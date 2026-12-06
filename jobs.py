"""Выполнение задач в отдельном дереве процессов Windows с атомарной публикацией результата."""
import ctypes
from ctypes import wintypes
import json
import os
import subprocess
import sys
import tempfile
import time
import shutil
from contextlib import contextmanager
from pathlib import Path


class ProcessGroup:
    def __init__(self):
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        for name, args, restype in (
            ("CreateJobObjectW", [ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
            ("AssignProcessToJobObject", [wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
            ("TerminateJobObject", [wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
            ("CloseHandle", [wintypes.HANDLE], wintypes.BOOL)):
            fn = getattr(api, name)
            fn.argtypes, fn.restype = args, restype
        self.api = api
        self.handle = api.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

    def assign(self, proc):
        if not self.api.AssignProcessToJobObject(self.handle, int(proc._handle)):
            raise ctypes.WinError(ctypes.get_last_error())

    def stop(self):
        if self.handle and not self.api.TerminateJobObject(self.handle, 1):
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self):
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None


@contextmanager
def task_directory():
    folder = tempfile.mkdtemp(prefix="yapvv-")
    try:
        yield folder
    finally:
        # Windows can briefly retain inherited log handles after TerminateJobObject.
        for attempt in range(100):
            try:
                shutil.rmtree(folder)
                break
            except PermissionError:
                if attempt == 99:
                    raise
                time.sleep(.05)


def execute(request, cancelled, progress):
    group = ProcessGroup()
    try:
        with task_directory() as tmp:
            root = Path(tmp)
            env = dict(os.environ, TMP=tmp, TEMP=tmp, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
            python = Path(sys.executable).with_name("python.exe")
            with (root/"errors.log").open("wb") as log:
                proc = subprocess.Popen([python, __file__, tmp], stdin=subprocess.PIPE,
                                        stdout=log, stderr=log, env=env, creationflags=subprocess.CREATE_NO_WINDOW)
                try:
                    group.assign(proc)
                    proc.stdin.write(json.dumps(request, ensure_ascii=False).encode("utf-8"))
                    proc.stdin.close()
                    previous = None
                    while proc.poll() is None:
                        if cancelled.wait(.15):
                            group.stop()
                            break
                        try:
                            status = json.loads((root/"status").read_text("utf-8"))
                        except (OSError, ValueError):
                            continue
                        if status != previous:
                            progress(status)
                            previous = status
                finally:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait()
                    group.stop()
            import time
            if request["op"] == "render":
                part = Path(request["folder"]) / (request["token"]+".part.mp4")
                for attempt in range(60):
                    try:
                        part.unlink(missing_ok=True)
                        break
                    except PermissionError:
                        if attempt == 59:
                            raise
                        time.sleep(.05)
            if cancelled.is_set():
                return None
            if not (root/"result").is_file():
                raise RuntimeError((root/"errors.log").read_text("utf-8",errors="replace")[-1200:] or "Обработка прервана.")
            result = json.loads((root/"result").read_text("utf-8"))
            if "error" in result:
                raise RuntimeError(result["error"])
            return result["value"]
    finally:
        group.close()


def run(request, progress):
    from pipeline import ROOT, analyze, read_project
    from performance import record, export_rate
    if request["op"] == "analyze":
        path = Path(request["source"])
        title = path.stem
        return analyze(path, title, *request["options"], progress)
    import hashlib
    import time
    from media import render
    p = request["project"]
    read_project(Path(p["transcript"]).with_name("project.json"))
    segments = json.loads(Path(p["transcript"]).read_text(encoding="utf-8"))
    folder = Path(request["folder"])
    preview, indices = request["preview"], request["indices"]
    style, mode = request["style"], request["mode"]
    started = time.monotonic()
    spans = [p["clips"][i]["end"]-p["clips"][i]["start"] for i in indices]
    total = sum(spans)
    completed = 0
    os.environ["CUTTER_RENDER_TOKEN"] = request["token"]
    for j, i in enumerate(indices):
        c = p["clips"][i]
        rate = (time.monotonic()-started)/completed if completed else (.16 if preview else export_rate(ROOT,mode))
        seconds = max(1, round((total-completed)*rate))
        progress(f'{"Предпросмотр" if preview else "Экспорт"} · {j+1}/{len(indices)} · ориентир до конца ≈ {seconds} с')
        if preview:
            signature = repr((c["start"], c["end"], style, mode, c.get("look"), "540p-v3")).encode()
            path = folder / ("preview-"+hashlib.sha256(signature).hexdigest()[:16]+".mp4")
        else:
            path = folder / f'{j+1:02d}_{c["kind"]}_{int(c["start"])}s.mp4'
        if not preview or not path.exists():
            clip_started=time.monotonic()
            render(p["path"], p["stream"], segments, c, style, mode, path, preview)
            if not preview and spans[j]>0:
                record(ROOT,"export-"+mode,(time.monotonic()-clip_started)/spans[j])
        completed += spans[j]
    return str(path if preview else folder)


if __name__ == "__main__":
    from pipeline import save
    root = Path(sys.argv[1])
    try:
        value = run(json.load(sys.stdin), lambda text: save(root/"status", text))
        save(root/"result", {"value": value})
    except Exception as exc:
        save(root/"result", {"error": str(exc)})

