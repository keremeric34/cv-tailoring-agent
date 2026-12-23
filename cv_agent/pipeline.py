"""Ajanları sırayla çalıştırır: analiz -> yazım -> kontrol -> (gerekirse düzeltme) -> puan."""
import time
from dataclasses import dataclass
from typing import Callable

from . import agents, ats, documents
from .checks import Issue, find_issues, style_issues, unverified_evidence
from .llm import LLM, Usage
from .schemas import Draft, JobAnalysis, MatchReport, cv_text
from .scoring import Score, score


@dataclass
class Result:
    original: str
    analysis: JobAnalysis
    draft: Draft
    first_issues: list[Issue]  # ilk taslakta bulunanlar
    issues: list[Issue]        # düzeltmeden sonra kalanlar
    weak_evidence: list[str]
    matches: MatchReport
    before: Score
    after: Score
    ats_before: ats.AtsReport
    ats_after: ats.AtsReport
    seconds: float  # kota beklemeleri hariç
    steps: dict[str, float]
    usage: Usage


def run(cv: str, job: str, language: str | None = None, layout: list[str] | None = None,
        progress: Callable[[str], None] = lambda _: None, llm: LLM | None = None) -> Result:
    """language: 'tr', 'en' ya da None (ilanın dili). layout: orijinal dosyadaki ATS biçim sorunları."""
    llm = llm or LLM(on_wait=progress)
    steps: dict[str, float] = {}
    start = time.perf_counter()

    def step(name, fn, *args):
        progress(name)
        t, waited = time.perf_counter(), llm.usage.waited
        out = fn(llm, *args)
        steps[name] = time.perf_counter() - t - (llm.usage.waited - waited)
        return out

    def problems(draft, check):
        found = find_issues(draft, check, cv, job)
        flagged = {i.line_id for i in found}
        return found + [i for i in style_issues(draft, cv, language) if i.line_id not in flagged]

    analysis = step("İlan analiz ediliyor", agents.analyze_job, job)
    language = language or analysis.language
    draft = step("CV ve ön yazı yazılıyor", agents.write_draft, cv, job, analysis, language)
    check = step("Doğruluk kontrol ediliyor", agents.check_facts, cv, job, draft)
    first_issues = issues = problems(draft, check)

    if issues:
        notes = [f"- ({i.label}) {i.text} -> {i.explanation}" for i in issues]
        draft = step("Bulunan sorunlar düzeltiliyor", agents.revise_draft, cv, draft, notes, language)
        check = step("Düzeltme kontrol ediliyor", agents.check_facts, cv, job, draft)
        issues = problems(draft, check)

    new_text = cv_text(draft.cv)
    matches = step("Uyum puanı hesaplanıyor", agents.match_requirements, analysis, cv, new_text)
    # Yeni CV'nin ATS puanı, kullanıcının indireceği dosya geri okunarak ölçülür
    new_file = documents.cv_pdf(draft.cv)
    return Result(
        original=cv, analysis=analysis, draft=draft, first_issues=first_issues, issues=issues,
        weak_evidence=unverified_evidence(check, cv, job), matches=matches,
        before=score(analysis, matches, "a", cv), after=score(analysis, matches, "b", new_text),
        ats_before=ats.evaluate(cv, layout or [], analysis),
        ats_after=ats.evaluate(documents.read_cv("cv.pdf", new_file), ats.layout_issues("cv.pdf", new_file), analysis),
        seconds=time.perf_counter() - start - llm.usage.waited, steps=steps, usage=llm.usage,
    )
