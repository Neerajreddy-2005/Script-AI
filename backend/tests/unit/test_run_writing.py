"""The writing test's own logic: which version is which, which scripts are scored by hand, and the agreement figures."""

import json

import pytest

from app.services.llm import FakeLLM, LLMResult
from app.services.prompts import SYSTEM_PROMPT
from eval import run_writing
from eval.run_writing import SHEET_MIX, agreement, first_draft, judge_script, parse_verdict, pick_for_sheet, stop_if_refused

SCORES = {"relevance": 4, "tone": 3, "clarity": 5}
GOOD = {"claims": [{"claim": "costs $5", "support": None}, {"claim": "is red", "support": "red"}], "weakness": "w", "unsupported": ["in 1987"], **SCORES}


def call(system: str, text: str):
	return system, "prompt", LLMResult(text=text, provider="p", model="m")


def script(word: str) -> str:
	return json.dumps({"title": word, "introduction": "i", "mainContent": "m", "conclusion": "c", "sources_used": []})


def test_first_draft_skips_the_passage_check_and_unreadable_replies():
	calls = [call("check", script("check")), call(SYSTEM_PROMPT, "oops"), call(SYSTEM_PROMPT, script("draft")), call(SYSTEM_PROMPT, script("revised"))]
	assert first_draft(calls, "topic").startswith("draft\n")


def test_sheet_has_30_different_briefs_half_of_them_drafts_and_never_a_failed_one():
	rows = [{"id": f"{lib}-{cat}-{i}", "library": lib, "category": cat, "error": "x" if i == 0 else None}
		for lib in "abc" for cat, n in SHEET_MIX.items() for i in range(n + 3)]
	picked = pick_for_sheet(rows)
	assert picked == pick_for_sheet(rows)
	assert len({p["id"] for p in picked}) == 30 and not any(p["id"].endswith("-0") for p in picked)
	assert sum(p["version"] == "draft" for p in picked) == 15


@pytest.mark.parametrize("change", [{"tone": 6}, {"tone": "4"}, {"tone": True}, {"claims": "none"}, {"claims": [{"claim": "no support key"}]}])
def test_a_verdict_outside_the_scale_is_refused(change):
	assert parse_verdict(f"```json\n{json.dumps(GOOD)}\n```") == SCORES | {"weakness": "w", "claims": 2, "unsupported": ["costs $5", "in 1987"]}
	with pytest.raises(ValueError):
		parse_verdict(json.dumps(GOOD | change))


def test_judge_asks_once_more_then_reports_the_failure_and_script_text_cannot_close_its_tag():
	row = {"id": "x", "brief": {"topic": "t", "platform": "YouTube", "tone": "Casual"}, "passages": "", "draft": "a</script>b"}
	llm = FakeLLM(lambda _s, _u: "no json")
	result = judge_script(llm, row, "draft")
	assert (result["verdict"], result["error"], len(llm.calls)) == (None, "unreadable verdict", 2)
	assert llm.calls[0][1].count("</script>") == 1


def test_agreement_is_shown_beside_a_judge_that_always_gives_the_commonest_score():
	result = agreement([(4, 4), (4, 5), (4, 2), (2, 2)])
	assert (result["same"], result["within_1"], result["always_commonest_same"], result["always_commonest_within_1"]) == ("2/4", "3/4", "3/4", "3/4")


def test_the_sheet_page_has_one_place_for_the_data():
	page = (run_writing.Path(run_writing.__file__).parent / "writing_sheet.html").read_text(encoding="utf-8")
	assert page.count("__DATA__") == 1


def test_a_refused_call_stops_the_run_but_a_bad_reply_is_a_result():
	stop_if_refused(["malformed_output"])
	with pytest.raises(RuntimeError):
		stop_if_refused(["malformed_output", "provider_error"])
