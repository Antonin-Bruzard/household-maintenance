"""Prepare a new integration version and its changelog entry."""

import argparse
from datetime import date
import json
from pathlib import Path
import re
import subprocess


MANIFEST = Path("custom_components/household_maintenance/manifest.json")
CHANGELOG = Path("CHANGELOG.md")
CHANGELOG_INTRO = (
    "# Changelog\n\n"
    "All notable changes to this project are documented in this file.\n\n"
    "The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),\n"
    "and this project follows [Semantic Versioning](https://semver.org/).\n"
)
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
CONVENTIONAL_SUBJECT = re.compile(r"(?P<type>[a-z]+)(?:\([^()]+\))?(?P<breaking>!)?: ")
BREAKING_FOOTER = re.compile(r"^BREAKING[ -]CHANGE: ", re.MULTILINE)


def parse_version(value: object) -> tuple[int, int, int]:
    match = VERSION.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise ValueError(f"Expected a SemVer MAJOR.MINOR.PATCH version, got {value!r}.")
    major, minor, patch = match.groups()
    return int(major), int(minor), int(patch)


def next_version(current: str, requested: str) -> str:
    major, minor, patch = parse_version(current)
    bumps = {
        "major": (major + 1, 0, 0),
        "minor": (major, minor + 1, 0),
        "patch": (major, minor, patch + 1),
    }
    target = bumps.get(requested)
    if target is None:
        target = parse_version(requested)
    if target <= (major, minor, patch):
        raise ValueError(f"The new version must be greater than {current}.")
    return ".".join(map(str, target))


def git(*args: str, cwd: Path) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=cwd, encoding="utf-8"
    )


def changelog_section(root: Path, version: str) -> str:
    groups = {"Breaking changes": [], "Features": [], "Fixes": [], "Other": []}
    revision = "HEAD"
    if git("tag", "--merged", "HEAD", "--list", "v*", cwd=root):
        tag = git("describe", "--tags", "--abbrev=0", "--match", "v*", cwd=root).strip()
        revision = f"{tag}..HEAD"

    log = git("log", "--no-merges", "-z", "--format=%s%x00%b", revision, "--", cwd=root)
    fields = log.removesuffix("\0").split("\0") if log else []
    for subject, body in zip(fields[::2], fields[1::2], strict=True):
        match = CONVENTIONAL_SUBJECT.match(subject)
        if (match and match["breaking"]) or BREAKING_FOOTER.search(body):
            group = "Breaking changes"
        else:
            commit_type = match["type"] if match else ""
            group = {"feat": "Features", "fix": "Fixes"}.get(commit_type, "Other")
        groups[group].append(f"- {subject}")

    sections = [f"## [{version}] - {date.today().isoformat()}"]
    for heading, entries in groups.items():
        if entries:
            sections.append("\n".join([f"### {heading}", *entries]))
    return "\n\n".join(sections) + "\n"


def insert_section(changelog: str, section: str) -> str:
    first_section = re.search(r"^## ", changelog, re.MULTILINE)
    offset = first_section.start() if first_section else len(changelog)
    intro, previous = changelog[:offset], changelog[offset:]
    return intro.rstrip() + "\n\n" + section + ("\n" + previous if previous else "")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", metavar="major|minor|patch|X.Y.Z")
    parser.add_argument("--dry-run", action="store_true", help="Print the proposed changelog entry.")
    args = parser.parse_args()

    try:
        root = Path(git("rev-parse", "--show-toplevel", cwd=Path.cwd()).strip())
        if git("status", "--porcelain", "--untracked-files=all", cwd=root):
            raise ValueError("The Git working tree must be clean before bumping the version.")

        manifest_path = root / MANIFEST
        manifest = manifest_path.read_text(encoding="utf-8")
        current = json.loads(manifest)["version"]
        version = next_version(current, args.version)
        updated_manifest, replacements = re.subn(
            rf'("version"\s*:\s*)"{re.escape(current)}"',
            lambda match: match[1] + json.dumps(version),
            manifest,
        )
        if replacements != 1 or json.loads(updated_manifest)["version"] != version:
            raise ValueError(f"Could not locate a unique version field in {MANIFEST}.")

        section = changelog_section(root, version)
        if args.dry_run:
            print(section, end="")
            return

        changelog_path = root / CHANGELOG
        changelog = (
            changelog_path.read_text(encoding="utf-8")
            if changelog_path.exists()
            else CHANGELOG_INTRO
        )
        changelog_path.write_text(insert_section(changelog, section), encoding="utf-8")
        manifest_path.write_text(updated_manifest, encoding="utf-8")
        print(f"Bumped {current} to {version}.")
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
