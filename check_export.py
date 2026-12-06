"""Check the FFmpeg export against a short, locally generated input."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from media import probe, render, run


def check_export():
    with TemporaryDirectory(prefix="cutter export ") as directory:
        source = Path(directory) / "Исходное видео.mp4"
        output = Path(directory) / "Готовый клип.mp4"
        run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=15",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
            "-t", "21", "-threads", "1", "-c:v", "libx264", "-c:a", "aac", source,
        ])
        duration, stream = probe(source)
        assert duration >= 20
        clip = {"start": 0, "end": 20}
        speech = [{"start": 0, "end": 2, "text": "Проверка экспорта", "words": [
            {"start": 0, "end": 1, "text": "Проверка"},
            {"start": 1, "end": 2, "text": "экспорта"},
        ]}]
        render(source, stream, speech, clip, "Лайм", "По центру", output)
        streams = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", output]))["streams"]
        video = next(row for row in streams if row["codec_type"] == "video")
        assert (video["width"], video["height"], video["r_frame_rate"]) == (1080, 1920, "30/1")
        assert abs(float(video["duration"]) - 20) < .1
        assert any(row["codec_type"] == "audio" and row["codec_name"] == "aac" for row in streams)
        print("MP4 export verified at 1080 × 1920, 30 fps, with AAC audio.")


if __name__ == "__main__":
    check_export()
