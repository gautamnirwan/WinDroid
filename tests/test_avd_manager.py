"""Unit tests for AVD discovery, config editing, and emulator launch command building."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from droiddesk.avd_manager import AvdError, AvdManager, parse_flat_properties, write_flat_properties
from droiddesk.models import LaunchOptions, SdkEnvironment


class TestAvdManager(unittest.TestCase):
    def test_parse_and_update_flat_properties(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.ini"
            cfg.write_text("# comment\nhw.ramSize=2048\nhw.device.name=pixel_7\n", encoding="utf-8")

            parsed = parse_flat_properties(cfg)
            self.assertEqual(parsed["hw.ramSize"], "2048")
            self.assertEqual(parsed["hw.device.name"], "pixel_7")

            write_flat_properties(cfg, {"hw.ramSize": "4096", "hw.keyboard": "yes"})
            updated = parse_flat_properties(cfg)
            self.assertEqual(updated["hw.ramSize"], "4096")
            self.assertEqual(updated["hw.device.name"], "pixel_7")
            self.assertEqual(updated["hw.keyboard"], "yes")

    def test_list_avds_reads_ini_and_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp) / "avd"
            avd_dir = avd_home / "Pixel_8.avd"
            avd_dir.mkdir(parents=True)

            (avd_home / "Pixel_8.ini").write_text(
                f"avd.ini.encoding=UTF-8\npath={avd_dir}\ntarget=android-34\n",
                encoding="utf-8",
            )
            (avd_dir / "config.ini").write_text(
                "\n".join(
                    [
                        "abi.type=x86_64",
                        "hw.device.name=pixel_8",
                        "hw.ramSize=4096",
                        "disk.dataPartition.size=8G",
                        "PlayStore.enabled=true",
                        "image.sysdir.1=system-images/android-34/google_apis_playstore/x86_64/",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            mgr = AvdManager(SdkEnvironment(), avd_home=avd_home)
            avds = mgr.list_avds()
            self.assertEqual(len(avds), 1)
            avd = avds[0]
            self.assertEqual(avd.name, "Pixel_8")
            self.assertEqual(avd.api_level, 34)
            self.assertEqual(avd.ram_mb, 4096)
            self.assertTrue(avd.play_store)
            self.assertEqual(avd.display_target, "Android API 34 (Play Store)")

    def test_build_launch_command_options(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            emu = Path(tmp) / "emulator.exe"
            emu.write_text("", encoding="utf-8")
            env = SdkEnvironment(emulator_path=emu)
            mgr = AvdManager(env, avd_home=Path(tmp))

            cmd = mgr.build_launch_command(
                "Pixel_8",
                LaunchOptions(
                    gpu_mode="host",
                    cold_boot=True,
                    wipe_data=True,
                    no_audio=True,
                    fullscreen_cinema=True,
                    memory_mb=4096,
                ),
            )
            self.assertEqual(
                cmd,
                [
                    str(emu),
                    "-avd",
                    "Pixel_8",
                    "-gpu",
                    "host",
                    "-no-snapshot-load",
                    "-wipe-data",
                    "-no-audio",
                    "-camera-front",
                    "webcam0",
                    "-camera-back",
                    "webcam0",
                    "-no-skin",
                    "-no-mouse-reposition",
                    "-memory",
                    "4096",
                ],
            )

            cmd_mic = mgr.build_launch_command("Pixel_8", LaunchOptions(enable_mic=True, camera_front="webcam0", camera_back="emulated"))
            self.assertIn("-allow-host-audio", cmd_mic)
            self.assertIn("emulated", cmd_mic)

    def test_list_webcams_parses_emulator_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            emu = Path(tmp) / "emulator.exe"
            emu.write_text("", encoding="utf-8")
            mgr = AvdManager(SdkEnvironment(emulator_path=emu), avd_home=Path(tmp))
            sample = " Camera 'USB2.0 HD UVC WebCam' can be specified by label as 'webcam0' or by id as 'x'\n"
            with patch("droiddesk.avd_manager.run_command", return_value=subprocess.CompletedProcess([], 0, stdout=sample, stderr="")):
                cams = mgr.list_webcams()
            self.assertEqual(cams, [{"name": "USB2.0 HD UVC WebCam", "label": "webcam0"}])

    def test_create_avd_requires_avdmanager(self) -> None:
        mgr = AvdManager(SdkEnvironment())
        with self.assertRaises(AvdError):
            mgr.create_avd("TestAvd", "system-images;android-34;google_apis;x86_64")

    def test_create_avd_invokes_avdmanager_and_updates_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            avdmanager = tmp_path / "avdmanager.bat"
            avdmanager.write_text("", encoding="utf-8")
            java_exe = tmp_path / "java.exe"
            java_exe.write_text("", encoding="utf-8")
            avd_home = tmp_path / "avd"

            env = SdkEnvironment(sdk_root=tmp_path, avdmanager_path=avdmanager, java_path=java_exe)
            mgr = AvdManager(env, avd_home=avd_home)

            def fake_run(cmd, **_kwargs):
                cfg_dir = avd_home / "My_Phone.avd"
                cfg_dir.mkdir(parents=True, exist_ok=True)
                (avd_home / "My_Phone.ini").write_text(f"path={cfg_dir}\ntarget=android-34\n", encoding="utf-8")
                (cfg_dir / "config.ini").write_text("hw.ramSize=1536\n", encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, stdout="Created", stderr="")

            with patch("droiddesk.avd_manager.run_command", side_effect=fake_run):
                avd = mgr.create_avd("My Phone", "system-images;android-34;google_apis;x86_64", ram_mb=6144, disk_size="12G")

            self.assertEqual(avd.name, "My_Phone")
            self.assertEqual(avd.ram_mb, 6144)
            self.assertEqual(avd.disk_size, "12G")


    def test_heals_stale_ini_path_when_bundle_moved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp) / "runtime" / "avd"
            avd_dir = avd_home / "Pixel_8_Android.avd"
            avd_dir.mkdir(parents=True)
            (avd_dir / "config.ini").write_text("abi.type=x86_64\ntarget=android-34\n", encoding="utf-8")

            ini_path = avd_home / "Pixel_8_Android.ini"
            ini_path.write_text(
                "avd.ini.encoding=UTF-8\npath=C:\\OldUser\\.android\\avd\\Pixel_8_Android.avd\ntarget=android-34\n",
                encoding="utf-8",
            )

            mgr = AvdManager(SdkEnvironment(), avd_home=avd_home)
            avds = mgr.list_avds()
            self.assertEqual(len(avds), 1)
            self.assertEqual(avds[0].avd_dir.resolve(), avd_dir.resolve())
            healed = parse_flat_properties(ini_path)
            self.assertEqual(Path(healed["path"]).resolve(), avd_dir.resolve())

    def test_create_avd_blocks_overwrite_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp) / "avd"
            (avd_home / "Android_17_Tablet.avd").mkdir(parents=True)
            mgr = AvdManager(SdkEnvironment(), avd_home=avd_home)
            with self.assertRaises(AvdError):
                mgr.create_avd("Android_17_Tablet", "system-images;android-37.0;google_apis_playstore;x86_64")

    def test_update_hardware_preserves_userdata_and_resizes_disk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            emu_dir = tmp_path / "emulator"
            emu_dir.mkdir()
            emu = emu_dir / "emulator.exe"
            emu.write_text("", encoding="utf-8")
            (emu_dir / "qemu-img.exe").write_text("", encoding="utf-8")

            avd_home = tmp_path / "avd"
            avd_dir = avd_home / "Android_17_Tablet.avd"
            (avd_dir / "snapshots" / "default_boot").mkdir(parents=True)
            (avd_dir / "snapshots" / "default_boot" / "ram.bin").write_text("stale", encoding="utf-8")
            userdata = avd_dir / "userdata-qemu.img.qcow2"
            userdata.write_text("USER_APPS_AND_LOGINS", encoding="utf-8")

            (avd_home / "Android_17_Tablet.ini").write_text(f"path={avd_dir}\ntarget=android-37.0\n", encoding="utf-8")
            (avd_dir / "config.ini").write_text(
                "hw.ramSize=4096\nhw.cpu.ncore=4\ndisk.dataPartition.size=12G\n",
                encoding="utf-8",
            )

            mgr = AvdManager(SdkEnvironment(emulator_path=emu), avd_home=avd_home)
            # Shrinking must fail safely
            with self.assertRaises(AvdError):
                mgr.update_hardware("Android_17_Tablet", 6144, 6, "8G")

            resize_calls: list[list[str]] = []

            def fake_run(cmd, **_kwargs):
                resize_calls.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, stdout="Image resized.", stderr="")

            with patch("droiddesk.avd_manager.run_command", side_effect=fake_run):
                updated = mgr.update_hardware("Android_17_Tablet", 8192, 6, "32G")

            self.assertEqual(updated.ram_mb, 8192)
            self.assertEqual(updated.cpu_cores, 6)
            self.assertEqual(updated.disk_size, "32G")
            self.assertEqual(userdata.read_text(encoding="utf-8"), "USER_APPS_AND_LOGINS")
            self.assertFalse((avd_dir / "snapshots").exists())
            self.assertEqual(len(resize_calls), 1)
            self.assertEqual(resize_calls[0][-2:], [str(userdata), "32G"])


if __name__ == "__main__":
    unittest.main()
