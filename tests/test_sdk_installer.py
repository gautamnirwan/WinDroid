"""Unit tests for Android SDK installer URL resolution."""

from __future__ import annotations

import unittest

from droiddesk.sdk_installer import FALLBACK_CMDLINE_TOOLS_URL, resolve_latest_cmdline_tools_url


SAMPLE_REPO_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<sdk:sdk-repository xmlns:sdk="http://schemas.android.com/sdk/android/repo/repository2/03">
  <remotePackage path="cmdline-tools;11.0">
    <archives>
      <archive>
        <complete><url>commandlinetools-win-10406996_latest.zip</url></complete>
        <host-os>windows</host-os>
      </archive>
    </archives>
  </remotePackage>
  <remotePackage path="cmdline-tools;16.0">
    <archives>
      <archive>
        <complete><url>commandlinetools-linux-12266719_latest.zip</url></complete>
        <host-os>linux</host-os>
      </archive>
      <archive>
        <complete><url>commandlinetools-win-12266719_latest.zip</url></complete>
        <host-os>windows</host-os>
      </archive>
    </archives>
  </remotePackage>
</sdk:sdk-repository>
"""


class TestSdkInstaller(unittest.TestCase):
    def test_resolves_newest_windows_archive(self) -> None:
        url = resolve_latest_cmdline_tools_url(xml_bytes=SAMPLE_REPO_XML)
        self.assertEqual(
            url,
            "https://dl.google.com/android/repository/commandlinetools-win-12266719_latest.zip",
        )

    def test_invalid_xml_returns_fallback(self) -> None:
        url = resolve_latest_cmdline_tools_url(xml_bytes=b"<not-valid")
        self.assertEqual(url, FALLBACK_CMDLINE_TOOLS_URL)


if __name__ == "__main__":
    unittest.main()
