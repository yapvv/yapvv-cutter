import os
import subprocess
import time
from urllib.request import urlopen
import json

from portable import model_service

with model_service():
    env = os.environ.copy()
    server = "127.0.0.1:" + env.get("CLIP_STUDIO_OLLAMA_PORT", "11434")
    env["OLLAMA_HOST"] = server
    exe = env.get("CUTTER_OLLAMA_EXE", "ollama.exe")
    for attempt in range(20):
        try:
            with urlopen("http://" + server + "/api/tags", timeout=2) as response:
                models = json.load(response)["models"]
            break
        except OSError:
            if attempt == 0 and not env.get("CUTTER_OLLAMA_EXE"):
                subprocess.Popen([exe, "serve"], env=env, creationflags=subprocess.CREATE_NO_WINDOW,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            time.sleep(1)
    else:
        raise RuntimeError("Ollama не отвечает")
    if not any(m["name"] == "qwen2.5:7b" for m in models):
        print(">> Загружаем Qwen (около 4,7 ГБ)", flush=True)
        subprocess.run([exe, "pull", "qwen2.5:7b"], env=env, check=True)
