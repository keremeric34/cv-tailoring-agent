"""Arayüzün uçtan uca testi (sahte LLM ile)."""
import pytest
from streamlit.testing.v1 import AppTest

from benchmark.ornek_cv import CV
from cv_agent import config, demo, documents, pipeline, tracker
from cv_agent.schemas import cv_text
from tests.fake import FAKE_LINE, FakeLLM

JOB = "Python bilen bir backend geliştirici arıyoruz. " * 5


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "TRACKER_PATH", tmp_path / "liste.csv")
    monkeypatch.setattr(config, "DEMO_DIR", tmp_path / "demo")
    monkeypatch.setattr(pipeline, "LLM", lambda **_: FakeLLM(fixes_on_revision=False))
    return AppTest.from_file("../app.py", default_timeout=30).run()


def click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception
    return app


def tailor(app):
    app.file_uploader[0].upload("cv.pdf", documents.cv_pdf(CV), "application/pdf")
    app.text_area[0].set_value(JOB)
    return click(app, "CV'mi hazırla")


def to_download(app):
    return click(click(app, "Metni kontrol et"), "Şablon seç ve indir")


def spy_docx(monkeypatch):
    used, real = [], documents.cv_docx
    monkeypatch.setattr(documents, "cv_docx", lambda cv, t: used.append((cv_text(cv), t)) or real(cv, t))
    return used


def test_missing_input_shows_error(app):
    click(app, "CV'mi hazırla")
    assert "yükle" in app.error[0].value


def test_result_page_explains_scores(app):
    tailor(app)
    page = " ".join(h.proto.body for h in app.get("html"))
    assert "ATS uygunluğu" in page and "1 satır" in page
    assert "Sende var (1)" in page and "CV'nde görünmüyor (1)" in page


def test_download_needs_approval(app):
    to_download(tailor(app))
    assert not app.get("download_button")
    app.checkbox(key="approved").check().run()
    assert len(app.get("download_button")) == 4 and not app.exception


def test_flagged_line_is_dropped_by_default(app, monkeypatch):
    used = spy_docx(monkeypatch)
    click(tailor(app), "Metni kontrol et")
    assert any(FAKE_LINE == t.value for t in app.text)
    click(app, "Şablon seç ve indir").checkbox(key="approved").check().run()
    assert FAKE_LINE not in used[-1][0]


def test_decision_survives_navigation_and_resets_approval(app, monkeypatch):
    used = spy_docx(monkeypatch)
    to_download(tailor(app)).checkbox(key="approved").check().run()
    click(app, "Metne dön").radio[0].set_value("Düzenle").run()
    app.text_area[0].set_value("Düzeltilmiş satır").run()
    click(app, "Şablon seç ve indir")
    assert not app.checkbox(key="approved").value and not app.get("download_button")
    assert click(app, "Metne dön").radio[0].value == "Düzenle"
    assert app.text_area[0].value == "Düzeltilmiş satır"
    click(app, "Şablon seç ve indir").checkbox(key="approved").check().run()
    assert "Düzeltilmiş satır" in used[-1][0] and FAKE_LINE not in used[-1][0]


def test_add_to_tracker(app):
    to_download(tailor(app)).checkbox(key="approved").check().run()
    click(app, "Başvurularıma ekle")
    assert list(tracker.load()["Şirket"]) == ["Deneme A.Ş."]
    click(app, "Yeni bir ilan için hazırla")
    assert any("Başvurularım (1)" in s.value for s in app.subheader)


def test_demo_works_without_api_key(app, monkeypatch):
    assert not any("örnek" in s.value for s in app.subheader)  # kayıt yoksa bölüm gizli
    result = pipeline.run(cv_text(CV), JOB, llm=FakeLLM())
    demo.save(demo.Recording("01_ornek", "gemini-test", "2026-12-21", JOB, result))
    monkeypatch.setattr(config, "API_KEY", "")
    monkeypatch.setattr(pipeline, "LLM", None)  # çağrılırsa test patlar
    app.run()
    click(app, "Örneği aç")
    assert any("gemini-test" in i.value for i in app.info)
    to_download(app).checkbox(key="approved").check().run()
    assert len(app.get("download_button")) == 4


def test_template_and_color_change_output(app, monkeypatch):
    used = spy_docx(monkeypatch)
    to_download(tailor(app)).checkbox(key="approved").check().run()
    click(app, "Klasik")
    app.segmented_control(key="color").set_value("Bordo").run()
    assert not app.exception and app.checkbox(key="approved").value  # şablon değişince onay düşmez
    assert (used[-1][1].pdf_font, used[-1][1].color) == ("Serif", "7A2E3A")
