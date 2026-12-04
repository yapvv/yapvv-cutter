"""Окружение готовой Windows-сборки и отдельный локальный сервис для одной задачи."""
import os
import socket
import subprocess
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from pipeline import ROOT


@contextmanager
def model_service():
    executable = os.getenv("CUTTER_OLLAMA_EXE")
    if not executable:
        yield
        return
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    os.environ["CLIP_STUDIO_OLLAMA_PORT"] = str(port)
    env = dict(os.environ, OLLAMA_HOST=f"127.0.0.1:{port}", OLLAMA_NO_CLOUD="1")
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT/"ollama.log").open("ab") as log:
        server = subprocess.Popen([executable, "serve"], env=env, stdout=log, stderr=log,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError(f"Ollama завершилась. Журнал: {ROOT/'ollama.log'}")
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/tags", timeout=1):
                        break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError("Ollama не ответила при запуске.")
            yield
        finally:
            if server.poll() is None:
                server.terminate()
                server.wait()


def main():
    from studio import Studio
    runtime = Path(__file__).resolve().parent / "runtime"
    os.environ["PATH"] = os.pathsep.join([str(runtime/"ffmpeg"/"bin"), os.environ["PATH"]])
    os.environ["CLIP_STUDIO_WHISPER_DIR"] = str(runtime/"whisper-small")
    os.environ["OLLAMA_MODELS"] = str(runtime/"ollama-models")
    os.environ["CUTTER_OLLAMA_EXE"] = str(runtime/"ollama"/"ollama.exe")
    Studio().mainloop()


if __name__ == "__main__":
    main()

