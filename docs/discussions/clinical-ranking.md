# Clinical ranking milestone

Implementation started 2026-12-10. Historical retrieval artifacts and all 360 historical candidate rankings are preserved. The current evaluator is `scripts/evaluate_retrieval.py`; the official scorer and supplied datasets remain unchanged.

The full local retrieval comparison is complete. A balanced 12-note Groq GPT-OSS comparison completed on each artifact with 30/40-second evaluation pacing because the account reports 8,000 tokens/minute. Six synthetic cases were checked independently against the supplied taxonomy and cached, versioned WHO metadata. These cases are a narrow smoke set, not human clinical validation or a hidden-score estimate.

The grading runtime selects only OpenAI or Anthropic. Groq is available only through `--ranker groq-dev` on the evaluator. No key or failed ranking preserves the strongest measured local configuration. Docker image tests are deferred by the user for this phase.

## Verified model and implementation sources

- [OpenAI GPT-6 Luna model and pricing](https://developers.openai.com/api/docs/models/gpt-6-luna)
- [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)
- [Anthropic Haiku 5.5 model and pricing](https://platform.claude.com/docs/en/models/haiku-5-5/overview)
- [Groq GPT-OSS 120B model and pricing](https://console.groq.com/docs/model/openai/gpt-oss-120b)
- [Groq structured outputs](https://console.groq.com/docs/structured-outputs)
- [Vehicle-project Groq settings](https://github.com/KayvanShah1/conversational-commercial-vehicle-search/blob/030311d468b490e02faa3f75cf75b5be5694e8bf/agents/src/vehicle_search_agent/settings.py)
- [Vehicle-project OpenAI-compatible clients](https://github.com/KayvanShah1/conversational-commercial-vehicle-search/blob/030311d468b490e02faa3f75cf75b5be5694e8bf/agents/src/vehicle_search_agent/agent/definition.py)

## Full local comparison

All rows use the same 60 dev notes, existing snapshot and query preparation, with zero missing/invalid/duplicate predictions. Latency includes query encoding/retrieval and excludes model loading. Union's full pool can contain up to 70 candidates; its Recall@50 remains lexical Recall@50 because lexical order is preserved.

| Corpus | Mode | Score /75 | Top-1 | Top-3 | R@10 | R@20 | R@50 | Pool recall | p50 / p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| title | lexical | 16.7 | 20.0% | 26.7% | 48.3% | 58.3% | 66.7% | 66.7% | 23.40 / 32.19 |
| title | semantic | 15.4 | 18.3% | 25.0% | 35.0% | 46.7% | 56.7% | 56.7% | 38.12 / 60.98 |
| title | rrf-1 | 20.0 | 25.0% | 30.0% | 45.0% | 58.3% | 75.0% | 75.0% | 71.85 / 91.82 |
| title | rrf-2 | 19.2 | 23.3% | 30.0% | 46.7% | 63.3% | 66.7% | 66.7% | 71.62 / 93.32 |
| title | rrf-3 | 18.3 | 21.7% | 30.0% | 46.7% | 61.7% | 66.7% | 66.7% | 72.22 / 89.60 |
| title | union | 16.7 | 20.0% | 26.7% | 48.3% | 58.3% | 66.7% | 73.3% | 70.08 / 92.49 |
| enriched | lexical | 35.0 | 41.7% | 56.7% | 71.7% | 80.0% | 86.7% | 86.7% | 33.88 / 42.61 |
| enriched | semantic | 17.9 | 20.0% | 31.7% | 46.7% | 55.0% | 65.0% | 65.0% | 38.72 / 60.03 |
| enriched | rrf-1 | 34.6 | 41.7% | 55.0% | 68.3% | 75.0% | 85.0% | 85.0% | 74.82 / 99.59 |
| enriched | rrf-2 | 38.3 | 46.7% | 60.0% | 70.0% | 80.0% | 86.7% | 86.7% | 74.75 / 100.18 |
| enriched | rrf-3 | 38.7 | 46.7% | 61.7% | 70.0% | 80.0% | 86.7% | 86.7% | 75.51 / 99.44 |
| enriched | union | 35.0 | 41.7% | 56.7% | 71.7% | 80.0% | 86.7% | 91.7% | 75.20 / 104.22 |

The two lexical-dominant RRF configurations were selected before comparison, not searched extensively. Automatic local fallback uses title RRF 1:1 and enriched RRF 3:1. These choices come from a small dev set and may not generalize. Historical modes remain explicitly selectable.

## Commands and boundaries

```sh
uv run --locked morbitype --db artifacts/title-only.duckdb --ranker off in/notes.jsonl out/local.jsonl
uv run --locked python scripts/evaluate_retrieval.py --db artifacts/icd11.duckdb --gold data/dev_notes.jsonl --mode hybrid --lexical-weight 3 --ranker off --predictions out/local.jsonl
uv run --locked python scripts/evaluate_retrieval.py --db artifacts/title-only.duckdb --gold data/dev_notes.jsonl --mode union --ranker auto --predictions out/clinical.jsonl
uv run --locked python scripts/score.py --gold data/dev_notes.jsonl --pred out/clinical.jsonl --mms data/mms-2026-01.json
```

`--ranker groq-dev` is available only on the evaluator. It reads `GROQ__API_KEYS` (JSON list), `GROQ__BASE_URL` and `GROQ__PRIMARY_MODEL` from typed settings. The endpoint and model are restricted to the verified Groq route. The user requested working-key rotation. Ten of eleven supplied credentials authenticated and exposed the selected model; one HTTP 401 credential was excluded. Development requests rotate through the validated pool while sharing one ledger, zero retries and the same evaluation pacing. Rotation does not increase an account-level token allowance. `--delay-seconds` paces development evaluation outside measured request latency. The user-authorized credential is in ignored `.env`, which is excluded from Docker and Git.

The exact prediction CLI auto-selects OpenAI then Anthropic if configured. It ignores custom provider base URLs, uses HTTPS_PROXY through the SDK transport and never selects Groq from its presence alone. For this phase, published allowed model availability is verified, but real OpenAI/Anthropic calls and a grading proxy cannot be claimed without their credentials. Compose image testing was explicitly deferred. To test an existing image without networking later, create a Compose override setting `network_mode: none`, then use `--ranker off`.

A request reserves conservative UTF-8 byte-count input tokens plus 2,048 framing/schema tokens, with a 22,000-token bound and at most 256 output tokens. The allowed-provider ledger uses $0.125/MTok input (also covering standard short cache writes) and $0.50/MTok output, a $0.90 cap, ten-second timeout, zero retries and a 3,300-second hosted deadline. Unknown usage retains the reservation. Mock transport checks accepted all 120 dev contexts, with projected 300-note reservation totals $0.465 title and $0.714 enriched. These are conservative estimates, not measured hosted spend or accuracy.

## Paired hosted development comparison

The hosted comparison uses a fixed 12-note sample selected before the calls: the first four notes in each supplied style (typed, short and ambient). No labels enter inference. All rows below use those same IDs. This small sample is exploratory; it is not the full 60-note dev result, a hidden score, or a clean-clone hosted submission score. There was one fixed prompt and one clinical pool configuration, with no prompt/weight search against these labels.

| Artifact | Configuration | N | Pool recall | Top-1 | Top-3 | Official score /75 |
|---|---|---:|---:|---:|---:|---:|
| title | lexical local | 12 | 58.3% | 8.3% | 16.7% | 8.3 |
| title | rrf-1 local | 12 | 66.7% | 8.3% | 8.3% | 6.2 |
| title | rrf-3 local | 12 | 58.3% | 8.3% | 16.7% | 8.3 |
| title | union local | 12 | 66.7% | 8.3% | 16.7% | 8.3 |
| title | Union + GPT-OSS 120B | 12 | 66.7% | 41.7% | 41.7% | 31.2 |
| enriched | lexical local | 12 | 75.0% | 41.7% | 41.7% | 31.2 |
| enriched | rrf-1 local | 12 | 91.7% | 41.7% | 41.7% | 31.2 |
| enriched | rrf-3 local | 12 | 75.0% | 33.3% | 50.0% | 29.2 |
| enriched | union local | 12 | 91.7% | 41.7% | 41.7% | 31.2 |
| enriched | Union + GPT-OSS 120B | 12 | 91.7% | 66.7% | 75.0% | 52.1 |

All 24 hosted dev requests returned validated rankings, with zero fallback, missing IDs, invalid codes or duplicates. Clinical contexts use equal-weight fusion scores as hints; the independent local fallback uses the measured artifact-specific RRF weights. Candidate pool and lexical ordering are identical to the evaluated union.

| Artifact | Prompt tokens | Output tokens incl. reasoning | Conservative estimated cost | Estimated 300-note cost | p50 / p95 ms | Fallback |
|---|---:|---:|---:|---:|---:|---:|
| title | 38,004 | 1,897 | $0.013888 | $0.347 | 931.09 / 1808.48 | 0.0% |
| enriched | 59,357 | 1,546 | $0.020685 | $0.517 | 1351.61 / 2877.55 | 0.0% |

Costs use verified Groq standard prices without cache discounts and extrapolate sample usage linearly. They are not observed 300-note spend and do not establish OpenAI/Anthropic usage. Latency includes CPU retrieval, context assembly and the hosted request, but excludes model loading and the explicit 30-second title / 40-second enriched evaluation pacing. The observed 8,000-token/minute Groq account limit would constrain a large run; Groq is not a grading runtime dependency. For allowed providers, the independent byte-bound reservation estimates above stay below the assessment budget.

### Per-note findings

On the title sample, clinical ranking added top-three hits for `dev-003`, `dev-005` and `dev-007` relative to lexical, with no lost lexical top-three hits. Four misses had no gold in the union (`dev-002`, `dev-006`, `dev-008`, `dev-012`); three were ranking failures despite available gold (`dev-001`, `dev-004`, `dev-010`).

On the enriched sample, it added top-three hits for `dev-002`, `dev-006`, `dev-010` and `dev-012`, with no lost lexical hits. The remaining retrieval miss was `dev-003`, and ranking misses were `dev-001` and `dev-014`. These IDs diagnose a fixed measured sample, not inference-time lookup rules.

## Independent synthetic examples

The six examples live in `tests/fixtures/clinical_examples.jsonl`, separately from dev data, with release-qualified WHO URI, fetched timestamp, title and label rationale. A fresh-context reviewer checked labels against the supplied taxonomy and cached WHO definitions, exclusions and hierarchy. They cover specified and unspecified migraine, negation, Spanish tension-type headache, suspected etiology without an established disease, unrelated thyroid history, and unspecified hypothyroidism. They are not human-validated clinical cases and do not establish broad generalization.

| Artifact | Ranker | N | Pool recall | Top-1 | Top-3 | Fallback |
|---|---|---:|---:|---:|---:|---:|
| title | lexical-1 | 6 | 100.0% | 50.0% | 50.0% | 0.0% |
| title | hybrid-1 | 6 | 100.0% | 33.3% | 66.7% | 0.0% |
| title | hybrid-3 | 6 | 100.0% | 33.3% | 66.7% | 0.0% |
| title | union-1 | 6 | 100.0% | 50.0% | 50.0% | 0.0% |
| title | groq | 6 | 100.0% | 83.3% | 83.3% | 0.0% |
| enriched | lexical-1 | 6 | 83.3% | 33.3% | 50.0% | 0.0% |
| enriched | hybrid-1 | 6 | 83.3% | 33.3% | 66.7% | 0.0% |
| enriched | hybrid-3 | 6 | 83.3% | 33.3% | 66.7% | 0.0% |
| enriched | union-1 | 6 | 83.3% | 33.3% | 50.0% | 0.0% |
| enriched | groq | 6 | 83.3% | 83.3% | 83.3% | 0.0% |

Both six-note hosted runs returned validated outputs for every case. Title-only missed the aura-specificity case: it selected parent `8A80.1` despite `8A80.1Z` being candidate rank 4. Enriched missed the uncertain-cough case: `MD12` was absent from its union, and the model selected `SA7Z`. This separates a clinical specificity error from an upstream retrieval miss. The prompt was not tuned repeatedly against these six labels.

The final enriched synthetic run used six distinct credentials from the ten-key validated pool. One shared ledger recorded six requests, 27,857 input tokens and 678 output tokens, estimated at $0.009674 without cache discounts. Round-robin authentication headers and wraparound are also verified using the actual OpenAI SDK over a mocked HTTP transport.

## Verification and remaining limits

- The final 42-test suite passed on Python 3.14. Targeted checks covered empty semantic fallback, completion-after-validation, union preservation, weighted fusion, output validation, timeout/budget/deadline limits, proxy transport, key rotation and consistent local fallback.
- All 360 historical candidate lists matched exactly. The supplied data and official scorer are unchanged. The full 60-note comparisons and paired 12-note hosted predictions were checked with the official scorer, with zero missing/invalid/duplicate predictions. All 36 hosted clinical evaluation requests succeeded without fallback.
- The actual offline CLI produced all 60 title predictions with socket connections blocked and scored 20.0/75. Actual SDK calls through an unreachable local proxy fell back for all 60 notes on each artifact, preserving scores 20.0 and 38.7. Three attempted calls were conservatively reserved before the circuit disabled further calls.
- `uv lock --check` and `uv sync --locked --all-packages` passed. Wheel build/readback confirmed the prompt, candidate SQL and encoder are packaged. Local documentation links passed. Relevant Ruff checks and formatting passed. Repository-wide checks still report only the unchanged official scorer's original FURB122 and formatting issue.
- Compose configuration validation passed. Docker image build/run was not performed in this phase, as explicitly requested. Earlier image results remain historical; this phase's runtime changes need a clean-clone image check before submission.
- OpenAI/Anthropic published model IDs and pricing were verified, but live allowed-provider calls through a real grading proxy remain unverified without their credentials. Groq results are development-only. The enriched artifact remains local, and its score must not be presented as a clean-clone submission score.

No FAISS, VSS, NPU tuning, cross-encoder, agent framework or extra model loop was added. Remaining accuracy risks include missing candidates, parent/residual specificity and the narrow hosted sample. Hidden accuracy is unmeasured.
