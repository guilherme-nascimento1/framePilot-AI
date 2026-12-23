"""Testes de interface (offscreen): exercitam widgets e fluxos reais, com mídias geradas em disco."""
import subprocess
import time
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import theme
from app.context import AppContext
from app.main_window import MainWindow
from integrations.ffmpeg import FFmpegTool
from models.clip import Clip, KIND_IMAGE, KIND_VIDEO
from ui import timeline_editor as te

FF = FFmpegTool("")


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply_theme(app)
    return app


@pytest.fixture()
def ctx(qapp, tmp_path):
    c = AppContext(home=tmp_path / "home")
    c.settings.set("projects_dir", str(tmp_path / "proj"))
    yield c
    c.db.close()


@pytest.fixture()
def win(ctx):
    w = MainWindow(ctx)
    w.resize(1400, 900)
    w.show()
    yield w
    w.ctx.dirty = False
    w.close()


def wait_for(cond, qapp, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture()
def media_dir(tmp_path):
    d = tmp_path / "midias"
    (d / "sub").mkdir(parents=True)
    Image.new("RGB", (640, 360), (200, 30, 30)).save(d / "foto_galeao.jpg")
    Image.new("RGB", (100, 100), (30, 30, 200)).save(d / "sub" / "mapa_rio.png")
    if FF.available:
        run = lambda args: subprocess.run([str(FF.ffmpeg), "-y", "-loglevel", "error", *args], check=True)
        run(["-f", "lavfi", "-i", "testsrc=duration=3:size=320x180:rate=10", "-pix_fmt", "yuv420p", str(d / "video_nuvens.mp4")])
        run(["-f", "lavfi", "-i", "sine=frequency=440:duration=4", str(d / "1.mp3")])
        run(["-f", "lavfi", "-i", "sine=frequency=880:duration=2", str(d / "musica_misterio.mp3")])
    return d


def test_every_page_opens_without_project(win, qapp):
    for key in win.pages:
        win.show_page(key)
        qapp.processEvents()
        assert win.stack.currentWidget() is win.pages[key]


def test_new_project_via_context_updates_topbar_and_recents(win, ctx):
    ctx.new_project("Projeto X")
    assert win.project_btn.text() == "Projeto X"
    assert [r.name for r in ctx.projects.recent_projects()] == ["Projeto X"]
    ctx.mark_dirty()
    assert "Não salvo" in win.save_pill.text()
    ctx.save()
    assert "Salvo" in win.save_pill.text()


def test_import_real_media_and_analyze(win, ctx, qapp, media_dir):
    ctx.new_project("Lib")
    lib = win.pages["library"]
    lib.import_folder_path(str(media_dir))
    p = ctx.project
    expected = 4 + (3 if FF.available else 0) - (0)
    assert len(p.assets) == (5 if FF.available else 2)
    assert wait_for(lambda: all(a.analyzed for a in p.assets), qapp)
    by = {a.name: a for a in p.assets}
    assert (by["foto_galeao.jpg"].width, by["foto_galeao.jpg"].height) == (640, 360)
    assert by["mapa_rio.png"].category.value == "map"
    if FF.available:
        assert by["video_nuvens.mp4"].duration == pytest.approx(3.0, abs=0.3)
        assert (by["video_nuvens.mp4"].width, by["video_nuvens.mp4"].height) == (320, 180)
        assert by["1.mp3"].duration == pytest.approx(4.0, abs=0.3)
        assert by["musica_misterio.mp3"].category.value == "music"
    # originais intactos e nada copiado
    assert sorted(x.name for x in media_dir.rglob("*") if x.is_file()).count("foto_galeao.jpg") == 1
    assert ctx.dirty
    # miniaturas chegam em segundo plano
    assert wait_for(lambda: lib.grid.count() > 0, qapp)
    # filtros
    lib.search.setText("galeao")
    assert lib.grid.count() == 1
    lib.search.setText("")
    lib.set_category(by["mapa_rio.png"].category)
    assert lib.grid.count() == 1


def test_missing_file_flow(win, ctx, qapp, media_dir):
    ctx.new_project("Miss")
    win.pages["library"].import_folder_path(str(media_dir))
    wait_for(lambda: all(a.analyzed for a in ctx.project.assets), qapp)
    ctx.save()
    (media_dir / "foto_galeao.jpg").rename(media_dir / "outro.jpg")
    ctx.open_project(ctx.project.file_path)
    missing = [a for a in ctx.project.assets if a.missing]
    assert [a.name for a in missing] == ["foto_galeao.jpg"]


def test_prompt_to_timeline_with_real_files(win, ctx, qapp, media_dir):
    ctx.new_project("P")
    lib = win.pages["library"]
    lib.import_folder_path(str(media_dir))
    wait_for(lambda: all(a.analyzed for a in ctx.project.assets), qapp)
    ai = win.pages["ai"]
    ai.editor.setPlainText('Áudio 1 · 1.mp3\nMúsica: musica_misterio baixa\n'
                           '1. "um dois três" → foto_galeao.jpg\n   Texto: OLA\n   Efeito: zoom lento\n'
                           '2. "quatro cinco seis" → inexistente.mp4\n')
    r = ai.analyze()
    assert r.ok and not r.errors
    assert any("inexistente.mp4" in m.text for m in r.warnings)
    assert ai.b_generate.isEnabled()
    # gera sem diálogo: usa o motor diretamente como o botão faria
    from core.timeline_engine import build_timeline
    rep = build_timeline(r, ctx.project.assets)
    ctx.project.timeline = rep.timeline
    ctx.mark_dirty()
    tl = ctx.project.timeline
    names = {c.name: c for c in tl.clips()}
    assert "foto_galeao.jpg" in names and names["inexistente.mp4"].meta["unresolved"]
    if FF.available:
        assert names["1.mp3"].duration == pytest.approx(4.0, abs=0.3)     # duração REAL do áudio
        assert names["1.mp3"].meta["estimated"] is False
    win.show_page("timeline")
    qapp.processEvents()
    assert win.pages["timeline"].canvas.timeline is tl


def test_prompt_history_and_persistence(win, ctx):
    ctx.new_project("H")
    ai = win.pages["ai"]
    ai.editor.setPlainText("Áudio 1 · a.mp3\n1. \"x\" → f.jpg")
    ai.save_prompt()
    ai.save_prompt()                      # duplicado não repete
    assert len(ctx.project.prompts) == 1 and ai.history.count() == 1
    ctx.save()
    again = ctx.projects.open(ctx.project.file_path)
    assert again.prompts[0].text.startswith("Áudio 1") and again.current_prompt.startswith("Áudio 1")


# ---- timeline: interação real com o mouse ------------------------------------------------
@pytest.fixture()
def canvas(win, ctx, qapp):
    ctx.new_project("T")
    tl = ctx.project.timeline
    a = tl.add_clip("V2", Clip(name="a", kind=KIND_IMAGE, start=2, duration=4))
    b = tl.add_clip("V2", Clip(name="b", kind=KIND_IMAGE, start=10, duration=3))
    win.show_page("timeline")
    page = win.pages["timeline"]
    cv = page.canvas
    qapp.processEvents()          # deixa o ajuste de zoom adiado (QTimer) acontecer antes de fixar a escala
    qapp.processEvents()
    cv.pps, cv.scroll = 50.0, 0.0
    cv.ids = (a.id, b.id)
    cv.page = page
    return cv


def clip_center(cv, cid):
    tr, c = cv.timeline.find(cid)
    r = cv.clip_rect(cv.timeline.track_index(tr.id), c)
    return r.center()


def test_drag_moves_clip_and_marks_dirty(canvas, ctx, qapp):
    a, _b = canvas.ids
    ctx.dirty = False
    start = clip_center(canvas, a)
    QTest.mousePress(canvas, Qt.LeftButton, Qt.NoModifier, start.toPoint())
    QTest.mouseMove(canvas, (start + QPointF(100, 0)).toPoint())      # +2 s a 50 px/s
    QTest.mouseRelease(canvas, Qt.LeftButton, Qt.NoModifier, (start + QPointF(100, 0)).toPoint())
    assert canvas.timeline.get(a).start == pytest.approx(4.0, abs=0.05)
    assert ctx.dirty and a in canvas.selected


def test_drag_snaps_to_neighbor_edge(canvas):
    a, b = canvas.ids         # a: 2-6, b: 10-13 ; arrastar a até ~0,1 s do início de b deve encaixar em 6→10
    start = clip_center(canvas, a)
    dx = (10 - 6 - 0.08) * 50     # o fim de a (6) iria a 9,92 e deve encaixar em 10 (início de b)
    QTest.mousePress(canvas, Qt.LeftButton, Qt.NoModifier, start.toPoint())
    QTest.mouseMove(canvas, (start + QPointF(dx, 0)).toPoint())
    QTest.mouseRelease(canvas, Qt.LeftButton, Qt.NoModifier, (start + QPointF(dx, 0)).toPoint())
    assert canvas.timeline.get(a).end == pytest.approx(10.0, abs=1e-6)


def test_drag_cannot_go_before_zero(canvas):
    a, _ = canvas.ids
    start = clip_center(canvas, a)
    QTest.mousePress(canvas, Qt.LeftButton, Qt.NoModifier, start.toPoint())
    QTest.mouseMove(canvas, (start + QPointF(-900, 0)).toPoint())
    QTest.mouseRelease(canvas, Qt.LeftButton, Qt.NoModifier, (start + QPointF(-900, 0)).toPoint())
    assert canvas.timeline.get(a).start == 0


def test_drag_to_overlap_is_allowed_and_flagged(canvas):
    a, b = canvas.ids
    start = clip_center(canvas, a)
    QTest.mousePress(canvas, Qt.LeftButton, Qt.NoModifier, start.toPoint())
    QTest.mouseMove(canvas, (start + QPointF(8 * 50 - 25, 0)).toPoint())    # entra em cima de 'b'
    QTest.mouseRelease(canvas, Qt.LeftButton, Qt.NoModifier, (start + QPointF(8 * 50 - 25, 0)).toPoint())
    assert canvas.timeline.track("V2").overlapping_ids() == {a, b}


def test_resize_right_edge(canvas):
    a, _ = canvas.ids
    tr, c = canvas.timeline.find(a)
    r = canvas.clip_rect(canvas.timeline.track_index(tr.id), c)
    p0 = QPointF(r.right() - 2, r.center().y())
    QTest.mousePress(canvas, Qt.LeftButton, Qt.NoModifier, p0.toPoint())
    QTest.mouseMove(canvas, (p0 + QPointF(-100, 0)).toPoint())
    QTest.mouseRelease(canvas, Qt.LeftButton, Qt.NoModifier, (p0 + QPointF(-100, 0)).toPoint())
    assert c.start == 2 and c.duration == pytest.approx(2.0, abs=0.1)


def test_resize_left_edge_keeps_end(canvas):
    a, _ = canvas.ids
    tr, c = canvas.timeline.find(a)
    r = canvas.clip_rect(canvas.timeline.track_index(tr.id), c)
    p0 = QPointF(r.left() + 2, r.center().y())
    QTest.mousePress(canvas, Qt.LeftButton, Qt.NoModifier, p0.toPoint())
    QTest.mouseMove(canvas, (p0 + QPointF(50, 0)).toPoint())
    QTest.mouseRelease(canvas, Qt.LeftButton, Qt.NoModifier, (p0 + QPointF(50, 0)).toPoint())
    assert c.end == pytest.approx(6.0) and c.start == pytest.approx(3.0, abs=0.05)


def test_ctrl_click_multi_select_and_delete(canvas, ctx):
    a, b = canvas.ids
    QTest.mouseClick(canvas, Qt.LeftButton, Qt.NoModifier, clip_center(canvas, a).toPoint())
    QTest.mouseClick(canvas, Qt.LeftButton, Qt.ControlModifier, clip_center(canvas, b).toPoint())
    assert canvas.selected == {a, b}
    ctx.dirty = False
    QTest.keyClick(canvas, Qt.Key_Delete)
    assert canvas.timeline.clip_count == 0 and canvas.selected == set() and ctx.dirty


def test_click_empty_deselects(canvas):
    a, _ = canvas.ids
    QTest.mouseClick(canvas, Qt.LeftButton, Qt.NoModifier, clip_center(canvas, a).toPoint())
    assert canvas.selected == {a}
    QTest.mouseClick(canvas, Qt.LeftButton, Qt.NoModifier, QPointF(te.HEADER_W + 900, canvas.track_top(0) + 20).toPoint())
    assert canvas.selected == set()


def test_ruler_click_moves_playhead_and_preview(canvas):
    page = canvas.page
    QTest.mouseClick(canvas, Qt.LeftButton, Qt.NoModifier, QPointF(canvas.t2x(7.0), 10).toPoint())
    assert canvas.playhead == pytest.approx(7.0, abs=0.05)
    assert page.player.t == pytest.approx(7.0, abs=0.05)


def test_zoom_with_ctrl_wheel_keeps_anchor(canvas):
    t_before = canvas.x2t(600)
    canvas.zoom_by(2.0, 600)
    assert canvas.pps == pytest.approx(100.0)
    assert canvas.x2t(600) == pytest.approx(t_before, abs=0.05)
    canvas.zoom_by(1e6)
    assert canvas.pps == te.MAX_PPS


def test_inspector_edits_update_timeline(canvas, ctx):
    page = canvas.page
    a, _ = canvas.ids
    canvas.select({a})
    ins = page.inspector
    assert ins.start.value() == 2 and ins.duration.value() == 4
    ctx.dirty = False
    ins.start.setValue(5.0)
    ins.start.editingFinished.emit()
    ins.duration.setValue(1.5)
    ins.duration.editingFinished.emit()
    c = canvas.timeline.get(a)
    assert (c.start, c.duration) == (5.0, 1.5) and ctx.dirty
    assert page.player.slider.maximum() == int(canvas.timeline.duration * 100)    # preview atualizado


def test_split_via_canvas(canvas):
    a, _ = canvas.ids
    canvas.select({a})
    canvas.set_playhead(4.0)
    assert canvas.split_at_playhead()
    assert len(canvas.timeline.track("V2").clips) == 3
    canvas.set_playhead(100.0)
    canvas.select({a})
    assert not canvas.split_at_playhead()


def test_add_text_updates_everything(canvas, ctx, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Titulo", True)))
    canvas.set_playhead(3.0)
    canvas.page.add_text()
    t = [c for c in canvas.timeline.clips() if c.kind == "text"][0]
    assert (t.track_id, t.start, t.meta["text"]) == ("V3", 3.0, "Titulo")


def test_playback_advances_and_stops_at_end(canvas, qapp):
    page = canvas.page
    page.player.stop()
    page.player.play()
    assert page.player.playing
    assert wait_for(lambda: page.player.t > 0.2, qapp)
    assert canvas.playhead > 0.1                      # playhead da timeline acompanha
    page.player._set_time(canvas.timeline.duration - 0.01, True)
    assert wait_for(lambda: not page.player.playing, qapp)
    page.player.pause()


@pytest.mark.skipif(not FF.available, reason="FFmpeg indisponível")
def test_preview_extracts_real_video_frame(win, ctx, qapp, media_dir):
    ctx.new_project("V")
    win.pages["library"].import_folder_path(str(media_dir))
    wait_for(lambda: all(a.analyzed for a in ctx.project.assets), qapp)
    vid = next(a for a in ctx.project.assets if a.name == "video_nuvens.mp4")
    ctx.project.timeline.add_clip("V1", Clip(name=vid.name, kind=KIND_VIDEO, start=0, duration=3, source=vid.path, asset_id=vid.id))
    win.show_page("timeline")
    pl = win.pages["timeline"].player
    pl.seek(1.0)
    assert wait_for(lambda: any(k[0] == vid.path for k in pl._frames), qapp)
    img = pl._frames[next(k for k in pl._frames if k[0] == vid.path)]
    assert (img.width(), img.height()) == (320, 180)
    pix = pl.view.grab()
    assert not pix.isNull()


def test_autosave_only_when_dirty(win, ctx):
    ctx.new_project("Auto")
    assert ctx.autosaver.tick() is False
    ctx.project.name  # noqa
    ctx.mark_dirty()
    assert ctx.autosaver.tick() is True and not ctx.dirty
    assert ctx.autosaver.tick() is False


def test_rename_and_save_as_via_context(win, ctx, tmp_path):
    ctx.new_project("Orig")
    ctx.rename("Renomeado")
    assert win.project_btn.text() == "Renomeado"
    clone = ctx.save_as(str(tmp_path / "outra"), "Copia")
    assert Path(clone.file_path).is_file() and ctx.project is clone
    assert len(ctx.projects.recent_projects()) >= 2


def test_close_with_dirty_project_asks_and_can_cancel(win, ctx, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    ctx.new_project("D")
    ctx.mark_dirty()
    called = {}

    def fake_exec(self):
        called["asked"] = True
        for b in self.buttons():
            if b.text() == "Cancelar":
                self._clicked = b
    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: getattr(self, "_clicked", None))
    assert win._confirm_discard() is False and called["asked"]


@pytest.mark.skipif(not __import__("integrations.whisper", fromlist=["x"]).is_installed(), reason="faster-whisper ausente")
def test_generate_timeline_with_real_whisper_through_the_ui(win, ctx, qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from integrations import whisper
    from test_alignment import FRASES, synth_wav

    media = tmp_path / "m"
    media.mkdir()
    for n in ("a", "b", "c"):
        Image.new("RGB", (64, 36), (10, 10, 10)).save(media / f"foto_{n}.jpg")
    if not synth_wav(media / "1.wav", "  ".join(FRASES)):
        pytest.skip("voz pt-BR do Windows indisponível")
    if not whisper.model_downloaded(whisper.find_models_dir(), "medium"):
        pytest.skip("modelo medium não baixado")
    ctx.new_project("W")
    win.pages["library"].import_folder_path(str(media))
    assert wait_for(lambda: all(a.analyzed for a in ctx.project.assets), qapp)
    shown = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: shown.append(a[2]) or QMessageBox.Ok))
    ai = win.pages["ai"]
    ai.editor.setPlainText(
        'Áudio 1 · 1.wav\n'
        f'1. "{FRASES[0]}" → foto_a.jpg\n   Texto: BRASIL\n'
        f'2. "{FRASES[1]}" → foto_b.jpg\n'
        f'3. "{FRASES[2]}" → foto_c.jpg\n   Efeito: zoom lento\n')
    assert ai.analyze().ok
    assert ai.chk_align.isChecked()
    ai.generate()
    tl = ctx.project.timeline
    imgs = {c.name: c for c in tl.clips() if c.kind == "image"}
    assert [imgs[n].meta["align_status"] for n in ("foto_a.jpg", "foto_b.jpg", "foto_c.jpg")] == ["ok"] * 3
    assert imgs["foto_a.jpg"].start == 0
    assert 3.0 < imgs["foto_b.jpg"].start < 6.0 < imgs["foto_c.jpg"].start < 11.0     # frases em ordem, tempo real da fala
    narr = tl.track("A1").clips[0]
    assert imgs["foto_c.jpg"].end == pytest.approx(narr.end, abs=0.01)
    assert not imgs["foto_b.jpg"].meta["estimated"]
    assert any("Alinhamento Whisper" in m and "3 firmes" in m for m in shown), shown
    assert win.stack.currentWidget() is win.pages["timeline"]
