import hashlib
import json
import os
import subprocess
import sys
import tempfile
import uuid
import time
import math
from pathlib import Path

from editor import judge, select, shortlist, windows
from media import probe
from performance import forecast, record

ROOT = Path(os.getenv("CLIP_STUDIO_HOME") or Path.home() / "Videos" / "AI Clip Studio")


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def transcript_path(source, model):
    path = Path(source).resolve(strict=True)
    stat = path.stat()
    identity = f"{path}|{stat.st_size}|{stat.st_mtime_ns}|{model}|ru-v1"
    return ROOT / "Проекты" / hashlib.sha256(identity.encode()).hexdigest()[:20] / "speech.json"


def transcribe(path, target, model_name, device):
    # Добавляем CUDA DLL из установленных wheel до импорта CTranslate2.
    import site
    handles = []
    if os.name == "nt" and device == "cuda":
        for base in site.getsitepackages():
            for folder in Path(base).glob("nvidia/*/bin"):
                os.environ["PATH"] = str(folder) + os.pathsep + os.environ["PATH"]
                handles.append(os.add_dll_directory(str(folder)))
    from faster_whisper import WhisperModel
    local = ROOT / "Модели" / model_name
    if model_name == "small" and os.getenv("CLIP_STUDIO_WHISPER_DIR"):
        local = Path(os.environ["CLIP_STUDIO_WHISPER_DIR"])
    model = WhisperModel(str(local) if (local / "model.bin").is_file() else model_name, device=device, compute_type="int8_float16" if device == "cuda" else "int8",
                         download_root=str(ROOT / "Модели"))
    segments, _ = model.transcribe(str(path), language="ru", vad_filter=True, word_timestamps=True, beam_size=3)
    rows = []
    last_report = 0
    for s in segments:
        if time.monotonic() - last_report >= 1 and sys.stdout:
            print(s.end, flush=True)
            last_report = time.monotonic()
        words = [dict(start=w.start, end=w.end, text=w.word) for w in s.words or []]
        if words:
            rows.append(dict(start=s.start, end=s.end, text=s.text, words=words))
    if not rows:
        raise ValueError("Разборчивой речи не обнаружено.")
    save(target, rows)


def analyze(source, title, model, device, method, count, progress):
    path = Path(source).resolve(strict=True)
    duration, stream = probe(path)
    stat = path.stat()
    transcript = transcript_path(path,model)
    folder = transcript.parent
    folder.mkdir(parents=True,exist_ok=True)
    if not transcript.exists():
        prediction = forecast(ROOT,duration,model,device,method,count)
        low, high = (math.ceil(prediction[k]/60) for k in ("low","high"))
        progress(f"Распознавание · {model} · ориентир на анализ {low}–{high} мин")
        started = time.monotonic()
        with tempfile.TemporaryFile() as log:
            with subprocess.Popen([sys.executable, __file__, str(path), str(transcript), model, device],
                                  stdout=subprocess.PIPE, stderr=log, text=True, encoding="utf-8",
                                  env={**os.environ, "PYTHONIOENCODING": "utf-8"}) as child:
                for line in child.stdout:
                    try:
                        position = min(duration, float(line.strip()))
                    except ValueError:
                        continue
                    if position > 0:
                        remaining = max(1, math.ceil((time.monotonic()-started)*(duration-position)/position))
                        progress(f"Распознавание · {position/duration:.0%} · до конца этапа ≈ {remaining} с")
            if child.returncode:
                log.seek(0)
                details = log.read().decode("utf-8", errors="replace").strip()
                reason = details.splitlines()[-1] if details else f"Код завершения {child.returncode}"
                report = folder / "whisper-error.log"
                report.write_text(details or reason, encoding="utf-8")
                raise RuntimeError(f"Ошибка распознавания: {reason}\nПолный отчёт: {report}")
        elapsed=time.monotonic()-started
        if elapsed>10:
            record(ROOT,"asr-"+model+device,(elapsed-8)/duration)
    segments = json.loads(transcript.read_text(encoding="utf-8"))
    rows = windows(segments, duration)
    if method == "Ollama · быстро":
        rows = shortlist(rows, count)
    if method in ("Ollama", "Ollama · быстро"):
        from portable import model_service
        batch_size = 4
        batches = math.ceil(len(rows)/batch_size)
        progress("Запуск локальной модели Ollama…")
        with model_service():
            started = time.monotonic()
            for start in range(0, len(rows), batch_size):
                done = start//batch_size
                rate = (time.monotonic()-started)/done if done else 65
                progress(f"Оценка Ollama · {done+1}/{batches} · до конца этапа ≈ {math.ceil(rate*(batches-done))} с")
                judge(rows[start:start+batch_size], "qwen2.5:7b", last=start+batch_size >= len(rows))
            if batches:
                record(ROOT,"ollama-context",(time.monotonic()-started)/batches)
        rows = [row for row in rows if row["score"] > 45]
        if not rows:
            raise ValueError("Модель не нашла самостоятельного эпизода длительностью 20–60 секунд.")
    chosen = select(rows, count)
    if not chosen:
        raise ValueError("Не удалось выделить фрагмент с речью длиной от 20 секунд.")
    project = dict(path=str(path), title=title, duration=duration, stream=stream, clips=chosen,
                   transcript=str(transcript), method=method, size=stat.st_size, modified=stat.st_mtime_ns)
    save(folder / "project.json", project)
    return project


def read_project(path):
    project = json.loads(Path(path).read_text(encoding="utf-8"))
    stat = Path(project["path"]).stat()
    if (project["size"], project["modified"]) != (stat.st_size, stat.st_mtime_ns):
        raise ValueError("Исходник изменился. Запустите анализ повторно.")
    if not Path(project["transcript"]).is_file():
        raise ValueError("Расшифровка не найдена. Запустите анализ повторно.")
    return project


if __name__ == "__main__":
    transcribe(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:5])


