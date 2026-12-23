"""Motores de análise de instruções.

Hoje só existe o parser por regras (`core.prompt_parser`), que NÃO é inteligência artificial.
A interface `AnalysisEngine` define como um modelo de linguagem (API ou local) será plugado depois.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class EngineInfo:
    id: str
    label: str
    available: bool
    note: str


class AnalysisEngine(ABC):
    id: str = ""
    label: str = ""

    @abstractmethod
    def info(self) -> EngineInfo: ...

    @abstractmethod
    def analyze(self, text: str):
        """Recebe o texto do prompt e devolve um `core.prompt_parser.ParseResult`."""


class RulesEngine(AnalysisEngine):
    id = "rules"
    label = "Parser básico (regras)"

    def info(self) -> EngineInfo:
        return EngineInfo(self.id, self.label, True,
                          "Reconhece instruções estruturadas por regras. Não usa inteligência artificial.")

    def analyze(self, text: str):
        from core.prompt_parser import parse_prompt

        return parse_prompt(text)


class LanguageModelEngine(AnalysisEngine):
    """Reservado: modelo de linguagem via API ou local. Não implementado."""

    id = "llm"
    label = "Modelo de linguagem"

    def info(self) -> EngineInfo:
        return EngineInfo(self.id, self.label, False, "Não configurado — será adicionado em versão futura.")

    def analyze(self, text: str):
        raise NotImplementedError("Nenhum modelo de linguagem está configurado nesta versão.")


def engines() -> list:
    return [RulesEngine(), LanguageModelEngine()]


def get_engine(engine_id: str) -> AnalysisEngine:
    for e in engines():
        if e.id == engine_id and e.info().available:
            return e
    return RulesEngine()
