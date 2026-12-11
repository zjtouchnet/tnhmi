"""Maintainer-only native default/settings snapshot. Consumers need neither Qt nor TN."""
import argparse
import ctypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

SKILL = Path(__file__).resolve().parents[2]
FORBIDDEN_CONTROL_TYPES = {"pipeh", "pipev"}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--qt", type=Path, required=True)
    parser.add_argument("--vcvars", type=Path, required=True)
    parser.add_argument("--build-directory", type=Path, required=True)
    parser.add_argument("--pictures-directory", type=Path, help="Optional new directory for full Common Pic metadata and state previews")
    parser.add_argument("--common-pic-lib", type=Path)
    parser.add_argument("--common-pic-dll", type=Path)
    args = parser.parse_args()
    repo, qt, vcvars = (p.resolve(strict=True) for p in (args.repo, args.qt, args.vcvars))
    if os.name != "nt" or '"' in str(vcvars):
        raise ValueError("This maintenance build requires Windows VS2022")
    output = args.build_directory.resolve()
    output.mkdir(parents=True, exist_ok=False)
    setup = subprocess.run(f'cmd.exe /d /s /c ""{vcvars}" >nul && set"',
                           capture_output=True, check=True)
    # Capture compiler environment internally; do not log values or credentials.
    env = os.environ.copy()
    for line in setup.stdout.decode(errors="replace").splitlines():
        key, sep, value = line.partition("=")
        if sep and key: env[key.upper()] = value
    env["PATH"] = str(qt / "bin") + os.pathsep + env.get("PATH", "")
    env["QT_PLUGIN_PATH"] = str(qt / "plugins")
    compiler = shutil.which("cl.exe", path=env["PATH"])
    if not compiler: raise ValueError("VS2022 compiler unavailable after vcvars")
    scripts = SKILL / "scripts/maintainer"
    # The default exporter consumes this type/command table. Refresh it first,
    # otherwise newly added controls are silently omitted from native snapshots.
    subprocess.run([sys.executable, "-B", str(scripts / "refresh_catalogs.py"),
                    "--repo", str(repo), "--types-only"], check=True, timeout=600)
    drawlib_relative = "../../thirdparty/hmi_draw"
    drawlib_src = (repo / drawlib_relative).resolve(strict=True)
    pipe_metadata = SKILL / "catalogs/controls/pipe-endpoints.json"
    pipe_header = drawlib_src / "tn_draw_pipe.h"
    pipe_implementation = drawlib_src / "tn_draw_pipe.cpp"
    flags = [compiler, "/nologo", "/std:c++17", "/Zc:__cplusplus", "/permissive-",
             "/utf-8", "/EHsc", "/MD", "/I" + str(repo / "src")]
    flags += ["/I" + str(qt / "include" / part) for part in ("", "QtCore", "QtGui")]
    flags += ["/I" + str(drawlib_src)]
    flags += ["/Fo" + str(output) + os.sep]
    def run(command):
        previous = ctypes.windll.kernel32.SetErrorMode(3)
        try:
            subprocess.run([str(x) for x in command], env=env, cwd=repo, check=True, timeout=600)
        finally:
            ctypes.windll.kernel32.SetErrorMode(previous)
    settings_exe = output / "export_settings.exe"
    run(flags + [scripts / "export_settings.cpp", "/Fe" + str(settings_exe),
        "/link", "/LIBPATH:" + str(qt / "lib"), "Qt6Core.lib"])
    run([settings_exe, SKILL / "catalogs/site-settings.json"])
    resource = output / "defaults_resource.cpp"
    run([qt / "bin/rcc.exe", scripts / "export_defaults.qrc", "-o", resource])
    compiled_sources = ["src/editor/WidgetDefaults.cpp", "src/editor/TimelineRenderer.cpp",
                        "src/editor/bcg_chart_gauge/BCGChartGaugeCatalog.cpp",
                        "src/common/TranslationManager.cpp",
                        f"{drawlib_relative}/tn_draw_pipe.cpp"]
    sources = compiled_sources + [
        f"{drawlib_relative}/tn_draw_pipe.h",
        "doc/hmi-skill/scripts/maintainer/export_defaults.cpp",
        "doc/hmi-skill/scripts/maintainer/export_defaults.qrc",
        "doc/hmi-skill/scripts/maintainer/export_settings.cpp",
        "doc/hmi-skill/scripts/maintainer/export_native_catalogs.py",
        "doc/hmi-skill/scripts/maintainer/refresh_catalogs.py"]
    defaults_exe = output / "export_defaults.exe"
    run(flags + [scripts / "export_defaults.cpp"] + [repo / p for p in compiled_sources] +
        [resource, "/Fe" + str(defaults_exe), "/link", "/LIBPATH:" + str(qt / "lib"),
         "Qt6Core.lib", "Qt6Gui.lib"])
    run([defaults_exe, SKILL / "catalogs/widget-types.json",
         SKILL / "catalogs/controls/authoritative", pipe_metadata,
         pipe_header, pipe_implementation])
    for name in FORBIDDEN_CONTROL_TYPES:
        legacy_snapshot = SKILL / "catalogs/controls/authoritative" / (name + ".json")
        if legacy_snapshot.is_file():
            legacy_snapshot.unlink()
    sources += ["src/workspace/SiteSettingsTypes.h", "src/common/ProjectLanguageCatalog.h",
                "assets/config/widget_default_props.json"]
    result = {"createdUtc": datetime.now(timezone.utc).isoformat(),
        "sourceHashes": {p: digest(repo / p) for p in sources},
        "snapshotHashes": {p.relative_to(SKILL).as_posix(): digest(p)
            for p in [SKILL / "catalogs/site-settings.json", pipe_metadata] +
            sorted((SKILL / "catalogs/controls/authoritative").glob("*.json"))
            if p.stem.casefold() not in FORBIDDEN_CONTROL_TYPES},
        "scope": "Executed current source defaults and final settings definitions; not a full property-panel schema or runtime validation."}
    (SKILL / "catalogs/native-export-provenance.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.pictures_directory:
        if not args.common_pic_lib or not args.common_pic_dll:
            raise ValueError("Picture export requires existing --common-pic-lib and --common-pic-dll")
        library = args.common_pic_lib.resolve(strict=True)
        dll = args.common_pic_dll.resolve(strict=True)
        picture_output = args.pictures_directory.resolve()
        if picture_output.exists(): raise ValueError("Picture output must be a new directory")
        exe = output / "export_pictures.exe"
        run(flags + ["/I" + str(repo.parent / "draw_meta/fulldraw/src"), scripts / "export_pictures.cpp",
            repo / "src/common/CommonPictureCatalog.cpp", repo / "src/common/TranslationManager.cpp",
            "/Fe" + str(exe), "/link", "/LIBPATH:" + str(qt / "lib"),
            "Qt6Core.lib", "Qt6Gui.lib", "Qt6Core5Compat.lib", library])
        env["PATH"] = str(qt / "bin") + os.pathsep + str(dll.parent) + os.pathsep + env["PATH"]
        run([exe, picture_output])
        run([sys.executable, scripts / "audit_picture_catalog.py", picture_output, "--repo", repo, "--dll", dll])
    print(json.dumps({"success": True, "snapshots": len(result["snapshotHashes"])}))


if __name__ == "__main__":
    main()
