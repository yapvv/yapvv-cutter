"""Exercise CPU speech recognition and export with a synthetic Russian recording."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from media import render, run
from pipeline import analyze


def check_export():
    recording = Path(__file__).parent / "tests" / "fixtures" / "russian-speech.ogg"
    with TemporaryDirectory(prefix="cutter export ") as directory:
        source = Path(directory) / "Исходное видео.mp4"
        output = Path(directory) / "Готовый клип.mp4"
        run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=15",
            "-i", recording, "-shortest", "-threads", "1", "-c:v", "libx264", "-c:a", "aac", source,
        ])
        project = analyze(source, "Проверка распознавания", "small", "cpu", "Быстрый по тексту", 3, print)
        transcript = json.loads(Path(project["transcript"]).read_text(encoding="utf-8"))
        assert sum(len(segment["words"]) for segment in transcript) >= 15
        clip = project["clips"][0]
        render(source, project["stream"], transcript, clip, "Лайм", "По центру", output)
        streams = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", output]))["streams"]
        video = next(row for row in streams if row["codec_type"] == "video")
        assert (video["width"], video["height"], video["r_frame_rate"]) == (1080, 1920, "30/1")
        assert abs(float(video["duration"]) - (clip["end"] - clip["start"])) < .15
        assert any(row["codec_type"] == "audio" and row["codec_name"] == "aac" for row in streams)
        print("Russian speech recognition and MP4 export verified at 1080 × 1920, 30 fps, with AAC audio.")


if __name__ == "__main__":
    check_export()
