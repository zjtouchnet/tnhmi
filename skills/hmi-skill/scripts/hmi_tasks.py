#!/usr/bin/env python3
"""Thin file/JSON/hash host; task semantics run in packaged Lua 5.1."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import uuid
from json_delta import _serialize

SKILL = Path(__file__).resolve().parents[1]
MAX_BYTES = 8 * 1024 * 1024

class TaskError(ValueError):
    def __init__(self, code, message, **details):
        super().__init__(message); self.code, self.details = code, details

def sha(raw): return hashlib.sha256(raw).hexdigest()

def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result: raise TaskError("duplicate_json_key", key)
            result[key] = value
        return result
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(TaskError("non_json_number", value)))

def regular(path, *, exists=True):
    path = Path(os.path.abspath(path))
    for parent in (path, *path.parents):
        linked = parent.is_symlink() or (os.name == "nt" and parent.exists() and
                                        parent.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        if linked:
            raise TaskError("linked_path", str(parent))
    if path.resolve() != path: raise TaskError("linked_path", str(path))
    if exists and not path.is_file(): raise TaskError("missing_file", str(path))
    return path

def read_json(path):
    raw = regular(path).read_bytes()
    if len(raw) > MAX_BYTES: raise TaskError("input_too_large", "Input exceeds 8 MiB")
    return strict_json(raw)

def source_root(argument):
    root = Path(argument).absolute()
    manifest = regular(root) if root.is_file() else None
    if manifest is None:
        regular(root, exists=False)
        candidates = list(root.glob("*.tnp"))
        if len(candidates) != 1: raise TaskError("ambiguous_manifest", "Specify one .tnp file")
        manifest = regular(candidates[0])
    if manifest.suffix.lower() != ".tnp": raise TaskError("invalid_manifest", "Expected .tnp")
    root = manifest.parent
    if root == SKILL or SKILL in root.parents: raise TaskError("skill_read_only", "Do not edit the skill package")
    data = read_json(manifest)
    if not isinstance(data, dict) or not isinstance(data.get("paths", {}), dict):
        raise TaskError("invalid_manifest", "Manifest and paths must be JSON objects")
    paths = data.get("paths", {})
    pages, devices = paths.get("pages", "pages"), paths.get("devices", "device")
    for value in (pages, devices):
        if not isinstance(value, str) or not value or Path(value).is_absolute() or ".." in Path(value).parts:
            raise TaskError("invalid_project_path", "Native content directories must be relative")
        p = root / value
        if p.resolve() != p.absolute() or not p.resolve().is_relative_to(root): raise TaskError("invalid_project_path", value)
    return root, manifest, pages, devices

def target_path(root, manifest, pages, devices, name, *, exists=True):
    if not isinstance(name, str) or "\\" in name: raise TaskError("invalid_target", "Use project-relative forward-slash paths")
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts: raise TaskError("invalid_target", name)
    p = regular(root / relative, exists=exists)
    if not p.is_relative_to(root): raise TaskError("invalid_target", name)
    native = p == manifest or name == "simulation.json" or (
        p.is_relative_to(root / pages) and p.suffix.lower() in (".tui", ".lua")) or (
        p.is_relative_to(root / devices) and p.suffix.lower() == ".json")
    if not native: raise TaskError("invalid_target", "Only native project/page/device files may be edited")
    return p

def snapshot(root, manifest, pages, devices, selected):
    result, total = [], 0
    for name in dict.fromkeys(selected):
        p = target_path(root, manifest, pages, devices, name); raw = p.read_bytes(); total += len(raw)
        if total > MAX_BYTES: raise TaskError("input_too_large", "Selected sources exceed 8 MiB")
        kind = "lua" if p.suffix.lower() == ".lua" else "json"
        try: content = raw.decode("utf-8-sig") if kind == "lua" else strict_json(raw)
        except UnicodeDecodeError: raise TaskError("encoding_required", "Convert/inspect non-UTF-8 source explicitly; no guessed transcoding")
        result.append(dict(path=name, sha256=sha(raw), kind=kind, content=content, bom=raw.startswith(b"\xef\xbb\xbf")))
    return result

def lua_literal(value):
    if value is None: return "core.null"
    if value is True: return "true"
    if value is False: return "false"
    if isinstance(value, int) and abs(value) > 2**53: return 'core.bigint("' + str(value) + '")'
    if isinstance(value, (int, float)):
        if not math.isfinite(value): raise TaskError("non_json_number", "Non-finite input")
        return repr(value)
    if isinstance(value, str): return '"' + ''.join('\\%03d' % b for b in value.encode("utf-8")) + '"'
    if isinstance(value, list): return "core.array({" + ','.join(map(lua_literal, value)) + "})"
    if isinstance(value, dict): return "{" + ','.join('[' + lua_literal(k) + ']=' + lua_literal(v) for k, v in value.items()) + "}"
    raise TaskError("unsupported_json_type", type(value).__name__)

def lua_executable(argument):
    candidates = [argument, os.environ.get("TN_HMI_LUA_PATH"), str(SKILL.parent / "tools/hmi_skill_lua.exe"),
                  str(SKILL.parent.parent / "AI/resources/tools/hmi_skill_lua.exe")]
    designer = os.environ.get("TN_HMI_DESIGNER_PATH")
    if designer: candidates.append(str(Path(designer).parent / "AI/resources/tools/hmi_skill_lua.exe"))
    for value in candidates:
        if value and Path(value).is_file(): return regular(value)
    raise TaskError("lua_host_missing", "Use --lua or TN_HMI_LUA_PATH with the packaged static Lua 5.1 host")

def run_lua(request, executable):
    core = (SKILL / "scripts/lua/task_core.lua").read_text(encoding="utf-8")
    templates = (SKILL / "scripts/lua/task_templates.lua").read_text(encoding="utf-8")
    code = "local core=(function()\n" + core + "\nend)()\ncore.templates=(function(...)\n" + templates + "\nend)(core)\n"
    if request.get("command") in ("device-inspect", "device-plan"):
        device_logic = (SKILL / "scripts/lua/device_tasks.lua").read_text(encoding="utf-8")
        code += "core.devices=(function(...)\n" + device_logic + "\nend)(core)\n"
    code += "if _VERSION~='Lua 5.1' then error('Lua 5.1 host required') end\n"
    code += "local result=core.run(" + lua_literal(request) + ")\nlocal ok,encoded=pcall(core.encode,result)\n"
    code += "if not ok then encoded=core.encode({ok=false,error=type(encoded)=='table' and encoded or {code='json_output_error',message=tostring(encoded)},automaticReplay=false}) end\nio.write(encoded)\n"
    child = subprocess.run([str(executable), "-"], input=code.encode("utf-8"), stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    if child.returncode: raise TaskError("lua_host_failed", child.stderr.decode("utf-8", "replace")[:512])
    if len(child.stdout) > MAX_BYTES * 2: raise TaskError("output_too_large", "Lua result exceeded limit")
    return strict_json(child.stdout)

def output_path(path, root=None):
    path = regular(path, exists=False)
    if path == SKILL or SKILL in path.parents: raise TaskError("skill_read_only", "Keep outputs outside the skill package")
    if root is not None and path.is_relative_to(root) and not path.is_relative_to(root / ".tn-ai"):
        raise TaskError("invalid_output", "Put task outputs outside the project or under .tn-ai")
    if not path.parent.is_dir(): raise TaskError("invalid_output", "Output parent directory must already exist")
    if path.exists(): raise TaskError("output_exists", "Preserve existing output: " + str(path))
    return path

def write_new(path, data):
    path = output_path(path)
    with path.open("xb") as stream: stream.write(data)

def ordered_like(value, original):
    if isinstance(value, dict) and isinstance(original, dict):
        return {key:ordered_like(value[key], original.get(key)) for key in [*original, *[k for k in value if k not in original]] if key in value}
    if isinstance(value, list) and isinstance(original, list):
        return [ordered_like(v, original[i] if i < len(original) else None) for i,v in enumerate(value)]
    return value

def render(entry, old):
    if entry["kind"] == "json":
        doc = ordered_like(strict_json(entry["content"].encode("utf-8")), strict_json(old))
        return _serialize(doc, old.decode("utf-8-sig"), old.startswith(b"\xef\xbb\xbf"))
    new = entry["content"].encode("utf-8")
    return (b"\xef\xbb\xbf" if old.startswith(b"\xef\xbb\xbf") else b"") + new

def apply_plan(args):
    root, manifest, pages, devices = source_root(args.project)
    raw = regular(args.plan).read_bytes()
    if len(raw) > MAX_BYTES * 4: raise TaskError("input_too_large", "Plan exceeds 32 MiB")
    if sha(raw) != args.plan_sha256: raise TaskError("plan_changed", "Plan SHA-256 differs")
    plan = strict_json(raw)
    if not isinstance(plan, dict): raise TaskError("invalid_plan", "Plan must be an object")
    if plan.get("kind") != "hmi-batch-plan-v1" or plan.get("projectRoot") != str(root): raise TaskError("wrong_project", "Plan belongs to another project")
    files = plan.get("files", [])
    if not 1 <= len(files) <= 32: raise TaskError("invalid_plan", "Use 1..32 file entries")
    # Recompute Lua semantics against current bytes; a manually altered plan body
    # cannot bypass identity/type/anchor checks just by recomputing its digest.
    refreshed = run_lua(dict(command="plan", manifest=manifest.name, spec=plan["spec"],
        files=snapshot(root, manifest, pages, devices, [e["path"] for e in files])), lua_executable(args.lua))
    if not refreshed.get("ok"): raise TaskError(refreshed["error"]["code"], refreshed["error"]["message"])
    if [e["path"] for e in refreshed["files"]] != [e["path"] for e in files]: raise TaskError("plan_changed", "File list differs from the reviewed spec")
    calculated = {e["path"]:e for e in refreshed["files"]}
    targets, seen = [], set()
    for entry in files:
        p = target_path(root, manifest, pages, devices, entry["path"])
        if p in seen: raise TaskError("duplicate_file", entry["path"])
        seen.add(p); old = p.read_bytes()
        if sha(old) != entry["expectedSha256"]: raise TaskError("stale_source", entry["path"])
        new = render(calculated[entry["path"]], old)
        declared = entry["content"].encode("utf-8")
        if entry.get("bom"): declared = b"\xef\xbb\xbf" + declared
        if new != declared: raise TaskError("plan_changed", "Stored content differs from the Lua-computed changes")
        if sha(new) != entry["newSha256"]: raise TaskError("plan_changed", "Content digest differs")
        targets.append((p, old, new, entry))
    if sum(len(t[1]) + len(t[2]) for t in targets) > MAX_BYTES * 2: raise TaskError("input_too_large", "Plan exceeds size limit")
    receipt = output_path(args.receipt, root)
    lock = root / ".hmi-task.lock"
    nonce = uuid.uuid4().hex
    try:
        with lock.open("x", encoding="ascii") as stream: stream.write(nonce)
    except FileExistsError: raise TaskError("project_busy", "Existing task lock retained; inspect its owner")
    done = []; staged = []
    try:
        # Prepare all bytes before replacing any target. Preserve modes.
        for p, old, new, entry in targets:
            fd, name = tempfile.mkstemp(prefix=".hmi-stage-", dir=p.parent)
            staged.append(Path(name))
            with os.fdopen(fd, "wb") as stream: stream.write(new)
            os.chmod(name, stat.S_IMODE(p.stat().st_mode))
        for (p, old, new, entry), temp in zip(targets, staged):
            regular(p)
            if sha(p.read_bytes()) != entry["expectedSha256"]: raise TaskError("stale_source", entry["path"])
            os.replace(temp, p); done.append((p, old, new))
        result = dict(ok=True, kind="hmi-batch-commit", projectRoot=str(root),
                      files=[dict(path=e[3]["path"], sha256=e[3]["newSha256"]) for e in targets], automaticReplay=False)
        write_new(receipt, (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        return result
    except Exception as error:
        restored, retained = [], []
        for p, old, new in reversed(done):
            temporary = None
            try:
                regular(p)
                if p.read_bytes() != new: retained.append(str(p)); continue
                fd, name = tempfile.mkstemp(prefix=".hmi-restore-", dir=p.parent)
                temporary = Path(name)
                with os.fdopen(fd, "wb") as stream: stream.write(old)
                os.chmod(name, stat.S_IMODE(p.stat().st_mode))
                if p.read_bytes() != new: retained.append(str(p)); continue
                os.replace(temporary, p); restored.append(str(p))
            except (TaskError, OSError): retained.append(str(p))
            finally:
                if temporary is not None and temporary.exists(): temporary.unlink()
        if retained:
            recovery = dict(ok=False, kind="hmi-batch-recovery-v1", error=dict(code="partial_commit", message=str(error)),
                            retained=retained, restored=restored,
                            originals=[dict(path=str(p), utf8=old.decode("utf-8-sig"), bom=old.startswith(b"\xef\xbb\xbf")) for p, old, _ in done], automaticReplay=False)
            try:
                write_new(receipt, (json.dumps(recovery, ensure_ascii=False, indent=2)+"\n").encode("utf-8"))
            except (TaskError, OSError) as receipt_error:
                raise TaskError("partial_commit", "Recovery receipt could not be written; inspect retained files, do not replay",
                                recovery=recovery, receiptError=str(receipt_error)) from error
            raise TaskError("partial_commit", "Inspect preserved recovery receipt; do not replay", receipt=str(receipt))
        raise TaskError("commit_rolled_back", "Commit failed; prior writes restored. Inspect cause before a new plan",
                        restored=restored, cause=str(error)) from error
    finally:
        for p in staged:
            if p.exists() and not p.is_symlink(): p.unlink()
        if lock.is_file() and not lock.is_symlink() and lock.read_text(encoding="ascii") == nonce: lock.unlink()

def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lua", help="Packaged static Lua 5.1 host; no interpreter download")
    commands = parser.add_subparsers(dest="command", required=True)
    summary = commands.add_parser("summary"); summary.add_argument("--project", required=True)
    summary.add_argument("--pages", nargs="*", default=[]); summary.add_argument("--devices", action="store_true")
    summary.add_argument("--limit-controls", type=int, default=40)
    template = commands.add_parser("template"); template.add_argument("--name", required=True); template.add_argument("--params")
    plan = commands.add_parser("plan"); plan.add_argument("--project", required=True); plan.add_argument("--spec", required=True); plan.add_argument("--output", required=True)
    apply = commands.add_parser("apply"); apply.add_argument("--project", required=True); apply.add_argument("--plan", required=True)
    apply.add_argument("--plan-sha256", required=True); apply.add_argument("--receipt", required=True)
    recovery = commands.add_parser("recovery"); recovery.add_argument("--receipt", required=True)
    device_inspect = commands.add_parser("device-inspect")
    device_inspect.add_argument("--project", required=True)
    device_inspect.add_argument("--device-ids", nargs="*", default=[])
    device_inspect.add_argument("--point-ids", nargs="*", default=[])
    device_inspect.add_argument("--offset", type=int, default=0)
    device_inspect.add_argument("--reference-offset", type=int, default=0)
    device_inspect.add_argument("--limit", type=int, default=40)
    device_inspect.add_argument("--fields", nargs="*", default=[])
    device_plan = commands.add_parser("device-plan")
    device_plan.add_argument("--project", required=True); device_plan.add_argument("--spec", required=True)
    device_plan.add_argument("--output", required=True)
    device_apply = commands.add_parser("device-apply")
    device_apply.add_argument("--project", required=True); device_apply.add_argument("--plan", required=True)
    device_apply.add_argument("--plan-sha256", required=True); device_apply.add_argument("--receipt", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command.startswith("device-"):
            import device_task_io
            result = device_task_io.invoke(args, sys.modules[__name__])
        elif args.command == "apply": result = apply_plan(args)
        else:
            request = dict(command=args.command)
            if args.command in ("summary", "plan"):
                root, manifest, pages, devices = source_root(args.project)
                if args.command == "plan":
                    output_path(args.output, root)
                    spec = read_json(args.spec)
                    if not isinstance(spec, dict) or not isinstance(spec.get("files"), list):
                        raise TaskError("invalid_spec", "Spec must contain a files array")
                    entries = spec["files"]
                    if not 1 <= len(entries) <= 32: raise TaskError("invalid_spec", "Use 1..32 file entries")
                    selected = [e["path"] for e in entries]; request["spec"] = spec
                else:
                    if not 1 <= args.limit_controls <= 100: raise TaskError("invalid_limit", "limit-controls is 1..100")
                    codes = args.pages or [read_json(manifest).get("homePageId", "home")]
                    if len(codes) > 20: raise TaskError("invalid_limit", "Select at most 20 pages")
                    selected = [manifest.name]
                    for code in codes:
                        # Exact relative .tui paths support nested directories; plain codes use paths.pages.
                        name = code if code.endswith(".tui") else str(Path(pages) / (code + ".tui")).replace("\\", "/")
                        selected.append(name)
                        pair = str(Path(name).with_suffix(".lua")).replace("\\", "/")
                        if (root / pair).exists(): selected.append(pair)
                    if args.devices:
                        directory = root / devices
                        regular(directory, exists=False)
                        selected += [p.relative_to(root).as_posix() for p in directory.glob("*.json")]
                    request["limitControls"] = args.limit_controls
                request.update(manifest=manifest.name, files=snapshot(root, manifest, pages, devices, selected),
                               devicePaths={n:True for n in selected if n.startswith(devices+"/")})
            elif args.command == "template": request.update(name=args.name, params=read_json(args.params) if args.params else None)
            else: request["receipt"] = read_json(args.receipt)
            result = run_lua(request, lua_executable(args.lua))
            if args.command == "plan" and result.get("ok"):
                result["projectRoot"] = str(root)
                result["spec"] = request["spec"]
                originals = {f["path"]:f for f in request["files"]}
                for entry in result["files"]:
                    entry["bom"] = originals[entry["path"]]["bom"]
                    old = target_path(root, manifest, pages, devices, entry["path"]).read_bytes()
                    if sha(old) != entry["expectedSha256"]: raise TaskError("stale_source", entry["path"])
                    new = render(entry, old)
                    if len(new) > MAX_BYTES: raise TaskError("output_too_large", "A staged source exceeds 8 MiB")
                    entry["content"] = new.decode("utf-8-sig")
                    entry["newSha256"] = sha(new)
                data = (json.dumps(result, ensure_ascii=False, indent=2)+"\n").encode("utf-8")
                write_new(args.output, data)
                result = dict(ok=True, kind="hmi-batch-proposal", path=str(Path(args.output).absolute()), sha256=sha(data),
                              files=[dict(path=e["path"], operations=e["operations"]) for e in result["files"]], automaticExecution=False)
        print(json.dumps(result, ensure_ascii=False)); return 0 if result.get("ok") else 2
    except (TaskError, OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        result = dict(ok=False, error=dict(code=getattr(error,"code","task_host_error"), message=str(error), **getattr(error,"details",{})), automaticReplay=False)
        print(json.dumps(result, ensure_ascii=False)); return 2

if __name__ == "__main__": raise SystemExit(main())
