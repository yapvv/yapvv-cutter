"""Локальное окно WebView2. Обработка видео выполняется прежним рабочим процессом."""
import json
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
from pipeline import ROOT, transcript_path, read_project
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
        for name in ("studio.css","studio.js","Manrope.ttf","cutter.ico"):
            self._routes.get("/"+name, callback=lambda name=name: bottle.static_file(name, root=str(HERE)))
        self._routes.get("/media/<key>", callback=self._media)
        self._window = None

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
        self._show(read_project(file))

    def _show(self, project):
        self._set(project=project,source=project["path"],duration=project["duration"],preview=None,
                  export="",status="Подборка готова",phase="success")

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
                                          width=1280,height=820,min_size=(580,420),background_color="#0E1015")
        self._window.events.closing += self._close
        webview.start(gui="edgechromium",icon=str(HERE/"cutter.ico"))


if __name__ == "__main__":
    Studio().mainloop()

