import pytest

from core.prompt_parser import parse_prompt, resolve_references
from core.timeline_engine import build_timeline
from models.clip import Clip, KIND_IMAGE, KIND_MUSIC, KIND_TEXT, KIND_VIDEO, MIN_CLIP_DURATION
from models.media import MediaAsset, MediaCategory
from models.project import Project
from models.timeline import Timeline, TimelineError


def img(start=0, dur=2, name="a"):
    return Clip(name=name, kind=KIND_IMAGE, start=start, duration=dur)


def test_default_has_six_tracks_in_order():
    tl = Timeline()
    assert [t.id for t in tl.tracks] == ["V1", "V2", "V3", "A1", "A2", "A3"]


def test_add_and_duration_update():
    tl = Timeline()
    tl.add_clip("V2", img(0, 2))
    c = tl.add_clip("V2", img(5, 3))
    assert tl.duration == 8 and tl.clip_count == 2
    tl.move_clip(c.id, 10)
    assert tl.duration == 13


def test_track_rejects_incompatible_kind():
    tl = Timeline()
    with pytest.raises(TimelineError):
        tl.add_clip("V3", img())
    with pytest.raises(TimelineError):
        tl.add_clip("A1", Clip(name="t", kind=KIND_TEXT, start=0, duration=1))


def test_move_between_compatible_tracks_only():
    tl = Timeline()
    c = tl.add_clip("V1", Clip(name="v", kind=KIND_VIDEO, start=0, duration=3))
    tl.move_clip(c.id, 1, "V2")
    assert c.track_id == "V2" and tl.track("V1").clips == [] and c in tl.track("V2").clips
    with pytest.raises(TimelineError):
        tl.move_clip(c.id, 1, "V3")
    assert c.track_id == "V2"      # nada mudou após a falha


def test_move_clamps_at_zero():
    tl = Timeline()
    c = tl.add_clip("V2", img(2, 2))
    tl.move_clip(c.id, -5)
    assert c.start == 0


def test_resize_right_and_left_keeps_end_and_minimum():
    tl = Timeline()
    c = tl.add_clip("V2", img(4, 4))
    tl.resize_clip(c.id, duration=1)
    assert (c.start, c.end) == (4, 5)
    tl.resize_clip(c.id, start=2)                 # borda esquerda: fim fixo
    assert (c.start, c.end) == (2, 5)
    tl.resize_clip(c.id, start=99)                # não passa do mínimo
    assert c.duration == pytest.approx(MIN_CLIP_DURATION) and c.end == pytest.approx(5)
    tl.resize_clip(c.id, duration=0)
    assert c.duration == pytest.approx(MIN_CLIP_DURATION)


def test_overlap_allowed_and_detected():
    tl = Timeline()
    a = tl.add_clip("V2", img(0, 5))
    b = tl.add_clip("V2", img(3, 5))
    c = tl.add_clip("V2", img(20, 2))
    assert tl.track("V2").overlapping_ids() == {a.id, b.id}
    assert c.id not in tl.track("V2").overlapping_ids()
    d = tl.add_clip("V2", img(5, 1))        # encosta no fim de 'a' mas cai dentro de 'b'
    assert d.id in tl.track("V2").overlapping_ids()


def test_touching_clips_do_not_overlap():
    tl = Timeline()
    tl.add_clip("V2", img(0, 5))
    tl.add_clip("V2", img(5, 5))
    assert tl.track("V2").overlapping_ids() == set()


def test_remove_updates_duration():
    tl = Timeline()
    a = tl.add_clip("V2", img(0, 2))
    b = tl.add_clip("V2", img(2, 6))
    assert tl.remove_clip(b.id) is True and tl.duration == 2
    assert tl.remove_clip(b.id) is False
    assert tl.remove_clips([a.id]) == 1 and tl.duration == 0


def test_split_clip():
    tl = Timeline()
    c = tl.add_clip("V1", Clip(name="v", kind=KIND_VIDEO, start=2, duration=10, meta={"source_offset": 1.0}))
    left, right = tl.split_clip(c.id, 6)
    assert (left.start, left.end) == (2, 6) and (right.start, right.end) == (6, 12)
    assert right.meta["source_offset"] == pytest.approx(5.0) and right.id != left.id
    with pytest.raises(TimelineError):
        tl.split_clip(right.id, 6.05)


def test_clips_at_time():
    tl = Timeline()
    tl.add_clip("V2", img(0, 4, "a"))
    tl.add_clip("A2", Clip(name="m", kind=KIND_MUSIC, start=2, duration=4))
    assert [c.name for _, c in tl.clips_at(3)] == ["a", "m"]
    assert [c.name for _, c in tl.clips_at(4)] == ["m"]          # fim exclusivo


def test_serialization_roundtrip_keeps_everything():
    tl = Timeline()
    c = tl.add_clip("V3", Clip(name="t", kind=KIND_TEXT, start=1.25, duration=2.5, meta={"text": "oi"}))
    tl2 = Timeline.from_dict(tl.to_dict())
    c2 = tl2.get(c.id)
    assert (c2.start, c2.duration, c2.track_id, c2.meta["text"], c2.color) == (1.25, 2.5, "V3", "oi", c.color)


