"""ATS (başvuru tarama sistemi) uygunluğu: CV'nin makine tarafından ne kadar kolay okunduğu.

Kontrol listesi tamamen kodla değerlendirilir. Gerçek ATS ürünlerinin ortak bir puanı yoktur;
bu puan yaygın önerilere dayanan bir göstergedir ve adayın niteliklerini ölçmez.
"""
import io
import re
from dataclasses import dataclass
from pathlib import Path

import docx
import pdfplumber

from .checks import fold
from .schemas import JobAnalysis
from .scoring import has_keyword

HEADINGS = {
    "Deneyim": "deneyim|deneyimler|iş deneyimi|iş deneyimleri|iş tecrübesi|tecrübe|mesleki deneyim|profesyonel deneyim|"
               "çalışma geçmişi|staj deneyimi|stajlar|deneyim ve stajlar|experience|work experience|"
               "professional experience|employment history|internships|internship experience",
    "Eğitim": "eğitim|eğitim bilgileri|öğrenim|öğrenim bilgileri|education|academic background",
    "Beceriler": "beceriler|yetenekler|yetkinlikler|teknik beceriler|beceri ve yetkinlikler|teknik yetkinlikler|"
                 "skills|technical skills|key skills|core skills",
    "Özet": "özet|profil|hakkımda|kariyer özeti|profesyonel özet|summary|profile|about me|professional summary",
}


@dataclass
class Check:
    label: str
    value: float  # 0-1
    weight: int
    tip: str


@dataclass
class AtsReport:
    total: int
    checks: list[Check]


def layout_issues(name: str, data: bytes) -> list[str]:
    """ATS'lerin okurken karıştırdığı biçim öğeleri."""
    if Path(name).suffix.lower() == ".docx":
        return _docx_issues(data)
    return _pdf_issues(data)


def _docx_issues(data: bytes) -> list[str]:
    d = docx.Document(io.BytesIO(data))
    body = d.element.body
    issues = []
    if d.tables:
        issues.append("tablo")
    if any(int(c.get(docx.oxml.ns.qn("w:num")) or 1) > 1 for c in body.iter(docx.oxml.ns.qn("w:cols"))):
        issues.append("çok sütun")
    if next(body.iter(docx.oxml.ns.qn("w:txbxContent")), None) is not None:
        issues.append("metin kutusu")
    if d.inline_shapes or next(body.iter(docx.oxml.ns.qn("wp:anchor")), None) is not None:
        issues.append("görsel")
    if any(p.text.strip() for s in d.sections for p in s.header.paragraphs):
        issues.append("üstbilgide metin")
    return issues


def _pdf_issues(data: bytes) -> list[str]:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        issues = ["görsel"] if any(p.images for p in pdf.pages) else []
        if any(_has_columns(p) for p in pdf.pages):
            issues.append("çok sütun")
    return issues


def _has_columns(page) -> bool:
    """Sayfa ortasında, satırların çoğunun kesmediği ve iki yanında da metin olan dikey boşluk arar."""
    rows: dict[int, list] = {}
    for w in page.extract_words():
        rows.setdefault(round(w["top"] / 6), []).append(w)
    if len(rows) < 8:
        return False
    for x in range(int(page.width * 0.25), int(page.width * 0.7), 6):
        crossing = right = left = 0
        for words in rows.values():
            # Boşluk en az 12 punto genişliğinde olmalı; normal kelime arası 3-4 puntodur
            crossing += any(w["x0"] < x + 6 and w["x1"] > x - 6 for w in words)
            right += any(w["x0"] >= x + 6 for w in words)
            left += any(w["x1"] <= x - 6 for w in words)
        if crossing <= 0.15 * len(rows) and right >= 0.3 * len(rows) and left >= 0.3 * len(rows):
            return True
    return False


def evaluate(text: str, issues: list[str], analysis: JobAnalysis) -> AtsReport:
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    titles = {fold(line).rstrip(" :") for line in lines}
    checks = [
        Check("E-posta okunuyor", bool(re.search(r"[\w.+-]+@[\w-]+\.\w+", text)), 10, "E-posta adresini düz metin yaz."),
        Check("Telefon okunuyor", bool(re.search(r"\+?\(?\d[\d ()-]{8,}\d", text)), 10, "Telefonu düz metin yaz."),
    ]
    for name, words in HEADINGS.items():
        found = bool({fold(w) for w in words.split("|")} & titles)
        checks.append(Check(f"Standart başlık: {name}", found, 5 if name == "Özet" else 10,
                            f"Ayrı satırda \"{name}\" gibi bilinen bir başlık kullan."))
    words = len(text.split())
    checks += [
        Check("Tek sütun, tablo ve görsel yok", not issues, 20,
              "Bulunan: " + ", ".join(issues) + ". Bunlar okuma sırasını bozabilir."),
        Check("Tarihler okunuyor", bool(re.search(r"\b(19|20)\d\d\b", text)), 5, "Yılları dört haneli yaz (2024 - 2025)."),
        Check("Madde işaretleri", sum(line[0] in "•-*·▪●–" for line in lines) >= 3, 5, "Görevleri maddeler hâlinde yaz."),
        Check("Bozuk karakter yok", "(cid:" not in text and "\ufffd" not in text, 5, "Yaygın bir yazı tipi kullan."),
        Check("Uygun uzunluk", 100 <= words <= 1000, 5, f"{words} kelime. 100-1000 arası önerilir."),
    ]
    # Yalnızca adayın gerçekten sahip olduğu terimler sayılır; eksik beceri burada puan düşürmez
    owned = [k for k in analysis.keywords if has_keyword(k, text)]
    if owned:
        top = "\n".join(lines[:max(1, round(len(lines) * 0.4))])
        low = [k for k in owned if not has_keyword(k, top)]
        checks.append(Check("İlan terimleri CV'nin üst kısmında", 1 - len(low) / len(owned), 15,
                            "Daha yukarıda geçmesi iyi olur: " + ", ".join(low)))
    total = sum(c.value * c.weight for c in checks) / sum(c.weight for c in checks)
    return AtsReport(round(total * 100), checks)
