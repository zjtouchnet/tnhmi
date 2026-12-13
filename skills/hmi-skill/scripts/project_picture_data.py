"""Check changed table inputs locally, then batch exact native checks when available."""
from contextlib import closing
from functools import lru_cache
import math
import sqlite3

from picture_db import database_path
import picture_data


# The unconditional numeric columns in hmi_draw_svg_parameters_data.inc.
# Other columns depend on the asset's actual renderer, not its filename.
_NUMERIC = {"value", "max", "weight", "sourceLayer", "targetLayer", "part1", "part2",
            "part3", "start", "end", "x", "y", "size"}


@lru_cache(maxsize=128)
def _registered_formats(path, modified, source):
    names = [source, source.encode("utf-8")]
    try:
        names.append(source.encode("gbk"))
    except UnicodeEncodeError:
        pass
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        marks = ",".join("?" for _ in names)
        rows = db.execute("SELECT DISTINCT lower(CAST(file_ext AS TEXT)) FROM bs_file "
                          "WHERE file_name IN (" + marks + ")", names)
        return {ext for (ext,) in rows if ext}


def _check_table(raw):
    from hmi import strict_json_loads
    if not isinstance(raw, str):
        raise ValueError("Expected a string containing the SVG data JSON.")
    if len(raw.encode("utf-8")) > 65536:
        raise ValueError("SVG data exceeds 64 KiB.")
    data = strict_json_loads(raw)
    if not isinstance(data, dict) or not data:
        raise ValueError("Expected a nonempty SVG data object.")
    if "columns" not in data and "rows" not in data:
        # SmartArt nodes and older native chart objects need the original SVG.
        return
    columns, rows = data.get("columns"), data.get("rows")
    if (not isinstance(columns, list) or not 1 <= len(columns) <= 32
            or not isinstance(rows, list) or len(rows) > 256):
        raise ValueError("Expected 1..32 columns and up to 256 rows.")
    names = [c.strip() if isinstance(c, str) else "" for c in columns]
    if not all(names) or len(set(names)) != len(names):
        raise ValueError("SVG data column names must be nonempty and unique.")
    for index, row in enumerate(rows):
        if not isinstance(row, list) or len(row) != len(names):
            raise ValueError(f"SVG data row width does not match the columns at rows[{index}].")
        for name, cell in zip(names, row):
            if cell is None:
                continue
            if type(cell) not in (int, float, str) or (type(cell) is float and not math.isfinite(cell)):
                raise ValueError(f"Expected text, finite number or null at rows[{index}]/{name}.")
            if name in _NUMERIC and str(cell).strip():
                try:
                    valid = "_" not in str(cell) and abs(float(cell)) <= 1e15
                except (ValueError, OverflowError):
                    valid = False
                if not valid:
                    raise ValueError(f"Invalid number at rows[{index}]/{name}.")


def _source(holder, keys):
    return next((v.strip() for key in keys if isinstance(v := holder.get(key), str) and v.strip()), "")


def _inputs(widget):
    props = widget.get("props")
    if not isinstance(props, dict):
        return
    root = _source(props, ("imageSource", "imageSrc", "iconSource", "fallbackImageSource", "fallbackImageSrc"))
    state_keys = ("imageSource", "imageSrc", "source")
    # savedOptions() uses the root table when the selected state's options
    # are empty. A single enabled frame then identifies the exact renderer.
    frames = props.get("imageStates") or props.get("stateImages")
    if not root and isinstance(frames, list) and len(frames) == 1:
        frame = frames[0]
        if isinstance(frame, dict) and frame.get("useImage", True) and not frame.get("pic_options"):
            root = _source(frame, state_keys)
    entries = [("props", "props", props, root)]
    for key in ("imageStates", "stateImages"):
        states = props.get(key)
        if isinstance(states, list):
            for i, state in enumerate(states):
                if isinstance(state, dict):
                    entries.append((f"props.{key}[{i}]", (key, str(state.get("value"))), state,
                                    _source(state, state_keys)))
    for path, identity, holder, source in entries:
        for suffix, values in (("", holder), (".pic_options", holder.get("pic_options"))):
            if not isinstance(values, dict):
                continue
            for name in ("json-value", "json_value"):
                if name in values:
                    field = suffix + "." + name
                    yield (identity, source, field), path + field, values[name]


def validate_picture_data(widget, previous_widget, context, errors, warnings, pending=None, catalog=None):
    """Ignore scalar values and unchanged data, including reordered image states."""
    kind = widget.get("widgetType")
    if kind not in ("picture", "svg", "container"):
        return
    old = {}
    if previous_widget and previous_widget.get("widgetType") == kind:
        for key, _, value in _inputs(previous_widget):
            old.setdefault(key, []).append(value)
    for key, field, raw in _inputs(widget):
        if raw in old.get(key, ()):
            old[key].remove(raw)
            continue
        _, source, location = key
        prefix = f"{context}: {field}: "
        if location != ".pic_options.json-value":
            errors.append(prefix + 'Use pic_options["json-value"] on the picture or the matching image state.')
            continue
        try:
            _check_table(raw)
        except (ValueError, RecursionError) as exc:
            errors.append(prefix + str(exc))
            continue
        try:
            if isinstance(catalog, dict):
                source = source.lstrip("@").strip()
                path = catalog.get(source, (None, None))[1]
            else:
                path = database_path()
            if path and source and not source.startswith("@"):
                formats = _registered_formats(path, path.stat().st_mtime_ns, source)
                if formats and "svg" not in formats:
                    errors.append(prefix + "The registered resource is not an SVG.")
                    continue
                if pending is not None and formats == {"svg"}:
                    pending.append((path, source, raw, prefix))
                    continue
        except (ValueError, OSError, sqlite3.Error):
            pass
        warnings.append(prefix + "Verify SVG data support and renderer-specific columns against the original SVG.")


def validate_pending(pending, errors, warnings):
    """One request per unique asset/input pair, with errors at all affected CIDs."""
    groups = {}
    for path, source, raw, prefix in pending:
        groups.setdefault(path, {}).setdefault((source, raw), []).append(prefix)
    counts = dict(passed=0, rejected=0, unavailable=0)
    for path, targets in groups.items():
        keys = list(targets)
        for start in range(0, len(keys), picture_data.MAX_REQUESTS):
            batch = keys[start:start + picture_data.MAX_REQUESTS]
            requests = [dict(shortFileName=name, jsonValue=raw) for name, raw in batch]
            try:
                results = picture_data.query(requests, database=path)
            except ValueError as exc:
                counts["unavailable"] += len(keys)-start
                warnings.append(f"SVG renderer checks unavailable for {len(keys)-start} distinct inputs: {exc}")
                break
            for key, result in zip(batch, results):
                if result.get("valid") is True:
                    counts["passed"] += 1
                    continue
                counts["rejected" if result.get("valid") is False else "unavailable"] += 1
                messages = errors if result.get("valid") is False else warnings
                reason = result.get("error") or "Verify data against the original SVG."
                messages.extend(prefix + reason for prefix in targets[key])
    return counts
