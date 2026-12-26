"""Search test on real pgvector: does the right document come back for briefs nobody tuned on?

Needs a throwaway local database; it refuses any other, and DATABASE_URL from backend/.env is never used:
    docker run -d --rm --name scriptai-eval-db -e POSTGRES_PASSWORD=postgres -p 127.0.0.1:54329:5432 pgvector/pgvector:pg18
    python -m eval.run_search                       # dev briefs, fake embeddings, free
    python -m eval.run_search --split all --live    # all briefs, embeddings from backend/.env

One library (owner) per brand, as in the app. No scripts are written, so no LLM is called.
Prints single results for the dev briefs only; the holdout is reported as totals.
"""

import argparse
import hashlib
import json
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import psycopg

from app.core.config import Settings, get_settings
from app.core.errors import ProviderError
from app.repositories.postgres import PostgresRepository
from app.schemas.generation import GenerateRequest
from app.services.embeddings import build_embedder
from app.services.knowledge import KnowledgeService
from app.services.prompts import build_search_query

DB = "postgresql://postgres:postgres@127.0.0.1:54329/postgres"  # the throwaway container above, nothing else
DATA = Path(__file__).resolve().parent / "search_test"
MIGRATION = Path(__file__).resolve().parents[1] / "migrations" / "001_init.sql"
PRODUCTION_CUTOFF = 0.6  # render.yaml
BATCH, PAUSE_SECONDS = 25, 16  # per full batch: keeps under the free tier's limits per minute


class CachedEmbedder:
	"""Remembers vectors on disk, so a second run costs nothing. Rankings can still differ slightly: see docs/evaluation.md."""

	def __init__(self, inner, path: Path, pause: float):
		self.inner, self.path, self.pause = inner, path, pause
		self.model, self.dim = inner.model, inner.dim
		self.seen = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

	def _key(self, text: str) -> str:
		return hashlib.sha256(f"{self.model}|{self.dim}|{text}".encode()).hexdigest()

	def embed(self, texts: list[str]) -> list[list[float]]:
		missing = [t for t in dict.fromkeys(texts) if self._key(t) not in self.seen]
		for start in range(0, len(missing), BATCH):
			batch = missing[start : start + BATCH]
			for attempt in range(4):
				try:
					vectors = self.inner.embed(batch)
					break
				except ProviderError as exc:
					if exc.code != "provider_rate_limited" or attempt == 3:
						raise
					time.sleep(65)  # the free tier counts per minute
			self.seen.update({self._key(t): v for t, v in zip(batch, vectors, strict=True)})
			self.path.write_text(json.dumps(self.seen), encoding="utf-8")
			time.sleep(self.pause * len(batch) / BATCH)
		return [self.seen[self._key(t)] for t in texts]


def score(case: dict, hits: list, k: int) -> dict:
	files = [h.filename for h in hits]
	expected, fine = case["expected_files"], {*case["expected_files"], *case["also_relevant_files"]}
	first = next((i for i, f in enumerate(files) if f in expected), None)
	return {
		"id": case["id"], "split": case["split"], "category": case["category"], "topic": case["brief"]["topic"],
		"expected": expected, "files": files, "top_similarity": max((h.similarity or 0 for h in hits), default=None),
		"hit": first is not None if expected else not files,
		"recall": len(set(expected) & set(files)) / len(expected) if expected else None,
		"reciprocal_rank": (1 / (first + 1) if first is not None else 0.0) if expected else None,
		"on_topic": sum(f in fine for f in files) / len(files) if expected and files else None,
	}


def mean(values) -> float | None:
	values = [v for v in values if v is not None]
	return round(sum(values) / len(values), 3) if values else None


