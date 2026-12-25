"""Lightweight thread-safe in-memory broker for live SSE token streaming.

Zero database writes per token: only the final answer is persisted in PostgreSQL.
"""

import threading
from collections import OrderedDict
from dataclasses import dataclass, field

MAX_STREAMS = 128


@dataclass
class _TaskStream:
    chunks: list[str] = field(default_factory=list)
    generation: int = 0
    done: bool = False


_lock = threading.Lock()
_streams: OrderedDict[str, _TaskStream] = OrderedDict()


def _get_or_create(task_id: str) -> _TaskStream:
    stream = _streams.get(task_id)
    if stream is None:
        stream = _TaskStream()
        _streams[task_id] = stream
        while len(_streams) > MAX_STREAMS:
            _streams.popitem(last=False)
    else:
        _streams.move_to_end(task_id)
    return stream


def reset(task_id: str, *, mark_open: bool = True) -> None:
    """Clear buffered tokens (used at task start or if a model switches to a tool call)."""
    if not task_id:
        return
    with _lock:
        stream = _get_or_create(task_id)
        stream.chunks.clear()
        stream.generation += 1
        if mark_open:
            stream.done = False


def publish(task_id: str, text: str) -> None:
    """Append a streamed text delta for `task_id`."""
    if not task_id or not text:
        return
    with _lock:
        stream = _get_or_create(task_id)
        if not stream.done:
            stream.chunks.append(text)


def finish(task_id: str) -> None:
    """Mark a task's token stream complete."""
    if not task_id:
        return
    with _lock:
        stream = _streams.get(task_id)
        if stream is not None:
            stream.done = True


def read(task_id: str, offset: int, generation: int) -> tuple[str, int, int, bool]:
    """Return `(delta_text, next_offset, current_generation, reset_occurred)`.

    If `generation` changed since the caller's last read, `reset_occurred` is True
    and `delta_text` contains the full buffer from offset 0.
    """
    with _lock:
        stream = _streams.get(task_id)
        if stream is None:
            return "", 0, generation, False
        if stream.generation != generation:
            combined = "".join(stream.chunks)
            return combined, len(stream.chunks), stream.generation, True
        if offset >= len(stream.chunks):
            return "", offset, generation, False
        delta = "".join(stream.chunks[offset:])
        return delta, len(stream.chunks), generation, False
