from __future__ import annotations

import ast
import contextlib
import hashlib
import io
import logging
import multiprocessing
import time
from typing import Any

import numpy as np
import pandas as pd

from app.models import ExecutionResult
from app.registry import ArtefactRegistry

logger = logging.getLogger(__name__)

FORBIDDEN_NAMES = {
    "os", "sys", "subprocess", "open", "exec", "eval",
    "__import__", "__builtins__", "__class__", "__subclasses__",
    "importlib", "pathlib", "socket", "shutil",
}

_SAFE_BUILTINS = {
    "print": print, "len": len, "range": range, "enumerate": enumerate,
    "zip": zip, "list": list, "dict": dict, "tuple": tuple, "set": set,
    "str": str, "int": int, "float": float, "bool": bool, "abs": abs,
    "round": round, "min": min, "max": max, "sum": sum, "sorted": sorted,
    "reversed": reversed, "map": map, "filter": filter, "any": any,
    "all": all, "isinstance": isinstance, "type": type, "repr": repr,
}


def _ast_check(code: str) -> str | None:
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"Syntax error: {e}"
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            return "Import statements are not allowed."
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            return f"Forbidden name: '{node.id}'"
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            return f"Dunder attribute access not allowed: '.{node.attr}'"
    return None


def _worker(
    code: str,
    namespace_data: dict[str, Any],
    result_queue: multiprocessing.Queue,
    allowed_libs: list[str] | None,
) -> None:
    stdout_buf = io.StringIO()
    try:
        namespace: dict[str, Any] = {"pd": pd, "np": np, **namespace_data}
        namespace["__builtins__"] = _SAFE_BUILTINS

        if allowed_libs:
            import importlib as _importlib
            for lib_alias in allowed_libs:
                lib_alias = lib_alias.strip()
                if lib_alias in ("pd", "np"):
                    continue
                try:
                    namespace[lib_alias] = _importlib.import_module(lib_alias)
                except ImportError:
                    pass

        with contextlib.redirect_stdout(stdout_buf):
            exec(compile(code, "<sandbox>", "exec"), namespace)  # noqa: S102

        captured = stdout_buf.getvalue()
        if "result" not in namespace:
            result_queue.put({"success": False, "error": "Code did not assign to 'result'.", "stdout": captured})
        else:
            result_queue.put({"success": True, "output": namespace["result"], "stdout": captured})
    except Exception as e:
        result_queue.put({"success": False, "error": str(e), "stdout": stdout_buf.getvalue()})


def run_analysis(
    code: str,
    registry: ArtefactRegistry,
    requested_artefacts: list[str],
    timeout: int = 30,
    dry_run: bool = False,
    allowed_libs: list[str] | None = None,
) -> ExecutionResult:
    missing = [n for n in requested_artefacts if n not in registry.names()]
    if missing:
        available = registry.names()
        return ExecutionResult(
            success=False,
            error=f"Requested artefacts not found: {missing}. Available: {available}",
            code=code,
        )

    ast_error = _ast_check(code)
    if ast_error:
        return ExecutionResult(success=False, error=ast_error, code=code)

    if dry_run:
        return ExecutionResult(success=True, code=code)

    namespace_data = {name: registry.get(name) for name in requested_artefacts}
    code_hash = hashlib.sha256(code.encode()).hexdigest()[:12]
    logger.info("executor: artefacts=%s code_hash=%s", requested_artefacts, code_hash)
    logger.debug("executor: code=%s", code)

    ctx = multiprocessing.get_context("fork")
    result_queue: multiprocessing.Queue = ctx.Queue()
    proc = ctx.Process(target=_worker, args=(code, namespace_data, result_queue, allowed_libs))

    start = time.monotonic()
    proc.start()
    proc.join(timeout)
    duration_ms = (time.monotonic() - start) * 1000

    if proc.is_alive():
        proc.kill()
        proc.join()
        logger.info("executor: code_hash=%s timed out after %ds", code_hash, timeout)
        return ExecutionResult(success=False, error=f"Execution timed out after {timeout}s.", code=code, duration_ms=duration_ms)

    if result_queue.empty():
        return ExecutionResult(success=False, error="Worker exited without result.", code=code, duration_ms=duration_ms)

    worker_result = result_queue.get_nowait()
    success = worker_result.get("success", False)
    logger.info("executor: code_hash=%s success=%s duration_ms=%.1f", code_hash, success, duration_ms)

    return ExecutionResult(
        success=success,
        output=worker_result.get("output"),
        stdout=worker_result.get("stdout", ""),
        error=worker_result.get("error", ""),
        code=code,
        duration_ms=duration_ms,
    )
