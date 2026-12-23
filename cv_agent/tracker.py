"""Başvuru takip listesi: yerel bir CSV dosyası."""
from datetime import date
from pathlib import Path

import pandas as pd

from . import config

COLUMNS = ["Tarih", "Şirket", "Pozisyon", "Önceki puan", "Yeni puan", "Durum", "Not"]
STATUSES = ["Hazırlandı", "Başvuruldu", "Görüşme", "Teklif", "Olumsuz"]


def load(path: Path | None = None) -> pd.DataFrame:
    path = path or config.TRACKER_PATH
    if not path.exists():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_csv(path, dtype=str, keep_default_na=False).reindex(columns=COLUMNS, fill_value="")


def save(df: pd.DataFrame, path: Path | None = None) -> None:
    path = path or config.TRACKER_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    # utf-8-sig: Excel Türkçe karakterleri doğru açsın
    df.fillna("").to_csv(path, index=False, encoding="utf-8-sig")


def add(company: str, title: str, before: int, after: int, path: Path | None = None) -> None:
    row = [date.today().isoformat(), company, title, str(before), str(after), STATUSES[0], ""]
    save(pd.concat([load(path), pd.DataFrame([row], columns=COLUMNS)], ignore_index=True), path)
