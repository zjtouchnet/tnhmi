"""In-memory checks for project declarations, separate from runtime identities."""
import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from project_security import validate_security


class ProjectSecurityTests(unittest.TestCase):
    def setUp(self):
        self.user = dict(userName="Operator", rightLevel=3, deliveryRequired=True, locked=True,
                         pendingActivation=True, roleId="Ops")
        self.permission = dict(permissionId="open", roleId="Ops", targetKind="control",
                               pageId="home", controlId="action", rightLevel=3)
        self.security = dict(schemaVersion=1, roles=[dict(roleId="Ops", rightLevel=3)],
                             users=[self.user], permissions=[self.permission])
        self.page = dict(ui_code="home", rightLevel=0,
                         widgets=[dict(widgetId="action", props=dict(rightLevel=3))])
        self.pages = {"home": ("home.tui", self.page)}

    def check(self):
        errors, warnings = [], []
        validate_security({"security": self.security}, self.pages, errors, warnings)
        return "\n".join(errors), "\n".join(warnings)

    def test_valid_pending_declaration_is_not_changed(self):
        snapshot = deepcopy((self.security, self.pages))
        self.assertEqual(self.check(), ("", ""))
        self.assertEqual((self.security, self.pages), snapshot)

    def test_file_check_uses_staged_declarations_and_page(self):
        import hmi
        manifest = SCRIPTS.parent / "assets/starter/project.tnp"
        file = manifest.parent / "pages/home.tui"
        doc = dict(hmi.read_json(manifest), security=self.security)
        page = hmi.read_json(file)
        page["widgets"][0].update(widgetId="action")
        page["widgets"][0]["props"]["rightLevel"] = 3
        def check():
            return hmi.check(manifest, staged={
                manifest: json.dumps(doc).encode(), file: json.dumps(page).encode()})
        self.assertTrue(check()["success"])
        self.assertFalse(any("security." in w for w in check()["warnings"]))
        page["widgets"][0]["props"]["rightLevel"] = 2
        self.assertTrue(any("security.permissions[0].rightLevel" in w for w in check()["warnings"]))
        self.security["roles"].append(dict(roleId="Ops", rightLevel=3))
        result = check()
        self.assertFalse(result["success"])
        self.assertTrue(any("security.roles[1].roleId" in e for e in result["errors"]))

    def test_empty_security_and_shipped_projects(self):
        for path in (SCRIPTS.parent / "assets").rglob("project.tnp"):
            with self.subTest(example=path.parent.name):
                self.security = json.loads(path.read_text(encoding="utf-8-sig")).get("security", {})
                self.assertEqual(self.check()[0], "")
        self.security = {}
        self.assertEqual(self.check(), ("", ""))
        self.security = {"schemaVersion": 1}
        self.assertIn("users/roles/permissions", self.check()[0])

    def test_exact_designer_presets_only(self):
        for preset, uid, name, level in (("builtin-admin-v1", "0", "admin", 9),
                                         ("builtin-user-v1", "1", "user", 1)):
            built_in = dict(userName=name, userId=uid, rightLevel=level, initialAccountPreset=preset,
                            deliveryRequired=False, locked=False, pendingActivation=False)
            self.security["users"] = [built_in]
            self.assertEqual(self.check(), ("", ""))
            for key, invalid in (("userId", "other"), ("userName", name.upper()), ("rightLevel", 4),
                                 ("deliveryRequired", 0), ("locked", 0), ("pendingActivation", 0),
                                 ("initialAccountPreset", [])):
                with self.subTest(preset=preset, field=key):
                    self.security["users"] = [dict(built_in, **{key: invalid})]
                    self.assertIn("initialAccountPreset", self.check()[0])

    def test_user_delivery_and_activation_are_boolean(self):
        for key in ("deliveryRequired", "locked", "pendingActivation"):
            for value in (None, 1, "true"):
                row = dict(self.user, **{key: value})
                if value is None:
                    del row[key]
                self.security["users"] = [row]
                self.assertIn(key, self.check()[0])
        self.security["users"] = [dict(self.user, locked=False, pendingActivation=False)]
        self.assertIn("pending users", self.check()[0])

    def test_user_name_case_insensitive_but_roles_and_permission_ids_exact(self):
        self.security["roles"].append(dict(roleId="ops", rightLevel=3))
        self.security["permissions"].append(dict(self.permission, permissionId="OPEN"))
        self.assertEqual(self.check(), ("", ""))
        self.security["users"].append(dict(self.user, userName=" operator "))
        self.security["roles"].append(dict(roleId=" Ops ", rightLevel=3))
        self.security["permissions"].append(dict(self.permission, permissionId=" open "))
        errors, _ = self.check()
        for key in ("users[1].userName", "roles[2].roleId", "permissions[2].permissionId"):
            self.assertIn(key, errors)

    def test_unknown_role_and_different_levels(self):
        self.user["roleId"] = "ops"
        self.permission["rightLevel"] = 4
        errors, _ = self.check()
        self.assertIn("users[0].roleId", errors)
        self.assertIn("permissions[0].roleId", errors)
        for group in ("roles", "users", "permissions"):
            for bad in (-1, 10, True, 1.5, "3"):
                self.security[group][0]["rightLevel"] = bad
                self.assertIn(f"{group}[0].rightLevel", self.check()[0])

    def test_recursive_credential_rejection_without_echoing_contents(self):
        self.user["metadata"] = [{"nested": {"ToKeN": "synthetic-marker"}}]
        errors, warnings = self.check()
        self.assertIn("credential fields", errors)
        self.assertNotIn("synthetic-marker", errors + warnings)

    def test_incomplete_target_is_an_error_but_unknown_target_is_a_warning(self):
        for key in ("targetKind", "pageId", "controlId"):
            self.security["permissions"] = [dict(self.permission, **{key: ""})]
            self.assertIn(key, self.check()[0])
        for key in ("pageId", "controlId"):
            self.security["permissions"] = [dict(self.permission, **{key: "missing"})]
            errors, warnings = self.check()
            self.assertEqual(errors, "")
            self.assertIn(key, warnings)

    def test_target_alignment_is_advisory_and_never_weakens_access(self):
        self.page["widgets"][0]["props"]["rightLevel"] = 9
        self.security["permissions"].append(dict(self.permission, targetKind="page", permissionId="view"))
        errors, warnings = self.check()
        self.assertEqual(errors, "")
        self.assertIn("page.rightLevel", warnings)
        self.assertIn("widget.props.rightLevel", warnings)
        self.assertEqual(self.page["widgets"][0]["props"]["rightLevel"], 9)


if __name__ == "__main__":
    unittest.main()
