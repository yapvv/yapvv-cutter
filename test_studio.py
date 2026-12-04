import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from editor import captions, judge, select, shortlist, windows
from media import coordinate
from pipeline import read_project, save


def speech(n):
    return [dict(start=t, end=t+3.5, text="Вот и развязка!", words=[
        dict(text="Вот", start=t, end=t+1), dict(text="и", start=t+1, end=t+2),
        dict(text="развязка!", start=t+2, end=t+3.5)]) for t in range(0, n, 4)]


class StudioTests(unittest.TestCase):
    def test_long_shortlist(self):
        rows = windows(speech(7200), 7200)
        best = rows[-2]
        best["score"] = 100
        picked = shortlist(rows, 5)
        self.assertEqual(len(picked), 15)
        self.assertIn(best, picked)
        self.assertLess(picked[0]["start"], 480)
        self.assertEqual(len(select(picked, 5)), 5)
        self.assertEqual(shortlist(rows[:3], 5), rows[:3])

    def test_intervals(self):
        for duration in (20, 21, 59, 60, 181, 3601):
            chosen = select(windows(speech(duration), duration), 5)
            self.assertTrue(chosen)
            self.assertLessEqual(len(chosen), 5)
            ordered = sorted(chosen, key=lambda c: c["start"])
            for i, c in enumerate(ordered):
                self.assertTrue(20 <= c["end"]-c["start"] <= 60)
                self.assertLessEqual(c["end"], duration)
                if i:
                    self.assertLessEqual(ordered[i-1]["end"], c["start"])

    def test_subtitles_clip_times(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"пример.ass"
            captions(path, speech(28), dict(start=4.5, end=24.5), "Лайм")
            text = path.read_text(encoding="utf-8-sig")
            self.assertIn("Dialogue: 0,0:00:00.00,", text)
            self.assertIn(",0:00:20.00,", text)
            self.assertIn(r"\t(0,120", text)
            self.assertIn("развязка!", text)

    def test_camera(self):
        expr = coordinate([(0,.2,.3),(1,.8,.3),(2,.81,.3)],1)
        self.assertIn("+0.6000", expr)
        self.assertEqual(coordinate([(0,.5,.5)],2), "0.5000")

    def test_ollama_response(self):
        from io import BytesIO
        for answer in ([], [{"id": 0, "kind": "Юмор", "score": 92, "title": "Микрофон"}]):
            response = BytesIO(json.dumps({"message": {"content": json.dumps({"clips": answer})}}).encode())
            with patch("urllib.request.urlopen", return_value=response):
                rows = [{"text": "Мы засмеялись."}]
                if answer:
                    judge(rows, "qwen2.5:7b")
                    self.assertEqual(rows[0]["score"], 92)
                else:
                    with self.assertRaises(ValueError):
                        judge(rows, "qwen2.5:7b")

    def test_changed_source(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)/"источник"
            source.write_bytes(b"video")
            project = Path(temp)/"project.json"
            save(project, dict(path=str(source), size=5, modified=source.stat().st_mtime_ns,
                               transcript=str(source)))
            self.assertEqual(read_project(project)["size"], 5)
            source.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                read_project(project)


if __name__ == "__main__":
    unittest.main()

