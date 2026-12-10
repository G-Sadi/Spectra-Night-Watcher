from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any

import httpx

from app.api.errors import CompilationFailedError
from app.config import settings
from app.rules.keywords import ALL_KEYWORDS
from app.rules.models import CompiledRule, ConditionNode, extract_keywords, parse_ast

_TEXT_CACHE: dict[str, ConditionNode] = {}


def cache_compiled_text(text: str, ast_dict: dict[str, Any]) -> ConditionNode:
    """Pre-populate the text-hash cache (useful for deterministic testing/replay)."""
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


async def _compile_one(client: httpx.AsyncClient, rule: dict[str, Any]) -> CompiledRule:
    text: str = rule["text"]
    text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()

    node = _TEXT_CACHE.get(text_hash)
    if node is None:
        if not settings.gemini_api_key:
            raise CompilationFailedError("GEMINI_API_KEY is not configured")

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{settings.gemini_model}:generateContent?key={settings.gemini_api_key}"
        )
        body = {
            "systemInstruction": {"parts": [{"text": _build_system_prompt()}]},
            "contents": [{"role": "user", "parts": [{"text": text}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.0,
            },
        }
        try:
            resp = await client.post(url, json=body, timeout=settings.compile_timeout_s)
            resp.raise_for_status()
            data = resp.json()
            raw_json = data["candidates"][0]["content"]["parts"][0]["text"]
            ast_dict = json.loads(raw_json)
            node = parse_ast(ast_dict)
        except Exception as exc:
            raise CompilationFailedError(f"Failed compiling rule {rule['id']}: {exc}") from exc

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
    async with httpx.AsyncClient() as client:
        return list(await asyncio.gather(*(_compile_one(client, r) for r in rules)))
