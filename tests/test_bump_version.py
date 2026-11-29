"""Exercise the version bump CLI against a temporary Git repository."""

from datetime import date
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.bump_version import CHANGELOG, MANIFEST


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "bump_version.py"
ORIGINAL_MANIFEST = '{\n  "domain": "example", "version": "1.2.3",\n  "codeowners": ["@someone"]\n}\n'
ORIGINAL_CHANGELOG = "# Changelog\n\n## [1.2.3] - 2026-01-01\n\n- Previous release\n"


class BumpVersionTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("config", "user.name", "Release test")
        self.git("config", "user.email", "release-test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "tag.gpgsign", "false")
        self.manifest = self.root / MANIFEST
        self.manifest.parent.mkdir(parents=True)
        self.manifest.write_text(ORIGINAL_MANIFEST, encoding="utf-8")
        self.git("add", ".")
        self.commit("feat: initial version")

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.root, encoding="utf-8", stderr=subprocess.STDOUT
        )

    def commit(self, subject, body=None):
        args = ["commit", "--quiet", "--allow-empty", "-m", subject]
        if body is not None:
            args.extend(["-m", body])
        self.git(*args)

    def bump(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=self.root,
            capture_output=True,
            text=True,
        )

    def test_dry_run_calculates_bumps_without_writing(self):
        for requested, expected in [
            ("major", "2.0.0"),
            ("minor", "1.3.0"),
            ("patch", "1.2.4"),
            ("1.10.0", "1.10.0"),
        ]:
            with self.subTest(requested=requested):
                result = self.bump(requested, "--dry-run")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"## [{expected}] - {date.today().isoformat()}", result.stdout)
                self.assertIn("### Features\n- feat: initial version", result.stdout)
                self.assertEqual(self.git("status", "--porcelain"), "")
                self.assertFalse((self.root / CHANGELOG).exists())

    def test_refuses_invalid_or_non_increasing_versions(self):
        for requested in ("1.2.3", "1.2.2", "1.02.4", "1.2", "v1.3.0", "2.0.0-rc.1"):
            with self.subTest(requested=requested):
                result = self.bump(requested)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Error:", result.stderr)
                self.assertEqual(self.git("status", "--porcelain"), "")

    def test_refuses_dirty_tree_including_untracked_files(self):
        untracked = self.root / "untracked"
        untracked.touch()
        result = self.bump("patch", "--dry-run")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must be clean", result.stderr)
        untracked.unlink()
        self.manifest.write_text(ORIGINAL_MANIFEST + "\n", encoding="utf-8")
        self.git("add", str(MANIFEST))
        result = self.bump("patch")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must be clean", result.stderr)
        self.assertFalse((self.root / CHANGELOG).exists())

    def test_ignored_python_artifacts_do_not_block_bump(self):
        ignore_rules = (SCRIPT.parents[1] / ".gitignore").read_bytes()
        (self.root / ".gitignore").write_bytes(ignore_rules)
        self.git("add", ".gitignore")
        self.commit("chore: ignore Python cache files")
        cache_dir = self.manifest.parent / "__pycache__"
        cache_dir.mkdir()
        (cache_dir / "cache-entry").touch()
        (self.root / "standalone.pyc").touch()

        result = self.bump("patch")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Bumped 1.2.3 to 1.2.4.", result.stdout)
        self.assertIn("## [1.2.4]", (self.root / CHANGELOG).read_text(encoding="utf-8"))

    def test_writes_grouped_changelog_since_last_release_and_preserves_manifest(self):
        changelog = self.root / CHANGELOG
        changelog.write_text(ORIGINAL_CHANGELOG, encoding="utf-8")
        self.git("add", str(CHANGELOG))
        self.commit("docs: previous release notes")
        self.git("tag", "v1.2.3")
        self.commit("feat(ui): add a panel")
        self.commit("fix: handle a missing task")
        self.commit("feat(api)!: require a new field")
        self.commit("refactor: change the store", "BREAKING CHANGE: store layout changed")
        self.git("checkout", "--quiet", "-b", "docs")
        self.commit("docs: explain the changes")
        self.git("checkout", "--quiet", "main")
        self.git("merge", "--quiet", "--no-ff", "docs", "-m", "feat: ignored merge subject")

        result = self.bump("major")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.manifest.read_text(encoding="utf-8"),
            ORIGINAL_MANIFEST.replace('"1.2.3"', '"2.0.0"'),
        )
        self.assertEqual(
            changelog.read_text(encoding="utf-8"),
            f"# Changelog\n\n## [2.0.0] - {date.today().isoformat()}\n\n"
            "### Breaking changes\n"
            "- refactor: change the store\n"
            "- feat(api)!: require a new field\n\n"
            "### Features\n- feat(ui): add a panel\n\n"
            "### Fixes\n- fix: handle a missing task\n\n"
            "### Other\n- docs: explain the changes\n\n"
            "## [1.2.3] - 2026-01-01\n\n- Previous release\n",
        )
