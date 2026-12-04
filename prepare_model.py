"""Первичная загрузка Whisper small с проверкой всех файлов модели."""
import hashlib
import os
import shutil
import tempfile
import urllib.request
from pathlib import Path

from faster_whisper.utils import download_model
from pipeline import ROOT

REVISION = "536b0662742c02347bc0e980a01041f333bce120"
DIGESTS = {
    "config.json": "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828",
    "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
}


def valid(path):
    if not path.is_file():
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == DIGESTS[path.name]


def prepare():
    dest = ROOT / "Модели" / "small"
    dest.mkdir(parents=True, exist_ok=True)
    if all(valid(dest/name) for name in DIGESTS):
        return
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        staging = Path(tmp)
        try:
            download_model("small", output_dir=tmp, revision=REVISION)
        except Exception as err:
            print("Hugging Face недоступен. Загрузка недостающих файлов с ModelScope.", err)
        for name in DIGESTS:
            path = staging / name
            if not valid(path):
                url = "https://www.modelscope.cn/models/Systran/faster-whisper-small/resolve/master/"+name
                with urllib.request.urlopen(url, timeout=120) as response, path.open("wb") as out:
                    shutil.copyfileobj(response, out)
            if not valid(path):
                raise ValueError("Не совпала контрольная сумма файла "+name)
        for name in DIGESTS:
            os.replace(staging / name, dest / name)
    print("Whisper small готова.")


if __name__ == "__main__":
    prepare()

