from core.prompt_parser import parse_prompt, resolve_references
from integrations.llm import RulesEngine, get_engine, engines
from models.media import MediaAsset, MediaCategory

EXEMPLO = '''Áudio 1 · N01_introducao.mp3

Música: musica_misterio bem baixinha desde o primeiro segundo.

1. "Brasil. Domingo, trinta e um de maio..." → mapa_rio_galeao.mp4.
   Texto: BRASIL · 31/05/2009.
   Efeito: som_maquina_escrever.

2. "Aeroporto Internacional do Galeão..." → foto_galeao.jpg.
   Texto: Galeão · Rio de Janeiro.

3. "Esse é um Airbus A trezentos e trinta..." → foto_aviao_real.jpg.
   Efeito: zoom lento.
'''


def test_example_from_spec():
    r = parse_prompt(EXEMPLO)
    assert r.errors == [] and r.ok
    assert len(r.blocks) == 1 and r.scene_count == 3
    b = r.blocks[0]
    assert b.audio.name == "N01_introducao.mp3" and b.number == 1
    assert b.music.ref.name == "musica_misterio" and b.music.volume == "muito_baixa" and b.music.from_start
    s1, s2, s3 = b.scenes
    assert s1.phrase.startswith("Brasil. Domingo") and s1.visual.name == "mapa_rio_galeao.mp4"
    assert s1.texts == ["BRASIL · 31/05/2009"]
    assert [e.name for e in s1.effects] == ["som_maquina_escrever"]
    assert s2.texts == ["Galeão · Rio de Janeiro"] and s2.effects == []
    # "Efeito: zoom lento" é MOVIMENTO, não efeito sonoro
    assert s3.motions == ["zoom_in"] and s3.effects == []


def test_recognized_kinds_cover_spec():
    kinds = {k for k, _, _ in parse_prompt(EXEMPLO).recognized}
    assert {"Áudio", "Frase", "Visual", "Texto", "Música", "Efeito sonoro", "Movimento"} <= kinds


def test_transition_and_motion_directives():
    r = parse_prompt('Áudio 1 · a.mp3\n1. "x y" → f.jpg\nMovimento: zoom out\nTransição: fade preto\nEfeito: dissolve')
    s = r.blocks[0].scenes[0]
    assert s.motions == ["zoom_out"] and s.transitions == ["fade_black", "dissolve"]


def test_multiple_effects_separated_by_semicolon():
    r = parse_prompt('Áudio 1 · a.mp3\n1. "x" → f.jpg\nEfeito: som_a; som_b.')
    assert [e.name for e in r.blocks[0].scenes[0].effects] == ["som_a", "som_b"]


def test_scene_without_arrow_is_error():
    r = parse_prompt('Áudio 1 · a.mp3\n1. "frase sem arquivo"')
    assert r.errors and not r.ok


def test_no_blocks_is_error():
    r = parse_prompt("qualquer texto solto")
    assert r.errors and r.blocks == []
    assert r.warnings            # linha não reconhecida


def test_empty_text():
    r = parse_prompt("")
    assert r.errors and not r.ok


def test_scene_before_audio_header_warns_but_parses():
    r = parse_prompt('1. "olá mundo" → foto.jpg')
    assert r.scene_count == 1 and r.blocks[0].audio is None
    assert any("antes de qualquer" in w.text for w in r.warnings)


def test_directive_outside_scene_is_ignored_with_warning():
    r = parse_prompt('Áudio 1 · a.mp3\nTexto: solto\n1. "a" → f.jpg')
    assert r.blocks[0].scenes[0].texts == []
    assert any("fora de uma cena" in w.text for w in r.warnings)


def test_out_of_sequence_numbering_warns():
    r = parse_prompt('Áudio 1 · a.mp3\n1. "a" → f.jpg\n3. "b" → g.jpg')
    assert any("fora de sequência" in w.text for w in r.warnings)


def test_music_stop_and_volume_levels():
    r = parse_prompt('Áudio 1 · a.mp3\nMúsica: musica_x baixa.\n1. "a" → f.jpg\nÁudio 2 · b.mp3\nMúsica: remover\n1. "b" → g.jpg')
    assert r.blocks[0].music.volume == "baixa"
    assert r.blocks[1].music.action == "stop"


def test_curly_quotes_and_ascii_arrow():
    r = parse_prompt('Áudio 1 · a.mp3\n1. “Olá, tudo bem?” -> foto.jpg')
    assert r.blocks[0].scenes[0].phrase == "Olá, tudo bem?"


def test_resolve_references_links_and_warns():
    r = parse_prompt(EXEMPLO)
    assets = [MediaAsset(name="mapa_rio_galeao.mp4", path="x", category=MediaCategory.MAP),
              MediaAsset(name="musica_misterio.mp3", path="x", category=MediaCategory.MUSIC),
              MediaAsset(name="som_maquina_escrever.mp3", path="x", category=MediaCategory.SFX)]
    resolve_references(r, assets)
    b = r.blocks[0]
    assert b.music.ref.found and b.scenes[0].visual.found and b.scenes[0].effects[0].found
    assert not b.audio.found and not b.scenes[1].visual.found
    missing = " ".join(w.text for w in r.warnings)
    assert "N01_introducao.mp3" in missing and "foto_galeao.jpg" in missing and "foto_aviao_real.jpg" in missing
    assert "mapa_rio_galeao" not in missing


def test_unique_files_dedup():
    r = parse_prompt('Áudio 1 · a.mp3\n1. "a" → f.jpg\n2. "b" → F.jpg')
    assert len([x for x in r.unique_files() if x.role == "visual"]) == 1


def test_engine_registry_is_honest():
    infos = {e.info().id: e.info() for e in engines()}
    assert infos["rules"].available and not infos["llm"].available
    assert isinstance(get_engine("llm"), RulesEngine)   # indisponível → cai no parser básico
    assert get_engine("rules").analyze(EXEMPLO).scene_count == 3
