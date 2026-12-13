"""Offline TNP declarations only. Never read a runtime account or authenticate."""
# SourceProjectManifest::validate and DefaultProjectUsers::isPreset.
_FORBIDDEN = {"password", "passwd", "passwordhash", "userpasswd", "credential",
              "secret", "token", "apikey", "cardno"}
_PRESETS = {"builtin-admin-v1": ("0", "admin", 9), "builtin-user-v1": ("1", "user", 1)}


def _has_credential(value):
    if isinstance(value, dict):
        return any(key.lower() in _FORBIDDEN or _has_credential(child) for key, child in value.items())
    if isinstance(value, list):
        return any(_has_credential(child) for child in value)
    return False


def _text(row, key):
    value = row.get(key)
    return value.strip() if isinstance(value, str) else ""


def _is_preset(row):
    preset = row.get("initialAccountPreset")
    expected = _PRESETS.get(preset) if isinstance(preset, str) else None
    return (expected is not None
            and (row.get("userId"), row.get("userName"), row.get("rightLevel")) == expected
            and row.get("deliveryRequired") is False and row.get("locked") is False
            and row.get("pendingActivation") is False)


def _rows(security, group, key, errors):
    seen = set()
    for i, row in enumerate(security[group]):
        path = f"security.{group}[{i}]"
        if not isinstance(row, dict):
            errors.append(f"{path}: expected an object")
            continue
        name = _text(row, key)
        identity = name.casefold() if key == "userName" else name
        if not name or identity in seen:
            errors.append(f"{path}.{key}: empty or duplicate {key}")
        seen.add(identity)
        level = row.get("rightLevel")
        if type(level) not in (int, float) or level not in range(10):
            errors.append(f"{path}.rightLevel: expected an integer from 0 to 9")
        yield row, path


def _check_target(row, path, pages, warnings):
    """Declaration consistency is advisory. The TUI has independent access levels."""
    if not pages:
        return
    page_id = _text(row, "pageId")
    page = pages.get(page_id.casefold(), pages.get(page_id))
    if isinstance(page, tuple):  # hmi.check stores (filename, page) by normalized ui_code.
        page = page[1]
    if not isinstance(page, dict):
        warnings.append(f"{path}.pageId: no matching .tui page")
        return
    target = page
    location = "page.rightLevel"
    if row["targetKind"] == "control":
        control_id = _text(row, "controlId")
        widgets = page.get("widgets")
        if not isinstance(widgets, list):
            return
        widget = next((w for w in widgets if isinstance(w, dict) and w.get("widgetId") == control_id), None)
        if not widget:
            warnings.append(f"{path}.controlId: no matching widgetId on the specified page")
            return
        target = widget.get("props", {})
        location = "widget.props.rightLevel"
    if not isinstance(target, dict) or target.get("rightLevel", 0) != row.get("rightLevel"):
        warnings.append(f"{path}.rightLevel differs from {location} in the .tui file")


def validate_security(manifest, pages, errors, warnings):
    security = manifest.get("security", {})
    if not security:  # SourceProjectManifest supplies an empty declaration.
        return
    if (not isinstance(security, dict) or type(security.get("schemaVersion")) is not int
            or security["schemaVersion"] != 1
            or any(not isinstance(security.get(key), list) for key in ("users", "roles", "permissions"))):
        errors.append("security must have schemaVersion 1 and users/roles/permissions arrays")
        return
    if _has_credential(security):
        errors.append("security must not contain credential fields")
        return

    levels = {}
    for role, _ in _rows(security, "roles", "roleId", errors):
        levels[_text(role, "roleId")] = role.get("rightLevel")
    for group, key in (("users", "userName"), ("permissions", "permissionId")):
        for row, path in _rows(security, group, key, errors):
            role_id = _text(row, "roleId")
            if role_id and (role_id not in levels or levels[role_id] != row.get("rightLevel")):
                errors.append(f"{path}.roleId: unknown role or different rightLevel")
            if group == "users":
                if not isinstance(row.get("deliveryRequired"), bool):
                    errors.append(f"{path}.deliveryRequired: expected a boolean")
                if "initialAccountPreset" in row:
                    if not _is_preset(row):
                        errors.append(f"{path}.initialAccountPreset: invalid built-in user declaration")
                elif row.get("locked") is not True or row.get("pendingActivation") is not True:
                    errors.append(f"{path}: pending users require locked=true and pendingActivation=true")
                continue

            kind = row.get("targetKind")
            if kind not in ("page", "control"):
                errors.append(f"{path}.targetKind: expected page or control")
            elif not _text(row, "pageId"):
                errors.append(f"{path}.pageId: required for page and control permissions")
            elif kind == "control" and not _text(row, "controlId"):
                errors.append(f"{path}.controlId: required for a control permission")
            else:
                _check_target(row, path, pages, warnings)
