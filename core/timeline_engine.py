"""Constrói a timeline a partir da análise do prompt.

IMPORTANTE: sem transcrição/alinhamento (Whisper), os tempos das cenas dentro de cada narração são
ESTIMADOS pela contagem de palavras. Todo clipe gerado carrega `meta.estimated = True` e o relatório
avisa o usuário. A duração total do bloco usa a duração real do áudio quando ela é conhecida.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from core.prompt_parser import ParseResult, ParsedBlock, ParsedScene
from models.clip import (
    Clip, KIND_IMAGE, KIND_MAP, KIND_MUSIC, KIND_NARRATION, KIND_SFX, KIND_TEXT, KIND_VIDEO,
)
from models.media import MediaAsset, MediaCategory, media_kind_for_ext
from models.timeline import Timeline

WORDS_PER_SECOND = 2.5          # ritmo médio de narração em português
BLOCK_GAP = 0.5                 # silêncio entre blocos
MIN_SCENE = 1.0
TEXT_DELAY = 0.3
TEXT_MAX = 4.0
DEFAULT_SFX = 1.5
MUSIC_VOLUME_DB = {"muito_baixa": -28, "baixa": -25, "padrao": -22, "alta": -16}


@dataclass
class BuildReport:
    timeline: Timeline
    clip_count: int = 0
    estimated_blocks: int = 0
    aligned_blocks: int = 0
    review: list = field(default_factory=list)     # [(arquivo visual, nº cena, status, score)]
    unresolved_files: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    @property
    def summary(self) -> str:
        return f"{self.clip_count} clipe(s), {self.timeline.duration:.1f} s"


def count_words(text: str) -> int:
    return len(re.findall(r"\w+", text, re.UNICODE))


def _asset(assets_by_id: dict, asset_id: Optional[str]) -> Optional[MediaAsset]:
    return assets_by_id.get(asset_id) if asset_id else None


def _visual_kind(asset: Optional[MediaAsset], name: str) -> str:
    if asset is not None:
        if asset.category == MediaCategory.MAP:
            return KIND_MAP
        return KIND_VIDEO if asset.kind == "video" else KIND_IMAGE
    k = media_kind_for_ext(Path(name).suffix)
    if "mapa" in name.lower() and k != "video":
        return KIND_MAP
    return KIND_VIDEO if k == "video" else KIND_IMAGE


def _scene_durations(scenes: list, total: float) -> list:
    weights = [max(1, count_words(s.phrase)) for s in scenes]
    wsum = float(sum(weights))
    raw = [total * w / wsum for w in weights]
    return raw


def build_timeline(result: ParseResult, assets: list, timings: Optional[dict] = None) -> BuildReport:
    """`timings`: {índice do bloco: [SceneTiming]} vindo do alinhamento com Whisper (mesma ordem das cenas).
    Blocos sem alinhamento usam tempos estimados por contagem de palavras."""
    timings = timings or {}
    assets_by_id = {a.id: a for a in assets}
    tl = Timeline()
    report = BuildReport(timeline=tl)
    cursor = 0.0
    music_clip: Optional[Clip] = None
    music_key = ""

    def close_music(at: float) -> None:
        nonlocal music_clip, music_key
        if music_clip is not None:
            music_clip.duration = max(0.1, at - music_clip.start)
        music_clip, music_key = None, ""

    for bi, block in enumerate(result.blocks):
        scenes: list = block.scenes
        if not scenes:
            continue
        audio_asset = _asset(assets_by_id, block.audio.asset_id) if block.audio else None
        words = sum(count_words(s.phrase) for s in scenes)
        estimated_total = max(MIN_SCENE * len(scenes), words / WORDS_PER_SECOND)
        if audio_asset and audio_asset.duration:
            block_dur, real = float(audio_asset.duration), True
        else:
            block_dur, real = estimated_total, False
            report.estimated_blocks += 1
            label = block.audio.name if block.audio else f"bloco {bi + 1}"
            report.notes.append(f"Duração de '{label}' estimada pela contagem de palavras (áudio sem duração conhecida).")

        t0 = cursor
        # narração (A1)
        if block.audio:
            tl.add_clip("A1", Clip(
                name=block.audio.name, kind=KIND_NARRATION, start=t0, duration=block_dur,
                source=audio_asset.path if audio_asset and audio_asset.path else block.audio.name,
                asset_id=audio_asset.id if audio_asset else None,
                meta={"estimated": not real, "unresolved": audio_asset is None, "block": block.number or bi + 1}))
            if audio_asset is None:
                report.unresolved_files.append(block.audio.name)

        # música (A2): continua entre blocos até ser trocada ou removida
        mus = block.music
        if mus is not None:
            if mus.action == "stop":
                close_music(t0)
            else:
                name = mus.ref.name if mus.ref else ""
                if music_clip is not None and music_key == name.lower():
                    pass  # mesma música: continua
                else:
                    close_music(t0)
                    masset = _asset(assets_by_id, mus.ref.asset_id) if mus.ref else None
                    music_clip = tl.add_clip("A2", Clip(
                        name=name, kind=KIND_MUSIC, start=t0, duration=block_dur,
                        source=masset.path if masset and masset.path else name,
                        asset_id=masset.id if masset else None,
                        meta={"volume_db": MUSIC_VOLUME_DB.get(mus.volume, -22), "volume": mus.volume,
                              "unresolved": masset is None}))
                    music_key = name.lower()
                    if masset is None:
                        report.unresolved_files.append(name)

        # cenas
        aligned = timings.get(bi)
        if aligned and len(aligned) == len(scenes):
            offsets = _aligned_offsets(aligned, block_dur)
            report.aligned_blocks += 1
            for k, (scene, tm) in enumerate(zip(scenes, aligned)):
                s0 = offsets[k]
                s1 = offsets[k + 1] if k + 1 < len(offsets) else block_dur
                meta = {"estimated": not tm.firm, "align_status": tm.status, "align_score": tm.score,
                        "align_text": tm.matched_text}
                _add_scene_clips(tl, scene, t0 + s0, s1 - s0, assets_by_id, report, meta)
                if not tm.firm:
                    report.review.append((scene.visual.name, tm.number, tm.status, tm.score))
        else:
            durations = _scene_durations(scenes, block_dur)
            s_start = t0
            for scene, dur in zip(scenes, durations):
                _add_scene_clips(tl, scene, s_start, dur, assets_by_id, report, {"estimated": True})
                s_start += dur

        cursor = t0 + block_dur
        if music_clip is not None:
            music_clip.duration = max(0.1, cursor - music_clip.start)
        cursor += BLOCK_GAP

    # a música termina com o último bloco
    if music_clip is not None:
        music_clip.duration = max(0.1, (cursor - BLOCK_GAP) - music_clip.start)

    report.clip_count = tl.clip_count
    if report.clip_count and report.aligned_blocks < sum(1 for b in result.blocks if b.scenes):
        report.notes.append("Blocos sem alinhamento com o áudio têm tempos das cenas ESTIMADOS por contagem de palavras. Ajuste na timeline.")
    if report.review:
        report.notes.append(f"{len(report.review)} cena(s) alinhadas com baixa confiança ou não localizadas: marcadas para revisão.")
    report.unresolved_files = sorted(set(report.unresolved_files), key=str.lower)
    return report


def _aligned_offsets(aligned: list, block_dur: float) -> list:
    """Início de cada cena relativo ao início do bloco. A 1ª cena cobre o começo (sem lacuna antes da fala)."""
    offs, prev = [], 0.0
    for k, tm in enumerate(aligned):
        s = 0.0 if k == 0 else (tm.start if tm.start is not None else prev)
        s = min(max(s, prev), block_dur)
        offs.append(s)
        prev = s
    return offs


def _add_scene_clips(tl: Timeline, scene: ParsedScene, start: float, dur: float,
                     assets_by_id: dict, report: BuildReport, base_meta: dict) -> None:
    estimated = base_meta.get("estimated", True)
    v = scene.visual
    asset = _asset(assets_by_id, v.asset_id)
    kind = _visual_kind(asset, v.name)
    track = "V1" if kind == KIND_VIDEO else "V2"
    meta = {**base_meta, "scene": scene.n, "phrase": scene.phrase, "unresolved": asset is None}
    if scene.motions:
        meta["motion"] = scene.motions[0]
    if scene.transitions:
        meta["transition"] = scene.transitions[0]
    tl.add_clip(track, Clip(name=v.name, kind=kind, start=start, duration=dur,
                            source=asset.path if asset and asset.path else v.name,
                            asset_id=asset.id if asset else None, meta=meta))
    if asset is None:
        report.unresolved_files.append(v.name)

    text_start = start + TEXT_DELAY
    text_dur = min(TEXT_MAX, max(1.0, dur - TEXT_DELAY))
    for txt in scene.texts:
        tl.add_clip("V3", Clip(name=txt, kind=KIND_TEXT, start=text_start, duration=text_dur,
                               meta={"text": txt, "estimated": estimated, "scene": scene.n}))
    for fx in scene.effects:
        fa = _asset(assets_by_id, fx.asset_id)
        tl.add_clip("A3", Clip(name=fx.name, kind=KIND_SFX, start=start,
                               duration=(fa.duration if fa and fa.duration else DEFAULT_SFX),
                               source=fa.path if fa and fa.path else fx.name,
                               asset_id=fa.id if fa else None,
                               meta={"estimated": estimated, "scene": scene.n, "unresolved": fa is None}))
        if fa is None:
            report.unresolved_files.append(fx.name)
