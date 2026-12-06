"""Выбор интервалов по расшифровке и построение анимированных ASS-субтитров."""
import json
import os
import re
import urllib.request
import urllib.error
from pathlib import Path

KINDS = ("Юмор", "Эмоции", "Идея", "История", "Конфликт")
STYLES = {"Лайм": "&H0074F6BC", "Лаванда": "&H00FFAECD", "Янтарь": "&H0058CEFF"}


def classify(text):
    low = text.lower()
    if re.search(r"сме[хш]|шутк|анекдот|хохот|смешн", low):
        return "Юмор", 78
    if re.search(r"страш|боял|сл[её]з|радост|невозможно|ужас|восторг", low):
        return "Эмоции", 76
    score = 57 + 6 * min(3, len(re.findall(r"почему|оказалось|впервые|секрет|представьте|на самом деле", low)))
    return "Идея", score


def windows(segments, duration):
    """Отрезки с началом на реплике и предпочтением законченной фразы."""
    result = []
    terminal = re.compile(r'[.!?…][»”"]?$')
    dependent = re.compile(r"^(?:поэтому|потому что|как я (?:уже )?сказал|в этом смысле|именно так)\b", re.I)
    conclusion = re.compile(r"\b(?:в итоге|тогда я понял[аи]?|оказалось|с тех пор|в результате)\b", re.I)
    next_start = 0
    for i, seg in enumerate(segments):
        a = max(0, seg["start"])
        if a < next_start or duration - a < 20:
            continue
        opening = seg["text"].strip()
        previous = segments[i-1]["text"].strip() if i else ""
        gap = a - segments[i-1]["end"] if i else 0
        if i and not terminal.search(previous) and gap < .75:
            continue
        choices = []
        for j in range(i, len(segments)):
            end = min(duration, segments[j]["end"])
            if end - a > 60:
                break
            # Разрешаем короткий хвост тишины после последней фразы.
            if j == len(segments)-1 and end-a < 20 <= duration-a and a+20-end <= 1:
                end = a+20
            if end-a < 20:
                continue
            tail = segments[j]["text"].strip()
            pause = segments[j+1]["start"]-end if j+1 < len(segments) else 1.5
            finish = 10 * bool(terminal.search(tail)) + 3 * min(2,max(0,pause))
            finish += 8 * bool(conclusion.search(tail)) - 15 * tail.endswith("?")
            choices.append((finish - abs(end-a-40)*.08, j, end))
        if not choices:
            continue
        quality, last, b = max(choices)
        phrase = " ".join(s["text"].strip() for s in segments[i:last+1])
        kind, score = classify(phrase)
        score += 8 * ("?" in opening and last > i) - 14 * bool(dependent.search(opening))
        score -= 10 * previous.endswith("?")
        score += round(quality-10)
        result.append(dict(start=a, end=b, text=phrase, kind=kind, score=max(0,min(100,score)),
                           before=previous[-180:], after=segments[last+1]["text"][:180] if last+1<len(segments) else "",
                           title=" ".join(phrase.split()[:8]).strip(" ,;:") or "Фрагмент"))
        next_start = a + (3 if opening.endswith("?") else 6)
        # Следующий вопрос может начать самостоятельную историю даже через секунду.
        if i+1<len(segments) and "?" in segments[i+1]["text"]:
            next_start = a
    return result


def shortlist(rows, count):
    """Выбираем по одному кандидату из каждой последовательной группы реплик."""
    limit = 3 * count
    if len(rows) <= limit:
        return rows
    picked = []
    for group in range(limit):
        left = group * len(rows) // limit
        right = (group + 1) * len(rows) // limit
        middle = (rows[left]["start"] + rows[right-1]["start"]) / 2
        picked.append(max(rows[left:right], key=lambda r: (r["score"], -abs(r["start"]-middle))))
    return picked


def judge(batch, model, last=True):
    data = [{"id": i, "до": row.get("before",""), "клип": row["text"],
             "после": row.get("after","")} for i,row in enumerate(batch)]
    prompt = ("Ты монтажёр интервью. Зритель услышит ТОЛЬКО поле клип. Поля до и после нужны, "
              "чтобы обнаружить потерянный вопрос, непонятную отсылку или развязку за границей. "
              "Оцени интерес зрителя: ясно ли в первые секунды, кто чего хочет или что произошло? "
              "Есть ли конкретная деталь, развитие и ответ, поворот или законченная мысль? "
              "Если смысл зависит от соседнего текста или ответ остался за кадром, ставь максимум 45. "
              "За понятную, но банальную мысль 46–65. Выше 80 только за убедительный самостоятельный эпизод. "
              "Не повышай оценку только за эмоциональные слова. Верни clips с id, score (0–100), "
              "kind (Юмор, Эмоции, Идея, История, Конфликт), title (конкретный заголовок без выдумок).")
    properties = {"id": {"type": "integer", "minimum": 0, "maximum": len(batch)-1},
                  "score": {"type": "integer", "minimum": 0, "maximum": 100},
                  "kind": {"type": "string", "enum": list(KINDS)},
                  "title": {"type": "string", "minLength": 1}}
    schema = {"type": "object", "required": ["clips"], "properties": {
        "clips": {"type": "array", "minItems": len(batch), "maxItems": len(batch),
                  "items": {"type": "object", "properties": properties, "required": list(properties)}}}}
    body = dict(model=model, stream=False, format=schema, keep_alive=0 if last else "5m",
                options={"temperature": 0.15, "num_ctx": 8192},
                messages=[dict(role="system", content=prompt),
                          dict(role="user", content=json.dumps(data, ensure_ascii=False))])
    port = int(os.getenv("CLIP_STUDIO_OLLAMA_PORT", "11434"))
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/chat",
                                 data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as response:
            answer = json.loads(json.load(response)["message"]["content"])["clips"]
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")[:450]
        raise RuntimeError(f"Ollama вернула ошибку {error.code}. Проверьте модель {model}.\n{detail}") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError("Нет ответа от Ollama. Проверьте сервис или выберите быстрый поиск по тексту.") from error
    seen = set()
    for row in answer:
        i = row["id"]
        if type(i) is not int or i not in range(len(batch)) or i in seen:
            continue
        if row["kind"] in KINDS and type(row["score"]) is int and isinstance(row["title"], str) and row["title"].strip():
            batch[i].update(kind=row["kind"], score=max(0, min(100, row["score"])),
                            title=row["title"].strip()[:100])
            seen.add(i)
    if len(seen) != len(batch):
        raise ValueError("Модель вернула неполную оценку. Попробуйте повторить анализ.")