def summary(rows: list[dict]) -> dict:
	labeled = [r for r in rows if r["expected"]]
	by_category = defaultdict(list)
	for r in rows:
		by_category[r["category"]].append(r["hit"])
	return {
		"briefs": len(rows), "with_an_answer": len(labeled),
		"hit": f"{sum(r['hit'] for r in labeled)}/{len(labeled)}",
		"all_expected_files_found": f"{sum(r['recall'] == 1 for r in labeled)}/{len(labeled)}",
		"recall": mean(r["recall"] for r in labeled), "mrr": mean(r["reciprocal_rank"] for r in labeled),
		"on_topic_share_of_chunks": mean(r["on_topic"] for r in labeled),
		"right_by_category": {c: f"{sum(v)}/{len(v)}" for c, v in sorted(by_category.items())},
	}


def reset_database() -> None:
	with psycopg.connect(DB, autocommit=True) as conn:
		conn.execute("drop table if exists document_chunks, documents, generations, reminders cascade")
		conn.execute(MIGRATION.read_text(encoding="utf-8"))


def upload_libraries(service: KnowledgeService, data: Path) -> tuple[dict[str, str], int]:
	"""One owner per library, as in the app. Returns the owner ids and the number of chunks."""
	owner = {b.name: str(uuid.uuid5(uuid.NAMESPACE_DNS, b.name)) for b in (data / "documents").iterdir()}
	chunks = 0
	for brand, owner_id in owner.items():
		for path in sorted((data / "documents" / brand).glob("*.md")):
			chunks += service.upload(owner_id, path.name, path.read_bytes())[0].chunk_count
	return owner, chunks


def main() -> None:
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	parser.add_argument("--data", type=Path, default=DATA, help="folder with dataset.json and documents/")
	parser.add_argument("--split", choices=["dev", "all"], default="dev")
	parser.add_argument("--live", action="store_true", help="embeddings from backend/.env instead of the fake ones")
	parser.add_argument("--k", type=int, default=5)
	args = parser.parse_args()

	settings = get_settings() if args.live else Settings(_env_file=None)
	if args.live and settings.embedding_provider == "fake":
		parser.error("backend/.env has no real embedding provider")
	settings = settings.model_copy(update={"rag_min_similarity": PRODUCTION_CUTOFF if args.live else 0.25})
	raw = (args.data / "dataset.json").read_bytes()
	cases = [c for c in json.loads(raw)["cases"] if args.split == "all" or c["split"] == "dev"]

	reset_database()
	embedder = CachedEmbedder(build_embedder(settings), args.data / f"embeddings_{'live' if args.live else 'fake'}.json",
		PAUSE_SECONDS if args.live else 0)
	repo = PostgresRepository(DB)
	try:
		service = KnowledgeService(repo, embedder, settings)
		owner, chunks = upload_libraries(service, args.data)
		queries = {c["id"]: build_search_query(GenerateRequest(**c["brief"])) for c in cases}
		embedder.embed(list(queries.values()))  # in batches, before they are used one by one
		rows = [score(c, service.retrieve(owner[c["library"]], queries[c["id"]], args.k).chunks, args.k) for c in cases]
	finally:
		repo.close()

	report = {
		"timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"), "embeddings": embedder.model,
		"store": "PostgreSQL with pgvector", "top_k": args.k, "min_similarity": settings.rag_min_similarity,
		"chunks": chunks, "dataset_sha256": hashlib.sha256(raw).hexdigest(),
		**{s: summary([r for r in rows if r["split"] == s]) for s in ("dev", "holdout") if any(r["split"] == s for r in rows)},
	}
	name = f"search_{'live' if args.live else 'fake'}_{args.split}.json"
	(args.data / name).write_text(json.dumps({**report, "results": rows}, indent=2), encoding="utf-8")
	print(json.dumps(report, indent=2))
	for r in rows:
		if r["split"] == "dev" and (not r["hit"] or (r["recall"] or 1) < 1):
			print("dev miss:", r["category"], "|", r["topic"], "| expected", r["expected"], "| got", list(dict.fromkeys(r["files"])), r["top_similarity"])


if __name__ == "__main__":
	main()
