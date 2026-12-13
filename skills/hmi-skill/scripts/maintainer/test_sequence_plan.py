"""Exercise serial operation planning with no project reads or writes."""

from copy import deepcopy
import unittest

from hmi_tasks import TaskError
from sequence_plan import parse


def page(page_id):
    return dict(kind="page", id=page_id)


def widget(page_id, widget_id):
    return dict(kind="widget", pageId=page_id, id=widget_id)


def point(point_id):
    return dict(kind="point", deviceId="0", id=point_id)


def edit(name, **fields):
    return dict(id=name, target=page("home"), set={"displayName": name}, **fields)


def add(name, page_id, *, alias=None, lua=None, **fields):
    item = dict(type="label", x=40, y=80)
    if alias is not None:
        item["tempRef"] = alias
    row = dict(id=name, op="addWidget", target=page(page_id), widgets=[item], **fields)
    if lua is not None:
        row["lua"] = [dict(op="appendText", newText=lua)]
    return row


def relink(name, source, destination):
    return dict(id=name, op="points.relink", target=point(source), replacement=point(destination))


def step(name, operations, **fields):
    return dict(id=name, operations=operations, **fields)


class SequencePlanTests(unittest.TestCase):
    def short(self, *rows):
        return parse(dict(revision="original", operations=list(rows)))

    def explicit(self, *steps):
        return parse(dict(revision="original", steps=list(steps)))

    def assert_sequence_error(self, code, data, *, step_id=None, task_id=None):
        with self.assertRaises(TaskError) as failure:
            parse(data)
        error = failure.exception
        self.assertEqual(error.code, code)
        if step_id is not None:
            self.assertEqual(error.details.get("stepId"), step_id)
        if task_id is not None:
            self.assertEqual(error.details.get("taskId"), task_id)

    def test_explicit_steps_keep_input_order_until_prerequisites_require_a_move(self):
        dependent = step("dependent", [edit("caption")], dependsOn=["layout"])
        layout = step("layout", [edit("second", dependsOn=["first"]), edit("first")])
        independent = step("independent", [edit("size")])
        ordered = self.explicit(dependent, layout, independent)
        self.assertEqual([item["id"] for item in ordered], ["layout", "dependent", "independent"])
        self.assertEqual(ordered[0]["operations"], layout["operations"])
        self.assertEqual(set(ordered[1]), {"id", "operations"})
        ordered[1]["operations"][0]["set"]["displayName"] = "changed"
        self.assertEqual(dependent["operations"][0]["set"]["displayName"], "caption")
        self.assertEqual([item["id"] for item in self.explicit(independent, layout)], ["independent", "layout"])

    def test_contiguous_native_families_and_satisfied_cross_step_dependencies(self):
        rows = [
            edit("caption"),
            dict(id="plc", op="device.create", deviceId="1007", driverId="modbus_tcp",
                 interface="Ethernet", model="Modbus TCP", dependsOn=["caption"]),
            dict(id="pressure", op="points.add", deviceId="1007", dependsOn=["plc", "caption"],
                 points=[dict(pointId="1200", name="Pressure", segment="4x", address="0", dataType="UINT16")]),
            add("new-widget", "home", alias="pv", dependsOn=["pressure"]),
            add("paired-lua", "home", lua='-- {{cid:pv}}\n', dependsOn=["new-widget"]),
            dict(id="bind", op="bindRead", target=widget("home", "reading"),
                 point=dict(kind="point", deviceId="1007", id="1200"), dependsOn=["pressure", "new-widget"]),
            relink("replace", "1001", "1002"),
            dict(id="sync", op="template.sync", target=page("family"), dependsOn=["replace"]),
            edit("final", dependsOn=["sync"]),
        ]
        original = deepcopy(rows)
        output = self.short(*rows)
        self.assertEqual([item["id"] for item in output], [f"step-{i:02}" for i in range(1, 8)])
        self.assertEqual([[row["id"] for row in item["operations"]] for item in output],
                         [["caption"], ["plc", "pressure"], ["new-widget", "paired-lua"],
                          ["bind"], ["replace"], ["sync"], ["final"]])
        self.assertEqual(output[1]["operations"][1]["dependsOn"], ["plc"])
        self.assertEqual(output[2]["operations"][1]["dependsOn"], ["new-widget"])
        self.assertEqual(output[2]["operations"][1]["lua"], rows[4]["lua"])
        for index in (1, 2, 3, 5, 6):
            self.assertNotIn("dependsOn", output[index]["operations"][0])
        self.assertEqual(rows, original)

    def test_keeps_forward_dependencies_inside_one_step(self):
        rows = [add("lua", "home", lua="-- {{cid:pv}}\n", dependsOn=["value"]),
                add("value", "home", alias="pv")]
        self.assertEqual(self.short(*rows), [step("step-01", rows)])

    def test_keeps_explicit_widget_references_for_resolution_after_save(self):
        ref = dict(kind="widget", pageId="home", fromStep="layout", tempRef="pv")
        binding = dict(id="bind", op="bindRead", target=ref, point=point("2007"))
        layout = step("layout", [add("control", "home", alias="pv")])
        connect = step("connect", [binding], dependsOn=["layout"])
        ordered = self.explicit(connect, layout)
        self.assertEqual([item["id"] for item in ordered], ["layout", "connect"])
        self.assertEqual(ordered[1]["operations"][0]["target"], ref)
        self.assert_sequence_error("invalid_temporary_reference", dict(revision="r", operations=[binding]),
                                   step_id="step-01", task_id="bind")
        self.assert_sequence_error("invalid_temporary_reference", dict(revision="r", steps=[step("bad", [binding]), layout]),
                                   step_id="bad", task_id="bind")
        change = dict(id="change", target=ref, set={"x": 10})
        self.assert_sequence_error("invalid_target", dict(revision="r", steps=[layout, step("bad", [change])]),
                                   step_id="bad", task_id="change")

    def test_rejects_ambiguous_splits(self):
        cases = [
            ([add("allocate", "home", alias="pv"), edit("caption"), add("use", "home", lua="{{cid:pv}}")],
             "invalid_temporary_reference", "step-03", "use"),
            ([add("allocate", "other", alias="pv"), add("use", "home", lua="{{cid:pv}}")],
             "invalid_temporary_reference", "step-01", "use"),
            ([add("allocate", "home", alias="pv"), add("second", "home", alias="pv")],
             "invalid_temporary_reference", "step-01", "second"),
            ([edit("first", dependsOn=["later"]), add("later", "home")],
             "invalid_sequence_dependencies", "step-01", "first"),
            ([edit("first", dependsOn=["missing"])], "invalid_sequence_dependencies", "step-01", "first"),
            ([relink("replace", "1001", "1002"), edit("caption"), relink("chain", "1002", "1003")],
             "invalid_point_mapping", "step-03", "chain"),
        ]
        for rows, code, step_id, task_id in cases:
            with self.subTest(task_id=task_id):
                self.assert_sequence_error(code, dict(revision="r", operations=rows), step_id=step_id, task_id=task_id)

    def test_copy_source_edits_are_split_before_the_source_is_read(self):
        source = add("source", "source")
        copy = dict(id="copy", op="copyWidgets", target=page("destination"), dx=50, dy=80,
                    dependsOn=["source"], sources=[dict(tempRef="caption", target=widget("source", "title"))])
        self.assertEqual(self.short(source, copy), [step("step-01", [source]),
                                                   step("step-02", [{key: value for key, value in copy.items()
                                                                    if key != "dependsOn"}])])
        self.assert_sequence_error("incompatible_sequence_operations",
                                   dict(revision="r", steps=[step("mixed", [source, copy])]),
                                   step_id="mixed", task_id="copy")

    def test_rejects_invalid_metadata_and_dependency_graphs(self):
        cases = [
            ("invalid_sequence", dict(revision="r", operations=[edit("a")], steps=[])),
            ("invalid_sequence", dict(revision="r", operations=[edit("a")], extra=True)),
            ("invalid_sequence_revision", dict(revision=" ", operations=[edit("a")])),
            ("invalid_sequence_step", dict(revision="r", steps=[step("a", [edit("job")], extra=True)])),
            ("invalid_sequence_step_id", dict(revision="r", steps=[step("con", [edit("job")])])),
            ("invalid_sequence_step_id", dict(revision="r", steps=[step("a", [edit("a")]), step("a", [edit("b")])])),
            ("invalid_sequence_dependencies", dict(revision="r", steps=[step("a", [edit("a")], dependsOn=["b"]),
                                                                         step("b", [edit("b")], dependsOn=["a"])])),
            ("invalid_sequence_dependencies", dict(revision="r", steps=[step("a", [edit("a", dependsOn=["b"])]),
                                                                         step("b", [edit("b")])])),
            ("invalid_sequence_dependencies", dict(revision="r", operations=[edit("a", dependsOn=["b"]),
                                                                              edit("b", dependsOn=["a"])])),
            ("invalid_sequence_operation", dict(revision="r", operations=[edit("workflow")])),
            ("invalid_operation", dict(revision="r", operations=[edit("a", unknown=True)])),
            ("duplicate_sequence_operation", dict(revision="r", operations=[edit("a"), add("a", "home")])),
            ("duplicate_sequence_operation", dict(revision="r", steps=[step("a", [edit("x")]), step("b", [edit("x")])])),
        ]
        for code, data in cases:
            with self.subTest(code=code, data=data):
                self.assert_sequence_error(code, data)

    def test_effective_round_limits(self):
        rows = [edit(f"job-{i}") for i in range(257)]
        self.assertEqual([len(item["operations"]) for item in self.short(*rows[:256])], [64, 64, 64, 64])
        self.assertEqual(len(self.explicit(*(step(f"block-{i}", [row]) for i, row in enumerate(rows[:16])))), 16)
        for steps in ([], [step("empty", [])], [step("big", rows[:65])],
                      [step(f"block-{i}", rows[i * 64:(i + 1) * 64]) for i in range(5)]):
            code = "sequence_operation_limit" if steps else "sequence_step_limit"
            self.assert_sequence_error(code, dict(revision="r", steps=steps))
        self.assert_sequence_error("sequence_operation_limit", dict(revision="r", operations=rows))
        self.assert_sequence_error("sequence_step_limit", dict(revision="r", operations=[
            edit(f"caption-{i}") if i % 2 else add(f"add-{i}", "home") for i in range(17)
        ]), step_id="step-17", task_id="add-16")


if __name__ == "__main__":
    unittest.main()
