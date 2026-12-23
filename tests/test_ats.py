import io

import docx
import pytest
from reportlab.pdfgen import canvas

from benchmark.ornek_cv import CV, two_column_docx
from cv_agent import ats, documents
from cv_agent.schemas import JobAnalysis


def job(*keywords):
    return JobAnalysis(title="", company="", language="tr", summary="", requirements=[], keywords=list(keywords))


def failed(report):
    return {c.label for c in report.checks if c.value < 1}


@pytest.mark.parametrize("template", documents.TEMPLATES)
@pytest.mark.parametrize("name,write", [("cv.pdf", documents.cv_pdf), ("cv.docx", documents.cv_docx)])
def test_every_template_is_readable(name, write, template):
    data = write(CV, documents.TEMPLATES[template])
    assert ats.layout_issues(name, data) == []
    assert failed(ats.evaluate(documents.read_cv(name, data), [], job())) == set()


def test_two_column_template_scores_lower():
    data = two_column_docx()
    issues = ats.layout_issues("cv.docx", data)
    assert issues == ["tablo"]
    bad = ats.evaluate(documents.read_cv("cv.docx", data), issues, job("Python"))
    assert "Tek sütun, tablo ve görsel yok" in failed(bad) and bad.total < 90


def test_pdf_columns_detected():
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer)
    for i in range(30):
        c.drawString(50, 780 - i * 20, "Sol sütun metni")
        c.drawString(320, 780 - i * 20, "Sağ sütunda daha uzun bir metin")
    c.save()
    assert ats.layout_issues("a.pdf", buffer.getvalue()) == ["çok sütun"]


def test_right_aligned_dates_are_not_columns():
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer)
    for i in range(30):
        c.drawString(50, 780 - i * 20, "Tek sütunlu CV'de sayfayı baştan sona dolduran uzunca bir satır örneği burada")
        if i % 6 == 0:
            c.drawString(480, 770 - i * 20, "2024 - 2025")
    c.save()
    assert ats.layout_issues("a.pdf", buffer.getvalue()) == []


def test_missing_basics_are_listed():
    report = ats.evaluate("Ad Soyad\nNeler yaptım\nBir şeyler", [], job())
    assert {"E-posta okunuyor", "Telefon okunuyor", "Standart başlık: Deneyim"} <= failed(report)


def test_missing_skill_does_not_change_score():
    text = documents.read_cv("cv.pdf", documents.cv_pdf(CV))
    assert ats.evaluate(text, [], job("Flask")).total == ats.evaluate(text, [], job("Flask", "Kubernetes")).total


def test_uppercase_turkish_heading():
    assert "Standart başlık: Eğitim" not in failed(ats.evaluate("EĞİTİM:\nx", [], job()))
