# Clinical ranking milestone

Implementation started 2026-12-10. Historical retrieval artifacts and all 360 historical candidate rankings are preserved. The current evaluator is `scripts/evaluate_retrieval.py`; the official scorer and supplied datasets remain unchanged.

The full local retrieval comparison is complete. A balanced 12-note Groq GPT-OSS comparison is running with 30-second evaluation pacing because the account reports 8,000 tokens/minute. Six synthetic cases were checked independently against the supplied taxonomy and cached, versioned WHO metadata. These cases are a narrow smoke set, not human clinical validation or a hidden-score estimate.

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
