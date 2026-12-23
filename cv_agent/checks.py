"""LLM'e güvenmeyen, kodla yapılan doğrulamalar."""
import re
import unicodedata
from dataclasses import dataclass

from .schemas import Draft, FactCheck, draft_lines

VERDICTS = {
    "exaggerated": "Abartılmış",
    "unsupported": "Orijinalde yok",
    "number": "Sayı orijinalde yok",
    "unchecked": "Denetlenmedi",
    "language": "Çevrilmemiş",
    "meta": "Uygunsuz ifade",
}
STYLE_KINDS = {"language", "meta"}  # uydurma değil, yazım kusuru


@dataclass
class Issue:
    line_id: str
    text: str
    kind: str
    explanation: str

    @property
    def label(self) -> str:
        return VERDICTS[self.kind]

    @property
    def is_style(self) -> bool:
        return self.kind in STYLE_KINDS


def fold(text: str) -> str:
    """Karşılaştırma için sadeleştirir. Türkçe I/ı/İ/i farkı ve boşluklar yok sayılır."""
    text = unicodedata.normalize("NFC", text)
    for ch in "İIı":
        text = text.replace(ch, "i")
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text.lower()).strip()


def _split_phones(text: str) -> tuple[str, set[str]]:
    """Telefonları ayırır; yoksa +90'daki 90, uydurma bir "%90" ifadesini doğru gösterirdi."""
    phones = {m for m in re.findall(r"\+?\(?\d[\d ()-]{8,}\d", text) if len(re.sub(r"\D", "", m)) >= 10}
    for phone in phones:
        text = text.replace(phone, " ")
    return text, {re.sub(r"\D", "", phone)[-10:] for phone in phones}


def _numbers(text: str) -> tuple[set[str], set[str]]:
    tokens = re.findall(r"\d+(?:[.,]\d+)*", text)
    parts = {p.lstrip("0") or "0" for t in tokens for p in re.split(r"[.,]", t)}
    joined = {re.sub(r"[.,]", "", t) for t in tokens}
    return parts, joined


def new_numbers(line: str, source: str) -> list[str]:
    """Satırda olup kaynakta olmayan sayılar."""
    source, source_phones = _split_phones(source)
    line, line_phones = _split_phones(line)
    parts, joined = _numbers(source)
    missing = sorted(line_phones - source_phones)
    for token in re.findall(r"\d+(?:[.,]\d+)*", line):
        own = {p.lstrip("0") or "0" for p in re.split(r"[.,]", token)}
        if not own <= parts and re.sub(r"[.,]", "", token) not in joined:
            missing.append(token)
    return missing


def find_issues(draft: Draft, check: FactCheck, cv: str, job: str) -> list[Issue]:
    """Ajan 3'ün sonucunu sayı kontrolü ve kapsam kontrolüyle birleştirir. Satır başına en çok bir sorun."""
    results = {c.line_id.strip("[] "): c for c in check.lines}
    issues = []
    for line_id, text in draft_lines(draft).items():
        result = results.get(line_id)
        source = cv if line_id.startswith("C") else f"{cv}\n{job}"
        numbers = new_numbers(text, source)
        if result and result.verdict in ("unsupported", "exaggerated"):
            issues.append(Issue(line_id, text, result.verdict, result.explanation))
        elif numbers:
            issues.append(Issue(line_id, text, "number", "Kaynakta bulunmayan sayı: " + ", ".join(numbers)))
        elif result is None:
            issues.append(Issue(line_id, text, "unchecked", "Doğruluk ajanı bu satır için sonuç vermedi."))
    return issues


def text_language(text: str) -> str:
    words = re.findall(r"\w+", fold(text))
    turkish = sum(w in {"ve", "ile", "bir", "için", "olarak", "da", "de", "bu"} for w in words)
    english = sum(w in {"and", "the", "with", "of", "to", "in", "for", "a"} for w in words)
    return "en" if english > turkish else "tr"


def style_issues(draft: Draft, cv: str, language: str) -> list[Issue]:
    """Çevrilmeden kalan CV satırlarını ve ön yazıda geçen "orijinal CV" gibi ifadeleri bulur."""
    source = fold(cv)
    translated = text_language(cv) != language
    issues = []
    for line_id, text in draft_lines(draft).items():
        if translated and line_id.startswith("C") and len(text.split()) >= 4 and text not in draft.cv.contact \
                and text_language(text) != language and fold(text) in source:
            issues.append(Issue(line_id, text, "language", "Satır hedef dile çevrilmemiş."))
        elif re.search(r"orijinal (cv|özgeçmiş)|original (cv|resume)|ilan analizi", fold(text)):
            issues.append(Issue(line_id, text, "meta", "İşverenin görmemesi gereken bir ifade içeriyor."))
    return issues


def unverified_evidence(check: FactCheck, cv: str, job: str) -> list[str]:
    """Ajan 3'ün kanıt diye gösterdiği ama kaynakta birebir bulunmayan alıntıların satırları.

    CV satırlarının kaynağı orijinal CV, ön yazınınki orijinal CV ve ilandır.
    """
    sources = {"C": fold(cv), "M": fold(f"{cv}\n{job}")}
    return [
        c.line_id.strip("[] ") for c in check.lines
        if c.verdict == "supported"
        and (not c.evidence or any(fold(q).strip(".… ") not in sources["M" if "M" in c.line_id else "C"] for q in c.evidence))
    ]
