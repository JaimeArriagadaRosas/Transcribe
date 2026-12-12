from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.providers.base import DownloadedMedia


def select_local_file() -> Path | None:
    """Open the native Windows file selection dialog; cancel is not an error."""
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    try:
        root.withdraw()
        selected = filedialog.askopenfilename(
            parent=root,
            title="Seleccionar archivo de audio o video",
            filetypes=[
                ("Audio y video", "*.mp4 *.mkv *.mov *.avi *.webm *.m4v *.wmv *.mpeg *.mpg *.mp3 *.wav *.flac *.m4a *.aac *.ogg *.opus *.wma *.aiff *.mka *.ts *.3gp"),
                ("Todos los archivos", "*.*"),
            ],
        )
        return Path(selected) if selected else None
    finally:
        root.destroy()


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True)
class LocalMedia:
    path: Path
    digest: str
    duration: float | None
    has_video: bool

    @property
    def key(self) -> str:
        # Versioned file identity; a modified file creates a new job.
        return f"{self.path.as_uri()}#sha256={self.digest}"

    def snapshot(self, job_dir: Path) -> DownloadedMedia:
        extension = self.path.suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,12}", extension):
            extension = ".media"
        target = job_dir / f"source{extension}"
        if not target.is_file() or _digest(target) != self.digest:
            partial = job_dir / ".source-copy.partial"
            try:
                shutil.copyfile(self.path, partial)
                if _digest(partial) != self.digest:
                    raise RuntimeError("El archivo original cambió durante la copia; selecciónalo nuevamente.")
                partial.replace(target)
            finally:
                partial.unlink(missing_ok=True)
        return DownloadedMedia(self.path.stem, target, self.duration, self.digest)


def inspect_local_file(path: Path) -> LocalMedia:
    path = path.expanduser().resolve(strict=True)
    if not path.is_file() or not path.stat().st_size:
        raise ValueError("Selecciona un archivo multimedia no vacío.")
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise ValueError("FFprobe no pudo leer el archivo multimedia: " + (result.stderr or "").strip()[-500:])
    info = json.loads(result.stdout)
    streams = info.get("streams", [])
    if not any(s.get("codec_type") == "audio" for s in streams):
        raise ValueError("El archivo no contiene una pista de audio.")
    has_video = any(
        s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        for s in streams
    )
    try:
        duration = float(info.get("format", {}).get("duration"))
        if not math.isfinite(duration) or duration <= 0:
            duration = None
    except (TypeError, ValueError):
        duration = None
    return LocalMedia(path, _digest(path), duration, has_video)
