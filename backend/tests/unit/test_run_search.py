"""The search test's own arithmetic and its embedding cache. No database, no network."""

import hashlib
import json

import pytest

from app.core.errors import ProviderError
from app.schemas.knowledge import Chunk, ScoredChunk
from eval import run_search
from eval.run_search import CachedEmbedder, score, summary


def test_published_totals_come_from_the_saved_results_of_the_frozen_dataset():
	report = json.loads((run_search.DATA / "results_2026-12-26.json").read_text(encoding="utf-8"))
	assert hashlib.sha256((run_search.DATA / "dataset.json").read_bytes()).hexdigest() == report["dataset_sha256"]
	for split in ("dev", "holdout"):
		assert summary([r for r in report["results"] if r["split"] == split]) == report[split]


def hit(filename: str) -> ScoredChunk:
	chunk = Chunk(id="c", document_id="d", owner_id="o", chunk_index=0, text="t", section=None, page_number=None,
		embedding_model="m", ingestion_version=1)
	return ScoredChunk(chunk=chunk, filename=filename, similarity=0.7)


def case(expected: list[str], category: str = "supported") -> dict:
	return {"id": "x", "split": "dev", "category": category, "brief": {"topic": "t"}, "expected_files": expected,
		"also_relevant_files": ["also.md"]}


def test_score_counts_rank_missing_files_and_off_topic_chunks():
	row = score(case(["a.md", "b.md"]), [hit("other.md"), hit("a.md"), hit("also.md"), hit("a.md")], 5)
	assert (row["hit"], row["recall"], row["reciprocal_rank"], row["on_topic"]) == (True, 0.5, 0.5, 0.75)
	missed = score(case(["a.md"]), [], 5)
	assert (missed["hit"], missed["recall"], missed["reciprocal_rank"]) == (False, 0, 0.0)


def test_a_brief_without_an_answer_is_right_only_when_nothing_comes_back():
	assert score(case([], "no_answer_near"), [], 5)["hit"] is True
	assert score(case([], "no_answer_near"), [hit("a.md")], 5)["hit"] is False


def test_summary_keeps_no_answer_briefs_out_of_the_hit_figure():
	rows = [score(case(["a.md"]), [hit("a.md")], 5), score(case(["a.md"]), [], 5), score(case([], "no_answer_far"), [], 5)]
	result = summary(rows)
	assert (result["hit"], result["mrr"], result["right_by_category"]["no_answer_far"]) == ("1/2", 0.5, "1/1")


class Provider:
	model, dim = "m", 1

	def __init__(self, *errors: str):
		self.errors, self.calls = list(errors), 0

	def embed(self, texts):
		self.calls += 1
		if self.errors:
			raise ProviderError("no", self.errors.pop(0))
		return [[float(len(t))] for t in texts]


def test_cache_is_reused_by_a_second_run(tmp_path):
	first = Provider()
	assert CachedEmbedder(first, tmp_path / "e.json", 0).embed(["aa", "b", "aa"]) == [[2.0], [1.0], [2.0]]
	second = Provider()
	assert CachedEmbedder(second, tmp_path / "e.json", 0).embed(["b"]) == [[1.0]]
	assert (first.calls, second.calls) == (1, 0)


def test_only_a_rate_limit_is_waited_out(tmp_path, monkeypatch):
	waits = []
	monkeypatch.setattr(run_search.time, "sleep", waits.append)
	limited = Provider("provider_rate_limited")
	assert CachedEmbedder(limited, tmp_path / "a.json", 0).embed(["a"]) == [[1.0]]
	assert limited.calls == 2 and 65 in waits
	bad_key = Provider("provider_error")
	with pytest.raises(ProviderError):
		CachedEmbedder(bad_key, tmp_path / "b.json", 0).embed(["a"])
	assert bad_key.calls == 1
