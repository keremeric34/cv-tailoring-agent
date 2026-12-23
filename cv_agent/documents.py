"""PDF/Word okuma ve yazma."""
import io
import re
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

import docx
import pdfplumber
import reportlab
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from docx.table import Table
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate

from .schemas import TailoredCV, summary_title

MIN_CHARS = 100


class DocumentError(Exception):
    """Kullanıcıya gösterilebilecek Türkçe hata."""


# --- Okuma ---
def read_cv(name: str, data: bytes) -> str:
    suffix = Path(name).suffix.lower()
    if suffix not in (".pdf", ".docx"):
        raise DocumentError("Yalnızca PDF ve Word (.docx) dosyaları desteklenir.")
    try:
        text = _read_pdf(data) if suffix == ".pdf" else _read_docx(data)
    except Exception as e:  # bozuk ya da şifreli dosyalarda kütüphaneler çok farklı hatalar verir
        raise DocumentError("Dosya okunamadı. Bozuk ya da şifreli olabilir.") from e
    if len(text) < MIN_CHARS:
        raise DocumentError("Dosyadan yeterli metin çıkmadı. Taranmış (görüntü) PDF'ler desteklenmez.")
    return text


def _read_pdf(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        text = "\n".join(p.extract_text() or "" for p in pdf.pages).strip()
    # Tanınmayan simgeler "(cid:127)" diye gelir: satır başındakiler madde işaretidir, kalanı atılır
    text = re.sub(r"(?m)^\(cid:\d+\)", "•", text)
    return re.sub(r"\(cid:\d+\)", "", text)


def _read_docx(data: bytes) -> str:
    document = docx.Document(io.BytesIO(data))
    lines: list[str] = []

    def collect(container) -> None:
        for block in container.iter_inner_content():
            if isinstance(block, Table):
                for row in block.rows:
                    seen = set()
                    for cell in row.cells:  # birleştirilmiş hücreler tekrar eder
                        if cell._tc not in seen:
                            seen.add(cell._tc)
                            collect(cell)
            elif block.text.strip():
                # Word'ün kendi madde işareti metinde yer almaz; biçiminden anlaşılır
                props = block._p.pPr
                is_list = block.style.name.startswith("List") or (props is not None and props.numPr is not None)
                lines.append(("• " if is_list else "") + block.text.strip())

    for section in document.sections:  # iletişim bilgisi çoğu zaman üstbilgidedir
        if not section.header.is_linked_to_previous:
            collect(section.header)
    collect(document)
    return "\n".join(lines)


# --- Şablonlar ---
# Hepsi tek sütunlu ve düz metindir; görünüm değişse de ATS okuması değişmez.
@dataclass(frozen=True)
class Template:
    description: str
    color: str                 # varsayılan ana renk
    word_font: str = "Calibri"
    pdf_font: str = "Vera"
    size: float = 9            # PDF gövde punto; Word'de 1,5 fazlası
    centered: bool = False     # ad ve iletişim ortalı
    upper: bool = False        # bölüm başlıkları büyük harf
    title: str = "rule"        # rule: altı çizgili, band: renkli şerit, plain: sade
    name_band: bool = False    # ad renkli şerit üzerinde
    inline_dates: bool = False # tarih, başlıkla aynı satırda


TEMPLATES = {
    "Modern": Template("Sola yaslı, ince çizgili başlıklar. Çoğu başvuru için uygun.", "1F4E79"),
    "Klasik": Template("Ortalı ad, serifli yazı, büyük harf başlıklar. Kurumsal ve akademik başvurular için.",
                       "222222", word_font="Cambria", pdf_font="Serif", centered=True, upper=True),
    "Kompakt": Template("Küçük punto, tarihler başlıkla aynı satırda. Uzun CV'leri kısaltır.",
                        "1E6B52", size=8, title="plain", inline_dates=True),
    "Vurgulu": Template("Renkli ad alanı ve başlık şeritleri. Daha dikkat çekici.", "7A2E3A", title="band", name_band=True),
}
COLORS = {"Lacivert": "1F4E79", "Siyah": "222222", "Yeşil": "1E6B52", "Bordo": "7A2E3A", "Mor": "5B3E8C"}
MODERN = TEMPLATES["Modern"]
GRAY = "555555"


def _upper(text: str, cv: TailoredCV) -> str:
    if summary_title(cv) == "Özet":  # Türkçe: i -> İ
        text = text.replace("i", "İ").replace("ı", "I")
    return text.upper()


# --- Word yazma ---
def _new_docx(t: Template):
    d = docx.Document()
    for s in d.sections:
        s.page_width, s.page_height = docx.shared.Cm(21), docx.shared.Cm(29.7)
        s.left_margin = s.right_margin = docx.shared.Cm(2)
        s.top_margin = s.bottom_margin = docx.shared.Cm(1.8)
    d.styles["Normal"].font.name = t.word_font
    d.styles["Normal"].font.size = Pt(t.size + 1.5)
    d.styles["Normal"].paragraph_format.space_after = Pt(2)
    d.styles["Normal"].paragraph_format.line_spacing = 1.0
    return d


def _docx_bytes(d) -> bytes:
    buffer = io.BytesIO()
    d.save(buffer)
    return buffer.getvalue()


def _shade(paragraph, color: str) -> None:
    shd = OxmlElement("w:shd")
    for key, value in (("val", "clear"), ("color", "auto"), ("fill", color)):
        shd.set(qn(f"w:{key}"), value)
    paragraph._p.get_or_add_pPr().insert_element_before(
        shd, "w:tabs", "w:spacing", "w:ind", "w:jc", "w:rPr")


def _underline(paragraph, color: str) -> None:
    borders, bottom = OxmlElement("w:pBdr"), OxmlElement("w:bottom")
    for key, value in (("val", "single"), ("sz", "6"), ("space", "1"), ("color", color)):
        bottom.set(qn(f"w:{key}"), value)
    borders.append(bottom)
    paragraph._p.get_or_add_pPr().insert_element_before(
        borders, "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc", "w:rPr")


def cv_docx(cv: TailoredCV, t: Template = MODERN) -> bytes:
    d = _new_docx(t)
    body = t.size + 1.5

    def run(p, text, size=None, bold=False, color=None):
        r = p.add_run(text)
        r.bold = bold
        r.font.name = t.word_font
        if size:
            r.font.size = Pt(size)
        if color:
            r.font.color.rgb = RGBColor.from_string(color)

    def line(text, size=None, bold=False, color=None, before=0, center=False):
        if text:
            p = d.add_paragraph()
            p.paragraph_format.space_before = Pt(before)
            if center:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run(p, text, size, bold, color)
            return p

    name = line(cv.full_name, 20, True, "FFFFFF" if t.name_band else t.color, center=t.centered)
    if name and t.name_band:
        _shade(name, t.color)
    line(cv.headline, body + 1.5, center=t.centered)
    line(" | ".join(cv.contact), body - 1, color=GRAY, center=t.centered)

    def title(text):
        h = d.add_heading(_upper(text, cv) if t.upper else text, level=1)
        h.paragraph_format.space_before, h.paragraph_format.space_after = Pt(10), Pt(3)
        for r in h.runs:
            r.font.name, r.font.size = t.word_font, Pt(body + 2)
            # Cambria/Calibri dışındaki tema fontu başlığa karışmasın
            r._r.get_or_add_rPr().rFonts.attrib.pop(qn("w:asciiTheme"), None)
            r.font.color.rgb = RGBColor.from_string("FFFFFF" if t.title == "band" else t.color)
        if t.title == "band":
            _shade(h, t.color)
        elif t.title == "rule":
            _underline(h, t.color)

    if cv.summary:
        title(summary_title(cv))
        line(cv.summary)
    for s in cv.sections:
        title(s.title)
        for e in s.entries:
            if t.inline_dates and e.heading and e.subheading:
                run(line(e.heading, bold=True, before=2), f" | {e.subheading}", body - 1, color=GRAY)
            else:
                line(e.heading, bold=True, before=3)
                line(e.subheading, body - 1, color=GRAY)
            for b in e.bullets:
                d.add_paragraph(b, style="List Bullet")
    return _docx_bytes(d)


def letter_docx(paragraphs: list[str], t: Template = MODERN) -> bytes:
    d = _new_docx(t)
    for p in paragraphs:
        d.add_paragraph(p).paragraph_format.space_after = Pt(10)
    return _docx_bytes(d)


# --- PDF yazma ---
# İki font ailesi de Türkçe karakterleri içerir ve projeyle gelir; bilgisayara font kurmak gerekmez.
_vera, _serif = Path(reportlab.__file__).parent / "fonts", Path(__file__).parent / "fonts"
for _name, _file in {"Vera": _vera / "Vera.ttf", "VeraBd": _vera / "VeraBd.ttf",
                     "Serif": _serif / "DejaVuSerif.ttf", "SerifBd": _serif / "DejaVuSerif-Bold.ttf"}.items():
    pdfmetrics.registerFont(TTFont(_name, _file))


def _style(font, size, color="222222", before=0, after=3, **kw) -> ParagraphStyle:
    return ParagraphStyle("s", fontName=font, fontSize=size, leading=size * 1.4,
                          textColor=HexColor(f"#{color}"), spaceBefore=before, spaceAfter=after, **kw)


def _pdf(flow: list, title: str) -> bytes:
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                      topMargin=1.8 * cm, bottomMargin=1.8 * cm, title=title).build(flow)
    return buffer.getvalue()


