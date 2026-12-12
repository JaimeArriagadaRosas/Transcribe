from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

from app.core.audio import ensure_flac, ensure_mp3
from app.core.jobs import Job, JobStore
from app.core.local_media import LocalMedia, inspect_local_file
from app.core.transcribe import _safe_output_stem, transcribe_audio
from app.providers.base import DownloadedMedia, DownloadedMediaBatch
from app.providers.instagram import InstagramProvider
from app.providers.tiktok import TikTokProvider
from app.providers.youtube import YouTubeProvider
from app.providers.zoom import ZoomProvider


PROVIDERS = {
    "zoom": ZoomProvider(),
    "youtube": YouTubeProvider(),
    "tiktok": TikTokProvider(),
    "instagram": InstagramProvider(),
}


def load_config(root: Path) -> dict:
    path = root / "config.json"
    if not path.is_file():
        raise RuntimeError("No existe config.json")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def setup_logger(root: Path, number: int) -> logging.Logger:
    logs = root / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(f"mediatranscribe-{number}-{time.time_ns()}")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    handler = logging.FileHandler(logs / f"job_{number:03d}.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    return logger


def _relative(job: Job, path: Path) -> str:
    return path.resolve().relative_to(job.directory.resolve()).as_posix()


def _resolve_name(requested: str | None, title: str | None, source_id: str | None,
                  provider: str, number: int, item_count: int) -> str:
    # Reserve space for batch suffixes so truncation cannot merge two outputs.
    suffix_length = len(f"_{item_count:02d}") if item_count > 1 else 0
    max_length = 80 - suffix_length
    fallback = f"{provider}_{source_id or number}"
    fallback = _safe_output_stem(fallback, f"{provider}_{number}", max_length)
    candidate = (requested or "").strip()
    if not candidate:
        candidate = (title or "").strip()
        if candidate.lower() in {"", "sin título", "untitled", "video", "media", "source"} or re.fullmatch(r"source_\d+_.+", candidate, re.I):
            candidate = fallback
    name = _safe_output_stem(candidate, fallback, max_length)
    # Windows reserves these basenames even when they have an extension.
    if re.match(r"^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)", name, re.I):
        name = "_" + name[:max_length - 1]
    return name


def process_url(root: Path, provider_name: str, url: str, transcription_name: str | None = None) -> Job:
    provider = PROVIDERS[provider_name]
    provider.validate_url(url)
    return _process_source(root, provider_name, url, transcription_name, provider=provider)


def process_local_file(root: Path, source: Path, transcription_name: str) -> Job:
    if not transcription_name or not transcription_name.strip():
        raise ValueError("El nombre es obligatorio para un archivo local.")
    local = inspect_local_file(source)
    return _process_source(root, "local", local.key, transcription_name, local=local)


def _process_source(
    root: Path, provider_name: str, url: str, transcription_name: str | None,
    *, provider=None, local: LocalMedia | None = None,
) -> Job:
    root = root.resolve()
    config = load_config(root)
    store = JobStore(root)
    existing = store.find_by_url(url)
    if existing:
        existing_job = store.load(int(existing["number"]))
        if existing_job.metadata.get("status") == "completed":
            print(f"Esta fuente ya está completada como trabajo #{existing_job.number:03d}.")
            return existing_job
        print(f"Reanudando trabajo #{existing_job.number:03d}...")
        job = existing_job
    else:
        job = store.create(provider_name, url, transcription_name)

    # Keep the original decision across retries, including after a partial batch.
    naming = job.metadata.get("naming")
    if not isinstance(naming, dict):
        requested = (transcription_name or "").strip() or None
        # An older unfinished job has no naming record. An empty response
        # retains its previous name when available rather than discarding it.
        if existing and requested is None:
            previous = job.metadata.get("transcription", {}).get("name")
            if previous and job.metadata.get("items"):
                previous = re.sub(r"_\d{2,}$", "", previous) if len(job.metadata["items"]) > 1 else previous
            requested = previous or None
        naming = {"mode": "custom" if requested else "automatic",
                  "requested": requested, "resolved": None}
        job.metadata["naming"] = naming
    elif existing:
        print("Se conserva el nombre del trabajo original al reanudarlo.")
    store.save(job)

    logger = setup_logger(root, job.number)
    try:
        job.metadata["status"] = "importing" if local else "downloading"
        job.metadata["error"] = None
        store.save(job)

        if local:
            print("[1/5] Archivo local validado.")
            print("[2/5] Preparando copia del archivo...")
            downloaded = local.snapshot(job.directory)
        else:
            downloaded = provider.download(root, job.directory, url, config, logger)
        is_batch = isinstance(downloaded, DownloadedMediaBatch)
        items = downloaded.items if is_batch else [downloaded]
        if not items:
            raise RuntimeError("La fuente no entregó archivos para transcribir")
        media = items[0]
        job.metadata["title"] = downloaded.title
        job.metadata["duration"] = media.duration
        job.metadata["source_id"] = media.source_id
        if local:
            job.metadata["files"]["source"] = _relative(job, media.video_path)
            job.metadata["source_sha256"] = local.digest
            job.metadata["files"]["video"] = _relative(job, media.video_path) if local.has_video else None
        else:
            job.metadata["files"]["video"] = _relative(job, media.video_path)
        job.metadata["status"] = "downloaded"
        resolved_name = naming.get("resolved")
        if not resolved_name:
            resolved_name = _resolve_name(naming.get("requested"), downloaded.title,
                                          media.source_id, provider_name, job.number, len(items))
            naming["resolved"] = resolved_name
        print(f"      Nombre: {resolved_name}")
        job.metadata.setdefault("transcription", {})["name"] = resolved_name
        job = store.finalize_directory_name(job, resolved_name)
        store.save(job)

        temp_dir = root / "temp" / f"{job.number:03d}"
        completed_items = []
        for i, item in enumerate(items, start=1):
            video = job.directory / item.video_path.name
            if not video.is_file() or not video.stat().st_size:
                raise RuntimeError(f"No se encontró el archivo {i} después de renombrar el trabajo")
            suffix = f"_{i:02d}" if is_batch and len(items) > 1 else ""
            name = f"{resolved_name}{suffix}"
            mp3 = job.directory / (f"audio{suffix}.mp3")
            flac = temp_dir / (f"audio{suffix}.flac")
            print(f"[3/5] Generando MP3{suffix}...")
            if local and video.suffix.lower() == ".mp3":
                mp3 = video  # The verified snapshot is already MP3; avoid lossy re-encoding.
            else:
                mp3 = ensure_mp3(video, mp3)
            if i == 1:
                job.metadata["files"]["audio"] = _relative(job, mp3)
            job.metadata["status"] = "audio_ready"
            store.save(job)

            print(f"[4/5] Transcribiendo{suffix}...")
            flac = ensure_flac(video, flac)
            result = transcribe_audio(flac, job.directory, config, logger, name)
            output_files = {kind: _relative(job, result[kind]) for kind in ("txt", "srt", "vtt")}
            if i == 1:
                job.metadata["files"].update(output_files)
            completed_items.append({
                "source_id": item.source_id,
                "video": _relative(job, video) if not local or local.has_video else None,
                "audio": _relative(job, mp3), **output_files,
            })
            if local:
                completed_items[-1]["source"] = _relative(job, video)
            job.metadata["items"] = completed_items
            job.metadata["transcription"] = {
                "name": resolved_name, "model": result["model"],
                "language": result["language"], "device": result["device"],
                "compute_type": result["compute_type"],
            }
            store.save(job)
            if bool(config.get("delete_temporary_audio", True)):
                flac.unlink(missing_ok=True)

        job.metadata["status"] = "completed"
        job.metadata["error"] = None
        store.save(job)
        if bool(config.get("delete_temporary_audio", True)):
            try:
                temp_dir.rmdir()
            except OSError:
                pass
        print("[5/5] Guardando resultados...")
        print(f"[OK] Trabajo #{job.number:03d} completado")
        print(f"  {job.directory.relative_to(root)}")
        return job
    except KeyboardInterrupt:
        job.metadata["status"] = "interrupted"
        job.metadata["error"] = "Interrumpido por el usuario"
        store.save(job)
        raise
    except Exception as exc:
        job.metadata["status"] = "failed"
        job.metadata["error"] = str(exc)[:4000]
        store.save(job)
        logger.exception("Trabajo fallido")
        raise
    finally:
        for handler in list(logger.handlers):
            handler.flush()
            handler.close()
            logger.removeHandler(handler)
