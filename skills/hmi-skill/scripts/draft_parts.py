"""Checkpoint small, independent generator modules before a project workflow exists.

Only create metadata in a fresh private directory. Never run scripts, concatenate
source files, write project data or infer that an unsealed file is complete.
"""
import argparse
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hmi_tasks as io


def part_names(names):
    if not isinstance(names, list) or not 1 <= len(names) <= 128:
        raise ValueError("Plan 1..128 separate modules")
    for name in names:
        if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}\.(?:py|json|lua)", name)
                or re.fullmatch(r"(?i)(?:con|prn|aux|nul|(?:lpt|com)[0-9])", name.split(".")[0])):
            raise ValueError("Use simple module names such as points.json, page_01.py, ui.lua")
    if len({n.casefold() for n in names}) != len(names):
        raise ValueError("Duplicate module names")
    return names


def checkpoint(args, *, collect=None):
    folder = io.regular(args.folder, exists=False)
    if folder.is_relative_to(io.SKILL) or any(
            p.is_dir() and io.manifest_candidates(p) for p in (folder, *folder.parents)):
        raise ValueError("Use a new private folder outside the skill and project")
    plan = folder / ".draft-plan.json"
    sources = [io.sha(io.regular(p).read_bytes()) for p in args.source]
    if args.init:
        data = dict(parts=part_names(args.init), sources=sources)
        folder.mkdir(mode=0o700)
        io.write_new(plan, json.dumps(data).encode())
    plan_bytes = io._json_bytes(plan)
    data = io.strict_json(plan_bytes)
    names = part_names(data["parts"])
    if sources != data["sources"]:
        raise ValueError("Provide the same --source files in order. If inputs changed, review and replan.")
    plan_hash = io.sha(plan_bytes)
    sealed = [os.path.lexists(folder / f".draft-{i:03d}.json") for i in range(len(names))]
    if sealed != sorted(sealed, reverse=True):
        raise ValueError("Missing checkpoint before a sealed module. Review the original working directory.")
    result = dict(success=True, planHash=plan_hash, total=len(names), automaticReplay=False,
                  projectWritten=False)
    if args.seal and args.seal not in names:
        raise ValueError("Not a planned module")
    for index, name in enumerate(names):
        file = io.regular(folder / name, exists=False)
        proof = folder / f".draft-{index:03d}.json"
        record = sealed[index]
        if record or name == args.seal:
            raw = io.regular(file).read_bytes()
            if not raw.strip() or len(raw) > io.MAX_BYTES:
                raise ValueError("Use a nonempty module up to 8 MiB")
            expected = dict(planHash=plan_hash, name=name, sha256=io.sha(raw))
            if record:
                if io.read_json(proof) != expected:
                    raise ValueError(f"Changed checkpoint at {name}. Preserve the edit and review dependents.")
                if collect is not None:
                    collect(name, raw)
            if name == args.seal:
                if args.sha256 != expected["sha256"]:
                    raise ValueError("Review the current draft and pass its --sha256 from status")
                if getattr(args, "check_lua", False):
                    from file_round import _check_lua
                    if _check_lua(name, raw) != "passed":
                        raise ValueError("Provide TN_HMI_LUA_PATH to verify a complete Lua module")
                result["sealed"] = name
            if not record:
                text = raw.decode("utf-8-sig")
                if name.endswith(".json"):
                    io.strict_json(raw)
                elif name.endswith(".py"):
                    compile(text, name, "exec", dont_inherit=True)
                if (io._json_bytes(plan) != plan_bytes or io.regular(file).read_bytes() != raw
                        or sources != [io.sha(io.regular(p).read_bytes()) for p in args.source]):
                    raise ValueError("Draft changed during review. Inspect again.")
                io.write_new(proof, json.dumps(expected).encode())
            continue
        if args.seal and "sealed" not in result:
            raise ValueError(f"Finish {name} first")
        if os.path.lexists(file):
            raw = io.regular(file).read_bytes()
            return dict(result, completed=index, next=name, state="review", bytes=len(raw), sha256=io.sha(raw))
        return dict(result, completed=index, next=name, state="missing")
    return dict(result, completed=len(names), next=None, state="drafts_sealed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--init", nargs="+", help="Ordered .py/.lua/.json basenames, folder must be new")
    mode.add_argument("--seal", help="Acknowledge a reviewed file, in order, without executing it")
    parser.add_argument("--source", type=Path, action="append", default=[], help="Pin input bytes on each call")
    parser.add_argument("--sha256", help="Expected module digest when sealing")
    parser.add_argument("--check-lua", action="store_true", help="Compile a complete Lua module before sealing")
    args = parser.parse_args()
    if bool(args.seal) != bool(args.sha256):
        parser.error("Supply --seal and --sha256 together")
    if args.check_lua and not (args.seal and args.seal.endswith(".lua")):
        parser.error("Use --check-lua with --seal module.lua")
    print(json.dumps(checkpoint(args), separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, TypeError, KeyError, SyntaxError, RecursionError, OverflowError) as error:
        print(json.dumps(dict(success=False, automaticReplay=False, error=str(error)[:180])))
        sys.exit(1)