def cv_pdf(cv: TailoredCV, t: Template = MODERN) -> bytes:
    flow = []
    font, bold, size, color = t.pdf_font, t.pdf_font + "Bd", t.size, HexColor(f"#{t.color}")
    align = {"alignment": 1} if t.centered else {}

    def line(text, style, **kw):
        if text:
            flow.append(Paragraph(escape(text), style, **kw))

    small = _style(font, size - 1, GRAY)
    if t.name_band:
        line(cv.full_name, _style(bold, 18, "FFFFFF", after=12, backColor=color, borderPadding=(5, 8, 8, 8)))
    else:
        line(cv.full_name, _style(bold, 18, t.color, after=4, **align))
    line(cv.headline, _style(font, size + 1.5, **align))
    line(" | ".join(cv.contact), _style(font, size - 1, GRAY, **align))

    def title(text):
        text = _upper(text, cv) if t.upper else text
        if t.title == "band":
            line(text, _style(bold, size + 1, "FFFFFF", before=12, after=7, keepWithNext=1,
                              backColor=color, borderPadding=(2, 8, 4, 8)))
            return
        line(text, _style(bold, size + 2.5, t.color, before=10 if t.title == "rule" else 7, after=2, keepWithNext=1))
        if t.title == "rule":
            flow.append(HRFlowable(width="100%", color=color, thickness=0.6, spaceAfter=4))

    if cv.summary:
        title(summary_title(cv))
        line(cv.summary, _style(font, size))
    bullet = _style(font, size, leftIndent=12, bulletIndent=2, bulletFontName=font, bulletFontSize=size,
                    after=1.5 if t.inline_dates else 3)
    for s in cv.sections:
        title(s.title)
        for e in s.entries:
            heading = _style(bold, size, before=3, keepWithNext=1)
            if t.inline_dates and e.heading and e.subheading:
                flow.append(Paragraph(f'{escape(e.heading)} <font name="{font}" size="{size - 1}" color="#{GRAY}">'
                                      f"| {escape(e.subheading)}</font>", heading))
            else:
                line(e.heading, heading)
                line(e.subheading, small)
            for b in e.bullets:
                line(b, bullet, bulletText="•")
    return _pdf(flow, cv.full_name)


def letter_pdf(paragraphs: list[str], t: Template = MODERN) -> bytes:
    style = _style(t.pdf_font, 10, after=10)
    return _pdf([Paragraph(escape(p), style) for p in paragraphs], "Ön Yazı")


def pdf_preview(data: bytes) -> list:
    """PDF sayfalarını ekranda göstermek için resme çevirir."""
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return [p.to_image(resolution=170, antialias=True).original for p in pdf.pages]
