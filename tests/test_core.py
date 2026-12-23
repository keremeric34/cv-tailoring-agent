import io

import docx
import pytest

from benchmark.ornek_cv import CV
from cv_agent import agents, documents, pipeline, tracker, ui
from cv_agent.checks import find_issues, new_numbers, style_issues, unverified_evidence
from cv_agent.schemas import Draft, FactCheck, JobAnalysis, LineCheck, cv_text, draft_lines, map_lines
from cv_agent.scoring import has_keyword, score
from tests.fake import FAKE_LINE, FakeLLM

DRAFT = Draft(cv=CV, cover_letter=["Merhaba,", "İlgileniyorum."], changes=[])
SOURCE = cv_text(CV)


# --- Dosyalar ---
@pytest.mark.parametrize("name,write", [("cv.pdf", documents.cv_pdf), ("cv.docx", documents.cv_docx)])
def test_round_trip_keeps_turkish(name, write):
    text = " ".join(documents.read_cv(name, write(CV)).split())
    for expected in ["Deniz Örnek", "İzmir", "Yazılım Mühendisliği Öğrencisi", "Gönüllülük",
                     "Ağustos 2025", "pytest ile 35 birim testi yazdı"]:
        assert expected in text
    assert "(cid:" not in text


def test_unknown_pdf_glyphs_become_bullets(monkeypatch):
    class Page:
        def extract_text(self):
            return "(cid:127) Madde bir\nTel (cid:9)555"

    class Pdf:
        pages = [Page()]
        __enter__ = lambda self: self
        __exit__ = lambda self, *a: None

    monkeypatch.setattr(documents.pdfplumber, "open", lambda _: Pdf())
    assert documents._read_pdf(b"") == "• Madde bir\nTel 555"


def test_cv_text_has_no_empty_lines_inside_sections():
    assert "Beceriler\n• Programlama" in SOURCE and "\n\n\n" not in SOURCE


def test_pdf_escapes_markup():
    cv = CV.model_copy(update={"summary": "A < B & C > D <b>kalın"})
    assert "A < B & C > D <b>kalın" in documents.read_cv("a.pdf", documents.cv_pdf(cv))


def test_docx_reads_tables_and_header():
    d = docx.Document()
    d.sections[0].header.paragraphs[0].text = "ad@example.com"
    d.add_table(1, 2).rows[0].cells[1].text = "Tablodaki deneyim " * 10
    buffer = io.BytesIO()
    d.save(buffer)
    text = documents.read_cv("a.docx", buffer.getvalue())
    assert "ad@example.com" in text and "Tablodaki deneyim" in text


@pytest.mark.parametrize("name,data", [("a.txt", b"x"), ("a.pdf", b"bozuk"), ("a.docx", b"bozuk"),
                                       ("a.pdf", documents.letter_pdf(["kısa"]))])
def test_bad_files_raise_readable_error(name, data):
    with pytest.raises(documents.DocumentError):
        documents.read_cv(name, data)


# --- Satırlar ---
def test_map_lines_removes_and_edits_by_id():
    lines = draft_lines(DRAFT)
    target = next(i for i, t in lines.items() if "35 birim testi" in t)
    edited = map_lines(DRAFT, lambda i, t: {target: "", "M1": "Sayın Yetkili,"}.get(i, t))
    assert "35 birim testi" not in cv_text(edited.cv)
    assert edited.cover_letter == ["Sayın Yetkili,", "İlgileniyorum."]
    assert len(draft_lines(edited)) == len(lines) - 1


# --- Doğruluk ---
@pytest.mark.parametrize("line,expected", [
    ("35 test yazdı", []), ("Ortalama 3,21", []), ("50 test yazdı", ["50"]), ("%90 azalttı", ["90"]),
    ("0555 000 00 00", []), ("+90 555 000 00 01", ["5550000001"]), ("2022 - 2027", [])])
def test_new_numbers(line, expected):
    assert new_numbers(line, SOURCE) == expected


def test_number_formats():
    assert new_numbers("10000 satır, 6 ay", "10.000 satır, 06 ay") == []


def checks(**overrides):
    return FactCheck(lines=[
        overrides.get(i) or LineCheck(line_id=i, verdict="supported", evidence=[t], explanation="")
        for i, t in draft_lines(DRAFT).items() if overrides.get(i, True) is not None])


def test_find_issues_flags_verdicts_and_skipped_lines():
    assert find_issues(DRAFT, checks(), SOURCE, "") == []
    bad = LineCheck(line_id="C5", verdict="exaggerated", evidence=[], explanation="abartı")
    assert [(i.line_id, i.kind) for i in find_issues(DRAFT, checks(C5=bad, C7=None), SOURCE, "")] == [
        ("C5", "exaggerated"), ("C7", "unchecked")]