def select(rows, count):
    chosen = []
    for row in sorted(rows, key=lambda r: -r["score"]):
        if all(row["end"] <= old["start"] or row["start"] >= old["end"] for old in chosen):
            chosen.append(row)
            if len(chosen) >= count:
                break
    return chosen


def stamp(t):
    n = max(0, round(t * 100))
    return f"{n//360000}:{n//6000%60:02}:{n//100%60:02}.{n%100:02}"


def captions(path, segments, clip, style):
    a, b = clip["start"], clip["end"]
    words = []
    for s in segments:
        for w in s["words"]:
            left, right = max(a, w["start"]), min(b, w["end"])
            clean = re.sub(r"[{}\\\r\n]", "", w["text"]).strip()
            if right > left and clean:
                words.append((left-a, right-a, clean))
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,Segoe UI,72,&H00FFFFFF,&H00FFFFFF,&H00121018,&H80000000,-1,0,0,0,100,100,0,0,1,5,2,2,75,75,340,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    if clip.get("look", {}).get("captions"):
        Path(path).write_text(header+"\n".join(styled_events(segments,clip))+"\n", encoding="utf-8-sig")
        return
    events = []
    groups = []
    for w in words:
        if not groups or len(groups[-1]) == 4 or re.search(r'[.!?…][»"]?$', groups[-1][-1][2]) or w[0]-groups[-1][-1][1] > .42 or sum(len(v[2])+1 for v in groups[-1])+len(w[2]) > 29:
            groups.append([])
        groups[-1].append(w)
    for group in groups:
        for i, (start, end, _) in enumerate(group):
            end = group[i+1][0] if i+1 < len(group) else end
            if stamp(start) == stamp(end) or end <= start:
                continue
            parts = [w[2] if j != i else "{\\1c"+STYLES[style]+"&\\fscx105\\fscy105\\t(0,120,\\fscx100\\fscy100)}"+w[2]+"{\\rMain}"
                     for j, w in enumerate(group)]
            events.append(f"Dialogue: 0,{stamp(start)},{stamp(end)},Main,,0,0,0,,{' '.join(parts)}")
    Path(path).write_text(header + "\n".join(events) + "\n", encoding="utf-8-sig")



def styled_events(segments, clip):
    look = clip["look"]
    c = look["captions"]
    presets = json.loads(Path(__file__).with_name("presets.json").read_text("utf-8-sig"))
    fx = presets.get(c["preset"], presets["Lime"])[2]
    a, b = clip["start"], clip["end"]

    def color(value):
        return "&H"+value[5:7]+value[3:5]+value[1:3]+"&"

    def placement(o, outline, shadow):
        return rf"\an5\pos({round(o['x']*1080)},{round(o['y']*1920)})\fs{round(o['size'])}\1c{color(o['color'])}\bord{outline}\shad{shadow}"

    def clean(text):
        return re.sub(r"[{}\\\r\n]", " ", text).strip()

    def event(layer, left, right, tags, text):
        return f"Dialogue: {layer},{stamp(left)},{stamp(right)},Main,,0,0,0,,{{{tags}}}{text}"

    if c["enabled"]:
        base = placement(c,c["outline"],c["shadow"])
        accent = color(c["accent"])
        per = max(1,min(7,int(c["words"])))
        for segment in segments:
            words = [w for w in segment.get("words",[]) if w["end"]>a and w["start"]<b]
            for i,w in enumerate(words):
                left,right=max(a,w["start"])-a,min(b,w["end"])-a
                if stamp(left)==stamp(right):
                    continue
                group = words[i//per*per:i//per*per+per] if fx!="solo" else [w]
                animation = {
                    "pop":r"\fscx78\fscy78\t(0,125,\fscx100\fscy100)",
                    "bounce":r"\fscx85\fscy85\t(0,75,\fscx112\fscy112)\t(75,170,\fscx100\fscy100)",
                    "fade":r"\fad(85,85)",
                    "neon":r"\blur1.6\3c&H8F409E&\bord8",
                    "glass":r"\3a&H55&\bord11\blur1",
                }.get(fx,"")
                parts=[]
                for word in group:
                    text=clean(word["text"])
                    if c["upper"]:
                        text=text.upper()
                    if word is w and fx!="plain":
                        text=r"{\1c"+accent+"}"+text+r"{\1c"+color(c["color"])+"}"
                    parts.append(text)
                yield event(0,left,right,base+animation," ".join(parts))

    title = look.get("title",{})
    if title.get("text") and title.get("end",0)>0:
        yield event(1,0,min(b-a,title["end"]),placement(title,4,3)+r"\fad(160,0)",clean(title["text"]))
