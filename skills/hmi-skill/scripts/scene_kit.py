"""Prepare a reviewable native Blender job. Never run a draft from this command."""
import ast
import hashlib
import json
import math
from pathlib import Path

from scene_sources import require


def job_ports(folder, doc):
    """Check the native job's port receipt against the GLB, in HMI coordinates."""
    receipt = folder / "result.json"
    require(receipt.resolve(strict=True) == receipt and receipt.stat().st_size <= 1024*1024,
            "Expected a bounded Blender result")
    result = json.loads(receipt.read_bytes())
    ports = result["ports"]
    require("error" not in result and isinstance(ports, list) and len(ports) <= 32,
            "Invalid Blender job")
    nodes = [n for n in doc["nodes"] if "tn_dn" in n.get("extras", {})]
    require(len(ports) == len(nodes) == len({p["name"] for p in ports}), "Port count mismatch")
    lookup = {p["name"]:p for p in ports}
    roots = set(doc["scenes"][0]["nodes"])
    for i, node in enumerate(doc["nodes"]):
        if "tn_dn" not in node.get("extras", {}):
            continue
        port = lookup.pop(node["name"])
        require(i in roots and "matrix" not in node and node.get("scale",[1,1,1])[1] > 0,
                "Keep kit ports at owner root")
        # glTF +Y corresponds to Blender's local +Z.
        x,y,z,w = node.get("rotation", [0,0,0,1])
        normal = [2*(x*y-z*w), 1-2*(x*x+z*z), 2*(y*z+x*w)]
        require(port["dn"] == node["extras"]["tn_dn"] and
                math.dist(port["p"],node.get("translation",[0,0,0])) < 1e-4 and
                math.dist(port["n"],normal) < 1e-4, "Port transform or DN changed: "+node["name"])
    return ports


def add_arguments(parser):
    parser.add_argument("draft", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="New file for hmi_scene3d edit request")
    parser.add_argument("--owner", help="Existing inspected object ID or a unique new one")
    parser.add_argument("--revision", help="Current inspected revision")


def assemble(draft):
    require(0 < draft.stat().st_size <= 65536, "Expected a bounded UTF-8 draft")
    code = draft.read_text("utf-8-sig")
    tree = ast.parse(code)
    require(any(isinstance(n, ast.Name) and n.id == "kit" for n in ast.walk(tree)),
            "Use kit calls here. Submit raw bpy through the existing designer review.")
    # Catch duplicate literal declarations before paying for a Blender launch.
    # Dynamic names and conditional branches are checked at construction time.
    declared = {}
    for stmt in tree.body:
        call = getattr(stmt, "value", None)
        if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute)
                or not isinstance(call.func.value, ast.Name) or call.func.value.id != "kit"
                or call.func.attr == "material" or not call.args):
            continue
        first = call.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            prior = declared.setdefault(first.value, stmt.lineno)
            require(prior == stmt.lineno, f"Duplicate part {first.value} at lines {prior}, {stmt.lineno}")
    library = Path(__file__).with_name("blender_parts.py").read_text("utf-8")
    text = library + "\n# --- Begin operator-reviewed recipe ---\n" + code
    require(len(text.encode("utf-16-le")) <= 131072, "Split owners or shorten the recipe")
    compile(text, "model.py", "exec")
    return text


def run(args):
    try:
        text = assemble(args.draft)
    except SyntaxError as exc:
        raise ValueError(f"Check draft line {exc.lineno}: {exc.msg}") from exc
    request = dict(mode="edit", code=text)
    if args.owner:
        request["owner"] = args.owner
    if args.revision:
        request["revision"] = args.revision
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(request, stream, ensure_ascii=False)
    return dict(success=True, out=str(args.out), reviewed=False,
                codeSha256=hashlib.sha256(text.encode()).hexdigest(),
                next="Review code before hmi_scene3d edit. Do not overwrite an existing owner.")
