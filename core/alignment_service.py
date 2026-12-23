"""Orquestra a transcrição (Whisper) e o alinhamento de cada bloco do prompt. Sem dependência de Qt."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from core.aligner import align_block
from core.prompt_parser import ParseResult


@dataclass
class AlignmentOutcome:
    timings: dict = field(default_factory=dict)        # {índice do bloco: [SceneTiming]}
    skipped: list = field(default_factory=list)        # [(rótulo do bloco, motivo)]
    cached: int = 0
    transcribed: int = 0
    device: str = ""
    seconds: float = 0.0


def align_result(result: ParseResult, assets: list, cache_dir, model: str = "medium", device: str = "auto",
                 models_dir: Optional[Path] = None, progress: Optional[Callable[[int, int, str], None]] = None,
                 cancelled: Optional[Callable[[], bool]] = None, transcribe_fn=None) -> AlignmentOutcome:
    """Para cada bloco com áudio real no disco: transcreve e alinha as frases das cenas.
    `transcribe_fn` permite injetar a transcrição (testes)."""
    import time

    from integrations import whisper

    fn = transcribe_fn or whisper.transcribe
    by_id = {a.id: a for a in assets}
    out = AlignmentOutcome()
    t0 = time.time()
    work = [(i, b) for i, b in enumerate(result.blocks) if b.scenes]
    for k, (i, block) in enumerate(work):
        label = block.audio.name if block.audio else f"bloco {i + 1}"
        if cancelled and cancelled():
            from integrations.whisper import TranscriptionCancelled

            raise TranscriptionCancelled()
        if progress:
            progress(k, len(work), label)
        asset = by_id.get(block.audio.asset_id) if block.audio and block.audio.asset_id else None
        if asset is None:
            out.skipped.append((label, "áudio não encontrado na biblioteca"))
            continue
        if not asset.path or not Path(asset.path).is_file():
            out.skipped.append((label, "arquivo de áudio ausente no disco"))
            continue
        data = fn(asset.path, cache_dir, model=model, device=device, models_dir=models_dir, cancelled=cancelled)
        out.cached += 1 if data.get("from_cache") else 0
        out.transcribed += 0 if data.get("from_cache") else 1
        out.device = data.get("device", out.device)
        out.timings[i] = align_block([(s.n, s.phrase) for s in block.scenes], data)
    if progress:
        progress(len(work), len(work), "")
    out.seconds = time.time() - t0
    return out
