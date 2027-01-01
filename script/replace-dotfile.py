"""Replace one managed path using Dotbot's backup, without a deletion fallback."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
PROFILES = {
    "install.yaml",
    "install.linux.yaml",
    "install.macos.yaml",
    "install.server.yaml",
    "install.wsl.yaml",
}


def managed_link(destination: Path, profile: str) -> tuple[str, Path]:
    """Return the literal manifest key and its resolved source for one managed link."""
    profile = (ROOT / profile).resolve()
    if profile.parent != ROOT or profile.name not in PROFILES:
        raise ValueError("Select a profile manifest from this repository.")

    sys.path.insert(0, str(ROOT / "dotbot/lib/pyyaml/lib"))
    import yaml

    tasks = yaml.safe_load(profile.read_text(encoding="utf-8"))
    matches = [
        (link, source)
        for task in tasks
        for link, source in task.get("link", {}).items()
        if link.startswith("~/") and Path(link).expanduser() == destination
    ]
    if len(matches) != 1 or not isinstance(matches[0][1], str):
        raise ValueError(f"{destination} is not a single managed link in {profile.name}.")

    key, path = matches[0]
    source = (ROOT / path).resolve(strict=True)
    if ROOT not in source.parents:
        raise ValueError("The link source is outside the repository.")
    return key, source


def validate_destination(destination: Path, source: Path) -> None:
    """Refuse to move repository contents, special files, or existing backups."""
    physical_path = destination.parent.resolve() / destination.name
    if physical_path == ROOT or ROOT in physical_path.parents or physical_path in ROOT.parents:
        raise ValueError("The destination resolves into or contains the repository.")
    if destination.is_symlink() or not destination.exists():
        return  # Dotbot will leave an existing symlink alone, even with backup enabled.
    if destination.samefile(source):
        raise ValueError("The destination is already the same file as its source.")
    if not (destination.is_file() or destination.is_dir()):
        raise ValueError("Only regular files and directories can be backed up.")
    prefix = f"{destination.name}.dotbot-backup."
    if any(path.name.startswith(prefix) for path in destination.parent.iterdir()):
        raise ValueError(f"Archive the existing {prefix}* first; no backup was overwritten.")


def replace_dotfile(destination: str, profile: str) -> int:
    """Run Dotbot with a single link and return its exit status."""
    destination = Path(os.path.abspath(Path(destination).expanduser()))
    key, source = managed_link(destination, profile)
    validate_destination(destination, source)
    link = {
        "path": str(source.relative_to(ROOT)),
        "create": True,
        "relative": True,
        "backup": True,
        "force": False,
        "relink": False,
    }
    with TemporaryDirectory(prefix="dotfiles-replace-") as temporary:
        # JSON is valid YAML; a temporary manifest keeps the committed profiles unchanged.
        manifest = Path(temporary) / "replace.yaml"
        manifest.write_text(json.dumps([{"link": {key: link}}]), encoding="utf-8")
        return subprocess.run(
            [str(ROOT / "dotbot/bin/dotbot"), "-d", str(ROOT), "-c", str(manifest)],
            check=False,
        ).returncode


if __name__ == "__main__":
    try:
        sys.exit(replace_dotfile(*sys.argv[1:]))
    except (OSError, ValueError) as error:
        sys.exit(f"Cannot replace dotfile: {error}")
