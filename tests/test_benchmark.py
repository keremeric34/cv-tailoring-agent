"""Ölçüm betiği: kota dolunca kaldığı yerden devam etmeli (sahte LLM ile)."""
import sys

import pytest

from benchmark import run_benchmark as bench
from cv_agent import config, pipeline
from cv_agent.llm import LLMError
from cv_agent.schemas import FactCheck
from tests.fake import FakeLLM


class CheckerLLM(FakeLLM):
    def ask(self, system, user, schema, thinking=None):
        return FactCheck(lines=[])  # her satır "denetlenmedi" sayılır


def test_resumes_after_quota_error(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DEMO_DIR", tmp_path / "demo")
    monkeypatch.setattr(bench, "OUT", tmp_path / "sonuclar")
    monkeypatch.setattr(bench, "LLM", CheckerLLM)
    monkeypatch.setattr(sys, "argv", ["x", "--workers", "1"])
    monkeypatch.setattr(sys.stdout, "reconfigure", lambda **_: None, raising=False)
    quota = [3]
    runs = []

    def limited(**_):
        if quota[0] == 0:
            raise LLMError("Günlük ücretsiz kota doldu.")
        quota[0] -= 1
        runs.append(1)
        return FakeLLM()

    monkeypatch.setattr(pipeline, "LLM", limited)
    with pytest.raises(SystemExit):
        bench.main()
    assert len(list((tmp_path / "demo").glob("*.json"))) == 3
    quota[0] = 99
    bench.main()
    assert len(runs) == 8
    report = (tmp_path / "sonuclar" / "sonuclar.md").read_text(encoding="utf-8")
    assert report.count("| 0") >= 8 and "Ortalama" in report and "yakalanan: 8/8" in report