def test_number_check_overrides_llm_approval():
    draft = DRAFT.model_copy(update={"cover_letter": ["Merhaba,", "99 proje yaptım. İlan no 777."]})
    assert [i.kind for i in find_issues(draft, checks(), SOURCE, "İlan no 777")] == ["number"]
    assert find_issues(draft, checks(), SOURCE, "99 ve 777") == []


def test_unverified_evidence():
    fake = LineCheck(line_id="C5", verdict="supported", evidence=["CV'de olmayan alıntı"], explanation="")
    assert "C5" in unverified_evidence(checks(C5=fake), SOURCE, "")
    assert unverified_evidence(FactCheck(lines=[
        LineCheck(line_id="C1", verdict="supported", evidence=["DENİZ  örnek"], explanation="")]), SOURCE, "") == []
    letter = FactCheck(lines=[LineCheck(line_id="M1", verdict="supported", evidence=["hibrit"], explanation="")])
    assert unverified_evidence(letter, SOURCE, "Hibrit çalışma") == []


# --- Puan ---
@pytest.mark.parametrize("keyword,text,expected", [
    ("Java", "JavaScript bilir", False), ("Java", "Java'yı bilir", True), ("raporlama", "Raporlaması iyi", True),
    ("API", "rest api", True), ("C++", "C++ ve C#", True), ("İSTATİSTİK", "istatistik", True), ("R", "Rust", False)])
def test_has_keyword(keyword, text, expected):
    assert has_keyword(keyword, text) is expected


def test_score_is_weighted():
    llm = FakeLLM()
    analysis, report = llm.ask("", "", JobAnalysis), llm.ask("", "", object)
    # must (2) kısmen + nice (1) yok = 1/3; anahtar kelime 1/2
    assert score(analysis, report, "a", "Python").total == round(100 * (0.7 / 3 + 0.15))
    assert score(analysis, report, "b", "Python").total == round(100 * (0.7 * 2 / 3 + 0.15))


def test_score_without_requirements():
    empty = JobAnalysis(title="", company="", language="tr", summary="", requirements=[], keywords=[])
    assert score(empty, FakeLLM().ask("", "", object), "a", "x").total == 0


# --- Akış ---
def test_pipeline_revises_fabrication():
    llm = FakeLLM()
    r = pipeline.run(SOURCE, "ilan", llm=llm)
    assert llm.calls == ["JobAnalysis", "Draft", "FactCheck", "Draft", "FactCheck", "MatchReport"]
    assert [i.text for i in r.first_issues] == [FAKE_LINE] and r.issues == []
    assert FAKE_LINE not in cv_text(r.draft.cv)


def test_pipeline_reports_what_revision_could_not_fix():
    r = pipeline.run(SOURCE, "ilan", llm=FakeLLM(fixes_on_revision=False))
    assert [i.text for i in r.issues] == [FAKE_LINE]


# --- Takip ---
def test_tracker_round_trip(tmp_path):
    path = tmp_path / "x" / "liste.csv"
    assert tracker.load(path).empty
    tracker.add("Şirket, A.Ş.", "Geliştirici", 40, 60, path)
    tracker.add("", "Analist", 10, 20, path)
    df = tracker.load(path)
    assert list(df["Şirket"]) == ["Şirket, A.Ş.", ""] and list(df["Yeni puan"]) == ["60", "20"]


# --- Yazım kusurları ---
def test_untranslated_lines_are_flagged_only_when_translating():
    assert style_issues(DRAFT, SOURCE, "tr") == []
    found = [i.text for i in style_issues(DRAFT, SOURCE, "en")]
    assert "pytest ile 35 birim testi yazdı" in found and "Deniz Örnek" not in found and "+90 555 000 00 00" not in found


def test_internal_wording_in_letter_is_flagged():
    draft = DRAFT.model_copy(update={"cover_letter": ["Merhaba,", "Orijinal özgeçmişimde yer alan bilgiler..."]})
    issues = style_issues(draft, SOURCE, "tr")
    assert [(i.line_id, i.kind, i.is_style) for i in issues] == [("M2", "meta", True)]


def test_section_titles_are_standardized():
    cv = CV.model_copy(deep=True)
    cv.sections[3].title = "Beceri ve Teknolojiler"
    fixed = agents._standard_titles(Draft(cv=cv, cover_letter=[], changes=[]))
    assert [s.title for s in fixed.cv.sections] == ["Eğitim", "Deneyim", "Projeler", "Beceriler", "Gönüllülük"]


def test_ui_escapes_untrusted_text():
    bad = "<img src=x onerror=alert(1)>"
    for page in (ui.paper(bad), ui.requirement_list("met", [(bad, True)]), ui.score_card("A", 1, 2, bad, bad)):
        assert "<img" not in page
