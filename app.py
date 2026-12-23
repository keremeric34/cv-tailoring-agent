"""CV Uyarlama Agent'ı: Streamlit arayüzü. Çalıştır: streamlit run app.py"""
import re
from dataclasses import replace

import streamlit as st

from cv_agent import ats, config, demo, documents, pipeline, tracker, ui
from cv_agent.llm import LLMError
from cv_agent.schemas import TailoredCV, cv_text, draft_lines, map_lines

st.set_page_config(page_title="CV Uyarlama Agent'ı", page_icon="📄", layout="wide")

STEPS = ["Yükle", "Sonuç", "Kontrol et", "İndir"]
LANGUAGE_OPTIONS = {"İlanın dili": None, "Türkçe": "tr", "İngilizce": "en"}
DROP, EDIT, KEEP = "Çıkar", "Düzenle", "Olduğu gibi tut"
OWN_COLOR = "Kendi rengi"
# İlerleme çubuğu: ajan adımı -> yaklaşık tamamlanma
PROGRESS = {"İlan analiz ediliyor": 0.05, "CV ve ön yazı yazılıyor": 0.2, "Doğruluk kontrol ediliyor": 0.45,
            "Bulunan sorunlar düzeltiliyor": 0.6, "Düzeltme kontrol ediliyor": 0.75, "Uyum puanı hesaplanıyor": 0.9}

state = st.session_state
state.setdefault("step", 0)


# --- Gezinme ---
def go(step: int) -> None:
    state.step = step
    state.scroll = True


def navigation(back: str | None = None, forward: str | None = None) -> None:
    left, _, right = st.columns([1, 1, 1])
    if back:
        left.button(back, icon=":material/arrow_back:", on_click=go, args=(state.step - 1,), width="stretch")
    if forward:
        right.button(forward, type="primary", icon=":material/arrow_forward:", icon_position="right",
                     on_click=go, args=(state.step + 1,), width="stretch")


def show_result(result: pipeline.Result, recording: demo.Recording | None = None) -> None:
    state.result, state.recording = result, recording
    state.tracked = False
    # Sorunlu satırlar için kararlar: satır no -> (karar, metin). Adımlar arasında kaybolmasın diye burada tutulur
    state.decisions = {i.line_id: (KEEP if i.is_style else DROP, i.text) for i in result.issues}
    go(1)


# --- 1. Yükle ---
def upload_step() -> None:
    st.title("CV'ni ilana göre hazırla")
    st.write("CV'ni yükle, ilanı yapıştır. Sana özel bir CV ve ön yazı hazırlayalım. "
             "Sende olmayan bir bilgi eklenmez, son karar hep senin.")
    if not config.API_KEY:
        demo_card()
        st.info("Kendi CV'ni denemek için .env dosyasına ücretsiz bir Gemini API anahtarı yaz. "
                "Adımlar README dosyasında.", icon=":material/key:")
    left, right = st.columns(2, gap="medium")
    with left.container(border=True, height="stretch"):
        st.subheader("CV'n")
        upload = st.file_uploader("PDF veya Word dosyası", type=["pdf", "docx"])
        language = st.selectbox("Hazırlanacak CV'nin dili", LANGUAGE_OPTIONS)
    with right.container(border=True, height="stretch"):
        st.subheader("İş ilanı")
        job = st.text_area("İlan metni", height=205, placeholder="İlanın tamamını kopyalayıp buraya yapıştır")
    st.caption(":material/lock: Metinler Google'ın Gemini servisine gönderilir ve ücretsiz sürümde ürün geliştirmede "
               "kullanılabilir. Adını, telefonunu ve adresini uydurma bilgilerle değiştirerek yükle.")
    if st.button("CV'mi hazırla", type="primary", icon=":material/auto_awesome:", width="stretch"):
        run_agents(upload, job.strip(), LANGUAGE_OPTIONS[language])
    if config.API_KEY:
        demo_card()
    tracker_section()


