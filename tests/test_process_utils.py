"""Unit tests for Windows batch argument quoting and process helpers."""

from __future__ import annotations

import sys
import unittest

from droiddesk.process_utils import prepare_command


class TestProcessUtils(unittest.TestCase):
    def test_quotes_semicolons_for_windows_bat(self) -> None:
        cmd = [
            r"C:\Android\Sdk\cmdline-tools\latest\bin\sdkmanager.bat",
            "--sdk_root=C:\\Android\\Sdk",
            "platforms;android-34",
            "system-images;android-34;google_apis_playstore;x86_64",
        ]
        prepared = prepare_command(cmd)
        if sys.platform == "win32":
            self.assertIsInstance(prepared, str)
            self.assertIn('"--sdk_root=C:\\Android\\Sdk"', prepared)
            self.assertIn('"platforms;android-34"', prepared)
            self.assertIn('"system-images;android-34;google_apis_playstore;x86_64"', prepared)
        else:
            self.assertEqual(prepared, cmd)

    def test_leaves_exe_commands_as_list(self) -> None:
        cmd = [r"C:\Android\Sdk\platform-tools\adb.exe", "devices", "-l"]
        self.assertEqual(prepare_command(cmd), cmd)


if __name__ == "__main__":
    unittest.main()
