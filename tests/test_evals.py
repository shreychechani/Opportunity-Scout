"""Critic cases in the golden set: a real draft and whether the critic must pass or fail it."""

from scout import evals
from scout.llm import Meter

JOB = {
    "source": "manual",
    "company": "Taskdesk",
    "title": "Student Software Engineer",
    "location": "Remote",
    "remote": True,
    "url": "https://example.com/t",
    "description": "Open-source app that runs software agents.",
}


class StubLLM:
    """Answers the critic the way a model would, with a fixed verdict."""

    def __init__(self, invented: list[str]):
        self.invented = invented
        self.meter = Meter(prices={}, budget_usd=1.0)

    def json(self, *, model, system, prompt, schema, tool_name, max_tokens=1000):
        return {"generic": False, "notes": "", "invented_claims": self.invented}, 0.0


def case(expect: str) -> dict:
    return {
        "id": "c1",
        "kind": "critic",
        "expect": expect,
        "job": JOB,
        # Passes every rule check, so only the model's verdict decides the outcome.
        "draft": {
            "message": "Hi, Taskdesk keeps people in control of agents. I built Ravel. Demo?",
            "cited_evidence_ids": ["ev2"],
            "company_fact": "keeps people in control of agents",
        },
    }


def test_critic_case_counts_a_correct_fail(cfg, profile):
    llm = StubLLM(["I built Ravel Security Room (team project, must be 'we')"])
    ok, line = evals.critic_case(llm, cfg, profile, case("fail"), live=True)
    assert ok is True and "ok" in line


def test_critic_case_catches_a_critic_that_lets_a_bad_draft_through(cfg, profile):
    ok, line = evals.critic_case(StubLLM([]), cfg, profile, case("fail"), live=True)
    assert ok is False and "BAD" in line


def test_critic_cases_need_the_live_model(cfg, profile):
    # Offline only the rule check runs, which can't judge claims; don't count these cases.
    ok, line = evals.critic_case(StubLLM([]), cfg, profile, case("fail"), live=False)
    assert ok is None and "skipped" in line


def test_real_cases_only_count_with_the_live_model():
    # The fake model scores by keyword overlap; real postings need a real model to judge.
    assert evals.skip_offline({"id": "r1", "live_only": True}, live=False)
    assert not evals.skip_offline({"id": "r1", "live_only": True}, live=True)
    assert not evals.skip_offline({"id": "g1"}, live=False)


def test_one_failing_case_does_not_stop_the_eval(cfg, profile):
    class Broken:
        meter = Meter(prices={}, budget_usd=1.0)

        def json(self, **kw):
            raise RuntimeError("provider down")

    c = {"id": "r1", "expect": "high", "job": JOB}
    ok, line = evals.score_case(Broken(), cfg, profile, c, live=True)
    assert ok is False and "ERROR" in line and "provider down" in line
