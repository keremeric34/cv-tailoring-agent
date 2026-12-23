"""API'ye gitmeyen sahte LLM: her şema için hazır yanıt döndürür."""
from benchmark.ornek_cv import CV
from cv_agent.llm import Usage
from cv_agent.schemas import Draft, FactCheck, JobAnalysis, LineCheck, Match, MatchReport, Requirement, draft_lines

FAKE_LINE = "Kubernetes ile dağıtım yaptı"


class FakeLLM:
    def __init__(self, fixes_on_revision=True):
        self.usage = Usage()
        self.fixes = fixes_on_revision
        self.drafts = 0
        self.calls = []

    def ask(self, system, user, schema, thinking=None):
        self.calls.append(schema.__name__)
        if schema is JobAnalysis:
            return JobAnalysis(title="Backend Geliştirici", company="Deneme A.Ş.", language="tr", summary="Özet.",
                               requirements=[Requirement(text="Python", importance="must"),
                                             Requirement(text="Docker", importance="nice")],
                               keywords=["Python", "Docker"])
        if schema is Draft:
            self.drafts += 1
            cv = CV.model_copy(deep=True)
            if self.drafts == 1 or not self.fixes:
                cv.sections[1].entries[0].bullets.append(FAKE_LINE)
            self.draft = Draft(cv=cv, cover_letter=["Merhaba,", "Python biliyorum.", "Deniz Örnek"],
                               changes=["Deneyim öne alındı"])
            return self.draft
        if schema is FactCheck:
            return FactCheck(lines=[
                LineCheck(line_id=i, verdict="unsupported", evidence=[], explanation="CV'de Kubernetes yok")
                if t == FAKE_LINE else
                LineCheck(line_id=i, verdict="supported", evidence=[t], explanation="")
                for i, t in draft_lines(self.draft).items()])
        return MatchReport(matches=[Match(requirement_id="R1", document_a="partial", document_b="met"),
                                    Match(requirement_id="R2", document_a="missing", document_b="missing")])
