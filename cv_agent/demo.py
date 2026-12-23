"""Kayıtlı çalıştırmalar: API anahtarı olmadan gösterilebilen gerçek model sonuçları.

Kayıtları benchmark/run_benchmark.py üretir; her dosya bir ilanın tam sonucudur.
"""
from dataclasses import dataclass
from pathlib import Path

from pydantic import TypeAdapter

from . import config
from .pipeline import Result


@dataclass
class Recording:
    name: str
    model: str
    date: str
    job: str
    result: Result

    @property
    def label(self) -> str:
        a = self.result.analysis
        return " / ".join(t for t in (a.title, a.company) if t) or self.name


_adapter = TypeAdapter(Recording)


def save(recording: Recording, folder: Path | None = None) -> None:
    folder = folder or config.DEMO_DIR
    folder.mkdir(exist_ok=True)
    (folder / f"{recording.name}.json").write_bytes(_adapter.dump_json(recording, indent=1))


def load_all(folder: Path | None = None) -> list[Recording]:
    return [_adapter.validate_json(p.read_bytes()) for p in sorted((folder or config.DEMO_DIR).glob("*.json"))]
