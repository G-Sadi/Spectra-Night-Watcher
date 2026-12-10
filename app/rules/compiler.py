from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from typing import Any

from google import genai
from google.genai import types

from app.api.errors import CompilationFailedError
from app.config import settings
from app.rules.keywords import ALL_KEYWORDS
from app.rules.models import CompiledRule, ConditionNode, extract_keywords, parse_ast

logger = logging.getLogger("night_watch")
_TEXT_CACHE: dict[str, tuple[ConditionNode, dict[str, Any]]] = {}


def _normalize_upper(val: Any) -> str | None:
    if not isinstance(val, str):
        return None
    cleaned = val.strip().upper()
    return cleaned or None


def _unpack_compiled_payload(data: dict[str, Any]) -> tuple[ConditionNode, dict[str, Any]]:
    if "condition" in data and isinstance(data["condition"], dict):
        node = parse_ast(data["condition"])
        raw_action = data.get("action") if data.get("action") is not None else data.get("decision")
        raw_reason = data.get("reason_code") if data.get("reason_code") is not None else data.get("reason")
        meta = {
            "action": _normalize_upper(raw_action),
            "reason_code": _normalize_upper(raw_reason),
            "stop": bool(data.get("stop", False)),
            "freeze": bool(data.get("freeze", False)),
        }
        return node, meta
    return parse_ast(data), {}


def cache_compiled_text(text: str, ast_dict: dict[str, Any]) -> ConditionNode:
    """Pre-populate the text-hash cache for deterministic testing and replay."""
    node, meta = _unpack_compiled_payload(ast_dict)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    _TEXT_CACHE[digest] = (node, meta)
    return node


def clear_compile_cache() -> None:
    _TEXT_CACHE.clear()


def _build_system_prompt() -> str:
    kw_list = "\n".join(f"- {kw}" for kw in sorted(ALL_KEYWORDS))
    return (
        "You are a compiler that translates banking fraud rule text into a strict JSON object.\n"
        "Return ONLY valid JSON with this top-level schema:\n"
        "{\n"
        '  "condition": <node>,\n'
        '  "action": "APPROVE" | "HOLD" | "DECLINE",\n'
        '  "reason_code": "<UPPER_SNAKE_CASE_REASON>",\n'
        '  "stop": <boolean>,\n'
        '  "freeze": <boolean>\n'
        "}\n\n"
        "Where <node> matches one of:\n"
        '1) {"all": [<node>, ...]}\n'
        '2) {"any": [<node>, ...]}\n'
        '3) {"not": <node>}\n'
        '4) {"field": "<keyword>", "op": "<op>", "value": <json_value>}\n\n'
        "Rules for action/reason_code/stop/freeze:\n"
        "- action: DECLINE, HOLD, or APPROVE as stated in the rule.\n"
        "- reason_code: concise UPPER_SNAKE_CASE code matching the rule's stated reason (e.g. ACCOUNT_TAKEOVER, CONFIRMED_FRAUD_PAYEE, HIGH_AMOUNT, VELOCITY, SUSPICIOUS_MEMO).\n"
        "- stop: true if the rule says not to check further rules / stop evaluating, else false.\n"
        "- freeze: true if the rule says to freeze the account, else false.\n\n"
        "Allowed operators (<op>):\n"
        "- eq, neq (exact typed equality)\n"
        "- gt, gte, lt, lte (integer comparisons)\n"
        "- in, not_in (array membership)\n"
        "- contains_any (case-insensitive substring match against string array)\n"
        "- is_missing (value: true)\n\n"
        "Allowed keywords (<keyword>):\n"
        f"{kw_list}\n\n"
        "Keyword hints:\n"
        "- Use `counterparty.is_new` (eq true) when a rule checks if a payee has never been paid before / is a new payee.\n"
    )


async def _compile_one(client: genai.Client | None, rule: dict[str, Any]) -> CompiledRule:
    rule_id: str = rule["id"]
    text: str = rule["text"]
    text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()

    cached = _TEXT_CACHE.get(text_hash)
    if cached is None:
        if client is None:
            logger.error("Rule compilation failed for rule %s: missing GEMINI_API_KEY/GOOGLE_API_KEY", rule_id)
            raise CompilationFailedError("GEMINI_API_KEY is not configured")

        cfg = types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type="application/json",
            system_instruction=_build_system_prompt(),
        )
        model_name = settings.gemini_model or "gemini-3.5-flash-lite"
        timeout_s = max(settings.compile_timeout_s, 6.5)
        retries = max(settings.compile_retries, 1)
        last_exc: Exception | None = None
        node: ConditionNode | None = None
        meta: dict[str, Any] = {}
        for attempt in range(retries + 1):
            try:
                resp = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=model_name,
                        contents=text,
                        config=cfg,
                    ),
                    timeout=timeout_s,
                )
                ast_dict = json.loads(resp.text)
                node, meta = _unpack_compiled_payload(ast_dict)
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                if attempt < retries:
                    await asyncio.sleep(0.3)
                else:
                    logger.exception("Rule compilation failed for rule %s", rule_id)

        if last_exc is not None or node is None:
            raise CompilationFailedError(f"Failed compiling rule {rule_id}: {last_exc}") from last_exc

        _TEXT_CACHE[text_hash] = (node, meta)
    else:
        node, meta = cached

    raw_action = rule.get("action") or rule.get("decision") or meta.get("action") or "HOLD"
    raw_reason = rule.get("reason_code") or rule.get("reason") or meta.get("reason_code") or "RULE_MATCHED"
    action = _normalize_upper(raw_action) or "HOLD"
    reason_code = _normalize_upper(raw_reason) or "RULE_MATCHED"
    stop = bool(rule["stop"]) if rule.get("stop") is not None else bool(meta.get("stop", False))
    freeze = bool(rule["freeze"]) if rule.get("freeze") is not None else bool(meta.get("freeze", False))

    return CompiledRule(
        id=rule_id,
        priority=rule["priority"],
        enabled=rule["enabled"],
        action=action,
        reason_code=reason_code,
        condition=node,
        referenced_keywords=extract_keywords(node),
        stop=stop,
        freeze=freeze,
    )


async def compile_ruleset(rules: list[dict[str, Any]]) -> list[CompiledRule]:
    if not rules:
        return []
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or settings.gemini_api_key
    client = genai.Client(api_key=api_key) if api_key else None
    return list(await asyncio.gather(*(_compile_one(client, r) for r in rules)))
