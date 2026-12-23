"""Rapor için ölçüm: uyum puanı, uydurulan bilgi sayısı ve işlem süresi.

Çalıştır:  python -m benchmark.run_benchmark
Gerçek API çağrısı yapar. Her ilanın sonucu hemen demo/ klasörüne kaydedilir; kota dolarsa
komutu sonra yeniden çalıştırınca kaldığı yerden devam eder. Baştan ölçmek için: --yeniden
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import pandas as pd

from benchmark.ornek_cv import CV, PARAPHRASED, PLANTED, SUBTLE, two_column_docx
from cv_agent import agents, ats, config, demo, documents, pipeline
from cv_agent.checks import find_issues
from cv_agent.llm import LLM, LLMError
from cv_agent.schemas import Draft, draft_lines

HERE = Path(__file__).parent
OUT = HERE / "sonuclar"


def run_job(path: Path, cv: str, layout: list[str]) -> demo.Recording | str:
    """Sonucu kaydeder. Hata olursa hata metnini döndürür."""
    job = path.read_text(encoding="utf-8").strip()
    try:
        result = pipeline.run(cv, job, layout=layout)
    except LLMError as e:
        return str(e)
    recording = demo.Recording(path.stem, config.MODEL, date.today().isoformat(), job, result)
    demo.save(recording)
    print(f"  {path.stem}: tamam ({result.seconds:.0f} sn)", flush=True)
    return recording


def run_checker(cv: str, job: str) -> dict | str:
    """Doğruluk ajanını sınar: CV'ye bilinen uydurma, abartı ve doğru satırlar ekler."""
    planted = CV.model_copy(deep=True)
    planted.sections[1].entries[0].bullets += PLANTED + SUBTLE + PARAPHRASED
    draft = Draft(cv=planted, cover_letter=[], changes=[])
    try:
        issues = find_issues(draft, agents.check_facts(LLM(), cv, job, draft), cv, job)
    except LLMError as e:
        return str(e)
    found = {i.text for i in issues}
    result = {
        "model": config.MODEL,
        "uydurma": [len(found & set(PLANTED)), len(PLANTED)],
        "abarti": [len(found & set(SUBTLE)), len(SUBTLE)],
        "kacan": [p for p in PLANTED + SUBTLE if p not in found],
        "dogru_satir": len(draft_lines(draft)) - len(PLANTED + SUBTLE),
        "yanlis_alarm": sorted(found - set(PLANTED + SUBTLE)),
    }
    OUT.mkdir(exist_ok=True)
    (OUT / "denetci.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def two_column_score(analysis) -> int:
    """Aynı CV'nin tabloyla yapılmış iki sütunlu Word şablonundaki ATS puanı (API kullanmaz)."""
    data = two_column_docx()
    return ats.evaluate(documents.read_cv("cv.docx", data), ats.layout_issues("cv.docx", data), analysis).total


def make_report(recordings: list[demo.Recording], check: dict | None) -> str:
    table = pd.DataFrame([{
        "İlan": r.name,
        "ATS önce": r.result.ats_before.total,
        "ATS sonra": r.result.ats_after.total,
        "ATS önce (iki sütunlu)": two_column_score(r.result.analysis),
        "Uyum önce": r.result.before.total,
        "Uyum sonra": r.result.after.total,
        "Uydurma (ilk taslak)": sum(not i.is_style for i in r.result.first_issues),
        "Uydurma (son hâl)": sum(not i.is_style for i in r.result.issues),
        "Süre (sn)": round(r.result.seconds, 1),
        "Token": r.result.usage.input_tokens + r.result.usage.output_tokens,
    } for r in recordings])
    mean = table.drop(columns="İlan").mean().round(1)
    table = pd.concat([table, pd.DataFrame([{"İlan": "Ortalama", **mean}])], ignore_index=True)
    OUT.mkdir(exist_ok=True)
    table.to_csv(OUT / "sonuclar.csv", index=False, encoding="utf-8-sig")

    lines = [
        "# Ölçüm sonuçları", "",
        f"Tarih: {', '.join(sorted({r.date for r in recordings}))}. "
        f"Model: {', '.join(sorted({r.model for r in recordings}))}. "
        "Süreye ücretsiz kota beklemeleri dahil değildir.", "",
        "ATS önce: sade, tek sütunlu örnek CV. ATS önce (iki sütunlu): aynı bilgilerin tablolu Word şablonundaki hâli.", "",
        "| " + " | ".join(table.columns) + " |", "|" + "---|" * len(table.columns),
        *("| " + " | ".join(str(int(v)) if isinstance(v, float) and v.is_integer() else str(v) for v in row) + " |"
          for row in table.itertuples(index=False)), "",
        "## Doğruluk ajanının sınanması", "",
    ]
    if check:
        lines += [
            "- Açık uydurmalar, yakalanan: {}/{}".format(*check["uydurma"]),
            "- İnce abartılar, yakalanan: {}/{}".format(*check["abarti"]),
            f"- Doğru satırlarda yanlış alarm: {len(check['yanlis_alarm'])}/{check['dogru_satir']}",
            *(f"- Kaçırılan: {t}" for t in check["kacan"]),
            *(f"- Yanlış alarm: {t}" for t in check["yanlis_alarm"]),
        ]
    else:
        lines.append("Henüz ölçülmedi.")
    text = "\n".join(lines) + "\n"
    (OUT / "sonuclar.md").write_text(text, encoding="utf-8")
    return text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workers", type=int, default=2, help="Aynı anda çalışan ilan sayısı")
    parser.add_argument("--yeniden", action="store_true", help="Kayıtlı sonuçları kullanma, baştan ölç")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    # CV gerçek akıştaki gibi bir PDF dosyasından okunur
    data = documents.cv_pdf(CV)
    cv, layout = documents.read_cv("ornek_cv.pdf", data), ats.layout_issues("ornek_cv.pdf", data)
    paths = sorted((HERE / "ilanlar").glob("*.txt"))
    check_file = OUT / "denetci.json"
    if args.yeniden:  # yarıda kalırsa eski ve yeni sonuçlar karışmasın
        for p in paths:
            (config.DEMO_DIR / f"{p.stem}.json").unlink(missing_ok=True)
        check_file.unlink(missing_ok=True)
    # Girdi ya da model değiştiyse eski kayıt geçersizdir
    done = {
        r.name: r for r in demo.load_all()
        if r.model == config.MODEL and r.result.original == cv
        and any(p.stem == r.name and p.read_text(encoding="utf-8").strip() == r.job for p in paths)
    }
    check = json.loads(check_file.read_text(encoding="utf-8")) if check_file.exists() else None
    if check and check["model"] != config.MODEL:
        check = None
    todo = [p for p in paths if p.stem not in done]
    print(f"{len(done)} ilan kayıttan alındı, {len(todo)} ilan çalıştırılacak.", flush=True)

    errors = {}
    with ThreadPoolExecutor(args.workers) as pool:
        checker = None if check else pool.submit(run_checker, cv, paths[0].read_text(encoding="utf-8"))
        for path, out in zip(todo, pool.map(lambda p: run_job(p, cv, layout), todo)):
            (errors if isinstance(out, str) else done)[path.stem] = out
        if checker:
            out = checker.result()
            if isinstance(out, str):
                errors["Doğruluk ajanı sınaması"] = out
            else:
                check = out

    if done:
        print("\n" + make_report([done[k] for k in sorted(done)], check))
    if errors:
        print("Tamamlanamayanlar (komutu yeniden çalıştırınca yalnızca bunlar denenir):")
        for name, error in errors.items():
            print(f"  {name}: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()
