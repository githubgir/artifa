from __future__ import annotations

import json
import os
import uuid
from typing import Any, Generator

import anthropic
import numpy as np
import pandas as pd

from app.executor import run_analysis
from app.models import Provenance
from app.registry import ArtefactRegistry
from app.session import SessionManager

_SYSTEM_TEMPLATE = """\
You are an assistant for an artefact registry — a store of named tabular datasets.

You can analyse registered artefacts by calling the run_analysis tool.
The tool executes sandboxed Python using only pd (pandas) and np (numpy).
Code must assign its final output to a variable named `result`.

Current registry:
{manifest}

Rules:
- Reference artefacts only by exact names from the manifest.
- List every artefact the code accesses in requested_artefacts.
- Write intent as a plain-English one-sentence description.
- Never use import, open(), eval(), exec(), or dunder attributes.
- Always assign final output to `result`.\
"""

TOOLS: list[dict] = [
    {
        "name": "run_analysis",
        "description": "Execute sandboxed Python code against registered artefacts.",
        "input_schema": {
            "type": "object",
            "properties": {
                "intent": {
                    "type": "string",
                    "description": "Plain-English description of what this code does.",
                },
                "code": {
                    "type": "string",
                    "description": "Python code. Must assign to `result`. Only pd and np available.",
                },
                "requested_artefacts": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Artefact names the code will access.",
                },
            },
            "required": ["intent", "code", "requested_artefacts"],
        },
    }
]


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _summarise_output(output: Any) -> str:
    if output is None:
        return "None"
    if isinstance(output, pd.DataFrame):
        return f"DataFrame {len(output):,} × {len(output.columns):,}"
    if isinstance(output, pd.Series):
        return f"Series len={len(output):,}"
    if isinstance(output, float):
        return f"{output:.6g}"
    return str(output)[:200]


def _can_register(output: Any) -> bool:
    return isinstance(output, (pd.DataFrame, pd.Series))


def _result_type(output: Any) -> str:
    if output is None:
        return "none"
    return type(output).__name__


def chat_turn(
    message: str,
    registry: ArtefactRegistry,
    session_id: str,
    session_manager: SessionManager,
    conversation_history: list[dict],
) -> Generator[str, None, None]:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        yield _sse("text", {"text": "Error: ANTHROPIC_API_KEY is not set. Please configure the API key."})
        return

    client = anthropic.Anthropic(api_key=api_key)
    manifest = registry.manifest()
    system_prompt = _SYSTEM_TEMPLATE.format(manifest=manifest)

    conversation_history.append({"role": "user", "content": message})

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=system_prompt,
        tools=TOOLS,
        messages=conversation_history,
    )

    text_blocks = [b for b in response.content if b.type == "text"]
    tool_use_blocks = [b for b in response.content if b.type == "tool_use"]

    for block in text_blocks:
        yield _sse("text", {"text": block.text})

    assistant_content = [b.model_dump() if hasattr(b, "model_dump") else b for b in response.content]
    conversation_history.append({"role": "assistant", "content": assistant_content})

    if not tool_use_blocks:
        return

    tool_results: list[dict] = []

    for tool_block in tool_use_blocks:
        if tool_block.name != "run_analysis":
            continue

        inputs = tool_block.input
        intent: str = inputs.get("intent", "")
        code: str = inputs.get("code", "")
        requested_artefacts: list[str] = inputs.get("requested_artefacts", [])
        execution_id = str(uuid.uuid4())

        yield _sse("pending_execution", {
            "execution_id": execution_id,
            "intent": intent,
            "code": code,
            "requested_artefacts": requested_artefacts,
        })

        result = run_analysis(code, registry, requested_artefacts)

        can_reg = _can_register(result.output) if result.success else False
        if can_reg and result.output is not None:
            session_manager.store_execution_result(execution_id, result.output)

        yield _sse("execution_result", {
            "execution_id": execution_id,
            "success": result.success,
            "stdout": result.stdout,
            "result_type": _result_type(result.output),
            "result_summary": _summarise_output(result.output) if result.success else result.error,
            "duration_ms": result.duration_ms,
            "can_register": can_reg,
        })

        tool_result_content: str
        if result.success:
            tool_result_content = (
                f"Success. Output: {_summarise_output(result.output)}"
                + (f"\nStdout: {result.stdout}" if result.stdout else "")
            )
        else:
            tool_result_content = f"Error: {result.error}"

        tool_results.append({
            "type": "tool_result",
            "tool_use_id": tool_block.id,
            "content": tool_result_content,
        })

    if tool_results:
        conversation_history.append({"role": "user", "content": tool_results})

        followup = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=4096,
            system=system_prompt,
            tools=TOOLS,
            messages=conversation_history,
        )

        followup_content = [b.model_dump() if hasattr(b, "model_dump") else b for b in followup.content]
        conversation_history.append({"role": "assistant", "content": followup_content})

        for block in followup.content:
            if block.type == "text":
                yield _sse("text", {"text": block.text})
