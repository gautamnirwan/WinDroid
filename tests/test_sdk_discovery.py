"""Unit tests for Android SDK discovery."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from droiddesk.sdk_discovery import discover_environment, list_installed_system_images


class TestSdkDiscovery(unittest.TestCase):
    def test_discovers_sdk_tools_and_system_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdk = Path(tmp) / "Sdk"
            (sdk / "platform-tools").mkdir(parents=True)
            (sdk / "platform-tools" / "adb.exe").write_text("", encoding="utf-8")

            (sdk / "emulator").mkdir(parents=True)
            (sdk / "emulator" / "emulator.exe").write_text("", encoding="utf-8")

            (sdk / "cmdline-tools" / "latest" / "bin").mkdir(parents=True)
            (sdk / "cmdline-tools" / "latest" / "bin" / "sdkmanager.bat").write_text("", encoding="utf-8")
            (sdk / "cmdline-tools" / "latest" / "bin" / "avdmanager.bat").write_text("", encoding="utf-8")

            img_dir = sdk / "system-images" / "android-34" / "google_apis_playstore" / "x86_64"
            img_dir.mkdir(parents=True)
            (img_dir / "source.properties").write_text("Pkg.Revision=12\n", encoding="utf-8")

            env = discover_environment(custom_sdk_root=sdk, check_virt=False)
            self.assertEqual(env.sdk_root, sdk)
            self.assertTrue(env.has_adb)
            self.assertTrue(env.has_emulator)
            self.assertTrue(env.has_sdk_tools)
            self.assertEqual(
                env.installed_system_images,
                ["system-images;android-34;google_apis_playstore;x86_64"],
            )
            self.assertTrue(env.is_ready_to_run)

    def test_missing_system_images_not_ready(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdk = Path(tmp) / "EmptySdk"
            (sdk / "platform-tools").mkdir(parents=True)
            (sdk / "platform-tools" / "adb.exe").write_text("", encoding="utf-8")
            self.assertEqual(list_installed_system_images(sdk), [])

            env = discover_environment(custom_sdk_root=sdk, check_virt=False)
            self.assertFalse(env.is_ready_to_run)

    def test_prefers_portable_runtime_sdk_and_jdk(self) -> None:
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "DroidDesk-Portable"
            jdk_bin = base / "runtime" / "jdk" / "bin"
            jdk_bin.mkdir(parents=True)
            (jdk_bin / "java.exe").write_text("", encoding="utf-8")

            sdk = base / "runtime" / "android-sdk"
            (sdk / "platform-tools").mkdir(parents=True)
            (sdk / "platform-tools" / "adb.exe").write_text("", encoding="utf-8")
            (sdk / "emulator").mkdir(parents=True)
            (sdk / "emulator" / "emulator.exe").write_text("", encoding="utf-8")
            img_dir = sdk / "system-images" / "android-34" / "google_apis_playstore" / "x86_64"
            img_dir.mkdir(parents=True)
            (img_dir / "source.properties").write_text("Pkg.Revision=14\n", encoding="utf-8")

            with patch("droiddesk.sdk_discovery.app_base_dir", return_value=base):
                env = discover_environment(check_virt=False)

            self.assertEqual(env.sdk_root, sdk)
            self.assertEqual(env.java_path, jdk_bin / "java.exe")
            self.assertTrue(env.is_ready_to_run)


if __name__ == "__main__":
    unittest.main()
