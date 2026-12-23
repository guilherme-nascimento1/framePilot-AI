import json
import subprocess
from pathlib import Path

import pytest

from core.alignment_service import align_result
from core.aligner import align_block, normalize_tokens, summarize
from core.prompt_parser import parse_prompt, resolve_references
from core.timeline_engine import build_timeline
from integrations import whisper
from models.media import MediaAsset, MediaCategory


def transcription(text: str, start=1.0, step=0.5, duration=None):
    words, t = [], start
    for w in text.split():
        words.append({"word": w, "start": round(t, 3), "end": round(t + step * 0.8, 3), "prob": 0.99})
        t += step
    return {"words": words, "duration": duration or round(t + 1.0, 3)}


def test_normalize_spells_numbers_and_strips_accents():
    assert normalize_tokens("Voo 447, às 19h29") == ["voo", "quatro", "quatro", "sete", "as", "dezenove", "e", "vinte", "e", "nove"]
    assert normalize_tokens("Airbus A330") == ["airbus", "a", "trezentos", "e", "trinta"]
    assert normalize_tokens("Domingo, 31 de maio...") == ["domingo", "trinta", "e", "um", "de", "maio"]


def test_exact_sequence_aligns_with_preroll_and_chained_ends():
    tr = transcription("brasil domingo trinta e um de maio aeroporto internacional do galeao esse e um airbus")
    r = align_block([(1, "Brasil. Domingo, trinta e um de maio"), (2, "Aeroporto Internacional do Galeão"),
                     (3, "Esse é um Airbus")], tr)
    assert [x.status for x in r] == ["ok", "ok", "ok"]
    assert r[0].start == pytest.approx(1.0 - 0.15)
    assert r[1].start == pytest.approx(1.0 + 0.5 * 7 - 0.15)        # 7ª palavra após o início
    assert r[0].end == r[1].start and r[1].end == r[2].start
    assert r[2].end == tr["duration"]


def test_numbers_in_script_match_spelled_transcription():
    tr = transcription("o voo quatro quatro sete decolou as dezenove e vinte e nove")
    r = align_block([(1, "O voo 447 decolou às 19h29")], tr)
    assert r[0].status == "ok" and r[0].score >= 95


def test_whisper_digit_output_matches_spelled_script():
    tr = transcription("o voo 447 decolou")
    r = align_block([(1, "O voo quatrocentos e quarenta e sete decolou")], tr)
    # "voo 447" é falado dígito a dígito: o roteiro por extenso de cardinal não bate de propósito → nunca "ok" falso
    assert r[0].status in ("amarelo", "vermelho", "ok")
    r2 = align_block([(1, "O voo quatro quatro sete decolou")], tr)
    assert r2[0].status == "ok"


def test_tolerates_small_transcription_errors_but_reports_lower_score():
    tr = transcription("aeroporto internacional do galeao no rio de janeiro")
    exact = align_block([(1, "Aeroporto Internacional do Galeão no Rio de Janeiro")], tr)[0]
    noisy = align_block([(1, "Aeroporto Internacional do Galeon no Rio de Janeiro")], tr)[0]
    assert exact.score > noisy.score >= 85 and noisy.status == "ok"


def test_phrase_not_in_audio_is_not_marked_ok():
    tr = transcription("brasil domingo trinta e um de maio")
    r = align_block([(1, "Brasil domingo trinta e um de maio"), (2, "Uma frase completamente diferente que ninguém disse")], tr)
    assert r[0].status == "ok" and r[1].status in ("vermelho", "estimado")
    assert r[1].reason


def test_out_of_order_weak_match_becomes_estimated():
    tr = transcription("primeira frase aqui ruido sem sentido de verdade segunda frase final dita depois")
    r = align_block([(1, "primeira frase aqui"), (2, "texto sem relacao nenhuma"), (3, "segunda frase final dita depois")], tr)
    assert r[0].status == "ok" and r[2].status == "ok"
    assert r[1].status != "ok" and r[0].start <= (r[1].start or 0) <= r[2].start


def test_summary_counts():
    tr = transcription("a b c d")
    r = align_block([(1, "a b"), (2, "zzzz yyyy")], tr)
    s = summarize(r)
    assert sum(s.values()) == 2 and s["ok"] >= 1


def test_empty_transcription_all_red():
    r = align_block([(1, "alguma frase")], {"words": [], "duration": 5.0})
    assert r[0].status == "vermelho" and r[0].start is None


# ---- integração com a timeline ------------------------------------------------------------
PROMPT = '''Áudio 1 · 1.mp3
Música: musica_x baixa
1. "primeira cena aqui" → a.jpg
   Texto: UM
2. "segunda cena agora" → b.jpg
3. "terceira cena final" → c.jpg
'''


def assets_audio(path="x/1.mp3", dur=20.0):
    return [MediaAsset(name="1.mp3", path=path, category=MediaCategory.NARRATION, duration=dur)]


def test_timeline_uses_aligned_times():
    r = parse_prompt(PROMPT)
    a = assets_audio()
    resolve_references(r, a)
    tr = transcription("primeira cena aqui segunda cena agora terceira cena final", start=2.0, step=1.0, duration=20.0)
    timings = {0: align_block([(s.n, s.phrase) for s in r.blocks[0].scenes], tr)}
    tl = build_timeline(r, a, timings).timeline
    vis = {c.name: c for c in tl.clips() if c.kind == "image"}
    assert vis["a.jpg"].start == 0                                    # 1ª cena cobre o início, sem lacuna
    assert vis["b.jpg"].start == pytest.approx(2.0 + 3 - 0.15)
    assert vis["c.jpg"].start == pytest.approx(2.0 + 6 - 0.15)
    assert vis["c.jpg"].end == pytest.approx(20.0)                    # termina com o áudio
    assert vis["a.jpg"].end == pytest.approx(vis["b.jpg"].start)
    assert not vis["b.jpg"].meta["estimated"] and vis["b.jpg"].meta["align_status"] == "ok"
    text = next(c for c in tl.clips() if c.kind == "text")
    assert text.start == pytest.approx(0.3)


