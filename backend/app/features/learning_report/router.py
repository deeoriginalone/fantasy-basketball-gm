"""Read-only MODEL PERFORMANCE report (V2.3.2 Phase O).

Serves ONE offline-generated summary file (``model-performance.json``) from the operator-configured directory
``LEARNING_REPORT_DIR``. The file name is fixed and the endpoint accepts no parameters, so the path is never
user-controllable. No database session, no provider call, no write. Anything other than an intact, checksum-valid
summary yields HTTP 200 with a status and no numbers.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends

from app.core.config import get_settings
from app.learning import performance_summary as ps

router = APIRouter(prefix="/api/v1/learning", tags=["learning"])


def report_dir() -> str | None:
    value = (get_settings().learning_report_dir or "").strip()
    return value or None


def _reject_constant(token: str) -> Any:
    raise ValueError(f"non-finite number {token} in summary")


def _unavailable(status: str, reason: str) -> dict[str, Any]:
    return {"status": status, "reason": reason, "source": None, "summary": None}


def load_report(directory: str | None) -> dict[str, Any]:
    if not directory:
        return _unavailable("NOT CONFIGURED", "LEARNING_REPORT_DIR is not set; no model performance summary is "
            "published on this deployment")
    path = Path(directory) / ps.SUMMARY_FILE
    try:
        info = os.lstat(path)
    except OSError:
        return _unavailable(ps.INSUFFICIENT, "model performance summary file not found")
    if not stat.S_ISREG(info.st_mode):
        return _unavailable(ps.INSUFFICIENT, "model performance summary is not a regular file")
    if info.st_size > ps.MAX_SUMMARY_BYTES:
        return _unavailable(ps.INSUFFICIENT, "model performance summary exceeds the size limit")
    try:
        with path.open("rb") as handle:
            raw = handle.read(ps.MAX_SUMMARY_BYTES + 1)
    except OSError:
        return _unavailable(ps.INSUFFICIENT, "model performance summary could not be read")
    if len(raw) > ps.MAX_SUMMARY_BYTES:
        return _unavailable(ps.INSUFFICIENT, "model performance summary exceeds the size limit")
    # "always 200": any parse or validation failure (including RecursionError from deep nesting and any
    # unexpected exception type from a checksum-valid but malformed document) degrades to INSUFFICIENT EVIDENCE.
    try:
        doc = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
    except Exception:  # noqa: BLE001 - UnicodeDecodeError, ValueError, RecursionError, MemoryError, ...
        return _unavailable(ps.INSUFFICIENT, "model performance summary is not valid JSON")
    try:
        ps.validate_summary(doc)
    except ValueError as exc:
        return _unavailable(ps.INSUFFICIENT, f"model performance summary rejected: {exc}")
    except Exception as exc:  # noqa: BLE001
        return _unavailable(ps.INSUFFICIENT, f"model performance summary rejected: malformed content "
            f"({type(exc).__name__})")
    return {"status": "AVAILABLE", "reason": "offline summary verified by its sha256 checksum",
        "source": {"file": ps.SUMMARY_FILE, "sha256": doc["sha256"]}, "summary": doc}


@router.get("/model-performance")
def model_performance(directory: str | None = Depends(report_dir)) -> dict[str, Any]:
    return load_report(directory)


# ---------------------------------------------------------------- V2.3.3 learning summary (same fail-closed rules)

def load_learning_summary(directory: str | None) -> dict[str, Any]:
    """V2.3.3 Fix Round 1 (Guardian F1/F3/F4): the fixed file is opened with O_NOFOLLOW (a symlink is never followed)
    and O_NONBLOCK (a FIFO never blocks), type and size come from fstat on the opened descriptor (no lstat/open
    race), and a rejection reports only the exception type, never document content."""
    from app.learning import learning_summary as ls
    if not directory:
        return _unavailable("NOT CONFIGURED", "LEARNING_REPORT_DIR is not set; no learning summary is published")
    path = Path(directory) / ls.SUMMARY_FILE
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        return _unavailable(ls.INSUFFICIENT, "learning summary file not found")
    except OSError:
        return _unavailable(ls.INSUFFICIENT, "learning summary is not a regular file (or a symlink)")
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > ls.MAX_SUMMARY_BYTES:
            return _unavailable(ls.INSUFFICIENT, "learning summary is not a regular file within the size limit")
        chunks, size = [], 0
        while size <= ls.MAX_SUMMARY_BYTES:
            chunk = os.read(fd, ls.MAX_SUMMARY_BYTES + 1 - size)
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
        raw = b"".join(chunks)
    except OSError:
        return _unavailable(ls.INSUFFICIENT, "learning summary could not be read")
    finally:
        os.close(fd)
    if len(raw) > ls.MAX_SUMMARY_BYTES:
        return _unavailable(ls.INSUFFICIENT, "learning summary exceeds the size limit")
    try:
        doc = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
    except Exception:  # noqa: BLE001
        return _unavailable(ls.INSUFFICIENT, "learning summary is not valid JSON")
    try:
        ls.validate(doc)
    except Exception as exc:  # noqa: BLE001 - any validation failure degrades to INSUFFICIENT EVIDENCE
        return _unavailable(ls.INSUFFICIENT, f"learning summary rejected: {type(exc).__name__}")
    return {"status": "AVAILABLE", "reason": "offline learning summary verified by its sha256 checksum",
        "source": {"file": ls.SUMMARY_FILE, "sha256": doc["sha256"]}, "summary": doc}


@router.get("/learning-summary")
def learning_summary(directory: str | None = Depends(report_dir)) -> dict[str, Any]:
    return load_learning_summary(directory)
