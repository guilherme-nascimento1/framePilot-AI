"""Transcrição local com faster-whisper: palavras com timestamps, VAD e cache por hash do áudio."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import time
from pathlib import Path
from typing import Callable, Optional

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

APP_ROOT = Path(__file__).resolve().parent.parent
MODEL_SIZES = ("tiny", "base", "small", "medium", "large-v3")


class TranscriptionCancelled(Exception):
    pass


def is_installed() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def cuda_available() -> bool:
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:  # noqa: BLE001
        return False


def status() -> tuple:
    if not is_installed():
        return False, "faster-whisper não instalado (execute install.bat)."
    gpu = "GPU NVIDIA (CUDA) disponível" if cuda_available() else "sem GPU CUDA: usará CPU (mais lento)"
    return True, f"faster-whisper instalado · {gpu}."


def _register_cuda_dlls() -> None:
    """Torna visíveis as DLLs cuBLAS/cuDNN instaladas via pip (nvidia-*-cu12) no Windows."""
    import site
    import sys

    bases = [Path(p) for p in site.getsitepackages()] + [Path(sys.prefix) / "Lib" / "site-packages"]
    for b in bases:
        for sub in ("cublas", "cudnn", "cuda_nvrtc"):
            d = b / "nvidia" / sub / "bin"
            if d.is_dir() and hasattr(os, "add_dll_directory"):
                os.add_dll_directory(str(d))
                os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")


def find_models_dir(configured: str = "", fallback: Optional[Path] = None) -> Path:
    """Pasta dos modelos: configurada → modelos_whisper ao lado da pasta do app (se existir) → pasta própria."""
    if configured:
        return Path(configured)
    legacy = APP_ROOT.parent / "modelos_whisper"
    if legacy.is_dir() and any(legacy.glob("models--*")):
        return legacy
    return fallback or (APP_ROOT / "models_whisper")


def model_downloaded(models_dir: Path, name: str) -> bool:
    return any(models_dir.glob(f"models--*faster-whisper-{name}"))


def suggest_model(gpu: bool, vram_gb: float = 0.0, ram_gb: float = 0.0) -> str:
    if gpu:
        return "large-v3" if vram_gb >= 8 else "medium" if vram_gb >= 5 else "small"
    return "small" if ram_gb >= 8 else "base"


def hash_audio(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


_models: dict = {}


def _load_model(name: str, device: str, models_dir: Path):
    from faster_whisper import WhisperModel

    _register_cuda_dlls()
    models_dir.mkdir(parents=True, exist_ok=True)
    options = {"auto": [("cuda", "float16"), ("cpu", "int8")], "cuda": [("cuda", "float16")], "cpu": [("cpu", "int8")]}
    last: Optional[Exception] = None
    for dev, ct in options.get(device, options["auto"]):
        key = (name, dev, ct, str(models_dir))
        if key in _models:
            return _models[key], dev, ct
        try:
            m = WhisperModel(name, device=dev, compute_type=ct, download_root=str(models_dir))
            _models[key] = m
            return m, dev, ct
        except Exception as e:  # noqa: BLE001 — CUDA ausente, libs faltando etc.
            last = e
    raise RuntimeError(f"Não foi possível carregar o modelo Whisper '{name}': {last}")


def detect_pauses(words: list, duration: float, minimum: float = 0.4) -> list:
    pauses = []
    if words and words[0]["start"] >= minimum:
        pauses.append((0.0, words[0]["start"]))
    for a, b in zip(words, words[1:]):
        if b["start"] - a["end"] >= minimum:
            pauses.append((a["end"], b["start"]))
    if words and duration - words[-1]["end"] >= minimum:
        pauses.append((words[-1]["end"], duration))
    return [{"start": round(s, 3), "end": round(e, 3), "duration": round(e - s, 3)} for s, e in pauses]


def transcribe(audio, cache_dir, model: str = "medium", device: str = "auto", models_dir: Optional[Path] = None,
               cancelled: Optional[Callable[[], bool]] = None, language: str = "pt") -> dict:
    """Devolve {words:[{word,start,end,prob}], segments, duration, pauses, ...}. Usa cache por hash do áudio."""
    audio = Path(audio)
    if not audio.is_file():
        raise FileNotFoundError(f"Áudio não encontrado: {audio}")
    h = hash_audio(audio)
    cache_file = Path(cache_dir) / f"{h}_{model}.json"
    if cache_file.is_file():
        data = json.loads(cache_file.read_text(encoding="utf-8"))
        data["from_cache"] = True
        return data
    if not is_installed():
        raise RuntimeError("faster-whisper não está instalado. Execute install.bat.")
    models_dir = models_dir or find_models_dir()
    t0 = time.time()
    order = ["cuda", "cpu"] if device == "auto" else [device]
    last: Optional[Exception] = None
    words: list = []
    segments: list = []
    used_dev = used_ct = ""
    info = None
    for attempt in order:
        try:
            m, used_dev, used_ct = _load_model(model, attempt, models_dir)
            seg_iter, info = m.transcribe(str(audio), language=language, word_timestamps=True, vad_filter=True,
                                          vad_parameters={"min_silence_duration_ms": 300}, beam_size=5)
            words, segments = [], []
            for s in seg_iter:  # execução preguiçosa: erro de CUDA aparece aqui
                if cancelled and cancelled():
                    raise TranscriptionCancelled()
                segments.append({"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip()})
                for w in s.words or []:
                    words.append({"word": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3),
                                  "prob": round(w.probability, 3)})
            last = None
            break
        except TranscriptionCancelled:
            raise
        except Exception as e:  # noqa: BLE001
            last = e
            for k in [k for k in _models if k[1] == attempt]:
                _models.pop(k, None)
    if last is not None or info is None:
        raise RuntimeError(f"A transcrição falhou: {last}")
    data = {"audio": str(audio), "hash": h, "model": model, "device": used_dev, "compute_type": used_ct,
            "language": info.language, "duration": round(info.duration, 3),
            "processing_seconds": round(time.time() - t0, 2), "segments": segments, "words": words,
            "pauses": detect_pauses(words, info.duration), "from_cache": False}
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, cache_file)
    return data
