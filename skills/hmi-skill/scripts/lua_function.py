"""Identify one complete, unambiguous, top-level Lua function. Never run Lua."""
import argparse
import json
from pathlib import Path

import hmi_tasks as io
from page_compose import identifier, require
from project_references import _TOKEN


def locate(source, name):
    """Return the exact declaration through its closing end, without adjacent comments."""
    identifier(name)
    tokens = [m for m in _TOKEN.finditer(source) if not m[0].startswith("--")]
    blocks, matches = [], []
    start = None
    for i, token in enumerate(tokens):
        word = token[0]
        if word == name and i+1 < len(tokens) and tokens[i+1][0] == "=":
            require(i+2 < len(tokens) and tokens[i+2][0] == "=", "Review assignment to " + name)
        if word == "function" and i+2 < len(tokens) and tokens[i+1][0] == name and tokens[i+2][0] == "(":
            require(not blocks, "Nested declaration: " + name)
            local = i > 0 and tokens[i-1][0] == "local"
            start = tokens[i-int(local)].start()
            require(not source[source.rfind("\n", 0, start)+1:start].strip(),
                    "Expected a standalone function: " + name)
            signature = []
            for arg in tokens[i+2:]:
                signature.append(arg[0])
                if arg[0] == ")":
                    break
            require(signature[-1] == ")", "Incomplete function: " + name)
        if word in ("function", "do", "if", "repeat"):
            blocks.append(word)
        elif word in ("end", "until"):
            require(blocks and (blocks.pop() == "repeat") == (word == "until"), "Unbalanced Lua blocks")
            if not blocks and start is not None:
                matches.append((source[start:token.end()], (local, signature)))
                start = None
    require(not blocks and len(matches) == 1, "Expected one top-level function: " + name)
    return matches[0]


def validate(name, old, new):
    first, signature = locate(old, name)
    last, updated = locate(new, name)
    require(first == old and last == new and signature == updated and old != new,
            "Supply only the changed function with unchanged name, scope and arguments")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("name")
    args = parser.parse_args()
    try:
        require(args.source.suffix.lower() == ".lua", "Expected a Lua source file")
        raw = io._json_bytes(args.source)
        function, _ = locate(raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n"), args.name)
        print(json.dumps(dict(sourceSha256=io.sha(raw), function=function), ensure_ascii=False))
    except (ValueError, OSError, io.TaskError) as error:
        parser.error(str(error))
