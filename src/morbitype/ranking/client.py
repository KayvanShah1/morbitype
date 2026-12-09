"""Single-request clinical ranking with validated outputs and one run-level budget."""

import json
from time import monotonic

import anthropic
import httpx
import openai
from pydantic import BaseModel, ConfigDict, Field

from morbitype.ranking.context import SYSTEM_PROMPT, prepare_prompt
from morbitype.settings import GroqSettings, RankerSettings

MODELS = {"openai": "gpt-6-luna", "anthropic": "claude-haiku-5-5", "groq-dev": "openai/gpt-oss-120b"}
# Verified 2026-12-10. USD per million tokens, no cache discounts assumed.
OUTPUT_PRICE = 0.50
RESERVED_INPUT_PRICE = 0.125  # Also covers a standard short-lived cache write.


class RankedCodes(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    codes: list[str] = Field(max_length=3)


def validate_ranking(payload: dict, allowed: set[str]) -> list[str]:
    parsed = RankedCodes.model_validate(payload)
    codes = list(dict.fromkeys(code.strip().upper() for code in parsed.codes))
    if not codes or any(code not in allowed for code in codes):
        raise ValueError("Ranking contains no valid candidate selection")
    return codes


class ClinicalRanker:
    """Own provider connection, conservative reservations, usage and failure state."""

    def __init__(self, config: RankerSettings, *, enabled: bool = True, development: GroqSettings | None = None):
        self.config = config
        self.started = monotonic()
        self.spent_usd = 0.0
        self.input_tokens = self.output_tokens = self.requests = self.successes = 0
        self.failures = 0
        self.disabled_reason = None
        self.provider = None
        self.client = None
        self.groq_keys = []
        self.key_slots_used = set()
        self.input_price = RESERVED_INPUT_PRICE
        self.output_price = OUTPUT_PRICE
        if not enabled:
            self.disabled_reason = "offline"
            return
        if development is not None:
            self.provider = "groq-dev"
            self.input_price, self.output_price = 0.33, 0.71  # Verified Groq model card, 2026-12-10.
            if not development.api_keys:
                self.disabled_reason = "no_key"
                return
            self.groq_keys = list(development.api_keys)
            try:
                self.client = openai.OpenAI(
                    api_key=development.api_keys[0].get_secret_value(),
                    base_url=development.base_url,
                    timeout=config.timeout_seconds,
                    max_retries=0,
                )
            except (ValueError, ImportError, OSError, httpx.InvalidURL):
                self.disabled_reason = "transport_unavailable"
            return
        for provider in ("openai", "anthropic"):
            key = getattr(config, f"{provider}_api_key")
            if config.provider in ("auto", provider) and key and key.get_secret_value():
                self.provider = provider
                sdk = openai.OpenAI if provider == "openai" else anthropic.Anthropic
                try:
                    self.client = sdk(
                        api_key=key.get_secret_value(),
                        base_url="https://api.openai.com/v1" if provider == "openai" else "https://api.anthropic.com",
                        timeout=config.timeout_seconds,
                        max_retries=0,
                    )
                except ValueError, ImportError, OSError, httpx.InvalidURL:
                    self.disabled_reason = "transport_unavailable"
                    return
                break
        if self.client is None:
            self.disabled_reason = "no_key"

    def close(self):
        if self.client is not None:
            self.client.close()

    def report(self) -> dict:
        return {
            "provider": self.provider,
            "model": MODELS.get(self.provider),
            "requests": self.requests,
            "successes": self.successes,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "charged_or_reserved_usd": round(self.spent_usd, 6),
            "disabled_reason": self.disabled_reason,
            **(
                {"credential_slots": len(self.groq_keys), "credential_slots_used": len(self.key_slots_used)}
                if self.provider == "groq-dev"
                else {}
            ),
        }

    def rank(self, note: str, context: list[dict]) -> tuple[list[str] | None, str]:
        if self.disabled_reason:
            return None, self.disabled_reason
        if monotonic() - self.started + self.config.timeout_seconds > self.config.deadline_seconds:
            self.disabled_reason = "deadline"
            return None, "deadline"
        allowed = {item["code"] for item in context}
        schema = RankedCodes.model_json_schema()
        schema["properties"]["codes"]["items"]["enum"] = sorted(allowed)
        prepared = prepare_prompt(note, context, schema, self.config.max_input_bytes)
        if prepared is None:
            return None, "context_limit"
        prompt, input_bound = prepared
        reservation = (input_bound * self.input_price + self.config.max_output_tokens * self.output_price) / 1e6
        if self.spent_usd + reservation > self.config.budget_usd:
            self.disabled_reason = "budget"
            return None, "budget"
        self.spent_usd += reservation
        self.requests += 1
        try:
            if self.provider == "groq-dev":
                slot = (self.requests - 1) % len(self.groq_keys)
                self.client.api_key = self.groq_keys[slot].get_secret_value()
                self.key_slots_used.add(slot)
            if self.provider in {"openai", "groq-dev"}:
                response = self.client.chat.completions.create(
                    model=MODELS[self.provider],
                    reasoning_effort="none" if self.provider == "openai" else "low",
                    messages=[{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
                    response_format={
                        "type": "json_schema",
                        "json_schema": {"name": "clinical_codes", "strict": True, "schema": schema},
                    },
                    max_completion_tokens=self.config.max_output_tokens,
                )
                usage = response.usage
                if usage is None:
                    raise ValueError("Missing token usage")
                input_tokens, output_tokens = usage.prompt_tokens, usage.completion_tokens
                message = response.choices[0]
                payload = message.message.content or "{}" if message.finish_reason == "stop" else "{}"
            else:
                response = self.client.messages.create(
                    model=MODELS[self.provider],
                    max_tokens=self.config.max_output_tokens,
                    system=SYSTEM_PROMPT,
                    messages=[{"role": "user", "content": prompt}],
                    thinking={"type": "disabled"},
                    tools=[
                        {
                            "name": "clinical_codes",
                            "description": "Select supported ICD-11 candidate codes",
                            "input_schema": schema,
                        }
                    ],
                    tool_choice={"type": "tool", "name": "clinical_codes"},
                )
                usage = response.usage
                input_tokens = (
                    usage.input_tokens + (usage.cache_creation_input_tokens or 0) + (usage.cache_read_input_tokens or 0)
                )
                output_tokens = usage.output_tokens
                payload = next((block.input for block in response.content if block.type == "tool_use"), {})
                if response.stop_reason != "tool_use":
                    payload = {}
            self.input_tokens += input_tokens
            self.output_tokens += output_tokens
            actual_upper_cost = (input_tokens * self.input_price + output_tokens * self.output_price) / 1e6
            self.spent_usd += actual_upper_cost - reservation
            if input_tokens > input_bound or output_tokens > self.config.max_output_tokens:
                self.disabled_reason = "usage_bound"
            if isinstance(payload, str):
                payload = json.loads(payload)
            codes = validate_ranking(payload, allowed)
            self.successes += 1
            return codes, "ranked"
        except (openai.APIError, anthropic.APIError, ValueError, KeyError, IndexError, TypeError) as error:
            # Never log SDK errors: their text may include request data. Unknown usage keeps its reservation.
            self.failures += 1
            if isinstance(error, (openai.AuthenticationError, anthropic.AuthenticationError)) or self.failures >= 3:
                self.disabled_reason = "provider_failed"
            return None, "api_or_response_error"
