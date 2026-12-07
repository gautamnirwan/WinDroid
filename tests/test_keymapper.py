"""Unit tests for Game Keymapper coordinates, multi-touch sendevent, and profile storage."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from droiddesk.keymapper import (
    KeyBinding,
    KeymapProfile,
    build_mt_down_commands,
    build_mt_move_commands,
    build_mt_up_commands,
    compute_wasd_target,
    delete_profile,
    list_profiles,
    norm_to_screen,
    parse_primary_touch_device,
    save_profile,
)


class TestKeymapper(unittest.TestCase):
    def test_norm_to_screen_clamps_bounds(self) -> None:
        self.assertEqual(norm_to_screen(-0.5, 1.5, 1920, 1200), (0, 1199))
        self.assertEqual(norm_to_screen(0.5, 0.5, 1920, 1200), (960, 600))

    def test_compute_wasd_target_cardinal_and_diagonal(self) -> None:
        self.assertIsNone(compute_wasd_target(set(), 300, 800, 100))
        self.assertIsNone(compute_wasd_target({"W", "S"}, 300, 800, 100))
        self.assertEqual(compute_wasd_target({"W"}, 300, 800, 100), (300, 700))
        self.assertEqual(compute_wasd_target({"D"}, 300, 800, 100), (400, 800))
        self.assertEqual(compute_wasd_target({"W", "D"}, 300, 800, 100), (371, 729))

    def test_profile_presets_save_load_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp)
            presets = list_profiles(pdir)
            names = [p.name for p in presets]
            self.assertIn("BGMI_FreeFire_FPS", names)
            self.assertIn("MOBA_Action", names)

            custom = KeymapProfile(
                name="Test Game!",
                bindings=[KeyBinding("b1", "tap", "Jump", "SPACE", 0.9, 0.6)],
            )
            save_profile(custom, pdir)
            reloaded = [p for p in list_profiles(pdir) if p.name == "Test_Game_"]
            self.assertEqual(len(reloaded), 1)
            self.assertEqual(reloaded[0].bindings[0].key, "SPACE")
            self.assertTrue(delete_profile("Test_Game_", pdir))

    def test_multitouch_sendevent_builders_and_parser(self) -> None:
        sample = (
            'add device 1: /dev/input/event13\n  name:     "qwerty2"\n'
            'add device 12: /dev/input/event2\n  name:     "virtio_input_multi_touch_1"\n'
        )
        self.assertEqual(parse_primary_touch_device(sample), "/dev/input/event2")

        down = build_mt_down_commands("/dev/input/event2", 0, 101, 16384, 24000)
        self.assertEqual(down[0], "sendevent /dev/input/event2 3 47 0")
        self.assertEqual(down[1], "sendevent /dev/input/event2 3 57 101")
        self.assertEqual(down[-1], "sendevent /dev/input/event2 0 0 0")

        move = build_mt_move_commands("/dev/input/event2", 1, 20000, 15000)
        self.assertEqual(move[0], "sendevent /dev/input/event2 3 47 1")

        up = build_mt_up_commands("/dev/input/event2", 0)
        self.assertEqual(up[1], "sendevent /dev/input/event2 3 57 -1")


if __name__ == "__main__":
    unittest.main()
