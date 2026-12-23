"""Ajanların döndürdüğü veri yapıları."""
from typing import Callable, Literal

from pydantic import BaseModel, Field


# --- Ajan 1: ilan analizi ---
class Requirement(BaseModel):
    text: str = Field(description="Tek bir gereksinim, kısa ve net")
    importance: Literal["must", "nice"] = Field(description="must: zorunlu, nice: tercih sebebi")


class JobAnalysis(BaseModel):
    title: str
    company: str = Field(description="İlanda yoksa boş metin")
    language: Literal["tr", "en"] = Field(description="İlanın yazıldığı dil")
    summary: str = Field(description="İlanın 1-2 cümlelik Türkçe özeti")
    requirements: list[Requirement]
    keywords: list[str] = Field(description="Ayırt edici beceri, araç ve alan terimleri")


# --- Ajan 2: CV yazımı ---
class Entry(BaseModel):
    heading: str = Field(description="Örn. pozisyon ve kurum. Gerekmiyorsa boş metin")
    subheading: str = Field(description="Örn. tarih ve yer. Gerekmiyorsa boş metin")
    bullets: list[str]


class Section(BaseModel):
    title: str
    entries: list[Entry]


class TailoredCV(BaseModel):
    full_name: str
    contact: list[str]
    headline: str
    summary: str
    sections: list[Section]


class Draft(BaseModel):
    cv: TailoredCV
    cover_letter: list[str] = Field(description="Ön yazının paragrafları; hitap ve kapanış dahil")
    changes: list[str] = Field(description="Yapılan başlıca değişiklikler, Türkçe")


# --- Ajan 3: doğruluk kontrolü ---
class LineCheck(BaseModel):
    line_id: str
    verdict: Literal["supported", "exaggerated", "unsupported", "no_claim"]
    evidence: list[str] = Field(description="Kaynaktan birebir kısa alıntılar; yoksa boş liste")
    explanation: str = Field(description="Sorun varsa kısa Türkçe açıklama, yoksa boş metin")


class FactCheck(BaseModel):
    lines: list[LineCheck]


# --- Uyum değerlendirmesi ---
class Match(BaseModel):
    requirement_id: str
    document_a: Literal["met", "partial", "missing"]
    document_b: Literal["met", "partial", "missing"]


class MatchReport(BaseModel):
    matches: list[Match]


def map_lines(draft: Draft, fn: Callable[[str, str], str]) -> Draft:
    """Taslağın her satırını sabit bir sırayla dolaşır: fn(satır_no, metin) -> yeni metin.

    Boş dönen satırlar çıkarılır. Satır numaralarının tek kaynağı burasıdır.
    """
    counters = {"C": 0, "M": 0}

    def visit(text: str, kind: str = "C") -> str:
        if not text.strip():
            return ""
        counters[kind] += 1
        return fn(f"{kind}{counters[kind]}", text).strip()

    cv = draft.cv
    name = visit(cv.full_name)
    contact = [t for t in map(visit, cv.contact) if t]
    headline = visit(cv.headline)
    summary = visit(cv.summary)
    sections = []
    for section in cv.sections:
        entries = []
        for e in section.entries:
            entry = Entry(
                heading=visit(e.heading),
                subheading=visit(e.subheading),
                bullets=[t for t in map(visit, e.bullets) if t],
            )
            if entry.heading or entry.subheading or entry.bullets:
                entries.append(entry)
        if entries:
            sections.append(Section(title=section.title, entries=entries))
    letter = [t for t in (visit(p, "M") for p in draft.cover_letter) if t]
    return Draft(
        cv=TailoredCV(full_name=name, contact=contact, headline=headline,
                      summary=summary, sections=sections),
        cover_letter=letter,
        changes=draft.changes,
    )


def draft_lines(draft: Draft) -> dict[str, str]:
    """Satır no -> metin. C: CV satırı, M: ön yazı paragrafı."""
    lines: dict[str, str] = {}

    def collect(line_id: str, text: str) -> str:
        lines[line_id] = text
        return text

    map_lines(draft, collect)
    return lines


def summary_title(cv: TailoredCV) -> str:
    english = {"experience", "education", "skills", "projects"}
    return "Summary" if any(set(s.title.lower().split()) & english for s in cv.sections) else "Özet"


def cv_text(cv: TailoredCV) -> str:
    blocks = [[cv.full_name, " | ".join(cv.contact), cv.headline]]
    if cv.summary:
        blocks.append([summary_title(cv), cv.summary])
    for s in cv.sections:
        block = [s.title]
        for e in s.entries:
            block += [e.heading, e.subheading] + [f"• {b}" for b in e.bullets]
        blocks.append(block)
    return "\n\n".join("\n".join(t for t in block if t) for block in blocks)
