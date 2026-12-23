"""Parser básico (por regras) de instruções de montagem. NÃO usa inteligência artificial.

Formato reconhecido (ver README):

    Áudio 1 · N01_introducao.mp3
    Música: musica_misterio bem baixinha desde o primeiro segundo.
    1. "Brasil. Domingo, trinta e um de maio..." → mapa_rio_galeao.mp4.
       Texto: BRASIL · 31/05/2009.
       Efeito: som_maquina_escrever.
       Efeito: zoom lento.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from models.media import AUDIO_EXTS, IMAGE_EXTS, VIDEO_EXTS

# ---- vocabulário ----------------------------------------------------------
MOTIONS = [
    (re.compile(r"^zoom[\s_-]*(in|lento|suave)?$|^aproximar", re.I), "zoom_in"),
    (re.compile(r"^zoom[\s_-]*(out|inverso)|^zoom\s+lento\s+(out|inverso)|^afastar", re.I), "zoom_out"),
    (re.compile(r"^pan[\s_-]*(para\s+)?(a\s+)?esquerda|^pan[\s_-]*left", re.I), "pan_left"),
    (re.compile(r"^pan[\s_-]*(para\s+)?(a\s+)?direita|^pan[\s_-]*right", re.I), "pan_right"),
    (re.compile(r"^(parado|est[áa]tico|sem\s+movimento)$", re.I), "static"),
]
TRANSITIONS = [
    (re.compile(r"fade.*(preto|black)|escurec", re.I), "fade_black"),
    (re.compile(r"^(fade|dissolve|dissolver|crossfade|fus[ãa]o)", re.I), "dissolve"),
    (re.compile(r"^corte(\s+seco)?$", re.I), "cut"),
]
MOTION_LABELS = {"zoom_in": "Zoom lento", "zoom_out": "Zoom out", "pan_left": "Pan à esquerda",
                 "pan_right": "Pan à direita", "static": "Parado"}
TRANSITION_LABELS = {"fade_black": "Fade para preto", "dissolve": "Dissolução", "cut": "Corte seco"}

_AUDIO_RE = re.compile(r"^[ÁáAa]udio\s*(?P<num>\d+)?\s*[·•|:\-–—]\s*(?P<file>\S+)\s*$")
_MUSIC_RE = re.compile(r"^M[úuÚU]sica\s*:\s*(?P<body>.+)$", re.I)
_SCENE_RE = re.compile(
    r"^(?P<n>\d+)\s*[.)]\s*[\"“”](?P<phrase>.*?)[\"“”]\s*(?:→|->|=>|—>|➜)\s*(?P<rest>.+)$")
_SCENE_NO_ARROW_RE = re.compile(r"^\d+\s*[.)]\s*[\"“”]")
_DIRECTIVE_RE = re.compile(r"^(?P<key>Texto|Efeito|Som|Movimento|Transi[çc][ãa]o)\s*:\s*(?P<val>.+)$", re.I)
_FILE_TOKEN_RE = re.compile(r"[\w\-.]+")
_VOLUME_RE = [
    (re.compile(r"bem\s+baix|muito\s+baix", re.I), "muito_baixa"),
    (re.compile(r"baix", re.I), "baixa"),
    (re.compile(r"alt[ao]|forte", re.I), "alta"),
]
_MEDIA_EXTS = AUDIO_EXTS | VIDEO_EXTS | IMAGE_EXTS


# ---- estruturas --------------------------------------------------------------
@dataclass
class FileRef:
    name: str
    line: int
    role: str                      # audio | visual | music | sfx
    asset_id: Optional[str] = None
    found: Optional[bool] = None   # None = ainda não resolvido


@dataclass
class ParsedMusic:
    ref: Optional[FileRef]
    action: str = "start"          # start | stop
    volume: str = "padrao"
    from_start: bool = False
    line: int = 0
    raw: str = ""


@dataclass
class ParsedScene:
    n: int
    line: int
    phrase: str
    visual: FileRef
    texts: list = field(default_factory=list)
    effects: list = field(default_factory=list)       # list[FileRef]
    motions: list = field(default_factory=list)       # list[str] normalizados
    transitions: list = field(default_factory=list)
    notes: list = field(default_factory=list)


@dataclass
class ParsedBlock:
    audio: Optional[FileRef]
    number: Optional[int]
    line: int
    music: Optional[ParsedMusic] = None
    scenes: list = field(default_factory=list)


@dataclass
class Message:
    line: int
    text: str


@dataclass
class ParseResult:
    blocks: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    recognized: list = field(default_factory=list)    # [(tipo, valor, linha)]

    @property
    def scene_count(self) -> int:
        return sum(len(b.scenes) for b in self.blocks)

    @property
    def ok(self) -> bool:
        return not self.errors and self.scene_count > 0

    def file_refs(self) -> list:
        refs: list = []
        for b in self.blocks:
            if b.audio:
                refs.append(b.audio)
            if b.music and b.music.ref:
                refs.append(b.music.ref)
            for s in b.scenes:
                refs.append(s.visual)
                refs.extend(s.effects)
        return refs

    def unique_files(self) -> list:
        seen: dict = {}
        for r in self.file_refs():
            seen.setdefault((r.role, r.name.lower()), r)
        return list(seen.values())


# ---- funções auxiliares -------------------------------------------------------
def _strip_trailing(token: str) -> str:
    return token.strip().rstrip(".,;:!").strip()


def match_motion(value: str) -> Optional[str]:
    v = value.strip().rstrip(".")
    for rx, key in MOTIONS:
        if rx.search(v):
            return key
    return None


def match_transition(value: str) -> Optional[str]:
    v = value.strip().rstrip(".")
    for rx, key in TRANSITIONS:
        if rx.search(v):
            return key
    return None


def _split_items(value: str) -> list:
    return [p.strip() for p in re.split(r"[;]", value) if p.strip()]


def _classify_visual(name: str) -> str:
    ext = Path(name).suffix.lower()
    return ext if ext in _MEDIA_EXTS else ""


# ---- parser ---------------------------------------------------------------------
def parse_prompt(text: str) -> ParseResult:
    res = ParseResult()
    block: Optional[ParsedBlock] = None
    scene: Optional[ParsedScene] = None

    def err(line: int, msg: str) -> None:
        res.errors.append(Message(line, msg))

    def warn(line: int, msg: str) -> None:
        res.warnings.append(Message(line, msg))

    def ensure_block(line: int) -> ParsedBlock:
        nonlocal block
        if block is None:
            warn(line, "Conteúdo antes de qualquer linha 'Áudio N · arquivo'. Criado um bloco sem áudio.")
            block = ParsedBlock(audio=None, number=None, line=line)
            res.blocks.append(block)
        return block

    for idx, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip().lstrip("-*• \t") if raw.strip().startswith(("-", "*", "•")) else raw.strip()
        if not line or line.startswith(("#", "---", "===", ">", "//")):
            continue

        m = _AUDIO_RE.match(line)
        if m:
            fname = _strip_trailing(m.group("file"))
            block = ParsedBlock(audio=FileRef(fname, idx, "audio"), number=int(m.group("num")) if m.group("num") else None, line=idx)
            res.blocks.append(block)
            scene = None
            res.recognized.append(("Áudio", fname, idx))
            if Path(fname).suffix.lower() not in AUDIO_EXTS:
                warn(idx, f"'{fname}' não tem extensão de áudio conhecida.")
            continue

        m = _MUSIC_RE.match(line)
        if m:
            b = ensure_block(idx)
            body = m.group("body").strip()
            if re.match(r"^(remover|parar|sem\s+m[úu]sica|encerrar|nenhuma)", body, re.I):
                b.music = ParsedMusic(ref=None, action="stop", line=idx, raw=body)
                res.recognized.append(("Música", "remover", idx))
                continue
            tok = _FILE_TOKEN_RE.search(body)
            if not tok:
                err(idx, "Linha de música sem nome de arquivo.")
                continue
            fname = _strip_trailing(tok.group(0))
            volume = "padrao"
            for rx, vol in _VOLUME_RE:
                if rx.search(body[tok.end():]):
                    volume = vol
                    break
            b.music = ParsedMusic(ref=FileRef(fname, idx, "music"), volume=volume,
                                  from_start=bool(re.search(r"primeiro\s+segundo|desde\s+o\s+(in[ií]cio|come[çc]o)", body, re.I)),
                                  line=idx, raw=body)
            res.recognized.append(("Música", f"{fname} ({volume})", idx))
            continue

        m = _SCENE_RE.match(line)
        if m:
            b = ensure_block(idx)
            rest = m.group("rest").strip()
            tokens = rest.split()
            visual_name = _strip_trailing(tokens[0]) if tokens else ""
            if not visual_name:
                err(idx, f"Cena {m.group('n')}: arquivo visual ausente depois da seta.")
                scene = None
                continue
            scene = ParsedScene(n=int(m.group("n")), line=idx, phrase=m.group("phrase").strip(),
                                visual=FileRef(visual_name, idx, "visual"))
            leftover = " ".join(tokens[1:]).strip(" .")
            if leftover:
                mo = match_motion(leftover)
                if mo:
                    scene.motions.append(mo)
                else:
                    warn(idx, f"Cena {scene.n}: trecho '{leftover}' depois do arquivo foi ignorado.")
            if not _classify_visual(visual_name):
                warn(idx, f"Cena {scene.n}: '{visual_name}' não tem extensão de imagem/vídeo conhecida.")
            expected = len(b.scenes) + 1
            if scene.n != expected:
                warn(idx, f"Numeração fora de sequência no bloco: esperado {expected}, encontrado {scene.n}.")
            b.scenes.append(scene)
            res.recognized.append(("Frase", f"{scene.n}. “{scene.phrase[:48]}”", idx))
            res.recognized.append(("Visual", visual_name, idx))
            continue
        if _SCENE_NO_ARROW_RE.match(line):
            err(idx, "Cena sem arquivo visual: use  N. \"frase\" → arquivo.ext")
            scene = None
            continue

        m = _DIRECTIVE_RE.match(line)
        if m:
            key = m.group("key").lower().replace("ç", "c").replace("ã", "a")
            val = m.group("val").strip()
            if scene is None:
                warn(idx, f"Instrução '{m.group('key')}' fora de uma cena foi ignorada.")
                continue
            if key == "texto":
                t = val.rstrip(".").strip() if not val.endswith("...") else val
                if t:
                    scene.texts.append(t)
                    res.recognized.append(("Texto", t, idx))
            elif key == "movimento":
                for item in _split_items(val):
                    mo = match_motion(item)
                    if mo:
                        scene.motions.append(mo)
                        res.recognized.append(("Movimento", MOTION_LABELS[mo], idx))
                    else:
                        warn(idx, f"Movimento desconhecido: '{item}'.")
            elif key.startswith("transic"):
                for item in _split_items(val):
                    tr = match_transition(item)
                    if tr:
                        scene.transitions.append(tr)
                        res.recognized.append(("Transição", TRANSITION_LABELS[tr], idx))
                    else:
                        warn(idx, f"Transição desconhecida: '{item}'.")
            else:  # efeito / som: pode ser movimento, transição ou efeito sonoro
                for item in _split_items(val):
                    item_clean = item.rstrip(".").strip()
                    mo = match_motion(item_clean)
                    tr = None if mo else match_transition(item_clean)
                    if mo:
                        scene.motions.append(mo)
                        res.recognized.append(("Movimento", MOTION_LABELS[mo], idx))
                    elif tr:
                        scene.transitions.append(tr)
                        res.recognized.append(("Transição", TRANSITION_LABELS[tr], idx))
                    else:
                        tok = _FILE_TOKEN_RE.search(item_clean)
                        if not tok:
                            warn(idx, f"Efeito não reconhecido: '{item}'.")
                            continue
                        fname = _strip_trailing(tok.group(0))
                        scene.effects.append(FileRef(fname, idx, "sfx"))
                        res.recognized.append(("Efeito sonoro", fname, idx))
            continue

        warn(idx, f"Linha não reconhecida: “{line[:60]}”")

    if not res.blocks:
        err(0, "Nenhum bloco encontrado. Comece com uma linha como:  Áudio 1 · arquivo.mp3")
    elif res.scene_count == 0:
        err(0, "Nenhuma cena encontrada. Use:  1. \"frase narrada\" → arquivo.ext")
    for b in res.blocks:
        if b.audio is None and b.scenes:
            warn(b.line, "Bloco sem arquivo de áudio: a duração será estimada pela contagem de palavras.")
    return res


def resolve_references(result: ParseResult, assets: list) -> None:
    """Liga cada arquivo citado a um asset da biblioteca; gera avisos para os ausentes."""
    from core.asset_manager import AssetManager

    reported: set = set()
    for ref in result.file_refs():
        asset = AssetManager.find_by_name(assets, ref.name)
        ref.asset_id = asset.id if asset else None
        ref.found = asset is not None
        if not asset:
            key = ref.name.lower()
            if key not in reported:
                reported.add(key)
                result.warnings.append(Message(ref.line, f"Arquivo não encontrado na biblioteca: {ref.name}"))
