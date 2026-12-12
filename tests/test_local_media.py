from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core.local_media import inspect_local_file
from app.core.pipeline import process_local_file
from app.main import menu


class LocalMenuTests(unittest.TestCase):
    @patch("app.main.check_environment", return_value=[])
    @patch("app.main.process_local_file")
    @patch("app.main.select_local_file", return_value=Path("sample.wav"))
    @patch("builtins.input", side_effect=["5", "test", "", "6"])
    def test_selection_dispatches_to_local_pipeline(self, _input, _select, process, _diagnostics):
        self.assertEqual(menu(), 0)
        self.assertEqual(process.call_args.args[1:], (Path("sample.wav"), "test"))

    @patch("app.main.check_environment", return_value=[])
    @patch("app.main.process_local_file")
    @patch("app.main.select_local_file", return_value=None)
    @patch("builtins.input", side_effect=["5", "", "6"])
    def test_cancel_returns_to_menu(self, _input, _select, process, _diagnostics):
        self.assertEqual(menu(), 0)
        process.assert_not_called()


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg and FFprobe required")
class LocalMediaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "project"
        self.root.mkdir()
        (self.root / "config.json").write_text(json.dumps({"delete_temporary_audio": True}), encoding="utf-8")
        self.source = Path(self.tmp.name) / "prueba con espacios.wav"
        self.ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=1", str(self.source))

    def ffmpeg(self, *args):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True, capture_output=True)

    @staticmethod
    def transcribe(audio, job_dir, config, logger, name):
        assert audio.is_file() and audio.stat().st_size > 0
        result = dict(name=name, model="test", language="es", device="cpu", compute_type="test")
        for extension, text in {"txt": "test", "srt": "test", "vtt": "WEBVTT"}.items():
            path = job_dir / f"{name}.{extension}"
            path.write_text(text, encoding="utf-8")
            result[extension] = path
        return result

    def test_local_audio_and_duplicate(self):
        before = hashlib.sha256(self.source.read_bytes()).hexdigest()
        with patch("app.core.pipeline.transcribe_audio", side_effect=self.transcribe) as mocked:
            job = process_local_file(self.root, self.source, "prueba")
            repeated = process_local_file(self.root, self.source, "otro")
        self.assertEqual(mocked.call_count, 1)
        self.assertEqual(job.number, repeated.number)
        self.assertEqual(job.metadata["status"], "completed")
        self.assertIsNone(job.metadata["files"]["video"])
        self.assertEqual(job.metadata["source_sha256"], before)
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), before)
        self.assertEqual((job.directory / job.metadata["files"]["source"]).read_bytes(), self.source.read_bytes())
        for key in ("audio", "txt", "srt", "vtt"):
            self.assertTrue((job.directory / job.metadata["files"][key]).is_file())
        self.assertFalse((self.root / "temp" / f"{job.number:03d}").exists())

    def test_local_video(self):
        video = self.source.with_suffix(".mp4")
        self.ffmpeg("-f", "lavfi", "-i", "color=c=black:s=64x64:d=1", "-i", str(self.source), "-shortest", "-c:v", "mpeg4", "-c:a", "aac", str(video))
        with patch("app.core.pipeline.transcribe_audio", side_effect=self.transcribe):
            job = process_local_file(self.root, video, "video")
        self.assertEqual(job.metadata["files"]["video"], job.metadata["files"]["source"])
        self.assertTrue((job.directory / job.metadata["files"]["audio"]).is_file())

    def test_local_mp3_keeps_original_encoding(self):
        mp3 = self.source.with_suffix(".mp3")
        self.ffmpeg("-i", str(self.source), str(mp3))
        with patch("app.core.pipeline.transcribe_audio", side_effect=self.transcribe), patch("app.core.pipeline.ensure_mp3") as convert:
            job = process_local_file(self.root, mp3, "mp3")
        convert.assert_not_called()
        self.assertEqual(job.metadata["files"]["audio"], job.metadata["files"]["source"])
        self.assertEqual((job.directory / job.metadata["files"]["audio"]).read_bytes(), mp3.read_bytes())

    def test_changed_source_gets_new_job(self):
        with patch("app.core.pipeline.transcribe_audio", side_effect=self.transcribe):
            first = process_local_file(self.root, self.source, "first")
            self.ffmpeg("-f", "lavfi", "-i", "sine=frequency=880:duration=1", str(self.source))
            second = process_local_file(self.root, self.source, "second")
        self.assertNotEqual(first.number, second.number)

    def test_invalid_file_and_video_without_audio(self):
        invalid = self.source.with_suffix(".txt")
        invalid.write_text("not media", encoding="utf-8")
        with self.assertRaises(ValueError):
            inspect_local_file(invalid)
        silent = self.source.with_suffix(".mp4")
        self.ffmpeg("-f", "lavfi", "-i", "color=c=black:s=64x64:d=1", "-c:v", "mpeg4", str(silent))
        with self.assertRaisesRegex(ValueError, "pista de audio"):
            process_local_file(self.root, silent, "invalid")
        self.assertFalse((self.root / "data" / "jobs.json").exists())

    def test_resume_after_transcription_failure(self):
        with patch("app.core.pipeline.transcribe_audio", side_effect=RuntimeError("test failure")):
            with self.assertRaises(RuntimeError):
                process_local_file(self.root, self.source, "resume")
        with patch("app.core.pipeline.transcribe_audio", side_effect=self.transcribe):
            job = process_local_file(self.root, self.source, "resume")
        self.assertEqual(job.number, 1)
        self.assertEqual(job.metadata["status"], "completed")


if __name__ == "__main__":
    unittest.main()
