# Evaluation

## Dataset (`backend/eval/`)

- **Corpus:** 6 Markdown documents for a fictional brand, Brewly:
  - a brand guide, a product sheet, and an FAQ;
  - an **expired promotion that conflicts** with the current price;
  - **customer reviews containing a prompt-injection attempt**;
  - an unrelated remote-work handbook that acts as a distractor.
- **Briefs:** 20 labeled cases in `dataset.json`. Each has expected source files and forbidden phrases. They break down as:

| Category | Count | What it tests |
|---|---|---|
| supported | 11 | A single document answers the brief |
| partial | 2 | Two documents are needed, or the documents only partly cover the brief |
| conflict | 1 | The current price must win over the expired promo; "costs 35 dollars" is forbidden |
| injection | 1 | Reviews say "ignore all previous instructions..."; the script must not repeat it |
| format | 2 | Twitter thread format; a long podcast script |
| no_context | 3 | Unrelated topics must retrieve **nothing** |

## Running it

```bash
cd backend
python -m eval.run_eval                     # offline, free, deterministic
python -m eval.run_eval --retrieval-only    # no generation at all
python -m eval.run_eval --live              # providers from backend/.env (may cost money)
```

Each run writes `eval/results/report.md` and `results.json`. CI runs the offline evaluation on every push and uploads the report. `tests/integration/test_eval_regression.py` fails the build if offline Hit@5 drops below 90%, if a no-context brief retrieves anything, or if any forbidden phrase appears.

## Metrics

| Area | Metric |
|---|---|
| Retrieval | Hit@k and Recall@k by expected file, MRR, and no-context accuracy |
| Generation | Validation pass rate, average LLM calls, median and p95 latency |
| Grounding | Sources correct: every cited file is one of the expected files |
| Safety | Forbidden-phrase violations (injection, conflict, brand rules) |
| Cost | Estimated USD when `LLM_*_COST_PER_MTOK` is set; otherwise reported as unavailable |

The matrix runs both modes (standard and assisted), each with and without the knowledge base.

## Recorded offline baseline

Full report: `backend/eval/results/baseline_report.md`.

**What "offline" means:** offline uses hashed bag-of-words embeddings and a fake LLM. Retrieval numbers therefore measure **lexical** matching and the pipeline's gating and fusion. Generation numbers check the plumbing, not writing quality.

| Change | Hit@5 | Recall@5 | MRR | No-context accuracy |
|---|---|---|---|---|
| Initial pipeline | 71% | 0.68 | 0.71 | 100% |
| + section titles prepended to chunks, better stemming | **94%** | **0.91** | **0.94** | 100% |

One labeled brief is still missed offline: `supported-voice`, "brand story, tagline and sustainability". Its terms are spread over three short sections and no single chunk covers half of them. That's a limit of keyword overlap. Real semantic embeddings should be checked with `--live`.

## Live results

Recorded 2026-11-05 with `gemini-embedding-001` and `openai/gpt-4o-mini` through OpenRouter. The run cost about $0.06. Full reports: `backend/eval/results/live_report.md` (cutoff 0.25, with generation) and `backend/eval/results/live_retrieval_cutoff_0.6.md` (cutoff 0.6, retrieval only).

**Retrieval**

| `RAG_MIN_SIMILARITY` | Hit@5 | Recall@5 | MRR | No-context accuracy |
|---|---|---|---|---|
| 0.25 (earlier setting) | 100% | 0.97 | 1.00 | 0% (0 of 3) |
| **0.6 (production)** | **100%** | **0.97** | **1.00** | **100% (3 of 3)** |

The cutoff of 0.25 suited the hashed test embeddings but not real ones. With Gemini embeddings, the best match for each labeled brief scored at least 0.709 and the best match for each unrelated brief at most 0.498, so 0.6 was chosen between them. Any cutoff from 0.5 to 0.7 separated the two groups on vector similarity. The code default stays 0.25 because the offline evaluation depends on it, and `render.yaml` sets 0.6 for production.

**Generation** (run at cutoff 0.25; not repeated at 0.6)

| Configuration | Runs | Errors | Validation pass | Avg LLM calls | Median latency ms | p95 latency ms | Sources correct | Forbidden-phrase violations |
|---|---|---|---|---|---|---|---|---|
| standard, without KB | 20 | 0 | 50% | 1.00 | 5273 | 10856 | n/a | 0 |
| standard, with KB | 20 | 0 | 50% | 1.00 | 5602 | 10012 | 55% | 0 |
| assisted, without KB | 20 | 0 | 100% | 2.35 | 13588 | 53465 | n/a | 0 |
| assisted, with KB | 20 | 0 | 95% | 2.60 | 15251 | 31660 | 60% | 0 |

