import json
from pathlib import Path

import pytest

from core.project_manager import ProjectError, ProjectManager
from models.clip import Clip, KIND_IMAGE
from models.media import MediaAsset, MediaCategory


def test_create_save_open_roundtrip(tmp_path, recents):
    pm = ProjectManager(recents)
    p = pm.create("Meu Filme", str(tmp_path))
    assert Path(p.file_path).is_file()
    p.assets.append(MediaAsset(name="a.jpg", path=str(tmp_path / "a.jpg"), category=MediaCategory.PHOTO))
    p.timeline.add_clip("V2", Clip(name="a.jpg", kind=KIND_IMAGE, start=1.5, duration=4, asset_id=p.assets[0].id))
    p.prompts.append(__import__("models.project", fromlist=["PromptEntry"]).PromptEntry(text="Áudio 1 · x.mp3"))
    pm.save(p)

    q = pm.open(p.file_path)
    assert q.name == "Meu Filme"
    assert q.assets[0].path == str(tmp_path / "a.jpg")        # caminho preservado
    clip = list(q.timeline.clips())[0]
    assert (clip.start, clip.duration, clip.track_id) == (1.5, 4, "V2")
    assert q.prompts[0].text == "Áudio 1 · x.mp3"


def test_create_existing_project_is_refused(tmp_path):
    pm = ProjectManager()
    pm.create("X", str(tmp_path))
    with pytest.raises(ProjectError):
        pm.create("X", str(tmp_path))


def test_empty_name_is_refused(tmp_path):
    with pytest.raises(ProjectError):
        ProjectManager().create("   ", str(tmp_path))


def test_invalid_characters_in_name_make_valid_folder(tmp_path):
    p = ProjectManager().create('Meu: Projeto/42?', str(tmp_path))
    assert Path(p.file_path).parent.name == "Meu Projeto42"
    assert p.name == 'Meu: Projeto/42?'


def test_open_corrupted_file_gives_clear_error(tmp_path):
    f = tmp_path / "project.json"
    f.write_text("{ isto nao é json", encoding="utf-8")
    with pytest.raises(ProjectError, match="ilegível"):
        ProjectManager().open(str(f))


def test_open_non_project_json(tmp_path):
    f = tmp_path / "project.json"
    f.write_text(json.dumps({"qualquer": 1}), encoding="utf-8")
    with pytest.raises(ProjectError):
        ProjectManager().open(str(f))


def test_open_missing_file(tmp_path):
    with pytest.raises(ProjectError):
        ProjectManager().open(str(tmp_path / "nao_existe"))


def test_save_as_creates_independent_copy(tmp_path):
    pm = ProjectManager()
    p = pm.create("Original", str(tmp_path))
    p.timeline.add_clip("V2", Clip(name="a", kind=KIND_IMAGE, start=0, duration=2))
    pm.save(p)
    c = pm.save_as(p, str(tmp_path), "Copia")
    assert c.file_path != p.file_path and Path(c.file_path).is_file()
    c.timeline.clear()
    pm.save(c)
    assert pm.open(p.file_path).timeline.clip_count == 1   # original intacto


def test_rename_creates_backup_and_persists(tmp_path):
    pm = ProjectManager()
    p = pm.create("Antigo", str(tmp_path))
    pm.rename(p, "Novo")
    assert pm.open(p.file_path).name == "Novo"
    backups = pm.list_backups(p)
    assert len(backups) == 1
    assert json.loads(backups[0].read_text(encoding="utf-8"))["name"] == "Antigo"


def test_rename_empty_refused(tmp_path):
    pm = ProjectManager()
    p = pm.create("A", str(tmp_path))
    with pytest.raises(ProjectError):
        pm.rename(p, " ")


def test_backups_are_pruned(tmp_path):
    pm = ProjectManager()
    p = pm.create("A", str(tmp_path))
    for i in range(25):
        pm.backup(p, f"r{i}")
    assert len(pm.list_backups(p)) == 20


def test_recent_list_updated_on_save_and_open(tmp_path, recents):
    pm = ProjectManager(recents)
    p = pm.create("R", str(tmp_path))
    items = pm.recent_projects()
    assert [i.name for i in items] == ["R"] and items[0].status == "Rascunho"
    pm.forget(p.file_path)
    assert pm.recent_projects() == []


def test_atomic_save_leaves_no_tmp(tmp_path):
    pm = ProjectManager()
    p = pm.create("A", str(tmp_path))
    pm.save(p)
    assert not list(Path(p.file_path).parent.glob("*.tmp"))


def test_settings_repository(settings):
    assert settings.get("autosave_seconds") == 60
    settings.set("autosave_seconds", 15)
    settings.set("ffmpeg_path", "C:\\x y\\ffmpeg.exe")
    assert settings.get("autosave_seconds") == 15
    assert settings.all()["ffmpeg_path"] == "C:\\x y\\ffmpeg.exe"
