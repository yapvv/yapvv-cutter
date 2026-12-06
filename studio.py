"""Локальное окно WebView2. Обработка видео выполняется прежним рабочим процессом."""
import ctypes
import subprocess
from functools import lru_cache
import json
import math
import os
import secrets
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import bottle
import webview
from editor import STYLES
from jobs import execute
from media import probe
from pipeline import save, ROOT, transcript_path, read_project
from performance import detect, forecast, export_rate

HERE = Path(__file__).resolve().parent


class Studio:
    def __init__(self):
        self._lock = threading.RLock()
        self._cancel = threading.Event()
        self._thread = None
        self._state = dict(busy=False, status="Готово к работе", phase="idle", started=0,
                           source="", duration=None, project=None, preview=None, export="", version=0)
        self._files = {}
        self._projects = {}
        self._routes = bottle.Bottle()
        self._routes.get("/")(lambda: bottle.static_file("studio.html", root=str(HERE)))
        for name in ("studio.css","studio.js","clip-edit.js","clip-look.js","presets.json","Manrope.ttf","cutter.ico","ava.jpg"):
            self._routes.get("/"+name, callback=lambda name=name: bottle.static_file(name, root=str(HERE)))
        self._routes.get("/media/<key>", callback=self._media)
        self._routes.get("/thumbnail/<key>/<index:int>", callback=self._thumbnail)
        self._routes.get("/edit-source/<key>", callback=self._edit_source)
        self._routes.get("/edit-frame/<key>/<second:float>", callback=self._edit_frame)
        self._window = None

    @staticmethod
    @lru_cache(maxsize=96)
    def _frame(path, size, modified, stream, start):
        result = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(start), "-i", path,
             "-map", f"0:{stream}", "-frames:v", "1", "-vf", "scale=192:108:force_original_aspect_ratio=decrease",
             "-threads", "1", "-c:v", "mjpeg", "-f", "image2pipe", "pipe:1"],
            capture_output=True, timeout=18, creationflags=subprocess.CREATE_NO_WINDOW)
        return result.stdout if result.returncode == 0 else b""

    def _thumbnail(self, key, index):
        state = self.state()
        project = state["project"]
        if not project or key != state.get("thumbnailKey") or not 0 <= index < len(project["clips"]):
            bottle.abort(404)
        clip = project["clips"][index]
        frame = self._frame(project["path"], project["size"], project["modified"], project["stream"],
                            (clip["start"] + clip["end"]) / 2)
        if not frame:
            bottle.abort(404)
        bottle.response.content_type = "image/jpeg"
        bottle.response.set_header("Cache-Control", "private, max-age=86400")
        return frame

    def window_action(self, action):
        window = self._window
        if action == "minimize":
            window.minimize()
        elif action == "maximize":
            if ctypes.windll.user32.IsZoomed(self._handle()):
                window.restore()
            else:
                window.maximize()
        elif action == "quit":
            window.destroy()
        elif action in ("w","e","n","nw","ne","s","sw","se"):
            edge = ("w","e","n","nw","ne","s","sw","se").index(action) + 1
            ctypes.windll.user32.PostMessageW(self._handle(), 0x0112, 0xF000 + edge, 0)

    def _handle(self):
        return ctypes.c_void_p(self._window.native.Handle.ToInt64())

    def motion_preference(self):
        try:
            return json.loads((ROOT / "appearance.json").read_text("utf-8"))["motion"]
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def set_motion(self, enabled):
        save(ROOT / "appearance.json", {"motion": bool(enabled)})

    def _media(self, key):
        path = self._files.get(key)
        if path is None:
            bottle.abort(404)
        return bottle.static_file(path.name, root=str(path.parent), mimetype="video/mp4")

    def _set(self, **values):
        with self._lock:
            self._state.update(values)
            self._state["version"] += 1

    def state(self):
        with self._lock:
            return dict(self._state)

    def pick(self):
        if self.state()["busy"]:
            return
        names = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=(
            "Видео (*.mp4;*.mkv;*.mov;*.avi;*.webm;*.m4v;*.mts;*.m2ts)", "Все файлы (*.*)"))
        if names:
            path = Path(names[0]).resolve()
            duration, _ = probe(path)
            self._set(source=str(path),duration=duration,project=None,preview=None,export="",
                      status="Источник готов",phase="idle")

    def forecast(self, model, device, method, count):
        state=self.state()
        prediction=None
        if state["duration"]:
            try:
                cached=transcript_path(state["source"],model).is_file()
            except OSError:
                cached=False
            prediction=forecast(ROOT,state["duration"],model,device,method,int(count),cached)
        return dict(hardware=detect(),prediction=prediction, exportRates={m:export_rate(ROOT,m) for m in ("По говорящему","По центру")})

    def projects(self):
        rows = []
        for file in (ROOT/"Проекты").glob("*/project.json"):
            try:
                data = json.loads(file.read_text("utf-8"))
                stamp = file.stat().st_mtime
                rows.append(dict(key=file.parent.name,title=data["title"], count=len(data["clips"]),
                                 date=datetime.fromtimestamp(stamp).strftime("%d.%m.%Y · %H:%M"),stamp=stamp))
                self._projects[file.parent.name] = file
            except (OSError,ValueError,KeyError,TypeError):
                continue
        return sorted(rows,key=lambda row:-row["stamp"])

    def open_project(self, key=None):
        if self.state()["busy"]:
            return
        if key is None:
            files=self._window.create_file_dialog(webview.FileDialog.OPEN,file_types=("Проект (*.json)",))
            if not files:
                return
            file=files[0]
        else:
            file=self._projects[key]
        self._show(read_project(file), Path(file))

    def _show(self, project, file=None):
        self._project_file = file or Path(project["transcript"]).with_name("project.json")
        self._set(project=project,thumbnailKey=secrets.token_hex(12),source=project["path"],duration=project["duration"],preview=None,
                  export="",status="Подборка готова",phase="success")

    def _edit_project(self, key):
        state = self.state()
        if not state["project"] or key != state.get("thumbnailKey"):
            bottle.abort(404)
        return state["project"]

    def _edit_source(self, key):
        path = Path(self._edit_project(key)["path"])
        return bottle.static_file(path.name, root=str(path.parent))

    def _edit_frame(self, key, second):
        p = self._edit_project(key)
        if not 0 <= second < p["duration"]:
            bottle.abort(404)
        frame = self._frame(p["path"], p["size"], p["modified"], p["stream"], second)
        if not frame:
            bottle.abort(404)
        bottle.response.content_type = "image/jpeg"
        bottle.response.set_header("Cache-Control", "private, max-age=86400")
        return frame

    def _selected_clip(self, key, index):
        project = self._state["project"]
        if not project or key != self._state.get("thumbnailKey") or not 0 <= index < len(project["clips"]):
            raise ValueError("Откройте клип заново.")
        return project, project["clips"][index]

    def trim_context(self, key, index):
        with self._lock:
            project, clip = self._selected_clip(key, index)
            path = project["transcript"]
        segments = json.loads(Path(path).read_text("utf-8"))
        return [s for s in segments if s["end"] >= clip["start"]-100 and s["start"] <= clip["end"]+100]

    def trim_clip(self, key, index, start, end, look=None, apply_to=()):
        with self._lock:
            project, clip = self._selected_clip(key, index)
            if self._state["busy"]:
                raise ValueError("Дождитесь завершения обработки.")
            if not (math.isfinite(start) and math.isfinite(end)
                    and 0 <= start < end <= project["duration"] and 20-1e-8 <= end-start <= 60+1e-8):
                raise ValueError("Укажите границы внутри видео и длительность от 20 до 60 секунд.")
            segments = json.loads(Path(project["transcript"]).read_text("utf-8"))
            words = [w["text"].strip() for s in segments if s["end"] > start and s["start"] < end
                     for w in s.get("words", []) if start <= (w["start"]+w["end"])/2 < end]
            clips = list(project["clips"])
            clips[index] = dict(clip, start=start, end=end, text=" ".join(words),
                                original_bounds=clip.get("original_bounds", [clip["start"], clip["end"]]))
            if look is not None:
                clips[index]["look"] = look
                for target in apply_to:
                    if 0 <= target < len(clips) and target != index:
                        other = dict(clips[target].get("look", {}), captions=look["captions"])
                        clips[target] = dict(clips[target], look=other)
            updated = dict(project, clips=clips)
            save(self._project_file, updated)
            self._set(project=updated, preview=None, export="", status="Границы клипа сохранены", phase="success")

    def _start(self, request, phase, done):
        with self._lock:
            if self._state["busy"]:
                return
            self._cancel.clear()
            self._set(busy=True,started=time.time(),phase=phase,status="Подготовка…",export="")
        def work():
            try:
                result=execute(request,self._cancel,lambda msg:self._set(status=msg))
                if self._cancel.is_set():
                    self._set(status="Операция отменена",phase="idle")
                else:
                    done(result)
            except Exception as exc:
                self._set(status=str(exc),phase="error")
            finally:
                self._set(busy=False)
        self._thread=threading.Thread(target=work,daemon=True)
        self._thread.start()

    def analyze(self, model, device, method, count):
        source=self.state()["source"]
        if source:
            self._start(dict(op="analyze",source=source,options=[model,device,method,int(count)]),"analysis",self._show)

    def render(self, indices, style, mode, preview):
        state=self.state()
        p=state["project"]
        if state["busy"] or not p or not indices:
            return
        if style not in STYLES or mode not in ("По центру","По говорящему"):
            raise ValueError("Неизвестный стиль")
        if preview:
            folder=Path(p["transcript"]).parent
        else:
            dirs=self._window.create_file_dialog(webview.FileDialog.FOLDER)
            if not dirs:
                return
            folder=Path(dirs[0])/("Клипы "+datetime.now().strftime("%Y-%m-%d %H-%M-%S-%f"))
        def done(value):
            if preview:
                key=secrets.token_hex(16)
                self._files[key]=Path(value)
                self._set(preview=dict(url="/media/"+key,index=indices[0],style=style,mode=mode),
                          status="Предпросмотр готов",phase="success")
            else:
                self._set(export=value,status=f"Экспорт завершён · клипов: {len(indices)}",phase="success")
        self._start(dict(op="render",project=p,indices=indices,folder=str(folder),style=style,mode=mode,
                         preview=preview,token=uuid.uuid4().hex),"preview" if preview else "export",done)

    def folder(self):
        path=self.state()["export"]
        if path and Path(path).is_dir():
            os.startfile(path)

    def cancel(self):
        self._cancel.set()

    def _close(self):
        if self.state()["busy"]:
            if not self._window.create_confirmation_dialog("Закрыть студию?", "Отменить текущую обработку и выйти?"):
                return False
            self.cancel()
            if self._thread:
                self._thread.join(8)
        return True

    def mainloop(self):
        self._window=webview.create_window("yapvv - cutter", self._routes,js_api=self,
                                          width=1280,height=820,min_size=(580,420),background_color="#09090B",
                                          frameless=True,easy_drag=False)
        self._window.events.closing += self._close
        webview.start(gui="edgechromium",icon=str(HERE/"cutter.ico"))


if __name__ == "__main__":
    Studio().mainloop()