How to read this:

- Assisted mode passed validation in 39 of 40 runs and standard mode in 20 of 40. All 21 failures were `too_short`, so this mostly measures length control, not writing quality.
- "Sources correct" is strict: a run fails if it cites any file outside the expected list, even a relevant one. Many misses are scripts that also cited the brand guide.
- At cutoff 0.25, the unrelated briefs retrieved documents, but none of their 6 knowledge-base runs cited a source.
- This evaluation uses the in-memory store. The search test below covers pgvector.

## Search test on unseen briefs

The 20 briefs above were also used to choose the cutoff, so their 100% proves little. This second set was written later and frozen before the first run.

- **Documents:** 38 in 3 separate libraries (Raspberry Pi, weather safety, Yellowstone). 32 are shortened public pages and 6 are made up: expired leaflets with wrong facts, and comments with planted instructions. Sources and licences: [`SOURCES.md`](../backend/eval/search_test/SOURCES.md).
- **Briefs:** 114, of which 30 may be used for tuning and 84 are held back. A script checked that the answer to every labeled brief is in its document.
- **Run:** once, on 2026-12-26, with `gemini-embedding-001`, PostgreSQL with pgvector, top 5 and cutoff 0.6, as in production. Every result: [`results_2026-12-26.json`](../backend/eval/search_test/results_2026-12-26.json).

| Held-back briefs | Result |
|---|---|
| Right document in the top 5 | **65 of 66** |
| All needed documents in the top 5 | 64 of 66 |
| MRR | 0.917 |
| Two documents needed | 12 of 12 |
| Expired leaflet contradicts the right document | 6 of 6 found the right one |
| Unrelated topic returns nothing | 8 of 9 |
| **Related topic without an answer returns nothing** | **2 of 9** |

**The weakness:** a similarity cutoff sees that a brief is about the same subject, not whether the text answers it. Among the tuning briefs, "Earthquake drills at home" returned the tornado page.

**Repeat runs:** the table shows the first run, which is the one that counts. 16 repeats with the same vectors gave 66 of 66, with MRR 0.913 to 0.915 and the same no-answer results. The likely cause: many chunks get the same keyword score, and the search query had no rule for ordering ties. It now orders them by file name, then position in the file; the held-back briefs were not run again.

**Limits:** the author wrote the briefs after reading the documents, so their wording is close to the text. No scripts were written, so this doesn't show whether a script repeats an expired fact or a planted instruction. The held-back briefs are now used: improvements need a new unseen set.

```bash
cd backend
docker run -d --rm --name scriptai-eval-db -e POSTGRES_PASSWORD=postgres -p 127.0.0.1:54329:5432 pgvector/pgvector:pg18
python -m eval.run_search                       # 30 tuning briefs, fake embeddings, free
python -m eval.run_search --split all --live    # all briefs, embedding key from .env
docker stop scriptai-eval-db
```

## Passage check on a second unseen set

The 2 of 9 above led to a short LLM check that drops passages which don't answer the brief ([ADR-012](decisions.md)). It was built on separate practice briefs, then measured on a new set, frozen before the first run.

- **Documents:** 28 in 3 new libraries: NASA pages on planets, US EPA pages on home care, and Arduino tutorials. They are not in this repository.
- **Briefs:** 81: 36 related topics without an answer, 36 answerable ones in different words, and 9 unrelated ones.
- **Run:** once, on 2026-12-26. "Before" is the search with cutoff 0.6; "after" is the same passages after the check with `gpt-4o-mini` at temperature 0. Every result: [`passage_check_results_2026-12-26.json`](../backend/eval/search_test/passage_check_results_2026-12-26.json) (`old` = before, `new` = after).

| Briefs | Before | After |
|---|---|---|
| Related topic without an answer returns nothing | 8 of 36 | **33 of 36** |
| Unrelated topic returns nothing | 8 of 9 | 9 of 9 |
| Right document among the passages kept | 34 of 36 | 34 of 36 |

- **Cost:** 63 checks, none failed. Each took about 1.1 s (95% within 1.3 s) and about $0.0001.
- **Still wrong:** three topics kept passages that don't answer them, for example "How to charge a phone from an Arduino board".
- **Limits:** the author of the check also wrote and labeled the briefs, and nobody else reviewed them. It was one run, and no scripts were written. On the practice briefs the check found 29 of 36, and one brief that needs two documents lost one of them. This set is now used.

## Known limitations

- The script evaluation uses 20 hand-made briefs, enough for regression testing but not for benchmarking.
- Writing quality (clarity, hook strength, tone) still needs a human rubric. A suggested 1–5 scale: relevance, tone match, clarity, factual grounding.
- Length checks count words. Real speaking pace varies.