def run_agents(upload, job: str, language: str | None) -> None:
    if upload is None:
        st.error("Önce CV dosyanı yükle.")
        return
    if len(job) < 100:
        st.error("İlan metni çok kısa. İlanın tamamını yapıştır.")
        return
    bar = st.progress(0.0, "Başlıyor...")
    st.caption("Genelde yarım dakika ile iki dakika arasında sürer. Sayfayı kapatma.")
    done = [0.0]

    def progress(name: str) -> None:
        done[0] = PROGRESS.get(name, done[0])  # bekleme mesajlarında çubuk yerinde kalır
        bar.progress(done[0], f"{name}...")

    try:
        cv = documents.read_cv(upload.name, upload.getvalue())
        layout = ats.layout_issues(upload.name, upload.getvalue())
        result = pipeline.run(cv, job, language, layout, progress)
    except (documents.DocumentError, LLMError) as e:
        bar.empty()
        st.error(str(e))
        return
    show_result(result)
    st.rerun()


def demo_card() -> None:
    recordings = demo.load_all()
    if not recordings:
        return
    with st.container(border=True):
        st.subheader("Önce bir örnek gör")
        st.write("Uydurma bir CV'nin gerçek bir çalıştırmadan kaydedilmiş sonuçları. Hemen açılır, API anahtarı gerekmez.")
        left, right = st.columns([3, 1], vertical_alignment="bottom")
        choice = left.selectbox("Örnek ilan", recordings, format_func=lambda r: r.label)
        if right.button("Örneği aç", width="stretch"):
            show_result(choice.result, choice)
            st.rerun()


def tracker_section() -> None:
    df = tracker.load()
    if df.empty:
        return
    st.subheader(f"Başvurularım ({len(df)})")
    edited = st.data_editor(
        df, hide_index=True, num_rows="dynamic", width="stretch", key=f"tracker_{len(df)}",
        column_config={"Durum": st.column_config.SelectboxColumn(options=tracker.STATUSES)},
    )
    if st.button("Listeyi kaydet", disabled=edited.equals(df)):
        tracker.save(edited)
        st.rerun()


# --- 2. Sonuç ---
def ats_message(score: int) -> str:
    if score >= 90:
        return "Başvuru tarama sistemleri CV'ni rahatça okuyabilir."
    return "Okunması büyük ölçüde kolay, birkaç eksik var." if score >= 70 else "Tarama sistemleri okurken zorlanabilir."


def fit_message(score: int) -> str:
    if score >= 70:
        return "İlanın istediklerinin çoğu sende var."
    return "İlanın istediklerinin bir kısmı sende var." if score >= 40 else "İlanın istediklerinin azı CV'nde görünüyor."


def result_step(r: pipeline.Result) -> None:
    a = r.analysis
    st.title("CV'n hazır")
    st.write(f"**{' · '.join(t for t in (a.title, a.company) if t)}** için hazırlandı.")
    if recording := state.get("recording"):
        st.info(f"Bu kayıtlı bir örnek: {'.'.join(reversed(recording.date.split('-')))} tarihinde {recording.model} ile üretildi. "
                "Şu an API çağrısı yapılmadı.", icon=":material/history:")

    left = sum(not i.is_style for i in r.issues)
    fixed = sum(not i.is_style for i in r.first_issues) - left
    cards = [
        ui.score_card("ATS uygunluğu", r.ats_before.total, r.ats_after.total, ats_message(r.ats_after.total),
                      "Bilgisayarın CV'ni ne kadar kolay okuduğu."),
        ui.score_card("Nitelik uyumu", r.before.total, r.after.total, fit_message(r.after.total),
                      "Yalnızca CV'ne yeni ve gerçek bilgi eklersen belirgin yükselir."),
        ui.fact_card(left, fixed),
    ]
    for column, card in zip(st.columns(3), cards):
        column.html(card)

    st.subheader("İlan ne istiyor, sende ne var?")
    levels = {m.requirement_id.strip("[] "): m.document_b for m in r.matches.matches}
    groups = {kind: [] for kind, _, _ in ui.GROUPS}
    for i, req in enumerate(a.requirements, 1):
        groups[levels.get(f"R{i}", "missing")].append((req.text, req.importance == "must"))
    shown = {kind: items for kind, items in groups.items() if items}
    for column, (kind, items) in zip(st.columns(max(len(shown), 1), gap="medium"), shown.items()):
        column.html(ui.requirement_list(kind, items))
    if groups["missing"] or groups["partial"]:
        st.info("Eksik görünenlerden biri sende varsa orijinal CV'ne ekleyip yeniden dene. "
                "Uygulama bunları senin yerine eklemez.", icon=":material/lightbulb:")

    with st.expander("ATS kontrol listesi"):
        old, new = ({c.label: c for c in report.checks} for report in (r.ats_before, r.ats_after))
        st.dataframe([{
            "Kontrol": label,
            "Orijinal CV": ats_mark(old.get(label)),
            "Yeni CV": ats_mark(new.get(label)),
            "Orijinal için öneri": old[label].tip if label in old and old[label].value < 1 else "",
        } for label in {**old, **new}], hide_index=True, width="stretch")
        st.caption("Yaygın önerilere dayanır; şirketlerin kullandığı gerçek sistemlerin puanı değildir.")
    with st.expander("İlan özeti ve anahtar kelimeler"):
        st.write(a.summary)
        st.write("**Anahtar kelimeler:** " + ", ".join(a.keywords))
        if r.after.missing_keywords:
            st.write("**CV'nde geçmeyenler:** " + ", ".join(r.after.missing_keywords))
        if recording:
            st.write("**İlanın tam metni**")
            st.text(recording.job)
    navigation("Başa dön", "Metni kontrol et")