def test_from_dict_ignores_unknown_tracks_and_none():
    assert Timeline.from_dict(None).clip_count == 0
    assert Timeline.from_dict({"tracks": [{"id": "ZZ", "clips": [{"name": "x", "kind": "image"}]}]}).clip_count == 0


# ---- engine --------------------------------------------------------------------
PROMPT = '''Áudio 1 · 1.mp3
Música: musica_misterio bem baixinha.
1. "um dois três quatro" → mapa.mp4
   Texto: TITULO
   Efeito: som_pop
2. "cinco seis sete oito nove dez onze doze" → foto.jpg
   Efeito: zoom lento
Áudio 2 · 2.mp3
1. "treze quatorze" → video.mp4
'''


def assets_for_prompt():
    return [
        MediaAsset(name="1.mp3", path="x/1.mp3", category=MediaCategory.NARRATION, duration=12.0),
        MediaAsset(name="mapa.mp4", path="x/mapa.mp4", category=MediaCategory.MAP, duration=5),
        MediaAsset(name="foto.jpg", path="x/foto.jpg", category=MediaCategory.PHOTO),
        MediaAsset(name="musica_misterio.mp3", path="x/m.mp3", category=MediaCategory.MUSIC, duration=100),
    ]


def build(prompt=PROMPT, assets=None):
    r = parse_prompt(prompt)
    assets = assets_for_prompt() if assets is None else assets
    resolve_references(r, assets)
    return build_timeline(r, assets)


def test_build_places_clips_on_the_right_tracks():
    rep = build()
    tl = rep.timeline
    assert [c.name for c in tl.track("A1").sorted_clips()] == ["1.mp3", "2.mp3"]
    assert [c.name for c in tl.track("V2").sorted_clips()] == ["mapa.mp4", "foto.jpg"]
    kinds = {c.name: (c.track_id, c.kind) for c in tl.clips()}
    assert kinds["mapa.mp4"] == ("V2", "map")          # mapa vai para V2, não V1
    assert kinds["foto.jpg"] == ("V2", "image")
    assert kinds["video.mp4"] == ("V1", "video")       # vídeo não resolvido, mas tipo pela extensão
    assert kinds["TITULO"] == ("V3", "text")
    assert kinds["som_pop"] == ("A3", "sfx")


def test_scene_times_are_proportional_to_words_and_fill_audio():
    tl = build().timeline
    vis = sorted((c for c in tl.clips() if c.meta.get("scene") and c.kind in ("map", "image")), key=lambda c: c.start)
    mapa, foto = vis
    assert mapa.start == 0 and mapa.duration == pytest.approx(12 * 4 / 12)
    assert foto.start == pytest.approx(mapa.end) and foto.end == pytest.approx(12.0)   # termina com o áudio real


def test_blocks_are_sequential_with_gap():
    tl = build().timeline
    a1 = tl.track("A1").sorted_clips()
    assert a1[0].duration == 12.0
    assert a1[1].start == pytest.approx(12.5)


def test_music_continues_across_blocks_until_end():
    tl = build().timeline
    music = tl.track("A2").clips
    assert len(music) == 1 and music[0].start == 0
    assert music[0].end == pytest.approx(tl.track("A1").sorted_clips()[-1].end)
    assert music[0].meta["volume_db"] == -28


def test_music_change_and_stop_split_clips():
    p = ('Áudio 1 · 1.mp3\nMúsica: m1\n1. "a b c" → f.jpg\n'
         'Áudio 2 · 2.mp3\nMúsica: m2\n1. "a b c" → f.jpg\n'
         'Áudio 3 · 3.mp3\nMúsica: remover\n1. "a b c" → f.jpg\n')
    tl = build(p, []).timeline
    m = tl.track("A2").sorted_clips()
    assert [c.name for c in m] == ["m1", "m2"]
    assert m[0].end == pytest.approx(m[1].start)
    a1 = tl.track("A1").sorted_clips()
    assert m[1].end == pytest.approx(a1[2].start)       # música parou no início do bloco 3


def test_unresolved_files_are_reported_not_hidden():
    rep = build()
    assert "2.mp3" in rep.unresolved_files and "video.mp4" in rep.unresolved_files
    assert "foto.jpg" not in rep.unresolved_files
    assert any("ESTIMADOS" in n for n in rep.notes)
    assert rep.estimated_blocks == 1                         # bloco 2 sem duração real
    unresolved = [c for c in rep.timeline.clips() if c.meta.get("unresolved")]
    assert {c.name for c in unresolved} == {"2.mp3", "video.mp4", "som_pop"}


def test_motion_and_effects_recorded_in_meta():
    tl = build().timeline
    foto = next(c for c in tl.clips() if c.name == "foto.jpg")
    assert foto.meta["motion"] == "zoom_in"


def test_text_clip_duration_capped():
    tl = build().timeline
    t = next(c for c in tl.clips() if c.kind == "text")
    assert t.duration <= 4.0 and t.start == pytest.approx(0.3)


def test_estimated_duration_without_audio():
    rep = build('1. "um dois três quatro cinco" → f.jpg', [])
    assert rep.estimated_blocks == 1 and rep.timeline.duration == pytest.approx(max(1.0, 5 / 2.5))
