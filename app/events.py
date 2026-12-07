"""In-process pub/sub for SSE (/api/stream/inspections)."""
import json, queue, threading

_subs: list[queue.Queue] = []
_lock = threading.Lock()


def subscribe() -> queue.Queue:
    q = queue.Queue(maxsize=500)
    with _lock:
        _subs.append(q)
    return q


def unsubscribe(q):
    with _lock:
        if q in _subs:
            _subs.remove(q)


def publish(kind: str, item):
    msg = json.dumps({"type": kind, "item": item}, ensure_ascii=False, default=str)
    with _lock:
        for q in list(_subs):
            try:
                q.put_nowait(msg)
            except queue.Full:
                pass


def sse(obj) -> str:
    return "data: " + (obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=str)) + "\n\n"
