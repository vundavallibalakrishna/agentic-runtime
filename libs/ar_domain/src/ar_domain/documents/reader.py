"""Read files in child processes of the ingest worker.

Reading a long or scanned file is minutes of processor work inside native parser code.
Done on the worker's event loop it stops the worker from reporting that it is alive;
done on threads, several at once, the parser's own libraries fault and take the whole
worker down (seen on 4 December 2026). So the ingest worker reads each file in a child
process: the worker stays free, as many files are read at once as there are children,
and a parser that crashes ends one child and one attempt, not the worker.

Only the ingest worker turns this on (``use_processes``). Everywhere else (a test, a
script, a store with no database) the caller reads where it is.
"""

from __future__ import annotations

import asyncio
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from typing import TYPE_CHECKING

from ar_common.logging import get_logger

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Any

    from ar_domain.documents.extract import Extracted

READER_CRASHED = "reader_crashed"
_log = get_logger(__name__)
_STATE: dict[str, Any] = {"pool": None, "size": 0}


class ReaderCrashedError(RuntimeError):
    """A child process died while reading. The attempt can be made again."""


def use_processes(size: int) -> None:
    """Read in ``size`` child processes from now on. The ingest worker calls this once."""
    _STATE["size"] = max(1, size)
    _STATE["pool"] = _new_pool()


def in_processes() -> bool:
    """Whether this process reads files in children."""
    return _STATE["pool"] is not None


_ONE_CORE = ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS")


def _one_core() -> None:
    """In a new child, before any parser is loaded: use one processor core.

    The parsers' maths libraries otherwise each start a thread per core. With several
    children that is many times more threads than cores, and the machine has nothing
    left for the API (seen on 4 December 2026: uploads slowed to a minute and failed
    while a dozen children read). One core a child makes "children" mean "cores used".
    """
    import os  # noqa: PLC0415

    for name in _ONE_CORE:
        os.environ[name] = "1"


def _new_pool() -> ProcessPoolExecutor:
    # Spawned, not forked: a child starts clean, with none of the worker's threads,
    # connections or loaded models.
    return ProcessPoolExecutor(
        max_workers=int(_STATE["size"]),
        mp_context=multiprocessing.get_context("spawn"),
        initializer=_one_core,
    )


async def _in_child(job: Callable[..., tuple[Any, ...]], *args: object) -> tuple[Any, ...]:
    pool = _STATE["pool"]
    try:
        answer: tuple[Any, ...] = await asyncio.get_running_loop().run_in_executor(pool, job, *args)
    except BrokenProcessPool as exc:
        # A child died (out of memory, a fault inside a parser). The pool it belonged to
        # cannot be used again, so the next read gets a new one.
        if _STATE["pool"] is pool:
            _STATE["pool"] = _new_pool()
        _log.warning("reader_crashed")
        raise ReaderCrashedError(READER_CRASHED) from exc
    return answer


def _layout_job(data: bytes, filename: str, media_type: str) -> tuple[Any, ...]:
    """In the child: the layout reading, or why the file cannot be read."""
    from ar_domain.documents.extract import ExtractError  # noqa: PLC0415
    from ar_domain.documents.layout import parse_layout  # noqa: PLC0415

    _limit_torch()
    try:
        return ("ok", parse_layout(data, filename=filename, media_type=media_type))
    except ExtractError as exc:
        return ("unreadable", exc.code, exc.message)


def _limit_torch() -> None:
    """Hold the layout models to one core too, where they are installed."""
    try:
        import torch  # noqa: PLC0415
    except ImportError:
        return
    if torch.get_num_threads() != 1:
        torch.set_num_threads(1)


def _markdown_job(raw: bytes, mime_type: str, name: str, max_bytes: int) -> tuple[Any, ...]:
    """In the child: the file as markdown, or why it cannot be read."""
    from ar_domain.knowledge.parse import ParseError, parse_bytes  # noqa: PLC0415

    _limit_torch()
    try:
        return ("ok", parse_bytes(raw, mime_type=mime_type, name=name, max_bytes=max_bytes))
    except ParseError as exc:
        return ("unreadable", exc.code, str(exc))


async def read_layout(data: bytes, *, filename: str, media_type: str) -> Extracted:
    """The layout reading of a file, made in a child. Raises ``ExtractError`` as the parser does."""
    from ar_domain.documents.extract import ExtractError  # noqa: PLC0415

    answer = await _in_child(_layout_job, data, filename, media_type)
    if answer[0] != "ok":
        raise ExtractError(str(answer[1]), str(answer[2]))
    found: Extracted = answer[1]
    return found


async def read_markdown(raw: bytes, *, mime_type: str, name: str, max_bytes: int) -> str:
    """A file as markdown, made in a child. Raises ``ParseError`` as the parser does."""
    from ar_domain.knowledge.parse import ParseError  # noqa: PLC0415

    answer = await _in_child(_markdown_job, raw, mime_type, name, max_bytes)
    if answer[0] != "ok":
        raise ParseError(str(answer[1]), str(answer[2]))
    return str(answer[1])