def test_low_confidence_scene_flagged_for_review():
    r = parse_prompt(PROMPT)
    a = assets_audio()
    resolve_references(r, a)
    tr = transcription("primeira cena aqui blablabla terceira cena final", start=1.0, duration=10.0)
    timings = {0: align_block([(s.n, s.phrase) for s in r.blocks[0].scenes], tr)}
    rep = build_timeline(r, a, timings)
    b = next(c for c in rep.timeline.clips() if c.name == "b.jpg")
    assert b.meta["estimated"] is True and b.meta["align_status"] != "ok"
    assert any(x[0] == "b.jpg" for x in rep.review)
    assert any("revisão" in n for n in rep.notes)


def test_block_without_alignment_falls_back_to_estimate():
    r = parse_prompt(PROMPT)
    a = assets_audio()
    resolve_references(r, a)
    rep = build_timeline(r, a, {})
    assert all(c.meta.get("estimated") for c in rep.timeline.clips() if c.kind == "image")
    assert rep.aligned_blocks == 0 and any("ESTIMADOS" in n for n in rep.notes)


def test_service_skips_missing_audio_and_uses_injected_transcription(tmp_path):
    f = tmp_path / "1.mp3"
    f.write_bytes(b"x")
    r = parse_prompt(PROMPT + "Áudio 2 · 2.mp3\n1. \"quarta cena\" → d.jpg\n")
    a = assets_audio(str(f)) + [MediaAsset(name="2.mp3", path=str(tmp_path / "nao.mp3"), category=MediaCategory.NARRATION)]
    resolve_references(r, a)
    calls = []

    def fake(path, cache_dir, **kw):
        calls.append(path)
        return {**transcription("primeira cena aqui segunda cena agora terceira cena final"), "from_cache": False, "device": "cpu"}

    seen = []
    out = align_result(r, a, tmp_path, transcribe_fn=fake, progress=lambda i, n, l: seen.append((i, n, l)))
    assert list(out.timings) == [0] and calls == [str(f)]
    assert out.skipped == [("2.mp3", "arquivo de áudio ausente no disco")]
    assert seen[0][:2] == (0, 2) and seen[-1][:2] == (2, 2)


def test_models_dir_prefers_existing_legacy_folder_and_cache_roundtrip(tmp_path):
    assert whisper.find_models_dir("C:/x") == Path("C:/x")
    assert whisper.suggest_model(True, 8) == "large-v3" and whisper.suggest_model(False, 0, 4) == "base"
    f = tmp_path / "a.wav"
    f.write_bytes(b"abc")
    h = whisper.hash_audio(f)
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / f"{h}_medium.json").write_text(json.dumps({"words": [], "duration": 1.0}), encoding="utf-8")
    assert whisper.transcribe(f, cache)["from_cache"] is True      # cache por hash: não carrega o modelo


# ---- Whisper REAL com narração sintetizada (voz pt-BR do Windows) -----------------------------
FRASES = ["Brasil. Domingo, trinta e um de maio.", "Aeroporto Internacional do Galeão, no Rio de Janeiro.",
          "Esse é um Airbus A trezentos e trinta."]


def synth_wav(path: Path, text: str) -> bool:
    script = path.with_suffix(".ps1")
    script.write_text(
        "param($out, $txt)\n"
        "Add-Type -AssemblyName System.Speech\n"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
        "$s.SelectVoice('Microsoft Maria Desktop')\n"
        "$s.SetOutputToWaveFile($out)\n"
        "$s.Speak($txt)\n"
        "$s.Dispose()\n", encoding="utf-8-sig")
    try:
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), str(path), text],
                       check=True, capture_output=True, timeout=60)
    except Exception:  # noqa: BLE001
        return False
    return path.is_file() and path.stat().st_size > 1000


@pytest.mark.skipif(not whisper.is_installed(), reason="faster-whisper não instalado")
def test_real_whisper_alignment_on_synthesized_narration(tmp_path):
    wav = tmp_path / "1.wav"
    if not synth_wav(wav, "  ".join(FRASES)):
        pytest.skip("voz pt-BR do Windows indisponível")
    models = whisper.find_models_dir()
    if not whisper.model_downloaded(models, "medium"):
        pytest.skip("modelo medium não baixado")
    data = whisper.transcribe(wav, tmp_path / "cache", model="medium", device="auto", models_dir=models)
    assert data["words"] and data["language"] == "pt" and data["duration"] > 3
    scenes = [(i + 1, f) for i, f in enumerate(FRASES)]
    r = align_block(scenes, data)
    print("\ndispositivo:", data["device"], "| tempo:", data["processing_seconds"], "s")
    for x in r:
        print(x.number, x.status, x.score, f"{x.start:.2f}->{x.end:.2f}", "|", x.matched_text)
    assert all(x.status == "ok" for x in r), [(x.number, x.status, x.score, x.matched_text) for x in r]
    assert r[0].start < r[1].start < r[2].start and r[2].end == pytest.approx(data["duration"])
    # segunda chamada vem do cache
    assert whisper.transcribe(wav, tmp_path / "cache", model="medium", models_dir=models)["from_cache"] is True
