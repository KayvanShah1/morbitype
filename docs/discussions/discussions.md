# Engineering discussions and alternatives

Date: 2026-12-09. This is a synthesis of project discussion, not a record of measured experiments or a replacement for [DECISIONS.md](../DECISIONS.md). User preferences and proposed choices are distinguished below. The [brief](../BRIEF.md) and [scorer](../../scripts/score.py) govern the assessment.

## Context and direction

Morbitype is an ICD-11 coding assistant, named as a standalone project rather than a take-home. The user wants to finish today, with minimal implementation first and selective improvements. The focus is the score; preserve real commit history and submission requirements. A requested extension to Dec 11 was not confirmed in the email previously reviewed; verify deadline separately rather than treating it as granted.

The user has selected a uv workspace with a separate data_integration package and src layout, has WHO API credentials and reports a client, wants FAISS or Chroma for retrieval, and has Intel NPU hardware. No pushed WHO client, model, index or scoring implementation was observed at the snapshot.

## Options considered

See [DuckDB 2.0, FTS and VSS — detailed Q&A](duckdb.md) for the unified embedded database alternative, SQL examples, and SVG/Mermaid comparisons. DuckDB 2.0 is now selected as the persistent knowledge base; native exact retrieval is the proposed default, FAISS optional, and VSS deferred. The original alternatives remain for comparison.

| Topic | Options discussed | Current working hypothesis / condition |
|---|---|---|
| Packaging | Hatchling vs uv_build; flat vs src | Retain current uv_build/src/workspace. Python 3.14 only if dependency wheels work; otherwise align all workspace Python constraints and lock to supported 3.12/3.13. |
| Data source | Titles only, WHO hosted API, WHO local Docker, external datasets | Baseline titles immediately; use existing WHO credentials/client for version 2026-01 enrichment. Local WHO container alternative if hosted ingestion fails. Licensing and completeness are open. |
| Retrieval | DuckDB FTS/native exact; optional FAISS or VSS; BM25S, Chroma, NumPy | User selected DuckDB 2.0. Start FTS + native exact cosine + RRF. FAISS IndexFlatIP can be built from stored vectors at startup if measured benefit; defer VSS. Historical BM25S and Chroma alternatives retained in the Q&A. |
| Embeddings | multilingual E5 small/base, BGE-M3, SapBERT, MedCPT, Qwen3 | E5 small is proposed CPU-friendly multilingual baseline. Biomedical models may improve terminology but are often English-centric or trained for other tasks; compare only if recall fails. BGE-M3 sparse/dense or Qwen3 optional, heavier. |
| Reranking | RRF, dedicated cross-encoder, LLM | RRF is fusion, not semantic reranking. Single structured LLM ranking proposed after retrieval; BGE reranker v2 M3, MiniLM or MedCPT only if improvement is measurable. Cross-encoder relevance is not equivalent to correct primary diagnosis. |
| LLM development | Groq GPT-OSS 120B/20B, Gemini Flash/Flash-Lite, Vertex | Groq free tier or Gemini development-only, use appropriately de-identified/synthetic notes; confirm current quotas and models. No free-tier provider is promised. |
| LLM grading | Direct OpenAI/Anthropic | Select a currently available inexpensive model after official price/access verification and small test. No unverified model identifiers or prices treated as fixed. $1 for 300 notes across providers. |
| SDK | OpenAI SDK, Agents SDK, PydanticAI, Google Gen AI, ADK, Vertex | Direct SDK is simplest; typed schema. Agents SDK or PydanticAI only if bounded tool use proves useful. Google tools cannot bypass runtime provider restrictions. |
| Tools | Search, details, hierarchy, validate | Plain local functions first; optional model-callable interfaces after recall analysis. WHO API calls only in ingestion/build. |
| Hardware | PyTorch CPU, OpenVINO CPU/GPU/NPU, ONNX | Intel NPU is optional local optimization. Verify inference and benchmark; CPU required in grading. Do not spend submission time debugging unsupported shapes. |
| Evaluation | Official scorer, recall@k, independent cases, large ablations | Minimal comparisons of baseline vs selected improvements, no extensive ablation. Use held-out verified cases across chapters/languages; not dev-label lookup or fabricated accuracy. |

