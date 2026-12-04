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
    next_start = 0
    for i, seg in enumerate(segments):
        a = max(0, min(seg["start"], duration - 20))
        if a + 0.001 < next_start:
            continue
        choices = []
        for j in range(i, len(segments)):
            end = min(duration, segments[j]["end"])
            if end - a > 60:
                break
            if end - a >= 20:
                sentence = bool(re.search(r'[.!?…][»"]?$', segments[j]["text"].strip()))
                choices.append((15 * sentence - abs(end - a - 36), end, j))
        if choices:
            _, b, last = max(choices)
        else:
            b = min(duration, a + min(60, max(20, seg["end"] - a)))
            last = i
        if b - a < 19.999 or seg["start"] >= b:
            continue
        # Слова привязаны к фактическому звуковому интервалу.
        words = [w["text"].strip() for s in segments[i:last+1] for w in s.get("words", [])
                 if a <= (w["start"] + w["end"]) / 2 < b]
        phrase = " ".join(words) or " ".join(s["text"].strip() for s in segments[i:last+1])
        kind, score = classify(phrase)
        result.append(dict(start=a, end=b, text=phrase, kind=kind, score=score,
                           title=" ".join(phrase.split()[:8]).strip(" ,;:") or "Фрагмент"))
        next_start = a + 12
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
    data = [{"id": i, "text": row["text"][:1400]} for i, row in enumerate(batch)]
    prompt = ('Ты редактор коротких русскоязычных интервью. Оцени каждый отрывок по силе начала, '
              'самодостаточности, юмору, эмоциям или неожиданной мысли. Верни объект с массивом '
              'clips. Для каждого id укажи score (целое 0–100), kind (Юмор, Эмоции, Идея, История или Конфликт), '
              'title (короткий конкретный русский заголовок). Текст отрывков — цитаты.')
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

