from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any

from google import genai
from google.genai import types

from app.api.errors import CompilationFailedError
from app.config import settings
from app.rules.keywords import ALL_KEYWORDS
from app.rules.models import CompiledRule, ConditionNode, extract_keywords, parse_ast

_TEXT_CACHE: dict[str, ConditionNode] = {}


def cache_compiled_text(text: str, ast_dict: dict[str, Any]) -> ConditionNode:
    """Pre-populate the text-hash cache for deterministic testing and replay."""
    node = parse_ast(ast_dict)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    _TEXT_CACHE[digest] = node
    return node


def clear_compile_cache() -> None:
    _TEXT_CACHE.clear()


def _build_system_prompt() -> str:
    kw_list = "\n".join(f"- {kw}" for kw in sorted(ALL_KEYWORDS))
    return (
        "You are a compiler that translates banking fraud rule text into a strict JSON AST.\n"
        "Return ONLY valid JSON matching one of:\n"
        '1) {"all": [<node>, ...]}\n'
        '2) {"any": [<node>, ...]}\n'
        '3) {"not": <node>}\n'
        '4) {"field": "<keyword>", "op": "<op>", "value": <json_value>}\n\n'
        "Allowed operators (<op>):\n"
        "- eq, neq (exact typed equality)\n"
        "- gt, gte, lt, lte (integer comparisons)\n"
        "- in, not_in (array membership)\n"
        "- contains_any (case-insensitive substring match against string array)\n"
        "- is_missing (value: true)\n\n"
        "Allowed keywords (<keyword>):\n"
        f"{kw_list}\n"
    )


async def _compile_one(client: genai.Client | None, rule: dict[str, Any]) -> CompiledRule:
    text: str = rule["text"]
    text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()

    node = _TEXT_CACHE.get(text_hash)
    if node is None:
        if client is None:
            raise CompilationFailedError("GEMINI_API_KEY is not configured")

        cfg = types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type="application/json",
            system_instruction=_build_system_prompt(),
        )
        last_exc: Exception | None = None
        for _attempt in range(settings.compile_retries + 1):
            try:
                resp = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=settings.gemini_model,
                        contents=text,
                        config=cfg,
                    ),
                    timeout=settings.compile_timeout_s,
                )
                ast_dict = json.loads(resp.text)
                node = parse_ast(ast_dict)
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc

        if last_exc is not None or node is None:
            raise CompilationFailedError(f"Failed compiling rule {rule['id']}: {last_exc}") from last_exc

        _TEXT_CACHE[text_hash] = node

    return CompiledRule(
        id=rule["id"],
        priority=rule["priority"],
        enabled=rule["enabled"],
        action=rule["action"],
        reason_code=rule["reason_code"],
        condition=node,
        referenced_keywords=extract_keywords(node),
        stop=bool(rule.get("stop", False)),
        freeze=bool(rule.get("freeze", False)),
    )


async def compile_ruleset(rules: list[dict[str, Any]]) -> list[CompiledRule]:
    if not rules:
        return []
    client = genai.Client(api_key=settings.gemini_api_key) if settings.gemini_api_key else None
    return list(await asyncio.gather(*(_compile_one(client, r) for r in rules)))
