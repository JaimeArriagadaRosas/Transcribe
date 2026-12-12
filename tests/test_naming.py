from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core.jobs import JobStore
from app.core.pipeline import PROVIDERS, process_local_file, process_url
from app.core.transcribe import _safe_output_stem
from app.main import menu
from app.providers.base import DownloadedMedia, DownloadedMediaBatch


URLS = {
    "zoom": "https://unab-cl.zoom.us/rec/play/example",
    "youtube": "https://youtu.be/example",
    "tiktok": "https://www.tiktok.com/@account/video/123456",
    "instagram": "https://www.instagram.com/reel/example/",
}


class NamingMenuTests(unittest.TestCase):
    def test_online_menu_accepts_enter_for_all_providers(self):
        for option, (provider, url) in enumerate(URLS.items(), 1):
            with self.subTest(provider=provider), \
                 patch("app.main.check_environment", return_value=[]), \
                 patch("app.main.process_url") as process, \
                 patch("builtins.input", side_effect=[str(option), url, "", "", "6"]) as read:
                self.assertEqual(menu(), 0)
                self.assertEqual(process.call_args.args[1:], (provider, url, ""))
                self.assertIn("Enter para nombre automático", read.call_args_list[2].args[0])

    def test_local_menu_requires_name(self):
        with patch("app.main.check_environment", return_value=[]), \
             patch("app.main.select_local_file", return_value=Path("sample.wav")), \
             patch("app.main.process_local_file") as process, \
             patch("builtins.input", side_effect=["5", "", "  ", "Mi audio", "", "6"]):
            self.assertEqual(menu(), 0)
            self.assertEqual(process.call_args.args[1:], (Path("sample.wav"), "Mi audio"))
        with self.assertRaisesRegex(ValueError, "obligatorio"):
            process_local_file(Path("."), Path("sample.wav"), "")


class PipelineNamingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "config.json").write_text("{}", encoding="utf-8")
        self.title = "Título: del proveedor"
        self.source_id = "abc123"
        self.count = 1
        self.fail_item = None
        for target, effect in [
            ("app.core.pipeline.ensure_mp3", self.audio),
            ("app.core.pipeline.ensure_flac", self.audio),
            ("app.core.pipeline.transcribe_audio", self.transcribe),
        ]:
            p = patch(target, side_effect=effect)
            p.start()
            self.addCleanup(p.stop)
        for provider in PROVIDERS.values():
            p = patch.object(provider, "download", side_effect=self.download)
            p.start()
            self.addCleanup(p.stop)

    def download(self, root, job_dir, url, config, logger):
        items = []
        for i in range(1, self.count + 1):
            video = job_dir / f"source_{i:03d}.mp4"
            video.write_bytes(b"video")
            items.append(DownloadedMedia(self.title, video, source_id=self.source_id))
        return DownloadedMediaBatch(self.title, items) if self.count > 1 else items[0]

    @staticmethod
    def audio(source, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"audio")
        return target

    def transcribe(self, audio, directory, config, logger, name):
        if self.fail_item and name.endswith(self.fail_item):
            raise RuntimeError("interrupted")
        stem = _safe_output_stem(name)
        result = dict(name=stem, model="test", language="es", device="cpu", compute_type="test")
        for kind in ("txt", "srt", "vtt"):
            path = directory / f"{stem}.{kind}"
            path.write_text("texto", encoding="utf-8")
            result[kind] = path
        return result

    def check(self, job, stem, mode):
        self.assertEqual(job.directory.name, f"{job.number:03d}_{job.provider}_{stem}")
        self.assertEqual(job.metadata["naming"]["mode"], mode)
        self.assertEqual(job.metadata["naming"]["resolved"], stem)
        self.assertEqual(job.metadata["transcription"]["name"], stem)
        self.assertEqual(job.metadata["status"], "completed")
        self.assertEqual(job.metadata["title"], self.title)
        self.assertEqual(JobStore(self.root).load(job.number).directory, job.directory)
        for i, item in enumerate(job.metadata["items"], 1):
            suffix = f"_{i:02d}" if self.count > 1 else ""
            for kind in ("txt", "srt", "vtt"):
                self.assertEqual(item[kind], f"{stem}{suffix}.{kind}")
                self.assertTrue((job.directory / item[kind]).is_file())

    def test_automatic_all_online_providers(self):
        for provider, url in URLS.items():
            with self.subTest(provider=provider):
                job = process_url(self.root, provider, url, "")
                self.check(job, "Título_ del proveedor", "automatic")

    def test_custom_all_online_providers(self):
        for provider, url in URLS.items():
            with self.subTest(provider=provider):
                job = process_url(self.root, provider, url, "Mi: título")
                self.check(job, "Mi_ título", "custom")

    def test_fallback_uses_source_identifier(self):
        self.title = "Sin título"
        job = process_url(self.root, "youtube", URLS["youtube"])
        self.check(job, "youtube_abc123", "automatic")

    def test_missing_id_uses_job_number(self):
        self.title = ""
        self.source_id = None
        job = process_url(self.root, "zoom", URLS["zoom"])
        self.check(job, "zoom_1", "automatic")

    def test_windows_reserved_name(self):
        job = process_url(self.root, "youtube", URLS["youtube"], "CON")
        self.check(job, "_CON", "custom")

    def test_batch_long_names_have_distinct_suffixes(self):
        self.count = 2
        self.title = "A" * 100
        job = process_url(self.root, "instagram", URLS["instagram"], "")
        self.check(job, "A" * 77, "automatic")
        self.assertEqual(len({item["txt"] for item in job.metadata["items"]}), 2)

    def test_resume_retains_resolved_name_even_if_title_changes(self):
        self.count = 2
        self.fail_item = "_02"
        url = URLS["instagram"]
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            process_url(self.root, "instagram", url, "")
        first = JobStore(self.root).load(1)
        self.assertEqual(first.metadata["naming"]["resolved"], "Título_ del proveedor")
        self.fail_item = None
        self.title = "Otro título"
        job = process_url(self.root, "instagram", url, "Nombre nuevo")
        self.check(job, "Título_ del proveedor", "automatic")
        self.assertEqual(job.number, 1)

    def test_completed_jobs_are_not_renamed(self):
        url = URLS["youtube"]
        job = process_url(self.root, "youtube", url, "Original")
        again = process_url(self.root, "youtube", url, "")
        self.assertEqual(job.directory, again.directory)
        self.assertEqual(job.number, again.number)


if __name__ == "__main__":
    unittest.main()
