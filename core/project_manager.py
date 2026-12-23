"""Criar, abrir, salvar, salvar como e renomear projetos (JSON por projeto, com backups)."""
from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Optional

from models.project import Project, now_iso

PROJECT_FILE = "project.json"
BACKUP_DIR = "backups"
MAX_BACKUPS = 20


class ProjectError(Exception):
    """Erro com mensagem já pronta para exibir ao usuário."""


def safe_name(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .")
    return cleaned or "Projeto"


class ProjectManager:
    def __init__(self, recents=None) -> None:
        self.recents = recents  # RecentProjectsRepository | None

    # ---- criação / abertura --------------------------------------------
    def create(self, name: str, parent_dir: str, demo: bool = False) -> Project:
        name = name.strip()
        if not name:
            raise ProjectError("Informe um nome para o projeto.")
        folder = Path(parent_dir) / safe_name(name)
        file = folder / PROJECT_FILE
        if file.exists():
            raise ProjectError(f"Já existe um projeto em:\n{folder}\nEscolha outro nome ou abra o existente.")
        project = Project(name=name, demo=demo)
        project.file_path = str(file)
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise ProjectError(f"Não foi possível criar a pasta do projeto:\n{folder}\n{e}")
        self.save(project)
        return project

    def open(self, path: str) -> Project:
        p = Path(path)
        if p.is_dir():
            p = p / PROJECT_FILE
        if not p.is_file():
            raise ProjectError(f"Arquivo de projeto não encontrado:\n{p}")
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise ProjectError(f"O arquivo de projeto está ilegível ou corrompido:\n{p}\n{e}")
        if not isinstance(data, dict) or "name" not in data:
            raise ProjectError(f"Este arquivo não parece ser um projeto do FramePilot AI:\n{p}")
        try:
            project = Project.from_dict(data)
        except (KeyError, TypeError, ValueError) as e:
            raise ProjectError(f"Estrutura do projeto inválida:\n{p}\n{e}")
        project.file_path = str(p)
        self._touch_recent(project)
        return project

    # ---- salvar ---------------------------------------------------------
    def save(self, project: Project) -> None:
        if not project.file_path:
            raise ProjectError("O projeto ainda não tem um local de salvamento. Use 'Salvar como'.")
        project.modified = now_iso()
        target = Path(project.file_path)
        tmp = target.with_suffix(".json.tmp")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(project.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, target)  # atômico: nunca deixa o JSON pela metade
        except OSError as e:
            raise ProjectError(f"Não foi possível salvar o projeto:\n{target}\n{e}")
        self._touch_recent(project)

    def save_as(self, project: Project, parent_dir: str, new_name: Optional[str] = None) -> Project:
        """Grava uma cópia do projeto em <parent_dir>/<nome>/project.json e devolve o projeto novo."""
        name = (new_name or project.name).strip()
        if not name:
            raise ProjectError("Informe um nome para o projeto.")
        folder = Path(parent_dir) / safe_name(name)
        file = folder / PROJECT_FILE
        if file.exists() and str(file.resolve()) != str(Path(project.file_path or "").resolve()):
            raise ProjectError(f"Já existe um projeto em:\n{folder}\nEscolha outro nome ou pasta.")
        data = json.loads(json.dumps(project.to_dict()))
        data["name"] = name
        clone = Project.from_dict(data)
        clone.created = project.created
        clone.file_path = str(file)
        self.save(clone)
        return clone

    def rename(self, project: Project, new_name: str) -> None:
        new_name = new_name.strip()
        if not new_name:
            raise ProjectError("O nome do projeto não pode ficar vazio.")
        if project.file_path and Path(project.file_path).is_file():
            self.backup(project, "antes_renomear")
        project.name = new_name
        if project.file_path:
            self.save(project)

    # ---- backup ---------------------------------------------------------
    def backup(self, project: Project, reason: str = "manual") -> Optional[Path]:
        """Copia o project.json atual (em disco) para backups/. Retorna o caminho ou None."""
        if not project.file_path:
            return None
        src = Path(project.file_path)
        if not src.is_file():
            return None
        folder = src.parent / BACKUP_DIR
        try:
            folder.mkdir(exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
            dest = folder / f"project_{stamp}_{safe_name(reason)}.json"
            shutil.copy2(src, dest)
            backups = sorted(folder.glob("project_*.json"))
            for old in backups[:-MAX_BACKUPS]:
                old.unlink(missing_ok=True)
            return dest
        except OSError as e:
            raise ProjectError(f"Não foi possível criar o backup do projeto:\n{e}")

    def list_backups(self, project: Project) -> list:
        if not project.file_path:
            return []
        return sorted((Path(project.file_path).parent / BACKUP_DIR).glob("project_*.json"))

    # ---- recentes -------------------------------------------------------
    def _touch_recent(self, project: Project) -> None:
        if self.recents and project.file_path:
            self.recents.upsert(project.file_path, project.name, project.modified, project.duration,
                                project.media_count, project.status, project.demo)

    def recent_projects(self, limit: int = 50) -> list:
        return self.recents.list(limit) if self.recents else []

    def forget(self, path: str) -> None:
        if self.recents:
            self.recents.remove(path)
