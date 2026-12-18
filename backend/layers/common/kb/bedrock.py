"""Bedrock helpers (Person B): Converse API, JSON through one forced tool.

BEDROCK_MODEL_ID decides the model. Older Claude models take `temperature` and a
forced `toolChoice`; the newest ones reject one or both with a ValidationException.
The first such error switches that option off for the rest of the container's life,
so any Claude model ID works without a code change.
"""
from __future__ import annotations

import json
import os

from botocore.exceptions import ClientError

from kb import clients

_TOOL = "output"
# Models that refuse a forced tool also think before answering, and that counts
# towards maxTokens.
_THINKING_HEADROOM = 4000
_unsupported: set[str] = set()   # "temperature" and/or "forced_tool"


def _log(**fields) -> None:
    print(json.dumps({"eventId": None, **fields}, ensure_ascii=False))


def _learn_from(exc: Exception) -> bool:
    """True if `exc` names an option this model doesn't take (now switched off)."""
    if not isinstance(exc, ClientError) or exc.response["Error"]["Code"] != "ValidationException":
        return False
    msg = exc.response["Error"].get("Message", "").lower().replace("_", "").replace(" ", "")
    for option, word in (("temperature", "temperature"), ("forced_tool", "toolchoice")):
        if word in msg and option not in _unsupported:
            _unsupported.add(option)
            _log(msg="bedrock option not supported by this model", option=option)
            return True
    return False


def _converse(system: str, user: str, max_tokens: int, schema: dict | None) -> dict:
    if schema is not None and "forced_tool" in _unsupported:
        system += f"\n\nReturn your result by calling the `{_TOOL}` tool exactly once. Do not answer in plain text."
        max_tokens += _THINKING_HEADROOM
    elif "temperature" in _unsupported:
        max_tokens += _THINKING_HEADROOM
    config: dict = {"maxTokens": max_tokens}
    if "temperature" not in _unsupported:
        config["temperature"] = 0
    kwargs: dict = {
        "modelId": os.environ["BEDROCK_MODEL_ID"],
        "system": [{"text": system}],
        "messages": [{"role": "user", "content": [{"text": user}]}],
        "inferenceConfig": config,
    }
    if schema is not None:
        forced = "forced_tool" not in _unsupported
        kwargs["toolConfig"] = {
            "tools": [{"toolSpec": {"name": _TOOL, "description": "Return the result",
                                    "inputSchema": {"json": schema}}}],
            "toolChoice": {"tool": {"name": _TOOL}} if forced else {"auto": {}},
        }
    resp = clients.bedrock_runtime().converse(**kwargs)
    usage = resp.get("usage") or {}
    _log(msg="bedrock", inputTokens=usage.get("inputTokens"), outputTokens=usage.get("outputTokens"),
         stopReason=resp.get("stopReason"), latencyMs=(resp.get("metrics") or {}).get("latencyMs"))
    return resp


def _with_retry(system: str, user: str, max_tokens: int, schema: dict | None, read):
    """Call, then `read(content_blocks)`. One retry on any failure, then RuntimeError."""
    problem = "no attempt made"
    failures = 0
    while failures < 2:
        try:
            resp = _converse(system, user, max_tokens, schema)
            if resp.get("stopReason") == "max_tokens":
                max_tokens *= 2
                raise ValueError("answer was cut off at maxTokens")
            return read(resp["output"]["message"]["content"])
        except Exception as exc:  # noqa: BLE001
            if _learn_from(exc):
                continue           # same request without the rejected option; not a failure
            failures += 1
            problem = f"{type(exc).__name__}: {exc}"
            _log(level="warn", msg="bedrock call failed", attempt=failures, error=problem[:500])
    raise RuntimeError(f"Bedrock failed twice: {problem}")


def ask_json(system: str, user: str, schema: dict, max_tokens: int = 2000) -> dict:
    """Ask for JSON matching `schema` (top level must be an object). Raises RuntimeError."""
    def read(blocks: list[dict]) -> dict:
        for block in blocks:
            data = (block.get("toolUse") or {}).get("input")
            if isinstance(data, dict):
                missing = [k for k in schema.get("required", []) if k not in data]
                if missing:
                    raise ValueError(f"tool input is missing {missing}")
                return data
        raise ValueError("no tool use in the answer")

    return _with_retry(system, user, max_tokens, schema, read)


def ask_text(system: str, user: str, max_tokens: int = 400) -> str:
    """Plain-text answer. Raises RuntimeError."""
    def read(blocks: list[dict]) -> str:
        text = "".join(b.get("text", "") for b in blocks).strip()
        if not text:
            raise ValueError("empty answer")
        return text

    return _with_retry(system, user, max_tokens, None, read)
