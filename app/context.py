"""Estado compartilhado da aplicação: projeto atual, serviços e sinais para as telas."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, Signal

from core.asset_manager import AssetManager
from core.autosave import AutoSaver
from core.media_analyzer import MediaAnalyzer
from core.project_manager import ProjectError, ProjectManager
from database import Database, RecentProjectsRepository, SettingsRepository, app_home
from integrations.ffmpeg import FFmpegTool
from models.project import Project


class AppContext(QObject):
    projectChanged = Signal()        # outro projeto foi aberto/fechado
    projectModified = Signal()       # algo mudou (estado "não salvo")
    projectSaved = Signal()
    recentsChanged = Signal()
    settingsChanged = Signal()
    message = Signal(str)            # mensagem de status curta
    navigate = Signal(str)           # pede troca de página: dashboard|projects|library|ai|timeline|settings

    def __init__(self, home: Optional[Path] = None) -> None:
        super().__init__()
        self.home = Path(home) if home else app_home()
        self.home.mkdir(parents=True, exist_ok=True)
        self.db = Database(self.home / "framepilot.db")
        self.settings = SettingsRepository(self.db)
        self.recents = RecentProjectsRepository(self.db)
        self.projects = ProjectManager(self.recents)
        self.assets = AssetManager()
        self.ffmpeg = FFmpegTool(self.settings.get("ffmpeg_path") or "")
        self.analyzer = MediaAnalyzer(self.ffmpeg)
        self.project: Optional[Project] = None
        self.dirty = False
        self.autosaver = AutoSaver(lambda: self.dirty and self.project is not None and bool(self.project.file_path),
                                   self._autosave, int(self.settings.get("autosave_seconds") or 60), self)
        self.autosaver.failed.connect(lambda m: self.message.emit(f"Falha no salvamento automático: {m}"))

    # ---- configurações ---------------------------------------------------
    def reload_services(self) -> None:
        """Recria FFmpeg/analisador após mudança de configuração."""
        self.ffmpeg = FFmpegTool(self.settings.get("ffmpeg_path") or "")
        self.analyzer = MediaAnalyzer(self.ffmpeg)
        self.autosaver.set_interval(int(self.settings.get("autosave_seconds") or 0))
        self.settingsChanged.emit()

    def projects_dir(self) -> str:
        return self.settings.projects_dir()

    # ---- projeto -----------------------------------------------------------
    def _set_project(self, project: Optional[Project]) -> None:
        self.project = project
        self.dirty = False
        if project:
            self.assets.refresh_missing(project)
        self.projectChanged.emit()
        self.recentsChanged.emit()

    def new_project(self, name: str, parent_dir: Optional[str] = None) -> Project:
        p = self.projects.create(name, parent_dir or self.projects_dir())
        self._set_project(p)
        self.message.emit(f"Projeto “{p.name}” criado.")
        return p

    def open_project(self, path: str) -> Project:
        p = self.projects.open(path)
        self._set_project(p)
        missing = sum(1 for a in p.assets if a.missing)
        self.message.emit(f"Projeto “{p.name}” aberto." + (f" {missing} arquivo(s) ausente(s)." if missing else ""))
        return p

    def save(self) -> bool:
        if not self.project:
            return False
        if not self.project.file_path:
            raise ProjectError("O projeto ainda não tem um local de salvamento.")
        self.projects.save(self.project)
        self.dirty = False
        self.projectSaved.emit()
        self.recentsChanged.emit()
        return True

    def _autosave(self) -> None:
        self.save()
        self.message.emit("Salvamento automático concluído.")

    def save_as(self, parent_dir: str, new_name: Optional[str] = None) -> Project:
        if not self.project:
            raise ProjectError("Nenhum projeto aberto.")
        clone = self.projects.save_as(self.project, parent_dir, new_name)
        self._set_project(clone)
        self.message.emit(f"Projeto salvo como “{clone.name}”.")
        return clone

    def rename(self, new_name: str) -> None:
        if not self.project:
            raise ProjectError("Nenhum projeto aberto.")
        self.projects.rename(self.project, new_name)
        self.dirty = False
        self.projectChanged.emit()
        self.recentsChanged.emit()

    def backup(self, reason: str) -> None:
        if self.project:
            self.projects.backup(self.project, reason)

    def mark_dirty(self) -> None:
        if self.project is None:
            return
        self.dirty = True
        self.projectModified.emit()

    def close_project(self) -> None:
        self._set_project(None)