## Reusable engineering patterns

- [SettleSentry parser factory](https://github.com/KayvanShah1/settlesentry-payment-collection-agent/blob/main/settlesentry/src/settlesentry/agent/parsing/factory.py): deterministic-first fallback and optional LLM enhancement. Transfer pattern, not payment-specific logic or OpenRouter provider.
- [Vivi telemetry](https://github.com/KayvanShah1/conversational-commercial-vehicle-search/blob/main/agents/src/vehicle_search_agent/runner/telemetry.py): token usage and model-specific cost computation; replace old prices and reserve budget before requests.
- [Vivi ranking](https://github.com/KayvanShah1/conversational-commercial-vehicle-search/blob/main/agents/src/vehicle_search_agent/search/ranking.py): separate candidate search and ranking; do not copy vehicle weights.
- [Vivi Dockerfile](https://github.com/KayvanShah1/conversational-commercial-vehicle-search/blob/main/Dockerfile): uv locked multi-stage build; remove web app/workspace-specific pieces not needed for inference.
- [VirtuTA retrieval](https://github.com/KayvanShah1/VirtuTA/blob/main/data_ingestion/vector_search.py): retrieval-to-grounded-context pattern; do not carry runtime Atlas, Vertex or LangChain dependencies.
- Prior discussions: USC ISI structure-aware retrieval and thresholds, semantic cache exact cosine, Mercor reproducible evaluation. These were not independently re-inspected for this document. Do not import confidential employer/client code.

## Optional bounded tool calling

![Bounded tool-assisted coding workflow](diagrams/tool-calling-workflow.svg)

This is a deferred alternative to the single-call baseline, not a requirement. Local tools operate on packaged taxonomy and indexes; introduce additional calls only after recall and ranking evaluation.

## Failure-driven choices

```mermaid
flowchart TD
  A["Measure baseline and inspect misses"] --> B{"Gold in shortlist?"}
  B -->|No| C["Improve enrichment, query or retrieval"]
  B -->|Yes| D{"Gold at rank one?"}
  D -->|No| E["Improve diagnosis-aware ranking or specificity"]
  D -->|Yes| F["Check generalisation, budget and runtime"]
  C --> A
  E --> A
  F --> G{"Meets delivery contract?"}
  G -->|No| H["Fix packaging, coverage or cap handling"]
  G -->|Yes| I["Freeze and submit"]
  H --> F
```

## Sources to verify as implementation proceeds

- [WHO ICD API](https://icd.who.int/icdapi/), [schema](https://icd.who.int/docs/icd-api/ICD-schema/), [local Docker](https://icd.who.int/docs/icd-api/ICDAPI-DockerContainer/), [licence](https://icd.who.int/docs/icd-api/license/).
- [Multilingual E5 small](https://huggingface.co/intfloat/multilingual-e5-small), [BGE-M3](https://huggingface.co/BAAI/bge-m3), [BGE reranker](https://huggingface.co/BAAI/bge-reranker-v2-m3), [MedCPT](https://huggingface.co/ncbi/MedCPT-Cross-Encoder).
- [FAISS](https://github.com/facebookresearch/faiss), [BM25S](https://github.com/xhluca/bm25s), [OpenVINO](https://docs.openvino.ai/).
- [OpenAI pricing](https://openai.com/api/pricing/), [Anthropic pricing](https://docs.anthropic.com/en/docs/about-claude/pricing), [Groq rate limits](https://console.groq.com/docs/rate-limits).
- Third-party ICD vignette/CIEL/MAX-EVAL-11 and ICD-10 clinical note datasets were suggested earlier, not validated. Do not rely on them unless access, licence, coding version and label quality are verified. Prefer small independent cases today.

## Open questions

Which WHO fields are actually populated across the release? Does the enrichment licence allow distribution in a bundle? Does full-note retrieval miss explicit diagnoses? Which locally executable model fits CPU time and yields multilingual recall? Which affordable grading model is accessible? Do optional LLM/cross-encoder stages beat the local baseline? What can be completed before confirmed deadline? These are experiment questions, not settled decisions.
