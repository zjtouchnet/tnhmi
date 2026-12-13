"""Bounded derived data for one offline sequence. Never cache filesystem observations."""
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json


_current = ContextVar("sequence_cache", default=None)


@contextmanager
def session():
    """Independent for nested commands; exceptions also release the working set."""
    token = _current.set({})
    try:
        yield
    finally:
        _current.reset(token)


def active():
    return _current.get() is not None


def memo(group, key, compute, *, limit=128):
    """Only store completed computations. Consumers must treat cached values as read-only."""
    store = _current.get()
    if store is None or limit < 1:
        return compute()
    entries = store.setdefault(group, OrderedDict())
    if key in entries:
        entries.move_to_end(key)
        return entries[key]
    value = compute()
    if len(entries) >= limit:
        entries.popitem(last=False)
    entries[key] = value
    return value


def document_key(document):
    """Preserve array and object order. Overlays need not have updated source hashes."""
    if isinstance(document, bytes):
        return b"B" + hashlib.sha256(document).digest()
    data = json.dumps(document, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return b"J" + hashlib.sha256(data).digest()


def decode_json(raw, parser):
    """Return a fresh mutable object. Skip duplicate-key checks only for proven identical bytes."""
    digest = hashlib.sha256(raw).hexdigest()
    text = raw.decode("utf-8-sig")
    if not active():
        return parser(text), digest
    parsed = []

    def validate():
        parsed.append(parser(text))
        return True

    memo("strict-json", (parser, digest), validate, limit=4096)
    return (parsed[0] if parsed else json.loads(text)), digest
