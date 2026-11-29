"""Check that the version on a PR has release notes."""

import json
from pathlib import Path
import re
import unittest

from scripts.bump_version import CHANGELOG, MANIFEST, parse_version


ROOT = Path(__file__).resolve().parents[1]


class ReleaseContractTest(unittest.TestCase):
    def test_manifest_version_has_changelog_section(self):
        version = json.loads((ROOT / MANIFEST).read_text(encoding="utf-8"))["version"]
        parse_version(version)
        changelog = (ROOT / CHANGELOG).read_text(encoding="utf-8")
        heading = rf"(?m)^## \[{re.escape(version)}\] - [0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}$"
        self.assertRegex(changelog, heading, f"Missing CHANGELOG.md section for {version}")
