"""Integração com CapCut (MCP / Desktop) — ponto de extensão.

Nesta versão NÃO existe exportação: a interface abaixo só declara o contrato para os próximos
módulos. `status()` informa isso honestamente à tela de Configurações.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from models.timeline import Timeline


class TimelineExporter(ABC):
    """Contrato comum para exportadores (CapCut, DaVinci Resolve, Premiere...)."""

    name: str = ""

    @abstractmethod
    def status(self) -> tuple:
        """(disponivel: bool, mensagem: str)."""

    @abstractmethod
    def export(self, timeline: Timeline, destination: Path) -> Path:
        """Exporta a timeline e devolve o caminho gerado."""


class CapCutExporter(TimelineExporter):
    name = "CapCut"

    def __init__(self, drafts_dir: str = "") -> None:
        self.drafts_dir = drafts_dir

    def status(self) -> tuple:
        if self.drafts_dir and Path(self.drafts_dir).is_dir():
            return False, "Pasta de rascunhos encontrada, mas a exportação ainda não foi implementada nesta versão."
        return False, "Exportação para CapCut ainda não implementada nesta versão."

    def export(self, timeline: Timeline, destination: Path) -> Path:
        raise NotImplementedError("Exportação para o CapCut será implementada em uma próxima versão.")


class DaVinciExporter(TimelineExporter):
    name = "DaVinci Resolve"

    def status(self) -> tuple:
        return False, "Integração planejada; não implementada nesta versão."

    def export(self, timeline: Timeline, destination: Path) -> Path:
        raise NotImplementedError("Integração com DaVinci Resolve não implementada.")


class PremiereExporter(TimelineExporter):
    name = "Adobe Premiere"

    def status(self) -> tuple:
        return False, "Integração planejada; não implementada nesta versão."

    def export(self, timeline: Timeline, destination: Path) -> Path:
        raise NotImplementedError("Integração com Adobe Premiere não implementada.")


def exporters(settings: Optional[dict] = None) -> list:
    s = settings or {}
    return [CapCutExporter(s.get("capcut_drafts_dir", "")), DaVinciExporter(), PremiereExporter()]
