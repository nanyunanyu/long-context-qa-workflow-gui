import pytest
from lcqa import quality
from lcqa.config import Plan, Reject


@pytest.mark.parametrize(
    "n,expected",
    list(
        enumerate(
            ["review", "ablate", "ablate", "ablate", "borderline"] + ["rejected"] * 4
        )
    ),
)
def test_bands(n, expected):
    assert quality.band(n) == expected


def test_defaults_and_evidence():
    p = Plan(area="a", title="b")
    assert (p.minimum, p.target, p.stop, p.retries, p.budget) == (
        16000,
        10,
        "done",
        3,
        None,
    )
    text = "甲乙丙丁"
    gold = dict(
        question="?",
        evidence=["甲", "丙丁"],
        answer="A,C",
        options=list("1234"),
        reason="推导",
    )
    assert quality.validate(gold, text, "choice")["spans"] == [[0, 1], [2, 4]]
    for change in [
        dict(evidence=["缺失"]),
        dict(answer="A,A"),
        dict(options=["x"] * 4),
    ]:
        with pytest.raises(Reject):
            quality.validate(gold | change, text, "choice")


def test_blind_and_ablation():
    calls = []

    class Fake:
        def text(self, role, key, system, prompt):
            assert role == "exam" and "secret" not in prompt
            calls.append(key)
            return "a"

        def structured(self, role, key, system, data):
            if role == "judge":
                return {"correct": True}
            return {"decision": "hold"}

    d = {
        "gold": {"question": "?", "options": [], "answer": "secret", "reason": "secret"}
    }
    assert quality.ablate(Fake(), d, "body") == "disputed"
    assert len(set(calls)) == 7 and set(d["extra"]) == {"none", "truncated"}


def test_review():
    class Reviewer:
        def structured(self, *args):
            return {"valid": True, "corrected": [1, 3, 4, 8]}

    d = {"gold": {}, "runs": [{} for _ in range(8)]}
    assert quality.review(Reviewer(), d, "body") == "borderline"
    assert d["correct"] == 4
