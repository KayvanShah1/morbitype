"""Fetch clinical metadata and serialize bounded model context."""

import json
from dataclasses import asdict
from importlib.resources import files

from morbitype.retrieval import Candidate
from morbitype.sql_templates import load_queries

_SQL = load_queries("morbitype", "candidates.sql.jinja")
SYSTEM_PROMPT = files("morbitype").joinpath("prompts/clinical.txt").read_text(encoding="utf-8")


def candidate_context(connection, candidates: list[Candidate], *, detail_chars: int = 160) -> list[dict]:
    """Fetch available metadata for the entire pool in one bound SQL query."""
    cursor = connection.execute(_SQL.metadata, [[candidate.code for candidate in candidates]])
    columns = [column[0] for column in cursor.description]
    metadata = {row[0]: dict(zip(columns, row, strict=True)) for row in cursor.fetchall()}
    context = []
    for candidate in candidates:
        item = metadata[candidate.code]
        for field in ("definition", "long_definition", "coding_note"):
            if item[field]:
                item[field] = item[field][:detail_chars]
        # Keep each term kind, including exclusions, even when synonyms are numerous.
        terms = item.pop("terms") or []
        for kind in ("inclusion", "exclusion", "synonym", "indexTerm"):
            labels = [term["label"][:detail_chars] for term in terms if term["kind"] == kind][:2]
            if labels:
                item[kind] = labels
        for field in ("parents", "children"):
            item[field] = (item[field] or [])[:3]
        item.update(asdict(candidate))
        for field in ("lexical_score", "semantic_score", "fusion_score"):
            if item[field] is not None:
                item[field] = round(item[field], 6)
        context.append({key: value for key, value in item.items() if value is not None and value != []})
    return context


def prepare_prompt(note: str, context: list[dict], schema: dict, max_input_bytes: int) -> tuple[str, int] | None:
    """Reduce optional detail, keeping the original note and all candidate codes."""
    # Compact metadata progressively, preserving every candidate and the original note.
    for chars in (160, 80, 32, 0):
        compact = []
        for candidate in context:
            item = dict(candidate)
            if chars == 0:
                # Last resort: retain every code, full title, URI and retrieval ranks.
                item = {
                    key: value
                    for key, value in item.items()
                    if key
                    in {"code", "title", "uri", "leaf", "residual", "unspecified", "lexical_rank", "semantic_rank"}
                }
                compact.append(item)
                continue
            for field in ("definition", "long_definition", "coding_note"):
                if item.get(field):
                    item[field] = item[field][:chars]
            for field in ("inclusion", "exclusion", "synonym", "indexTerm"):
                if item.get(field):
                    item[field] = [label[:chars] for label in item[field]][: 1 if chars == 32 else 2]
            if chars == 32:
                for field in ("long_definition", "synonym", "indexTerm", "children"):
                    item.pop(field, None)
            for field in ("parents", "children"):
                if item.get(field):
                    item[field] = [
                        {
                            key: value
                            for key, value in relative.items()
                            if value is not None
                        }
                        for relative in item[field][: 1 if chars == 32 else 3]
                    ]
            compact.append(item)
        columns = list(dict.fromkeys(key for item in compact for key in item))
        prompt = json.dumps(
            {
                "note": note,
                "candidate_fields": columns,
                "candidates": [[item.get(field) for field in columns] for item in compact],
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        # UTF-8 byte count bounds text tokens; reserve extra schema/framing tokens.
        input_bound = len((SYSTEM_PROMPT + prompt + json.dumps(schema)).encode("utf-8")) + 2048
        if input_bound <= max_input_bytes:
            break
    if input_bound > max_input_bytes:
        return None
    return prompt, input_bound
