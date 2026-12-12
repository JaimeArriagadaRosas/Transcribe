import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core.jobs import JobStore
from app.core.pipeline import process_url
from app.providers.base import DownloadedMedia, DownloadedMediaBatch
from app.providers.instagram import InstagramProvider
from app.providers.social import normalize_social_url, prepare_social_access
from app.providers.tiktok import TikTokProvider


class SocialProviderTests(unittest.TestCase):
    def test_tiktok_urls(self):
        provider = TikTokProvider()
        for url in (
            "https://www.tiktok.com/@account/video/1234567890123456789",
            "https://www.tiktok.com/@torres.torresociel/video/7641375408507735316",
            "https://vm.tiktok.com/ZXexample/",
            "https://vt.tiktok.com/ZXexample/",
            "https://www.tiktok.com/t/ZXexample/",
        ):
            provider.validate_url(url)

    def test_rejects_tiktok_homepage_and_untrusted_host(self):
        provider = TikTokProvider()
        for url in ("https://www.tiktok.com/", "https://tiktok.com.evil.test/@a/video/123"):
            with self.assertRaises(ValueError):
                provider.validate_url(url)

    def test_instagram_urls(self):
        provider = InstagramProvider()
        for url in (
            "https://www.instagram.com/reel/C0example/",
            "https://www.instagram.com/p/C0example/?igsh=abc",
            "https://www.instagram.com/p/DeYZ4M-xrZR/",
            "https://www.instagram.com/tv/C0example/",
            "https://www.instagram.com/stories/account/1234567/",
        ):
            provider.validate_url(url)

    def test_instagram_rejects_profile_and_other_host(self):
        provider = InstagramProvider()
        for url in ("https://www.instagram.com/account/", "https://www.instagram.com.evil.test/p/a"):
            with self.assertRaises(ValueError):
                provider.validate_url(url)

    def test_tracking_parameters_are_removed(self):
        url = "https://www.instagram.com/reel/example/?igsh=abc"
        self.assertEqual(normalize_social_url(url), "https://www.instagram.com/reel/example/")

    @patch("app.providers.social._probe", return_value=(True, "OK"))
    @patch("app.providers.social.prepare_browser_session")
    def test_public_social_does_not_access_browser(self, browser, probe):
        with tempfile.TemporaryDirectory() as tmp:
            session = prepare_social_access(Path(tmp), "https://vm.tiktok.com/a/", "tiktok", {}, unittest.mock.Mock())
        self.assertEqual(session.source, "public")
        browser.assert_not_called()

    @patch("app.providers.social._probe", return_value=(False, "ERROR: HTTP Error 429"))
    @patch("app.providers.social.prepare_browser_session")
    def test_rate_limit_does_not_access_browser(self, browser, probe):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(RuntimeError, "429"):
            prepare_social_access(Path(tmp), "https://vm.tiktok.com/a/", "tiktok", {}, unittest.mock.Mock())
        browser.assert_not_called()



class InstagramNamingTests(unittest.TestCase):
    def test_user_name_controls_folder_and_transcripts_for_multiple_videos(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.json").write_text("{}", encoding="utf-8")
            url = "https://www.instagram.com/reel/example/"
            title = "Video by account"
            name = "Herramientas: animación 2D"

            def download(_root, job_dir, _url, _config, _logger):
                items = []
                for i in (1, 2):
                    video = job_dir / f"source_{i:03d}.mp4"
                    video.write_bytes(b"video")
                    items.append(DownloadedMedia(title, video, source_id=str(i)))
                return DownloadedMediaBatch(title, items)

            def audio(_source, target):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"audio")
                return target

            def transcribe(_audio, directory, _config, _logger, stem):
                # Use the actual output-name sanitizer so Windows names are valid.
                from app.core.transcribe import _safe_output_stem
                stem = _safe_output_stem(stem)
                result = dict(name=stem, model="test", language="es", device="cpu", compute_type="test")
                for kind in ("txt", "srt", "vtt"):
                    path = directory / f"{stem}.{kind}"
                    path.write_text("texto", encoding="utf-8")
                    result[kind] = path
                return result

            with patch("app.core.pipeline.PROVIDERS", {"instagram": InstagramProvider()}), \
                 patch.object(InstagramProvider, "download", side_effect=download), \
                 patch("app.core.pipeline.ensure_mp3", side_effect=audio), \
                 patch("app.core.pipeline.ensure_flac", side_effect=audio), \
                 patch("app.core.pipeline.transcribe_audio", side_effect=transcribe):
                job = process_url(root, "instagram", url, name)
                again = process_url(root, "instagram", url, "Otro nombre")

            self.assertEqual(job.directory.name, "001_instagram_Herramientas_ animación 2D")
            self.assertEqual(job.metadata["title"], title)
            self.assertEqual(job.metadata["status"], "completed")
            self.assertEqual(again.directory, job.directory)
            self.assertEqual(JobStore(root).load(job.number).directory, job.directory)
            index = json.loads((root / "data" / "jobs.json").read_text(encoding="utf-8"))
            self.assertEqual(index["jobs"][0]["directory"], job.directory.relative_to(root).as_posix())
            for i, item in enumerate(job.metadata["items"], 1):
                self.assertEqual(item["txt"], f"Herramientas_ animación 2D_{i:02d}.txt")
                self.assertTrue((job.directory / item["txt"]).is_file())


if __name__ == "__main__":
    unittest.main()