def ats_mark(check: ats.Check | None) -> str:
    if check is None:
        return "-"
    return "✅ Tamam" if check.value == 1 else "❌ Eksik" if check.value == 0 else f"🟡 %{check.value * 100:.0f}"


# --- 3. Kontrol et ---
def review_step(r: pipeline.Result) -> None:
    st.title("Metni kontrol et")
    if r.issues:
        st.write(f"**{len(r.issues)} satır için kararın gerekiyor.** Karar vermezsen önerilen seçenek uygulanır.")
        for issue in r.issues:
            decide(issue)
    else:
        st.success("Orijinal CV'nde olmayan bir bilgi bulunmadı. Yine de aşağıdaki metni oku.", icon=":material/check_circle:")

    flagged = {i.text for i in r.issues}
    new_tab, compare_tab, letter_tab = st.tabs(["Yeni CV", "Eskisiyle karşılaştır", "Ön yazı"])
    titles = [s.title for s in r.draft.cv.sections]
    new_cv = ui.paper(cv_text(r.draft.cv), titles, flagged)
    with new_tab:
        st.html(new_cv)
    with compare_tab:
        left, right = st.columns(2)
        left.markdown("**Orijinal CV**")
        left.html(ui.paper(r.original))
        right.markdown("**Yeni CV**")
        right.html(new_cv)
    with letter_tab:
        st.html(ui.paper("\n\n".join(r.draft.cover_letter), flagged=flagged))

    with st.expander("Neler değişti?"):
        for change in r.draft.changes:
            st.text(f"• {change}")
    if r.weak_evidence:
        lines = draft_lines(r.draft)
        with st.expander(f"Bir kez daha bakman iyi olacak {len(r.weak_evidence)} satır"):
            st.caption("Doğruluk ajanı bunları onayladı ama gösterdiği alıntı orijinal metinde aynen bulunamadı.")
            for line_id in r.weak_evidence:
                if line_id in lines:
                    st.text(f"• {lines[line_id]}")
    navigation("Sonuca dön", "Şablon seç ve indir")


def decide(issue) -> None:
    choice, text = state.decisions[issue.line_id]
    with st.container(border=True):
        st.text(issue.text)
        st.caption(f":material/warning: {issue.label}: {issue.explanation}")
        choice = st.radio("Karar", [DROP, EDIT, KEEP], index=[DROP, EDIT, KEEP].index(choice),
                          key=f"choice_{issue.line_id}", horizontal=True, label_visibility="collapsed")
        if choice == EDIT:
            text = st.text_area("Yeni metin", text, key=f"edit_{issue.line_id}")
    state.decisions[issue.line_id] = (choice, text)


