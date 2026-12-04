"""Read a bounded OpenCode SQLite timing slice without prompts/reasoning bodies.

Offline diagnostics only. Does not contact a model, edit history or claim
unobserved queue/first-token/server inference durations.
"""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from picture_db import database_path

sys.dont_write_bytecode = True


def interval_union(intervals):
    total, end = 0, None
    for start, stop in sorted(intervals):
        if stop < start:
            raise ValueError("Negative tool duration")
        total += max(0, stop - max(start, end if end is not None else start))
        end = max(stop, end if end is not None else stop)
    return total


def profile(path, session_id, since_message):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.execute("PRAGMA query_only=ON")
        first = db.execute("SELECT time_created FROM message WHERE session_id=? AND id=?",
                           (session_id, since_message)).fetchone()
        if first is None:
            raise ValueError("Starting message is not in this session")
        rows = db.execute("""SELECT id,json_extract(data,'$.role'),json_extract(data,'$.finish'),
            json_extract(data,'$.time.completed'),json_type(data,'$.error'),
            json_extract(data,'$.tokens.input'),json_extract(data,'$.tokens.cache.read'),
            json_extract(data,'$.tokens.output'),json_extract(data,'$.summary'),json_extract(data,'$.mode')
            FROM message WHERE session_id=? AND time_created>=?
            ORDER BY time_created LIMIT 501""", (session_id, first[0])).fetchall()
        tools = db.execute("""SELECT json_extract(data,'$.tool'),json_extract(data,'$.state.status'),
            json_extract(data,'$.state.time.start'),json_extract(data,'$.state.time.end') FROM part
            WHERE session_id=? AND time_created>=? AND json_extract(data,'$.type')='tool'
            ORDER BY time_created LIMIT 1001""", (session_id, first[0])).fetchall()
    if len(rows) > 500 or len(tools) > 1000:
        raise ValueError("History slice too large; choose a later starting message")
    assistants = [row for row in rows if row[1] == "assistant"]
    last = rows[-1] if rows else None
    completed = (last is not None and last[1] == "assistant" and last[2] == "stop"
                 and last[3] is not None and last[4] in (None, "null")
                 and not last[8] and last[9] != "compaction")
    finish = last[3] if completed else None
    intervals = [(start, end) for _tool, _status, start, end in tools
                 if isinstance(start, (int, float)) and isinstance(end, (int, float))]
    total = finish - first[0] if completed else None
    tool_wall = interval_union(intervals)
    return {"success": True, "source": "opencode-native-sqlite", "readOnly": True,
            "terminalMessageSeen": completed, "assistantRounds": len(assistants),
            "toolCalls": len(tools), "observedElapsedMs": total,
            "toolAndPermissionWallMs": tool_wall,
            "modelSchedulingAndAppRemainderMs": max(0, total - tool_wall) if total is not None else None,
            "queueMs": None, "firstTokenMs": None, "serverInferenceMs": None,
            "tools": [{"tool": name, "status": status,
                       "elapsedMs": end - start if start is not None and end is not None else None}
                      for name, status, start, end in tools],
            "roundUsage": [{"messageId": row[0], "input": row[5], "cachedInput": row[6], "output": row[7]}
                           for row in assistants],
            "limitations": ["Tool times include permission waits; not pure command execution.",
                            "Native message timestamps are not browser click or first-token times.",
                            "Queue, server timings and complete reasoning token counts are unobserved.",
                            "No prompt, reasoning body, tool input/output or credentials are read/exported."]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--since-message", required=True)
    args = parser.parse_args()
    try:
        path = database_path(args.database)
        if path is None:
            raise ValueError("Database does not exist")
        print(json.dumps(profile(path, args.session_id, args.since_message), ensure_ascii=False))
    except (ValueError, OSError, sqlite3.Error) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
        sys.exit(1)
