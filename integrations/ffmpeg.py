"""FFmpeg/FFprobe: localização, análise de mídia e extração de quadros."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class ProbeInfo:
    duration: Optional[float] = None
    width: Optional[int] = None
    height: Optional[int] = None
    fmt: str = ""
    has_video: bool = False
    has_audio: bool = False


def _exe(name: str) -> str:
    return name + (".exe" if os.name == "nt" else "")


def find_ffmpeg(custom: str = "") -> Optional[Path]:
    """Ordem: caminho configurado → PATH → pacote WinGet (Gyan.FFmpeg) → imageio-ffmpeg."""
    if custom:
        p = Path(custom)
        if p.is_dir():
            p = p / _exe("ffmpeg")
        if p.is_file():
            return p
    found = shutil.which("ffmpeg")
    if found:
        return Path(found)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        base = Path(local) / "Microsoft" / "WinGet" / "Packages"
        if base.is_dir():
            for pkg in base.glob("*FFmpeg*"):
                for hit in pkg.rglob(_exe("ffmpeg")):
                    return hit
    try:  # opcional
        import imageio_ffmpeg  # type: ignore

        p = Path(imageio_ffmpeg.get_ffmpeg_exe())
        if p.is_file():
            return p
    except Exception:
        pass
    return None


_DUR_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_VID_RE = re.compile(r"Stream #\d+:\d+.*?: Video: .*?, (\d{2,5})x(\d{2,5})[ ,\[]")


def parse_ffmpeg_info(stderr: str) -> ProbeInfo:
    """Interpreta a saída de `ffmpeg -i arquivo` (usada quando não há ffprobe)."""
    info = ProbeInfo()
    m = _DUR_RE.search(stderr)
    if m:
        info.duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    info.has_audio = ": Audio:" in stderr
    v = _VID_RE.search(stderr)
    if v:
        info.has_video = True
        info.width, info.height = int(v.group(1)), int(v.group(2))
    elif ": Video:" in stderr:
        info.has_video = True
    f = re.search(r"Input #0, ([^,]+(?:,[^,]+)*?), from", stderr)
    if f:
        info.fmt = f.group(1).split(",")[0].strip()
    return info


class FFmpegTool:
    def __init__(self, custom_path: str = "") -> None:
        self.ffmpeg: Optional[Path] = find_ffmpeg(custom_path)
        self.ffprobe: Optional[Path] = None
        if self.ffmpeg:
            cand = self.ffmpeg.with_name(_exe("ffprobe"))
            if cand.is_file():
                self.ffprobe = cand
            else:
                which = shutil.which("ffprobe")
                self.ffprobe = Path(which) if which else None

    @property
    def available(self) -> bool:
        return self.ffmpeg is not None

    def version(self) -> str:
        if not self.ffmpeg:
            return ""
        try:
            out = subprocess.run([str(self.ffmpeg), "-version"], capture_output=True, text=True,
                                 timeout=10, creationflags=_NO_WINDOW)
            return (out.stdout or "").splitlines()[0] if out.stdout else ""
        except (OSError, subprocess.SubprocessError):
            return ""

    def probe(self, path: str) -> Optional[ProbeInfo]:
        if not self.ffmpeg:
            return None
        if self.ffprobe:
            info = self._probe_ffprobe(path)
            if info:
                return info
        try:
            out = subprocess.run([str(self.ffmpeg), "-hide_banner", "-i", path], capture_output=True,
                                 timeout=30, creationflags=_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            return None
        text = out.stderr.decode("utf-8", errors="replace")
        if "Duration:" not in text and "Stream #" not in text:
            return None
        return parse_ffmpeg_info(text)

    def _probe_ffprobe(self, path: str) -> Optional[ProbeInfo]:
        try:
            out = subprocess.run(
                [str(self.ffprobe), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
                capture_output=True, timeout=30, creationflags=_NO_WINDOW)
            data = json.loads(out.stdout.decode("utf-8", errors="replace") or "{}")
        except (OSError, subprocess.SubprocessError, ValueError):
            return None
        if not data.get("streams") and not data.get("format"):
            return None
        info = ProbeInfo()
        fmt = data.get("format", {})
        try:
            info.duration = float(fmt["duration"])
        except (KeyError, TypeError, ValueError):
            pass
        info.fmt = str(fmt.get("format_name", "")).split(",")[0]
        for s in data.get("streams", []):
            if s.get("codec_type") == "video" and not info.has_video:
                info.has_video = True
                info.width, info.height = s.get("width"), s.get("height")
            elif s.get("codec_type") == "audio":
                info.has_audio = True
        return info

    def extract_frame(self, path: str, t: float = 0.0, max_width: int = 640) -> Optional[bytes]:
        """Retorna um quadro PNG (bytes) em `t` segundos, ou None se falhar."""
        if not self.ffmpeg:
            return None
        cmd = [str(self.ffmpeg), "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, t):.3f}", "-i", path,
               "-frames:v", "1", "-vf", f"scale='min({max_width},iw)':-2", "-f", "image2pipe", "-vcodec", "png", "-"]
        try:
            out = subprocess.run(cmd, capture_output=True, timeout=30, creationflags=_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            return None
        return out.stdout if out.returncode == 0 and out.stdout else None
