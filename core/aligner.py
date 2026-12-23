"""Alinha as frases do roteiro às palavras transcritas (correspondência aproximada, sempre em ordem).

Lógica de alinhamento narração↔roteiro, desacoplada dos modelos do app. Entrada: lista de cenas
(número + frase) e a transcrição do áudio. Saída: início/fim de cada cena e a confiança do acerto.

Status: ok (>=85) · amarelo (70-85) · vermelho (<70: revisão obrigatória) · estimado (não localizado
na ordem: o tempo é o fim da última cena firme e exige confirmação).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Optional

from num2words import num2words
from rapidfuzz import fuzz

PRE_ROLL = 0.15
OK_THRESHOLD = 85
YELLOW_THRESHOLD = 70


@dataclass
class SceneTiming:
    number: int
    phrase: str
    status: str                       # ok | amarelo | vermelho | estimado
    score: Optional[float] = None
    start: Optional[float] = None
    end: Optional[float] = None
    matched_text: Optional[str] = None
    word_start: Optional[float] = None
    word_end: Optional[float] = None
    reason: Optional[str] = None

    @property
    def firm(self) -> bool:
        return self.status == "ok"


def _spell(n, ordinal: bool = False) -> str:
    try:
        return num2words(int(n), lang="pt_BR", to="ordinal" if ordinal else "cardinal")
    except Exception:  # noqa: BLE001
        return str(n)


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def normalize_tokens(text: str) -> list:
    t = text.lower().replace("…", " ").replace("...", " ")
    t = re.sub(r"\b(voo|vôo)\s+(\d{2,4})\b", lambda m: f"{m.group(1)} " + " ".join(_spell(d) for d in m.group(2)), t)
    t = re.sub(r"(\d{1,2})\s*h\s*(\d{2})\b", lambda m: f" {_spell(m.group(1))} e {_spell(m.group(2))} ", t)
    t = re.sub(r"(\d{1,2})\s*h\b", lambda m: f" {_spell(m.group(1))} horas ", t)
    t = re.sub(r"(\d+)\s*[ºo°]\b", lambda m: f" {_spell(m.group(1), True)} ", t)
    t = re.sub(r"(?<=\d)\.(?=\d{3}\b)", "", t)
    t = re.sub(r"([a-z])(\d)", r"\1 \2", t)
    t = re.sub(r"(\d)([a-z])", r"\1 \2", t)
    t = re.sub(r"\d+", lambda m: f" {_spell(m.group(0))} ", t)
    t = _strip_accents(t)
    t = re.sub(r"[^a-z\s]", " ", t)
    return t.split()


def _transcript_tokens(words: list) -> tuple:
    toks, idx = [], []
    for i, w in enumerate(words):
        txt = w["word"]
        prev = words[i - 1]["word"].lower().strip(" ,.;:!?") if i else ""
        bare = txt.strip(" ,.;:!?")
        if prev in ("voo", "vôo") and re.fullmatch(r"\d{2,4}", bare):
            txt = " ".join(_spell(d) for d in bare)
        for tk in normalize_tokens(txt):
            toks.append(tk)
            idx.append(i)
    return toks, idx


def _classify(score: float) -> str:
    return "ok" if score >= OK_THRESHOLD else "amarelo" if score >= YELLOW_THRESHOLD else "vermelho"


def _fix_out_of_order(res: list) -> None:
    for k, e in enumerate(res):
        if e.status == "ok" or e.start is None:
            continue
        prev = next((x for x in reversed(res[:k]) if x.firm and x.start is not None), None)
        nxt = next((x for x in res[k + 1:] if x.firm and x.start is not None), None)
        before = prev is not None and e.start < prev.start
        after = nxt is not None and e.start > nxt.start
        if before or after:
            e.status = "estimado"
            e.start = prev.word_end if prev else 0.0
            e.matched_text = None
            e.reason = "frase não localizada na ordem: tempo ESTIMADO, exige confirmação"


def align_block(scenes: list, transcription: dict) -> list:
    """scenes: [(número, frase)]. Devolve um SceneTiming por cena, na mesma ordem."""
    words = transcription["words"]
    duration = transcription["duration"]
    toks, idx = _transcript_tokens(words)
    cursor = 0
    out: list = []
    for number, phrase in scenes:
        target = normalize_tokens(phrase or "")
        n = len(target)
        if n == 0 or cursor >= len(toks):
            out.append(SceneTiming(number, phrase, "vermelho", 0.0,
                                   reason="sem palavras restantes para comparar" if n else "cena sem fala"))
            continue
        target_s = " ".join(target)
        cands = []
        for i in range(cursor, len(toks)):
            for m in {min(k, len(toks) - i) for k in (n, max(1, n - 1), n + 1)}:
                cands.append((fuzz.ratio(target_s, " ".join(toks[i:i + m])), i, m))
        best = max(c[0] for c in cands)
        sc, i, m = min((c for c in cands if c[0] >= best - 3), key=lambda c: (c[1], -c[0]))
        w0, w1 = idx[i], idx[i + m - 1]
        status = _classify(sc)
        out.append(SceneTiming(
            number, phrase, status, round(sc, 1), max(0.0, round(words[w0]["start"] - PRE_ROLL, 3)), None,
            " ".join(w["word"] for w in words[w0:w1 + 1]), words[w0]["start"], words[w1]["end"],
            None if status != "vermelho" else "confiança baixa: revisão obrigatória"))
        if sc >= OK_THRESHOLD:       # só um acerto firme avança a busca
            cursor = i + m
    _fix_out_of_order(out)
    timed = [r for r in out if r.start is not None]
    for a, b in zip(timed, timed[1:]):
        a.end = max(a.start, b.start)
    if timed:
        timed[-1].end = duration
    return out


def summarize(timings: list) -> dict:
    counts = {"ok": 0, "amarelo": 0, "vermelho": 0, "estimado": 0}
    for t in timings:
        counts[t.status] += 1
    return counts
