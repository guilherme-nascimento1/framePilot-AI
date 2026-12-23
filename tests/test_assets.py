from pathlib import Path

from PIL import Image

from core.asset_manager import AssetManager, classify
from core.media_analyzer import MediaAnalyzer
from integrations.ffmpeg import FFmpegTool, parse_ffmpeg_info
from models.media import MediaAsset, MediaCategory
from models.project import Project


def make_tree(root: Path) -> None:
    (root / "sub").mkdir()
    Image.new("RGB", (320, 200), "red").save(root / "foto_galeao.jpg")
    Image.new("RGB", (64, 64), "blue").save(root / "sub" / "mapa_rio.png")
    for name in ("1.mp3", "musica_misterio.mp3", "som_pop.wav", "video_nuvens.mp4", "roteiro.md", "lixo.exe"):
        (root / name).write_bytes(b"x" * 10)


def test_classification_by_type_and_name():
    c = lambda n: classify(Path(n))
    assert c("foto.jpg") == MediaCategory.PHOTO
    assert c("mapa_rota.png") == MediaCategory.MAP
    assert c("mapa_rota.mp4") == MediaCategory.MAP
    assert c("clip.mp4") == MediaCategory.VIDEO
    assert c("musica_misterio.mp3") == MediaCategory.MUSIC
    assert c("som_pop.mp3") == MediaCategory.SFX
    assert c("1.mp3") == MediaCategory.NARRATION
    assert c("nota.md") == MediaCategory.OTHER
    assert c("programa.exe") is None


def test_import_folder_recursive_does_not_copy_and_skips_unknown(tmp_path):
    src = tmp_path / "midias"
    src.mkdir()
    make_tree(src)
    p = Project(name="t")
    rep = AssetManager().import_folder(p, str(src))
    assert len(rep.added) == 7 and rep.ignored == 1
    assert {a.name for a in p.assets} >= {"mapa_rio.png", "foto_galeao.jpg"}
    assert all(Path(a.path).parent.is_relative_to(src.resolve()) for a in p.assets)   # caminhos originais
    assert sorted(x.name for x in src.rglob("*") if x.is_file()).count("foto_galeao.jpg") == 1  # nada copiado
    assert p.media_dirs == [str(src.resolve())]


def test_import_twice_reports_duplicates(tmp_path):
    src = tmp_path / "m"
    src.mkdir()
    make_tree(src)
    p = Project(name="t")
    am = AssetManager()
    am.import_folder(p, str(src))
    rep = am.import_folder(p, str(src))
    assert len(rep.added) == 0 and rep.duplicates == 7


def test_missing_detection_and_relink(tmp_path):
    src = tmp_path / "m"
    src.mkdir()
    make_tree(src)
    p = Project(name="t")
    am = AssetManager()
    am.import_folder(p, str(src))
    moved = tmp_path / "novo"
    src.rename(moved)
    missing = am.refresh_missing(p)
    assert len(missing) == 7 and all(a.missing for a in p.assets)
    assert am.relink(p, str(moved)) == 7
    assert am.refresh_missing(p) == []


def test_demo_assets_never_flagged_missing():
    p = Project(name="d", assets=[MediaAsset(name="x.jpg", path=None, category=MediaCategory.PHOTO, demo=True)])
    assert AssetManager().refresh_missing(p) == []


def test_remove_reference_keeps_file(tmp_path):
    f = tmp_path / "a.jpg"
    Image.new("RGB", (4, 4)).save(f)
    p = Project(name="t")
    am = AssetManager()
    am.import_paths(p, [f])
    assert am.remove(p, [p.assets[0].id]) == 1
    assert f.exists() and p.assets == []


def test_search_and_filter():
    a = [MediaAsset(name="foto_galeao.jpg", path="x", category=MediaCategory.PHOTO),
         MediaAsset(name="mapa_galeao.png", path="y", category=MediaCategory.MAP),
         MediaAsset(name="1.mp3", path="z", category=MediaCategory.NARRATION)]
    assert [x.name for x in AssetManager.search(a, "GALEAO")] == ["foto_galeao.jpg", "mapa_galeao.png"]
    assert [x.name for x in AssetManager.search(a, "galeao", MediaCategory.MAP)] == ["mapa_galeao.png"]
    assert AssetManager.counts(a)[MediaCategory.PHOTO] == 1


def test_find_by_name_variants():
    a = [MediaAsset(name="musica_misterio.mp3", path="x", category=MediaCategory.MUSIC),
         MediaAsset(name="foto_a.jpg", path="x", category=MediaCategory.PHOTO),
         MediaAsset(name="foto_b.jpg", path="x", category=MediaCategory.PHOTO)]
    f = AssetManager.find_by_name
    assert f(a, "MUSICA_MISTERIO.MP3").name == "musica_misterio.mp3"
    assert f(a, "musica_misterio").name == "musica_misterio.mp3"       # sem extensão
    assert f(a, "foto") is None                                          # prefixo ambíguo
    assert f(a, "nao_existe.mp4") is None


def test_image_analysis_with_pillow(tmp_path):
    f = tmp_path / "a.png"
    Image.new("RGB", (320, 200)).save(f)
    asset = MediaAsset(name="a.png", path=str(f), category=MediaCategory.PHOTO)
    an = MediaAnalyzer(FFmpegTool(""))
    MediaAnalyzer.apply(asset, an.analyze(asset))
    assert (asset.width, asset.height, asset.fmt) == (320, 200, "PNG")
    assert asset.size == f.stat().st_size and asset.analyzed


def test_analysis_of_missing_file_flags_missing(tmp_path):
    asset = MediaAsset(name="a.png", path=str(tmp_path / "x.png"), category=MediaCategory.PHOTO)
    MediaAnalyzer.apply(asset, MediaAnalyzer(FFmpegTool("")).analyze(asset))
    assert asset.missing


def test_parse_ffmpeg_stderr():
    text = """Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'x.mp4':
  Duration: 00:01:05.50, start: 0.000000, bitrate: 1200 kb/s
  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p(progressive), 1920x1080 [SAR 1:1 DAR 16:9], 30 fps
  Stream #0:1[0x2](und): Audio: aac (LC), 48000 Hz, stereo"""
    info = parse_ffmpeg_info(text)
    assert info.duration == 65.5 and (info.width, info.height) == (1920, 1080)
    assert info.has_audio and info.has_video and info.fmt == "mov"


def test_parse_ffmpeg_audio_only_has_no_resolution():
    info = parse_ffmpeg_info("Input #0, mp3, from 'a.mp3':\n  Duration: 00:00:03.00, start: 0\n  Stream #0:0: Audio: mp3, 44100 Hz")
    assert info.duration == 3.0 and info.width is None and not info.has_video
