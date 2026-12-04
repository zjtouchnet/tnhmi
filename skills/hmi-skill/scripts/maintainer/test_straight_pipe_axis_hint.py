"""Pure hint semantics; no rendering, source edits or automatic corrections."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("hmi_axis", Path(__file__).parents[1] / "hmi.py")
hmi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hmi)


class PipeAxisHint(unittest.TestCase):
    def hint(self, width=240, height=24, orientation=0, angle=0, kind="straight"):
        value = {"width": width, "height": height, "props": {"pipe.type": kind,
                 "pipe.rotation.orientation": orientation, "pipe.rotation.angle_degrees": angle}}
        original = repr(value)
        warnings = []
        hmi.validate_straight_pipe_axis_hint(value, "page/pipe", warnings)
        self.assertEqual(repr(value), original)
        return warnings

    def test_swapped_bounds_do_not_implicitly_rotate(self):
        self.assertEqual(len(self.hint(28, 63, 0)), 1)
        self.assertEqual(len(self.hint(395, 28, 1)), 1)

    def test_matching_axes_and_effective_rotation(self):
        for values in [(240, 24, 0, 0), (24, 240, 1, 0), (24, 240, 0, 90),
                       (240, 24, 1, -90), (240, 24, 2, 0), (24, 240, 3, 0)]:
            self.assertEqual(self.hint(*values), [])

    def test_short_diagonal_and_nonstraight_not_inferred(self):
        self.assertEqual(self.hint(28, 28, 1), [])
        self.assertEqual(self.hint(28, 240, 0, 45), [])
        self.assertEqual(self.hint(28, 240, 0, kind="tee"), [])

    def test_invalid_inputs_are_left_to_structural_validation(self):
        for options in [dict(width="24"), dict(height=0), dict(angle=float("nan")),
                        dict(orientation=True), dict(orientation=7)]:
            self.assertEqual(self.hint(**options), [])


if __name__ == "__main__":
    unittest.main()
