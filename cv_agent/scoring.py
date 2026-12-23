"""Uyum puanı: gereksinimler %70, anahtar kelimeler %30. Hesap kodda yapılır, LLM puan vermez."""
import re
from dataclasses import dataclass

from .checks import fold
from .schemas import JobAnalysis, MatchReport

WEIGHTS = {"must": 2, "nice": 1}
VALUES = {"met": 1.0, "partial": 0.5, "missing": 0.0}


@dataclass
class Score:
    total: int
    requirements: float
    keywords: float
    missing_keywords: list[str]


def has_keyword(keyword: str, text: str) -> bool:
    """Kelime başından eşleşir. 5+ harfli terimlerde Türkçe ek serbesttir (raporlama -> raporlaması)."""
    k = fold(keyword)
    if not k:
        return False
    end = r"(?!\w)" if len(k) < 5 else ""
    return re.search(rf"(?<!\w){re.escape(k)}{end}", fold(text)) is not None


def score(analysis: JobAnalysis, report: MatchReport, document: str, text: str) -> Score:
    """document: MatchReport içindeki belge, 'a' veya 'b'."""
    results = {m.requirement_id.strip("[] "): getattr(m, f"document_{document}") for m in report.matches}
    possible = earned = 0.0
    for i, r in enumerate(analysis.requirements, 1):
        possible += WEIGHTS[r.importance]
        earned += WEIGHTS[r.importance] * VALUES[results.get(f"R{i}", "missing")]
    missing = [k for k in analysis.keywords if not has_keyword(k, text)]
    req = earned / possible if possible else None
    kw = 1 - len(missing) / len(analysis.keywords) if analysis.keywords else None
    if req is None and kw is None:
        total = 0.0
    elif req is None or kw is None:
        total = kw if req is None else req
    else:
        total = 0.7 * req + 0.3 * kw
    return Score(round(total * 100), req or 0.0, kw or 0.0, missing)
