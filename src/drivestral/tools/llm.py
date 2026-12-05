"""Traced Mistral calls with forced function calling (structured JSON out).

Every call is a Langfuse `generation` with the real token usage returned by the
API and a cost computed from the configured per-million-token prices.
If MISTRAL_API_KEY is missing or the call fails, the caller's deterministic
fallback is used and the result is flagged `source="fallback"` (never silent).
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

from drivestral.tools import tracing

log = logging.getLogger(__name__)

ORCHESTRATOR_MODEL = os.getenv("MISTRAL_MODEL", "mistral-large-4")
AGENT_MODEL = os.getenv("MISTRAL_AGENT_MODEL", ORCHESTRATOR_MODEL)
# USD per 1M tokens; override in .env with the event's price sheet.
REASONING_EFFORT = os.getenv("MISTRAL_REASONING_EFFORT", "low")
PRICE_IN = float(os.getenv("MISTRAL_PRICE_INPUT_PER_M", "0.5"))
PRICE_OUT = float(os.getenv("MISTRAL_PRICE_OUTPUT_PER_M", "1.5"))

_client = None


@dataclass
class LLMResult:
    args: dict[str, Any]
    source: str                 # "mistral" | "fallback"
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0
    error: str | None = None
    reasoning: str = ""         # the model's thinking, shown as "Thought for X s" in the UI
    raw: dict = field(default_factory=dict)


def available() -> bool:
    return bool(os.getenv("MISTRAL_API_KEY"))


def _mistral():
    global _client
    if _client is None:
        from mistralai.client import Mistral

        _client = Mistral(api_key=os.environ["MISTRAL_API_KEY"], timeout_ms=60_000)
    return _client


def call_tool(
    *,
    name: str,
    system: str,
    user: str,
    tool_name: str,
    tool_description: str,
    parameters: dict[str, Any],
    fallback: dict[str, Any],
    model: str | None = None,
    temperature: float = 0.2,
) -> LLMResult:
    """Ask the model to answer by calling exactly one function; return its arguments."""
    model = model or AGENT_MODEL
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    tool = {"type": "function", "function": {
        "name": tool_name, "description": tool_description, "parameters": parameters}}

    with tracing.observe(name, as_type="generation", model=model, input=messages,
                         model_parameters={"temperature": temperature, "tool_choice": "any"},
                         metadata={"tool": tool_name}) as gen:
        if not available():
            gen.update(output=fallback, level="WARNING",
                       status_message="MISTRAL_API_KEY missing: deterministic fallback")
            return LLMResult(args=fallback, source="fallback", model="none",
                             error="MISTRAL_API_KEY missing")
        started = time.perf_counter()
        try:
            res = _mistral().chat.complete(
                model=model, messages=messages, tools=[tool], tool_choice="any",
                temperature=temperature, max_tokens=6000, reasoning_effort=REASONING_EFFORT,
            )
            msg = res.choices[0].message
            reasoning = _thinking(msg.content)
            calls = msg.tool_calls or []
            if not calls:
                raise ValueError(f"model returned no tool call: {str(msg.content)[:200]}")
            raw_args = calls[0].function.arguments
            args = raw_args if isinstance(raw_args, dict) else json.loads(raw_args)
            usage = res.usage
            tin, tout = int(usage.prompt_tokens or 0), int(usage.completion_tokens or 0)
            cost_in, cost_out = tin * PRICE_IN / 1e6, tout * PRICE_OUT / 1e6
            gen.update(
                output={"arguments": args, "reasoning": reasoning[:4000]} if reasoning else args, model=res.model or model,
                usage_details={"input": tin, "output": tout},
                cost_details={"input": cost_in, "output": cost_out},
            )
            return LLMResult(args=args, source="mistral", model=res.model or model,
                             input_tokens=tin, output_tokens=tout,
                             cost_usd=cost_in + cost_out, reasoning=reasoning,
                             latency_s=round(time.perf_counter() - started, 2))
        except Exception as exc:  # noqa: BLE001 - degrade to the deterministic path
            log.warning("%s failed, using fallback: %s", name, exc)
            gen.update(output=fallback, level="ERROR", status_message=str(exc)[:500])
            return LLMResult(args=fallback, source="fallback", model=model, error=str(exc)[:500],
                             latency_s=round(time.perf_counter() - started, 2))


def _thinking(content) -> str:
    """Concatenate ThinkChunk text from a reasoning model's message content."""
    if not content or isinstance(content, str):
        return ""
    out = []
    for chunk in content:
        for t in getattr(chunk, "thinking", None) or []:
            text = getattr(t, "text", None)
            if text:
                out.append(text)
    return "\n".join(out).strip()
