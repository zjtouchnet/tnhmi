"""Bounded read-only file I/O. Parsing, cache access and writes stay on the caller."""
from collections import deque

import hmi_tasks as io


def read_source(path):
    return path, io.regular(path).read_bytes()


def source_digest(path):
    return path, io.sha(io.regular(path).read_bytes())


def ordered_map(fn, paths):
    """Yield in manifest order without queueing a whole project of file buffers."""
    if len(paths) < 64:
        yield from map(fn, paths)
        return

    from concurrent.futures import ThreadPoolExecutor

    items = iter(paths)
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="hmi-read") as pool:
        pending = deque(pool.submit(fn, next(items)) for _ in range(4))
        for path in items:
            yield pending.popleft().result()
            pending.append(pool.submit(fn, path))
        while pending:
            yield pending.popleft().result()
