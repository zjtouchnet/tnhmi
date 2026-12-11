"""Regression tests for exact native control-schema synchronization."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().with_name("refresh_catalogs.py")
SPEC = importlib.util.spec_from_file_location("refresh_catalogs", SCRIPT)
REFRESH = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(REFRESH)

REPO = SCRIPT.parents[4]
SKILL = REPO / "doc" / "hmi-skill"
CATALOGS = SKILL / "catalogs"
RUNTIME_SCHEMA_SOURCE = REPO / "doc" / "runtime_widget_schemas_actual" / "controls"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def find_definition(schema, path):
    for list_name in ("propertyDefs", "optionalPropertyDefs"):
        for definition in schema.get(list_name, []):
            if definition.get("path") == path:
                return definition
    raise AssertionError(f"Missing property definition: {path}")


class ControlSchemaSyncTest(unittest.TestCase):
    def test_grid_recipe_binding_is_writable_without_changing_static_defaults(self):
        native = read_json(CATALOGS / "controls/authoritative/grid.json")
        fields = read_json(CATALOGS / "controls/fields/grid.json")
        source = read_json(RUNTIME_SCHEMA_SOURCE / "grid.schema.json")
        packaged = read_json(CATALOGS / "controls/controls/grid.schema.json")
        refreshed = REFRESH._sync_one_control_schema("grid", native, fields, source)
        for schema in (source, packaged, refreshed):
            for path, kind in (("gridRecipeId", "string"), ("gridRecipeSelectedOnly", "boolean")):
                with self.subTest(path=path, schema=schema["schemaVersion"]):
                    definition = find_definition(schema, path)
                    self.assertEqual(definition["type"], kind)
                    self.assertIs(definition["presentByDefault"], False)
                    self.assertNotIn(path, schema["defaultProps"])
                    self.assertNotIn(path, schema["nonAuthoritativeDedicatedPaths"])

    def test_slider_step_and_orientation_are_published_optional_fields(self):
        native = read_json(CATALOGS / "controls/authoritative/slider.json")
        fields = read_json(CATALOGS / "controls/fields/slider.json")
        source = read_json(RUNTIME_SCHEMA_SOURCE / "slider.schema.json")
        packaged = read_json(CATALOGS / "controls/controls/slider.schema.json")
        refreshed = REFRESH._sync_one_control_schema("slider", native, fields, source)
        for path, kind in (("step", "integer"), ("orientation", "string"),
                           ("invertedAppearance", "boolean")):
            with self.subTest(path=path):
                self.assertEqual(find_definition(refreshed, path)["type"], kind)
                self.assertNotIn(path, refreshed["defaultProps"])
                self.assertNotIn(path, refreshed["nonAuthoritativeDedicatedPaths"])
        self.assertEqual(find_definition(refreshed, "step")["minimum"], 1)
        self.assertEqual(find_definition(refreshed, "orientation")["enum"], ["horizontal", "vertical"])

    def test_boxplot_axis_options_match_native_defaults(self):
        native = read_json(CATALOGS / "controls/authoritative/boxplot-chart.json")
        defaults = native["defaultProperties"]
        for root in (RUNTIME_SCHEMA_SOURCE, CATALOGS / "controls" / "controls"):
            with self.subTest(schema=root):
                variant = read_json(root / "chart.schema.json")["variantDefs"]["boxplot-chart"]
                for axis_label, axis in (("xAxis", "x"), ("yAxis", "y")):
                    for key in ("visible", "gridVisible"):
                        definition = find_definition(variant, f"{axis_label}.{key}")
                        self.assertEqual(definition["type"], "boolean")
                        self.assertIs(defaults[axis_label][key], True)
                        self.assertIs(variant["defaultProps"][axis_label][key], True)
                    for key in ("min", "max", "labelFormat"):
                        path = f"axis.{axis}.{key}"
                        self.assertEqual(find_definition(variant, path)["type"], "string")
                        self.assertEqual(variant["defaultProps"][path], defaults[path])
                        self.assertIn(path, variant["flatPropertyPaths"])

    def test_time_gauge_interval_shapes_remain_writable_after_catalog_refresh(self):
        native = read_json(CATALOGS / "controls/authoritative/time-gauge.json")
        fields = read_json(CATALOGS / "controls/fields/time-gauge.json")
        schema = read_json(RUNTIME_SCHEMA_SOURCE / "time-gauge.schema.json")
        packaged = read_json(CATALOGS / "controls/controls/time-gauge.schema.json")
        self.assertEqual(schema, packaged)
        refreshed = REFRESH._sync_one_control_schema("time-gauge", native, fields, schema)
        self.assertEqual(refreshed, packaged)
        for path in ("durationHours", "intervals", "majorStep", "maximum", "minimum",
                     "minorStep", "scaleLabels", "startPosition", "startTime", "frameWidth"):
            with self.subTest(path=path):
                self.assertFalse(find_definition(refreshed, path)["presentByDefault"])
                self.assertNotIn(path, refreshed["nonAuthoritativeDedicatedPaths"])
                self.assertNotIn(path, refreshed["defaultProps"])
        self.assertEqual(find_definition(refreshed, "scaleLabels")["itemSchema"], {"type": "string"})
        properties = find_definition(refreshed, "intervals")["itemSchema"]["properties"]
        self.assertEqual(properties["startTime"], {"type": "string"})
        self.assertEqual(properties["duration"], {"type": "number"})
        self.assertEqual(properties["color"], {"type": "string"})

    def test_bit_lamp_dialog_fields_are_published_but_not_initial_defaults(self):
        native = read_json(CATALOGS / "controls/authoritative/bit_lamp.json")
        fields = read_json(CATALOGS / "controls/fields/bit_lamp.json")
        schema = read_json(RUNTIME_SCHEMA_SOURCE / "bit_lamp.schema.json")
        packaged = read_json(CATALOGS / "controls/controls/bit_lamp.schema.json")
        self.assertEqual(schema, packaged)
        refreshed = REFRESH._sync_one_control_schema("bit_lamp", native, fields, schema)
        self.assertEqual(refreshed, packaged)
        expected = {
            "outputReverse": ("boolean", False),
            "indicatorMode": ("string", "none"),
            "fallbackImageEnabled": ("boolean", True),
        }
        for path, (value_type, editor_default) in expected.items():
            with self.subTest(path=path):
                definition = find_definition(refreshed, path)
                self.assertEqual(definition["type"], value_type)
                self.assertEqual(definition["editorDefault"], editor_default)
                self.assertFalse(definition["presentByDefault"])
                self.assertNotIn(path, native["defaultProperties"])
                self.assertNotIn(path, refreshed["defaultProps"])
                self.assertNotIn(path, refreshed["nonAuthoritativeDedicatedPaths"])
        self.assertEqual(find_definition(refreshed, "indicatorMode")["enum"],
                         ["none", "showWhen0", "showWhen1", "blinkWhen0", "blinkWhen1"])

    def test_template_lists_publish_row_objects_keyed_by_template_cid(self):
        for widget_type in ("ui_list", "list_view"):
            with self.subTest(widget_type=widget_type):
                native = read_json(CATALOGS / f"controls/authoritative/{widget_type}.json")
                fields = read_json(CATALOGS / f"controls/fields/{widget_type}.json")
                name = f"{widget_type}.schema.json"
                schema = read_json(RUNTIME_SCHEMA_SOURCE / name)
                packaged_schema = read_json(CATALOGS / "controls/controls" / name)
                row_contract = find_definition(schema, "rows")
                self.assertEqual(row_contract, find_definition(packaged_schema, "rows"))
                item_schema = row_contract["itemSchema"]
                self.assertEqual(item_schema, {"type": "object", "properties": {},
                                               "additionalProperties": True})
                self.assertNotIn("rows", schema["unsupportedArrayMutationPaths"])
                self.assertNotIn("rows", packaged_schema["unsupportedArrayMutationPaths"])
                self.assertTrue(REFRESH._array_item_schema_is_exact(
                    [{"la1": "设备一号", "lcd1": 37.5, "meta": {"station": "W01"}},
                     {"la1": "设备二号", "lcd1": 24}], item_schema))
                self.assertFalse(REFRESH._array_item_schema_is_exact(["设备一号"], item_schema))
                legacy_schema = json.loads(json.dumps(schema))
                find_definition(legacy_schema, "rows").update(
                    sourceLayer="authoritative-default-types", itemSchema={})
                legacy_schema["unsupportedArrayMutationPaths"].append("rows")
                refreshed = REFRESH._sync_one_control_schema(widget_type, native, fields, legacy_schema)
                self.assertEqual(find_definition(refreshed, "rows"), row_contract)
                self.assertNotIn("rows", refreshed["unsupportedArrayMutationPaths"])

    def test_function_key_dialog_fields_stay_optional_not_native_defaults(self):
        native = read_json(CATALOGS / "controls/authoritative/function_key.json")
        fields = read_json(CATALOGS / "controls/fields/function_key.json")
        schema = read_json(RUNTIME_SCHEMA_SOURCE / "function_key.schema.json")
        self.assertEqual(schema, read_json(CATALOGS / "controls/controls/function_key.schema.json"))
        self.assertEqual(set(native["defaultProperties"]["functionKey"]),
                         {"actionType", "windowFunction", "vectorAppearance"})
        expected = {
            "description": ("string", ""),
            "closePopupWithParent": ("boolean", False),
            "showPopupCloseButton": ("boolean", True),
            "popupSettings.titleBarVisible": ("boolean", True),
            "popupSettings.positionMode": ("string", "center"),
            "popupSettings.x": ("integer", 0), "popupSettings.y": ("integer", 0),
            "executeScript.functionName": ("string", ""),
            "calculator.keepOpenAfterPaste": ("boolean", False),
            "calculator.transition": ("object", {}),
            "screenCapture.grayscale": ("boolean", False),
            "screenCapture.cropWindow": ("boolean", False),
            "importUserData.functionMode": ("string", "emailSettingsContacts"),
            "importUserData.dataPosition": ("string", "usb"),
            "importUserData.accountMode": ("string", "overwrite"),
            "importUserData.deleteSource": ("boolean", False),
        }
        for root in ("windowTransition", "calculator.transition"):
            for phase in ("start", "end"):
                for key, value, kind in (("type", "none", "string"),
                                         ("durationMs", 300, "integer"),
                                         ("direction", "left", "string")):
                    expected[f"{root}.{phase}.{key}"] = (kind, value)
        optional = {field["path"]: field for field in schema["optionalPropertyDefs"]}
        self.assertEqual(len(expected), 28)
        native_paths = {tuple(field["pathComponents"]) for field in fields["fields"]}
        for suffix, (kind, value) in expected.items():
            path = "functionKey." + suffix
            definition = optional[path]
            self.assertEqual(definition["type"], kind)
            self.assertIs(definition["presentByDefault"], False)
            self.assertEqual(definition["editorDefault"], value)
            self.assertNotIn("defaultValue", definition)
            self.assertIn(path, schema["flatPropertyPaths"])
            self.assertNotIn(tuple(["props"] + path.split(".")), native_paths)
        self.assertNotIn("enum", optional["functionKey.windowTransition.start.type"])
        self.assertIn("fade", optional["functionKey.windowTransition.start.type"]["knownValues"])
        self.assertEqual(optional["functionKey.popupSettings.positionMode"]["enum"],
                         ["center", "custom"])
        for suffix in ("popupSettings.x", "popupSettings.y"):
            field = optional["functionKey." + suffix]
            self.assertEqual((field["minimum"], field["maximum"]), (-99999, 99999))
        before_sync = json.loads(json.dumps(schema))
        self.assertEqual(REFRESH._sync_one_control_schema("function_key", native,
                                                        fields, schema), before_sync)

    def test_thermo_value_position_schema_matches_native_and_save_contract(self):
        native = read_json(CATALOGS / "controls/authoritative/thermo.json")
        fields = read_json(CATALOGS / "controls/fields/thermo.json")
        schema = read_json(RUNTIME_SCHEMA_SOURCE / "thermo.schema.json")
        self.assertEqual(schema, read_json(CATALOGS / "controls/controls/thermo.schema.json"))
        definition = find_definition(schema, "valuePosition")
        self.assertEqual(definition["type"], "string")
        self.assertEqual(definition["enum"], ["top", "bottom", "left", "right"])
        self.assertIs(definition["presentByDefault"], True)
        self.assertEqual(definition["defaultValue"], native["defaultProperties"]["valuePosition"])
        self.assertEqual(definition["defaultValue"], "bottom")
        self.assertIn("valuePosition", schema["flatPropertyPaths"])
        self.assertNotIn("none", definition["enum"], "none is editor-only showValue=false")
        before_sync = json.loads(json.dumps(schema))
        self.assertEqual(REFRESH._sync_one_control_schema("thermo", native, fields, schema), before_sync)

    def test_registered_map_view_survives_display_name_omission(self):
        canonical = REFRESH.canonical_widget_type_names(
            (REPO / "src/ai/PlatformCapabilityCatalog.cpp").read_text(encoding="utf-8-sig"))
        self.assertIn("map_view", canonical)
        insertable = REFRESH.designer_insertable_canonical_types(
            (REPO / "src/ai/PlatformCapabilityCatalog.cpp").read_text(encoding="utf-8-sig"),
            (REPO / "src/editor/WidgetDefaults.cpp").read_text(encoding="utf-8-sig"))
        self.assertIn("map_view", insertable)
        self.assertNotIn("frame", insertable)
        self.assertNotIn("unknown", insertable)
        with self.assertRaises(ValueError):
            REFRESH.canonical_widget_type_names("unrecognized source")

    def test_map_view_source_derived_defaults_keep_literal_source_mode(self):
        native = read_json(CATALOGS / "controls/authoritative/map_view.json")
        fields = read_json(CATALOGS / "controls/fields/map_view.json")["fields"]
        self.assertEqual(native["sourceDerivation"]["kind"], "reviewed-source-not-executed-native-export")
        self.assertEqual(native["defaultSize"], {"width": 200, "height": 80})
        self.assertEqual(len(fields), 28)
        mode = next(f for f in fields if f["pathComponents"] == ["props", "source.mode"])
        self.assertEqual(mode["default"], "file")
        self.assertFalse(any(f["pathComponents"] == ["props", "source", "mode"] for f in fields))
        self.assertFalse(native["supportsReadBinding"])
        for schema_path in (RUNTIME_SCHEMA_SOURCE / "map_view.schema.json", CATALOGS / "controls/controls/map_view.schema.json"):
            self.assertEqual(read_json(schema_path)["defaultLayout"], native["defaultSize"])

    def test_container_material_contract_has_optional_legacy_safe_defaults(self):
        native = read_json(CATALOGS / "controls/authoritative/container.json")
        schema = read_json(RUNTIME_SCHEMA_SOURCE / "container.schema.json")
        packaged = read_json(CATALOGS / "controls/controls/container.schema.json")
        self.assertEqual(schema, packaged)
        defaults = {"showParticles": False, "materialType": "liquid", "particleSize": 3,
                    "particleColor": "", "particleDensity": "medium"}
        for key, value in defaults.items():
            self.assertEqual(native["defaultProperties"][key], value)
            self.assertEqual(schema["defaultProps"][key], value)
            self.assertEqual(find_definition(schema, key)["defaultValue"], value)
        self.assertEqual(find_definition(schema, "materialType")["enum"],
                         ["liquid", "powder", "sand", "round_granules", "long_granules", "chunks", "slurry"])
        self.assertEqual(find_definition(schema, "particleDensity")["enum"], ["sparse", "medium", "dense"])
        size = find_definition(schema, "particleSize")
        self.assertEqual((size["type"], size["minimum"], size["maximum"]), ("number", 1, 20))
        result = REFRESH._sync_one_control_schema("container", native,
            read_json(CATALOGS / "controls/fields/container.json"), schema)
        self.assertEqual(result, schema, "Repeated schema sync must retain the semantic constraints")

    def test_timeline_rows_have_optional_native_fields_and_typed_time_aliases(self):
        for widget_type in ("event_timeline", "state_timeline", "mileston"):
            schema = REFRESH._timeline_item_schema(widget_type)
            self.assertNotIn("required", schema)
            self.assertIs(schema["additionalProperties"], False)
            native_rows = read_json(CATALOGS / "controls" / "authoritative" /
                                    f"{widget_type}.json")["defaultProperties"]["value"]
            self.assertTrue(REFRESH._array_item_schema_is_exact(native_rows, schema))
            self.assertTrue(REFRESH._array_item_schema_is_exact(
                [{"name": "设备 A", "time": 1791244800000,
                  "description": "输入值保留", "state": "运行"}], schema))
            self.assertTrue(REFRESH._array_item_schema_is_exact([{}], schema))
            self.assertFalse(REFRESH._array_item_schema_is_exact([{"start": True}], schema))
            self.assertFalse(REFRESH._array_item_schema_is_exact([{"end": 1.25}], schema))
            self.assertFalse(REFRESH._array_item_schema_is_exact([{"title": {}}], schema))
            self.assertFalse(REFRESH._array_item_schema_is_exact([{"invented": 0}], schema))
            self.assertFalse(REFRESH._array_item_schema_is_exact([False], schema))
        self.assertIsNone(REFRESH._timeline_item_schema("picture"))

    def test_existing_local_control_schema_edits_remain_present(self):
        for root in (RUNTIME_SCHEMA_SOURCE, CATALOGS / "controls" / "controls"):
            calendar = read_json(root / "calendar.schema.json")
            self.assertIs(calendar["defaultProps"]["showWeekNumbers"], True)

            map_view = read_json(root / "map_view.schema.json")
            for path in ("initialZoom", "minZoom", "maxZoom", "zoomEnabled", "panEnabled",
                         "strokeColor", "strokeWidth", "fillColor", "fillOpacity",
                         "pointFillColor", "pointStrokeColor", "pointSize"):
                self.assertIn(path, map_view["defaultProps"])

            switch_gauge = read_json(root / "switch-gauge.schema.json")
            self.assertEqual(switch_gauge["defaultProps"]["backgroundColor"], "transparent")

            tree = read_json(root / "tree.schema.json")
            self.assertEqual(tree["defaultProps"]["contextMenu"], [])
            self.assertEqual(tree["defaultProps"]["currentNodeId"], "")
            self.assertEqual(tree["defaultProps"]["currentText"], "")
            self.assertIs(tree["defaultProps"]["showHeader"], False)

    def test_edit_password_mode_is_optional_source_backed_string(self):
        source = read_json(RUNTIME_SCHEMA_SOURCE / "edit.schema.json")
        definition = find_definition(source, "inputMode")
        self.assertIn(definition, source["optionalPropertyDefs"])
        self.assertEqual(definition["type"], "string")
        self.assertEqual(definition["enum"], ["text", "password", "integer", "float"])
        self.assertIs(definition["presentByDefault"], False)
        self.assertNotIn("inputMode", source["defaultProps"])
        self.assertIn("inputMode", source["flatPropertyPaths"])
        self.assertTrue(REFRESH._matches_json_type("string", "password"))
        self.assertFalse(REFRESH._matches_json_type("string", True))
        with tempfile.TemporaryDirectory(prefix="hmi-edit-password-sync-") as temporary:
            root = Path(temporary)
            REFRESH.synchronize_control_schemas(
                CATALOGS, RUNTIME_SCHEMA_SOURCE, root / "runtime", root / "package",
                widget_types=["edit"])
            for output in (root / "runtime", root / "package"):
                synchronized = read_json(output / "edit.schema.json")
                self.assertEqual(find_definition(synchronized, "inputMode"), definition)
                self.assertIn("inputMode", synchronized["nonAuthoritativeDedicatedPaths"])
                self.assertNotIn("inputMode", synchronized["defaultProps"])

    def test_grid_hide_scrollbars_is_optional_source_backed_boolean(self):
        source = read_json(RUNTIME_SCHEMA_SOURCE / "grid.schema.json")
        definition = find_definition(source, "hideScrollBars")
        self.assertIn(definition, source["optionalPropertyDefs"])
        self.assertEqual(definition["type"], "boolean")
        self.assertIs(definition["defaultValue"], False)
        self.assertIs(definition["presentByDefault"], False)
        self.assertEqual(definition["sourceLayer"], "designer-runtime-grid")
        self.assertIn("hideScrollBars", source["flatPropertyPaths"])
        self.assertNotIn("hideScrollBars", source["defaultProps"])

        for value in (True, False):
            self.assertTrue(REFRESH._matches_json_type(definition["type"], value))
        for value in (1, 0, "true", "false", None, [], {}):
            self.assertFalse(REFRESH._matches_json_type(definition["type"], value))

        # The existing maintainer sync is the owner of the packaged schema.
        # Verify its dedicated-path convention in isolated outputs; do not edit
        # generated catalogs directly or inject an absent native default.
        with tempfile.TemporaryDirectory(prefix="hmi-grid-hide-scrollbars-sync-") as temporary:
            root = Path(temporary)
            runtime_out = root / "runtime-controls"
            package_out = root / "skill-controls"
            report = REFRESH.synchronize_control_schemas(
                CATALOGS, RUNTIME_SCHEMA_SOURCE, runtime_out, package_out,
                widget_types=["grid"])
            self.assertEqual(report["nativeTypes"], 1)
            for output in (runtime_out, package_out):
                synchronized = read_json(output / "grid.schema.json")
                synchronized_definition = find_definition(synchronized, "hideScrollBars")
                self.assertEqual(synchronized_definition, definition)
                self.assertIn("hideScrollBars", synchronized["flatPropertyPaths"])
                self.assertIn("hideScrollBars", synchronized["nonAuthoritativeDedicatedPaths"])
                self.assertNotIn("hideScrollBars", synchronized["defaultProps"])
            self.assertEqual(read_json(runtime_out / "grid.schema.json"),
                             read_json(package_out / "grid.schema.json"))

    def test_shared_binding_fields_follow_exact_native_capabilities(self):
        expected_types = {"type": "string", "length": "integer", "bitStart": "integer"}
        capability_bindings = (
            ("supportsReadBinding", "readDevice", "designer-read-binding"),
            ("supportsWriteBinding", "writeDevice", "designer-write-binding"),
        )
        with tempfile.TemporaryDirectory(prefix="hmi-binding-schema-sync-") as temporary:
            root = Path(temporary)
            runtime_out = root / "runtime-controls"
            package_out = root / "skill-controls"
            report = REFRESH.synchronize_control_schemas(
                CATALOGS, RUNTIME_SCHEMA_SOURCE, runtime_out, package_out,
                widget_types=["lcd", "numeric-indicator", "set_word", "button", "pdf"])
            self.assertEqual(set(report["selectedTypes"]),
                             {"lcd", "numeric-indicator", "set_word", "button", "pdf"})
            self.assertEqual({path.name for path in runtime_out.glob("*.schema.json")},
                             {"lcd.schema.json", "numeric-indicator.schema.json", "set_word.schema.json",
                              "button.schema.json", "pdf.schema.json"})
            self.assertEqual({path.name for path in package_out.glob("*.schema.json")},
                             {"lcd.schema.json", "numeric-indicator.schema.json", "set_word.schema.json",
                              "button.schema.json", "pdf.schema.json"})

            for widget_type in report["selectedTypes"]:
                authoritative = read_json(CATALOGS / "controls" / "authoritative" /
                                          f"{widget_type}.json")
                schema = read_json(package_out / f"{widget_type}.schema.json")
                defaults = authoritative["defaultProperties"]
                for capability, binding_name, source_layer in capability_bindings:
                    supported = authoritative.get(capability) is True
                    native_binding_defaults = defaults.get(binding_name, {})
                    for field_name, field_type in expected_types.items():
                        path = f"{binding_name}.{field_name}"
                        self.assertNotIn(field_name, native_binding_defaults)
                        if supported:
                            definition = find_definition(schema, path)
                            self.assertIn(definition, schema["optionalPropertyDefs"])
                            self.assertEqual(definition["type"], field_type)
                            self.assertIs(definition["presentByDefault"], False)
                            self.assertEqual(definition["sourceLayer"], source_layer)
                            self.assertNotIn("defaultValue", definition)
                            self.assertFalse({"enum", "minimum", "maximum"} & set(definition))
                            self.assertIn(path, schema["flatPropertyPaths"])
                            if widget_type in {"lcd", "bit_lamp", "numeric-indicator"}:
                                self.assertNotIn(path, schema["nonAuthoritativeDedicatedPaths"])
                        else:
                            self.assertNotIn(path, {item.get("path") for item in
                                                     schema.get("propertyDefs", []) +
                                                     schema.get("optionalPropertyDefs", [])})
                        self.assertNotIn(field_name,
                                         schema["defaultProps"].get(binding_name, {}))

            # Exact JSON types reject Python's bool-as-int corner case too.
            for value in ("DInt", "", "int32"):
                self.assertTrue(REFRESH._matches_json_type("string", value))
            for value in (1, 0, -1):
                self.assertTrue(REFRESH._matches_json_type("integer", value))
            for value in (True, False, 1.0, "1", None, [], {}):
                self.assertFalse(REFRESH._matches_json_type("integer", value))
            for value in (1, None, [], {}):
                self.assertFalse(REFRESH._matches_json_type("string", value))

            second = REFRESH.synchronize_control_schemas(
                CATALOGS, RUNTIME_SCHEMA_SOURCE, runtime_out, package_out,
                widget_types=["lcd", "numeric-indicator", "set_word", "button", "pdf"])
            self.assertEqual(second["writtenRuntime"], [])
            self.assertEqual(second["writtenPackage"], [])

    def test_shared_binding_fields_preserve_dedicated_metadata_and_reject_conflicts(self):
        widget_type = "numeric-indicator"
        authoritative = read_json(CATALOGS / "controls" / "authoritative" /
                                  f"{widget_type}.json")
        fields = read_json(CATALOGS / "controls" / "fields" / f"{widget_type}.json")
        source = read_json(RUNTIME_SCHEMA_SOURCE / f"{widget_type}.schema.json")
        dedicated = {"path": "readDevice.type", "type": "string",
                     "presentByDefault": False, "sourceLayer": "reviewed-device-protocol",
                     "enum": ["Bool", "DInt"], "customNote": "preserve"}
        source["optionalPropertyDefs"] = [item for item in source.get("optionalPropertyDefs", [])
                                          if item.get("path") != dedicated["path"]]
        source["optionalPropertyDefs"].append(dedicated.copy())

        result = REFRESH._sync_one_control_schema(
            widget_type, authoritative, fields, source)
        self.assertEqual(find_definition(result, "readDevice.type"), dedicated)
        self.assertIn("readDevice.type", result["flatPropertyPaths"])
        self.assertNotIn("type", result["defaultProps"]["readDevice"])

        conflict = read_json(RUNTIME_SCHEMA_SOURCE / f"{widget_type}.schema.json")
        conflict["optionalPropertyDefs"] = [item for item in conflict.get("optionalPropertyDefs", [])
                                            if item.get("path") != dedicated["path"]]
        conflict["optionalPropertyDefs"].append(
            {**dedicated, "type": "integer"})
        with self.assertRaisesRegex(ValueError, "Shared binding property type conflict"):
            REFRESH._sync_one_control_schema(widget_type, authoritative, fields, conflict)

    def test_authoritative_index_field_counts_match_catalog(self):
        controls = CATALOGS / "controls"
        index = read_json(controls / "authoritative-index.json")
        for entry in index["controls"]:
            with self.subTest(control=entry["requestedType"]):
                fields = read_json(controls / entry["fields"])["fields"]
                self.assertEqual(entry["fieldCount"], len(fields))

    def test_shared_binding_only_sync_preserves_both_schema_baselines(self):
        index = read_json(CATALOGS / "controls" / "authoritative-index.json")
        native_types = sorted({entry["widgetType"] for entry in index["controls"]},
                              key=str.casefold)
        read_supported = set()
        write_supported = set()
        for widget_type in native_types:
            authoritative = read_json(CATALOGS / "controls" / "authoritative" /
                                      f"{widget_type}.json")
            if authoritative.get("supportsReadBinding") is True:
                read_supported.add(widget_type)
            if authoritative.get("supportsWriteBinding") is True:
                write_supported.add(widget_type)
        self.assertEqual(set(native_types), {row["widgetType"] for row in read_json(CATALOGS / "widget-types.json")["types"]})
        self.assertEqual(len(read_supported), 48)
        self.assertEqual(len(write_supported), 21)
        self.assertEqual(len(read_supported & write_supported), 20)

        baselines = (
            ("runtime", RUNTIME_SCHEMA_SOURCE),
            ("package", CATALOGS / "controls" / "controls"),
        )
        with tempfile.TemporaryDirectory(prefix="hmi-shared-binding-only-") as temporary:
            root = Path(temporary)
            for label, schema_source in baselines:
                with self.subTest(baseline=label):
                    schema_output = root / label
                    source_files = {path.name: path.read_bytes()
                                    for path in schema_source.glob("*.schema.json")}
                    report = REFRESH.synchronize_shared_binding_schemas(
                        CATALOGS, schema_source, schema_output)
                    self.assertEqual(report["nativeTypes"], len(native_types))
                    self.assertEqual(set(report["selectedTypes"]), set(native_types))
                    self.assertEqual(report["readEnabledTypes"], 48)
                    self.assertEqual(report["writeEnabledTypes"], 21)
                    self.assertEqual(len(report["writtenSchemas"]), len(native_types))
                    self.assertEqual({path.name for path in schema_output.glob("*.schema.json")},
                                     {f"{widget_type}.schema.json" for widget_type in native_types})
                    self.assertFalse((schema_output / "pipeh.schema.json").exists())
                    self.assertFalse((schema_output / "pipev.schema.json").exists())

                    for widget_type in native_types:
                        old = read_json(schema_source / f"{widget_type}.schema.json")
                        new = read_json(schema_output / f"{widget_type}.schema.json")
                        authoritative = read_json(CATALOGS / "controls" / "authoritative" /
                                                  f"{widget_type}.json")
                        expected = REFRESH._shared_binding_optional_property_definitions(authoritative)
                        expected_by_path = {definition["path"]: definition for definition in expected}
                        old_definitions = {
                            item["path"]: item
                            for list_name in ("propertyDefs", "optionalPropertyDefs")
                            for item in old.get(list_name, [])
                            if isinstance(item, dict) and isinstance(item.get("path"), str)
                        }
                        old_optional = old.get("optionalPropertyDefs", [])
                        expected_new = [definition for definition in expected
                                        if definition["path"] not in old_definitions]
                        self.assertEqual(new["optionalPropertyDefs"], old_optional + expected_new)
                        self.assertEqual(new.get("defaultProps"), old.get("defaultProps"))
                        self.assertEqual(new.get("propertyDefs", []), old.get("propertyDefs", []))
                        changed_keys = {key for key in set(old) | set(new)
                                        if old.get(key, object()) != new.get(key, object())}
                        self.assertLessEqual(changed_keys, {
                            "optionalPropertyDefs", "flatPropertyPaths",
                            "nonAuthoritativeDedicatedPaths"})

                        for list_name in ("flatPropertyPaths", "nonAuthoritativeDedicatedPaths"):
                            old_paths = old.get(list_name, [])
                            if (widget_type in {"lcd", "bit_lamp", "numeric-indicator", "switch-gauge"}
                                    and list_name == "nonAuthoritativeDedicatedPaths"):
                                expected_paths = [path for path in old_paths if path not in expected_by_path]
                            else:
                                expected_paths = old_paths + [path for path in expected_by_path if path not in old_paths]
                            if list_name in old or expected_paths:
                                self.assertEqual(new.get(list_name), expected_paths)
                            else:
                                self.assertNotIn(list_name, new, "Do not invent absent empty metadata")
                        for path, expected_definition in expected_by_path.items():
                            matches = [item for list_name in ("propertyDefs", "optionalPropertyDefs")
                                       for item in new.get(list_name, [])
                                       if isinstance(item, dict) and item.get("path") == path]
                            self.assertEqual(len(matches), 1)
                            if path in old_definitions:
                                self.assertEqual(matches[0], old_definitions[path])
                            else:
                                self.assertEqual(matches[0], expected_definition)

                    self.assertEqual(source_files,
                                     {path.name: path.read_bytes()
                                      for path in schema_source.glob("*.schema.json")})
                    second = REFRESH.synchronize_shared_binding_schemas(
                        CATALOGS, schema_source, schema_output)
                    self.assertEqual(second["writtenSchemas"], [])

    def test_shared_binding_only_sync_preserves_custom_definition_and_rejects_conflicts(self):
        widget_type = "word_lamp"
        authoritative = read_json(CATALOGS / "controls" / "authoritative" /
                                  f"{widget_type}.json")
        baseline = read_json(RUNTIME_SCHEMA_SOURCE / f"{widget_type}.schema.json")
        dedicated = {"path": "readDevice.type", "type": "string",
                     "presentByDefault": False, "sourceLayer": "reviewed-device-protocol",
                     "enum": ["Bool", "DInt"], "customNote": "preserve"}
        baseline["optionalPropertyDefs"] = [item for item in baseline["optionalPropertyDefs"]
                                            if item.get("path") != dedicated["path"]]
        baseline["optionalPropertyDefs"].append(dedicated.copy())
        before = json.loads(json.dumps(baseline))

        result = REFRESH._sync_shared_binding_schema(widget_type, authoritative, baseline)
        self.assertEqual(find_definition(result, "readDevice.type"), dedicated)
        self.assertEqual(result["defaultProps"], before["defaultProps"])
        self.assertEqual(result["propertyDefs"], before["propertyDefs"])
        self.assertEqual(result["optionalPropertyDefs"][:len(before["optionalPropertyDefs"])],
                         before["optionalPropertyDefs"])
        self.assertIn("readDevice.length", result["flatPropertyPaths"])
        self.assertIn("readDevice.length", result["nonAuthoritativeDedicatedPaths"])

        conflict = read_json(RUNTIME_SCHEMA_SOURCE / f"{widget_type}.schema.json")
        conflict["optionalPropertyDefs"] = [item for item in conflict["optionalPropertyDefs"]
                                            if item.get("path") != dedicated["path"]]
        conflict["optionalPropertyDefs"].append({**dedicated, "type": "integer"})
        with self.assertRaisesRegex(ValueError, "Shared binding property type conflict"):
            REFRESH._sync_shared_binding_schema(widget_type, authoritative, conflict)

    def test_all_native_types_defaults_and_semantic_contracts(self):
        with tempfile.TemporaryDirectory(prefix="hmi-control-schema-sync-") as temporary:
            root = Path(temporary)
            runtime_out = root / "runtime-controls"
            package_out = root / "skill-controls"
            report = REFRESH.synchronize_control_schemas(
                CATALOGS, RUNTIME_SCHEMA_SOURCE, runtime_out, package_out)

            index = read_json(CATALOGS / "controls" / "authoritative-index.json")
            native_types = sorted({entry["widgetType"] for entry in index["controls"]})
            self.assertEqual(report["nativeTypes"], len(native_types))
            self.assertEqual(set(native_types), {row["widgetType"] for row in read_json(CATALOGS / "widget-types.json")["types"]})
            self.assertEqual({path.name for path in runtime_out.glob("*.schema.json")},
                             {f"{widget_type}.schema.json" for widget_type in native_types})
            self.assertEqual({path.name for path in package_out.glob("*.schema.json")},
                             {f"{widget_type}.schema.json" for widget_type in native_types})
            read_supported = 0
            write_supported = 0
            for widget_type in native_types:
                self.assertEqual(read_json(runtime_out / f"{widget_type}.schema.json"),
                                 read_json(package_out / f"{widget_type}.schema.json"))
                authoritative = read_json(CATALOGS / "controls" / "authoritative" /
                                          f"{widget_type}.json")
                schema = read_json(package_out / f"{widget_type}.schema.json")
                defaults = authoritative["defaultProperties"]
                for capability, binding_name, _source_layer in (
                        ("supportsReadBinding", "readDevice", "designer-read-binding"),
                        ("supportsWriteBinding", "writeDevice", "designer-write-binding")):
                    supported = authoritative.get(capability) is True
                    if capability == "supportsReadBinding" and supported:
                        read_supported += 1
                    if capability == "supportsWriteBinding" and supported:
                        write_supported += 1
                    for field_name, field_type in (("type", "string"),
                                                   ("length", "integer"),
                                                   ("bitStart", "integer")):
                        self.assertNotIn(field_name, defaults.get(binding_name, {}))
                        path = f"{binding_name}.{field_name}"
                        if supported:
                            definition = find_definition(schema, path)
                            self.assertIn(definition, schema["optionalPropertyDefs"])
                            self.assertEqual(definition["type"], field_type)
                            self.assertIs(definition["presentByDefault"], False)
                            self.assertNotIn("defaultValue", definition)
                            self.assertIn(path, schema["flatPropertyPaths"])
                        else:
                            self.assertNotIn(path, {item.get("path") for item in
                                                     schema.get("propertyDefs", []) +
                                                     schema.get("optionalPropertyDefs", [])})
                        self.assertNotIn(field_name,
                                         schema["defaultProps"].get(binding_name, {}))
            self.assertEqual(read_supported, 48)
            self.assertEqual(write_supported, 21)
            switch = read_json(package_out / "switch-gauge.schema.json")
            self.assertIs(switch["supportsWriteBinding"], True)
            self.assertIs(switch["defaultProps"]["writeDevice"]["enabled"], False)
            self.assertNotIn("write.algorithm", switch["defaultProps"])
            self.assertIn("write.algorithm", switch["flatPropertyPaths"])
            algorithm = find_definition(switch, "write.algorithm")
            self.assertIn(algorithm, switch["optionalPropertyDefs"])
            self.assertEqual(algorithm["properties"]["type"]["enum"],
                             ["setOn", "setOff", "toggle", "toggle2"])
            waiting_line = read_json(package_out / "line_wait.schema.json")
            for path, kind in (("min", "integer"), ("max", "integer"), ("value", "integer"),
                               ("fillColor", "string"), ("dimColor", "string")):
                self.assertNotIn(path, waiting_line["defaultProps"])
                self.assertIn(path, waiting_line["flatPropertyPaths"])
                self.assertNotIn(path, waiting_line["nonAuthoritativeDedicatedPaths"])
                self.assertEqual(find_definition(waiting_line, path)["type"], kind)
            second = REFRESH.synchronize_control_schemas(
                CATALOGS, RUNTIME_SCHEMA_SOURCE, runtime_out, package_out)
            self.assertEqual(second["nativeTypes"], len(native_types))
            self.assertEqual(second["writtenRuntime"], [])
            self.assertEqual(second["writtenPackage"], [])

            button = read_json(package_out / "button.schema.json")
            button_defaults = read_json(CATALOGS / "controls" / "authoritative" / "button.json")["defaultProperties"]
            for path in ("borderLineStyle", "borderRadius", "borderWidth"):
                definition = find_definition(button, path)
                self.assertEqual(definition["defaultValue"], button_defaults[path])
            # @trs markers encode native translation keys and survive only when
            # their suffix still equals the exact native literal.
            self.assertEqual(button["defaultProps"]["text"], "@trs:Button")
            self.assertEqual(find_definition(button, "text")["defaultValue"], "@trs:Button")

            bit_lamp = read_json(package_out / "bit_lamp.schema.json")
            bit_lamp_defaults = read_json(
                CATALOGS / "controls" / "authoritative" / "bit_lamp.json")["defaultProperties"]
            self.assertEqual(bit_lamp["defaultProps"]["imageStates"], bit_lamp_defaults["imageStates"])
            image_states = find_definition(bit_lamp, "imageStates")
            for item_field in ("value", "imageSource", "isDefault", "color"):
                self.assertIn(item_field, image_states["itemSchema"]["properties"])
                self.assertIn(item_field, image_states["itemSchema"]["required"])
            self.assertEqual(image_states["itemSchema"]["properties"]["useImage"]["type"], "boolean")
            self.assertNotIn("pic_category", image_states["itemSchema"]["required"])
            self.assertNotIn("imageStates", bit_lamp["unsupportedArrayMutationPaths"])
            self.assertEqual(image_states["itemSchema"]["properties"]["colorNode"]["type"], "string")
            self.assertEqual(find_definition(bit_lamp, "useState0LabelForBoth")["defaultValue"], False)
            self.assertIn("000_lamp_standard_0.svg",
                          bit_lamp["defaultProps"]["imageStates"][0]["imageSource"])
            self.assertTrue(bit_lamp["defaultProps"]["imageStates"][0]["useImage"])

            chart = read_json(package_out / "chart.schema.json")
            chart_field = next(field for field in read_json(
                CATALOGS / "controls" / "fields" / "chart.json")["fields"]
                if field["pathComponents"] == ["props", "border", "opacity"])
            chart_opacity = find_definition(chart, "border.opacity")
            self.assertEqual(chart_field["type"], "integer")
            self.assertEqual(chart_opacity["type"], "number")
            self.assertEqual(chart_opacity["defaultValue"], chart_field["default"])

            circular = read_json(package_out / "circular-progress-indicator.schema.json")
            start_angle = find_definition(circular, "startAngle")
            self.assertEqual(start_angle["type"], "number")
            self.assertEqual(start_angle["defaultValue"],
                             read_json(CATALOGS / "controls" / "authoritative" /
                                       "circular-progress-indicator.json")["defaultProperties"]["startAngle"])

            tree = read_json(package_out / "tree.schema.json")
            for path, expected in (("contextMenu", []), ("currentNodeId", ""),
                                   ("currentText", ""), ("showHeader", False)):
                self.assertEqual(tree["defaultProps"][path], expected)
                self.assertIn(path, tree["nonAuthoritativeDedicatedPaths"])
            self.assertIn("contextMenu", tree["unsupportedArrayMutationPaths"])

            pipe = read_json(package_out / "pipe.schema.json")
            pipe_defaults = read_json(CATALOGS / "controls" / "authoritative" / "pipe.json")
            pipe_connections = find_definition(pipe, "pipe.connections")
            self.assertEqual(pipe_connections["type"], "object")
            self.assertEqual(pipe_connections["defaultValue"], {})
            self.assertEqual(pipe_connections["additionalProperties"], {
                "type": "object",
                "properties": {
                    "peer_id": {"type": "string", "minLength": 1},
                    "peer_endpoint": {"type": "string", "minLength": 1},
                },
                "required": ["peer_id", "peer_endpoint"],
                "additionalProperties": False,
            })
            self.assertEqual(pipe_defaults["defaultProperties"]["pipe.connections"], {})
            pipe_connection_field = next(field for field in read_json(
                CATALOGS / "controls" / "fields" / "pipe.json")["fields"]
                if field["pathComponents"] == ["props", "pipe.connections"])
            self.assertEqual(pipe_connection_field["type"], "object")
            self.assertEqual(pipe_connection_field["default"], {})
            self.assertEqual(find_definition(pipe, "pipe.flow_direction")["defaultValue"],
                             read_json(CATALOGS / "controls" / "authoritative" / "pipe.json")
                             ["defaultProperties"]["pipe.flow_direction"])
            directions = find_definition(pipe, "pipe.endpoint_flow_directions")
            self.assertEqual(directions["type"], "object")
            self.assertEqual(directions["defaultValue"], {})
            self.assertIs(directions["additionalProperties"], False)
            self.assertEqual(set(directions["properties"]),
                             {"west", "east", "north_branch", "north", "south"})
            for value in directions["properties"].values():
                self.assertEqual(value, {"type": "integer", "enum": [-1, 0, 1]})
            self.assertIn("pipe.endpoint_flow_directions", pipe["flatPropertyPaths"])

    def test_pipe_only_sync_does_not_rewrite_other_control_schemas(self):
        with tempfile.TemporaryDirectory(prefix="hmi-pipe-schema-sync-") as temporary:
            root = Path(temporary)
            runtime_out = root / "runtime-controls"
            package_out = root / "skill-controls"
            report = REFRESH.synchronize_control_schemas(
                CATALOGS, RUNTIME_SCHEMA_SOURCE, runtime_out, package_out,
                widget_types=["pipe"])
            self.assertEqual(report["selectedTypes"], ["pipe"])
            self.assertEqual(report["writtenRuntime"], ["pipe"])
            self.assertEqual(report["writtenPackage"], ["pipe"])
            self.assertEqual({path.name for path in runtime_out.iterdir()},
                             {"pipe.schema.json"})
            self.assertEqual({path.name for path in package_out.iterdir()},
                             {"pipe.schema.json"})
            self.assertEqual(read_json(runtime_out / "pipe.schema.json"),
                             read_json(package_out / "pipe.schema.json"))

    def test_translation_marker_is_removed_when_literal_changes(self):
        authoritative = {"widgetType": "sample", "defaultProperties": {"text": "Changed"}}
        fields = {"widgetType": "sample", "fields": [{
            "pathComponents": ["props", "text"], "type": "string", "default": "Changed"}]}
        schema = {"type": "sample", "defaultProps": {"text": "@trs:Old"},
                  "propertyDefs": [{"path": "text", "type": "string",
                                    "defaultValue": "@trs:Old", "enum": ["Old", "Changed"]}],
                  "optionalPropertyDefs": []}
        result = REFRESH._sync_one_control_schema("sample", authoritative, fields, schema)
        self.assertEqual(result["defaultProps"]["text"], "Changed")
        self.assertEqual(find_definition(result, "text")["defaultValue"], "Changed")
        self.assertEqual(find_definition(result, "text")["enum"], ["Old", "Changed"])

    def test_native_saved_picture_states_do_not_require_picker_metadata(self):
        for widget_type in ("picture", "bit_lamp"):
            schema = read_json(RUNTIME_SCHEMA_SOURCE / f"{widget_type}.schema.json")
            item_schema = find_definition(schema, "imageStates")["itemSchema"]
            state = {"value": "0", "imageSource": "000_lamp_standard_0.svg",
                     "useImage": True, "isDefault": True, "color": "-1",
                     "pic_options": {"state": "0"}}
            self.assertTrue(REFRESH._array_item_schema_is_exact([state], item_schema))
            self.assertTrue(REFRESH._array_item_schema_is_exact([{**state, "colorNode": ""}], item_schema))
            self.assertFalse(REFRESH._array_item_schema_is_exact([{**state, "useImage": "true"}], item_schema))
            self.assertFalse(REFRESH._array_item_schema_is_exact([{**state, "colorNode": {}}], item_schema))
            self.assertFalse(REFRESH._array_item_schema_is_exact([{**state, "unexpected": 0}], item_schema))
            self.assertFalse(REFRESH._array_item_schema_is_exact([False], item_schema))
            self.assertFalse(REFRESH._array_item_schema_is_exact([{key: value for key, value in state.items()
                                                                    if key != "value"}], item_schema))


if __name__ == "__main__":
    unittest.main()
