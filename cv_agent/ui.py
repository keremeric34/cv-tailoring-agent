"""Arayüzün HTML parçaları. Dışarıdan gelen her metin burada escape edilir."""
from html import escape

from . import ats
from .checks import fold

CSS = """<style>
.stMainBlockContainer {max-width: 1080px; padding-top: 2.2rem;}
.steps {display:flex; gap:8px; margin:0 0 10px !important; padding:0 !important; list-style:none;}
.steps li {flex:1; margin:0 !important; border-top:4px solid #D3DEDD; padding-top:8px; color:#5A6B6E; font-size:.92rem;}
.steps li.done {border-color:#7DB8B3;}
.steps li.now {border-color:#0B6E69; color:#17262A; font-weight:650;}
.score {background:#EFF5F4; border-radius:14px; padding:18px 20px; min-height:242px; box-sizing:border-box; color:#17262A;}
.score .name {font-weight:650;}
.score .num {font-size:2.6rem; font-weight:700; line-height:1.15; margin-top:4px;}
.score .num small {font-size:1rem; font-weight:500; color:#5A6B6E;}
.score .say {margin-top:10px; line-height:1.4;}
.score .hint {color:#5A6B6E; font-size:.88rem; margin-top:6px; line-height:1.4;}
.meter {position:relative; height:10px; border-radius:5px; background:#C9DFDD; margin-top:12px;}
.meter i {position:absolute; left:0; top:0; bottom:0; border-radius:5px; background:#0B6E69;}
.meter b {position:absolute; top:-4px; bottom:-4px; width:3px; margin-left:-1.5px; background:#17262A; outline:2px solid #EFF5F4;}
.meterkey {display:flex; justify-content:space-between; font-size:.82rem; color:#5A6B6E; margin-top:7px;}
.reqs {margin:0 !important; padding:0 !important; list-style:none; color:#17262A;}
.reqs li {margin:0 !important; padding:8px 0; border-bottom:1px solid #E3EAEA; line-height:1.35;}
.reqs em {font-style:normal; font-size:.8rem; color:#5A6B6E; display:block;}
.reqhead {font-weight:650; font-size:1.05rem; display:flex; gap:8px; align-items:center; color:#17262A;}
.dot {width:22px; height:22px; border-radius:50%; display:inline-flex; align-items:center; justify-content:center;
      font-size:.8rem; font-weight:700; flex:none;}
.dot.met {background:#0B6E69; color:#fff;} .dot.partial {background:#F6D479; color:#3B2C00;}
.dot.missing {background:#fff; color:#5A6B6E; box-shadow:inset 0 0 0 2px #A9B8B8;}
.paper {height:560px; overflow-y:auto; background:#fff; border:1px solid #D3DEDD; border-radius:10px; padding:20px 22px;
        font-size:.9rem; line-height:1.55; color:#17262A; overflow-wrap:anywhere;}
.paper .h {font-weight:700; color:#0B6E69; margin-top:4px;}
.paper .flag {background:#FBE7B2; border-radius:4px; padding:1px 4px;}
@media (max-width:640px) {.score {min-height:0;} .steps li {font-size:.78rem;} .paper {height:420px;}}
</style>"""

SCROLL_TOP = "<script>document.querySelector('[data-testid=\"stMain\"]')?.scrollTo(0, 0)</script>"

GROUPS = [("met", "✓", "Sende var"), ("partial", "~", "Kısmen var"), ("missing", "–", "CV'nde görünmüyor")]


def stepper(names: list[str], current: int) -> str:
    items = []
    for i, name in enumerate(names):
        state = "now" if i == current else "done" if i < current else ""
        aria = ' aria-current="step"' if i == current else ""
        items.append(f'<li class="{state}"{aria}>{"✓ " if i < current else f"{i + 1}. "}{escape(name)}</li>')
    return f'<ol class="steps">{"".join(items)}</ol>'


def score_card(name: str, before: int, after: int, say: str, hint: str) -> str:
    label = f"{name}: önce {before}, şimdi {after} (100 üzerinden)"
    return (
        f'<div class="score"><div class="name">{escape(name)}</div>'
        f'<div class="num">{after}<small> / 100</small></div>'
        f'<div class="meter" role="img" title="{escape(label)}" aria-label="{escape(label)}">'
        f'<i style="width:{after}%"></i><b style="left:{before}%"></b></div>'
        f'<div class="meterkey"><span>Siyah çizgi: orijinal CV\'n ({before})</span></div>'
        f'<div class="say">{escape(say)}</div><div class="hint">{escape(hint)}</div></div>'
    )


def fact_card(left: int, fixed: int) -> str:
    value = "Temiz" if left == 0 else f"{left} satır"
    say = "Orijinal CV'nde olmayan bir bilgi bulunmadı." if left == 0 else "Bir sonraki adımda bakman gerekiyor."
    hint = f"Kontrol sırasında {fixed} satır otomatik düzeltildi. " if fixed > 0 else ""
    return (
        f'<div class="score"><div class="name">Doğruluk kontrolü</div><div class="num">{value}</div>'
        f'<div class="say">{say}</div><div class="hint">{hint}Yine de indirmeden önce metni kendin oku.</div></div>'
    )


def requirement_list(kind: str, items: list[tuple[str, bool]]) -> str:
    _, mark, title = next(g for g in GROUPS if g[0] == kind)
    rows = "".join(f"<li>{escape(text)}<em>{'Zorunlu' if must else 'Tercih sebebi'}</em></li>" for text, must in items)
    return (f'<div class="reqhead"><span class="dot {kind}">{mark}</span>{title} ({len(items)})</div>'
            f'<ul class="reqs">{rows or "<li>Yok</li>"}</ul>')


def paper(text: str, titles: list[str] = (), flagged: set[str] = frozenset()) -> str:
    """Metni kâğıt görünümünde gösterir; bölüm başlıklarını ve işaretli satırları belirginleştirir."""
    known = {fold(t) for t in titles} | {fold(w) for words in ats.HEADINGS.values() for w in words.split("|")}
    known |= {"projeler", "projects", "gönüllülük", "volunteering", "sertifikalar", "certifications"}
    rows = []
    for line in text.split("\n"):
        css = "flag" if line.removeprefix("• ") in flagged else "h" if fold(line).rstrip(" :") in known else ""
        rows.append(f'<div class="{css}">{escape(line) or "&nbsp;"}</div>')
    return f'<div class="paper" tabindex="0">{"".join(rows)}</div>'