# --- 4. İndir ---
@st.cache_data(max_entries=40, show_spinner=False)
def render(cv_json: str, template: documents.Template) -> tuple[bytes, list]:
    data = documents.cv_pdf(TailoredCV.model_validate_json(cv_json), template)
    return data, documents.pdf_preview(data)


def download_step(r: pipeline.Result) -> None:
    edits = {line_id: "" if choice == DROP else text
             for line_id, (choice, text) in state.decisions.items() if choice != KEEP}
    final = map_lines(r.draft, lambda line_id, text: edits.get(line_id, text))
    cv_json = final.cv.model_dump_json()

    st.title("Tasarımını seç ve indir")
    state.setdefault("template", next(iter(documents.TEMPLATES)))
    color = state.get("color_choice", OWN_COLOR)

    def styled(name: str) -> documents.Template:
        template = documents.TEMPLATES[name]
        return replace(template, color=documents.COLORS.get(color, template.color))

    for column, (name, template) in zip(st.columns(4), documents.TEMPLATES.items()):
        with column.container(border=True, height="stretch"):
            st.image(render(cv_json, styled(name))[1][0], width="stretch")
            selected = state.template == name
            st.button("Seçildi" if selected else name, key=f"template_{name}", width="stretch",
                      type="primary" if selected else "secondary", icon=":material/check:" if selected else None,
                      on_click=state.update, args=({"template": name},))
            st.caption(f"**{name}.** {template.description}")
    picked = st.segmented_control("Renk", [OWN_COLOR, *documents.COLORS], default=color, required=True, key="color")
    if picked != color:
        state.color_choice = picked
        st.rerun()

    template = styled(state.template)
    cv_pdf, pages = render(cv_json, template)
    with st.expander("Büyük önizleme"):
        for page in pages:
            st.image(page, width="stretch")

    with st.container(border=True):
        approved = st.checkbox("CV'yi ve ön yazıyı okudum, bilgilerin doğru olduğunu onaylıyorum.", key="approved")
        if approved:
            downloads(r, final, template, cv_pdf)
        else:
            st.caption("İndirme düğmeleri onayından sonra açılır.")
    if edits:
        st.caption("Puanlar, senin son düzenlemelerinden önceki hâle aittir.")
    navigation("Metne dön")
    st.button("Yeni bir ilan için hazırla", icon=":material/restart_alt:", on_click=go, args=(0,))


def downloads(r: pipeline.Result, final, template: documents.Template, cv_pdf: bytes) -> None:
    slug = re.sub(r"[^\w-]+", "_", f"{final.cv.full_name}_{r.analysis.company}").strip("_") or "cv"
    docx_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    files = [
        ("CV (PDF)", cv_pdf, f"CV_{slug}.pdf", "application/pdf"),
        ("CV (Word)", documents.cv_docx(final.cv, template), f"CV_{slug}.docx", docx_type),
        ("Ön yazı (PDF)", documents.letter_pdf(final.cover_letter, template), f"OnYazi_{slug}.pdf", "application/pdf"),
        ("Ön yazı (Word)", documents.letter_docx(final.cover_letter, template), f"OnYazi_{slug}.docx", docx_type),
    ]
    for i, (column, (label, data, name, mime)) in enumerate(zip(st.columns(4), files)):
        column.download_button(label, data, name, mime, width="stretch", icon=":material/download:",
                               type="primary" if i == 0 else "secondary")
    if state.tracked:
        st.success("Başvurularım listesine eklendi. Listeyi ilk adımda görebilirsin.")
    elif st.button("Başvurularıma ekle", icon=":material/bookmark_add:"):
        tracker.add(r.analysis.company, r.analysis.title, r.before.total, r.after.total)
        state.tracked = True
        st.rerun()


# --- Sayfa ---
st.html(ui.CSS)
if "result" not in state:
    state.step = 0
st.html(ui.stepper(STEPS, state.step))
if state.step == 0:
    upload_step()
else:
    [result_step, review_step, download_step][state.step - 1](state.result)
if state.pop("scroll", False):
    st.html(ui.SCROLL_TOP, unsafe_allow_javascript=True)
