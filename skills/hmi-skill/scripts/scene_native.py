"""Local bounded stdin/stdout adapter. No project or application startup."""
import hashlib
import json
import os
from pathlib import Path
import subprocess


def executable(designer):
    path = designer or os.environ.get("TN_HMI_DESIGNER_PATH")
    if not path:
        skill = Path(__file__).resolve().parents[1]
        if skill.parent.name == "resources" and skill.parent.parent.name == "AI":
            path = skill.parents[2] / "hmi_designer.exe"
    if not path or not Path(path).is_file():
        raise ValueError("Specify --designer pointing to a trusted local hmi_designer.exe")
    return Path(path).resolve(strict=True)


def invoke(designer, **request):
    exe = executable(designer)
    data = json.dumps(request, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(data) > 48 * 1024 * 1024:
        raise ValueError("Offline request exceeds 48 MiB")
    try:
        proc = subprocess.run([str(exe), "--scene3d-offline"], input=data, capture_output=True,
                              timeout=90, cwd=exe.parent, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Offline operation timed out") from exc
    if not proc.stdout:
        raise ValueError(f"Designer lacks the offline scene interface or failed ({proc.returncode})")
    result = json.loads(proc.stdout)
    if proc.returncode or not result.get("success"):
        raise ValueError(result.get("error") or "Native offline operation failed")
    return result


PROTECTED = b"TNRES2\r\n"
OVERHEAD = 144


def model_digest(data):
    # Only use this after load_model has authenticated the entire envelope.
    return data[-32:].hex() if data.startswith(PROTECTED) else hashlib.sha256(data).hexdigest()


def protected_info(path, data, designer=None):
    result = invoke(designer, mode="assetInfo", path=str(path.absolute()),
                    digest=hashlib.sha256(data).hexdigest())
    if result.get("sha256") != data[-32:].hex():
        raise ValueError("Protected model digest mismatch")
    return result
