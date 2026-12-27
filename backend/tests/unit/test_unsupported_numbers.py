"""Numbers in a script that its documents and brief don't have."""

import pytest

from app.schemas.generation import GenerateRequest
from app.schemas.knowledge import Chunk, ScoredChunk
from app.services.agent_workflow import ScriptWorkflow
from app.services.llm import FakeLLM, fake_script_responder
from app.services.validation import sentences_with_unknown_numbers
from tests.conftest import BRIEF

CHUNK = Chunk(id="1", document_id="d", owner_id="o", chunk_index=0, text="A permit costs $40.", embedding_model="m")
CONTEXT = [ScoredChunk(chunk=CHUNK, filename="a.md")]


@pytest.mark.parametrize(("script", "found"), [
	("A permit costs $40. Bring cash.", []),
	("Bring cash. A permit costs $47 [S1]!", ["A permit costs $47 !"]),
	("It opens at 9 and takes 1,200 guests.", []),  # "nine" and "1200" in the passages
	("It takes 12,000 guests.", ["It takes 12,000 guests."]),
	("Rated 4.5 stars.", ["Rated 4.5 stars."]),
	("[Visual cue: 3 boxes]\n1. Get a permit [S2].\n2) Go #top10", []),
	("Our 25 minute guide", []),  # from the brief
])
def test_finds_sentences_with_numbers_from_nowhere(script, found):
	known = "A permit costs $40. Open from nine. Up to 1200 guests.\nTopic: a 25 minute guide"
	assert sentences_with_unknown_numbers(script, known) == found


def run(max_revisions, context=CONTEXT, fixed_by_revising=True):
	"""The first draft has an invented price."""

	def respond(system, user):
		script = fake_script_responder(system, user)
		if "Revise the draft" in user and fixed_by_revising:
			return script
		return script.replace("Today we explore", "It costs $47. Today we explore")

	llm = FakeLLM(respond)
	return ScriptWorkflow(llm, max_steps=8, max_revisions=max_revisions).run(GenerateRequest(**BRIEF), context, []), llm


def test_an_invented_number_is_sent_back_to_the_writer():
	outcome, llm = run(max_revisions=2)
	assert [s.name for s in outcome.steps] == ["draft", "validate", "revise_1", "validate_1", "check_facts"]
	assert "It costs $47." in llm.calls[1][1]
	assert "$47" not in outcome.script.full_text() and not outcome.validation.issues


@pytest.mark.parametrize("max_revisions", [0, 2])  # standard mode, and assisted when revising doesn't help
def test_a_number_that_stays_is_only_a_warning(max_revisions):
	outcome, llm = run(max_revisions, fixed_by_revising=False)
	assert [i.code for i in outcome.validation.issues] == ["unsupported_number"]
	assert outcome.validation.passed and len(llm.calls) == 1 + max_revisions + bool(max_revisions)  # assisted mode ends with a fact check


def test_numbers_are_not_checked_without_documents():
	outcome, llm = run(max_revisions=2, context=[])
	assert not outcome.validation.issues and len(llm.calls) == 1
