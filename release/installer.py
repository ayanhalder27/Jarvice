"""Manage a local Jarvis installation without elevation or network access."""

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

BUNDLE = Path(__file__).resolve().parents[2]
PYTHON = r".benchmark-work\python\python.exe"
VERSION = re.compile(r"[a-f0-9]{20}")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def ordinary(path):
    if path.is_symlink() or path.is_junction():
        raise ValueError(f"Refusing linked path {path}")
    return path


def inventory(root):
    """Derive paths from the actual tree, never extract paths from a manifest."""
    root = ordinary(root)
    files = {}
    for directory, folders, names in root.walk(on_error=fail):
        for folder in folders:
            ordinary(directory / folder)
        for name in names:
            path = ordinary(directory / name)
            files[path.relative_to(root).as_posix()] = digest(path)
    return files


def fail(error):
    raise error


def verify(bundle, expected=None):
    manifest = ordinary(ordinary(bundle) / "manifest.json")
    version = digest(manifest)[:20]
    if expected is not None and version != expected:
        raise ValueError("Manifest does not match the selected build")
    wanted = json.loads(manifest.read_text(encoding="utf-8"))
    if wanted.get("format") != 1 or not wanted.get("files"):
        raise ValueError("Unknown or empty Jarvis manifest")
    if expected is None and "bootstrap" in wanted:
        bootstrap = {name: digest(ordinary(bundle / name)) for name in ("Manage.cmd", "OFFLINE.md")}
        if bootstrap != wanted["bootstrap"]:
            raise ValueError("Installer files changed")
    actual = inventory(bundle / "payload")
    if actual != wanted["files"]:
        mismatch = next(k for k in sorted(actual.keys() | wanted["files"].keys())
                        if actual.get(k) != wanted["files"].get(k))
        raise ValueError(f"Package integrity check failed at {mismatch}")
    return version


def launcher(current, previous):
    return (f"@rem Jarvis {current} {previous}\r\n"
            "@echo off\r\nsetlocal DisableDelayedExpansion\r\n"
            'set "JARVIS_STATE=%~dp0state"\r\n'
            f'"%~dp0versions\\{current}\\payload\\{PYTHON}" -B -m voice %*\r\n'
            "exit /b %errorlevel%\r\n").encode("ascii")


def selection(target):
    path = ordinary(target / "Jarvis.cmd")
    data = path.read_bytes()
    match = re.match(rb"@rem Jarvis ([0-9a-f]{20}) ([0-9a-f]{20}|none)\r\n", data)
    if not match:
        raise ValueError("No managed Jarvis installation at target")
    current, previous = (value.decode("ascii") for value in match.groups())
    if data != launcher(current, previous):
        raise ValueError("Launcher has been modified")
    return current, previous


def activate(target, version, previous):
    # Only switch after the complete new tree has passed verification.
    with tempfile.NamedTemporaryFile(dir=target, delete=False) as temp:
        temp.write(launcher(version, previous))
    Path(temp.name).replace(target / "Jarvis.cmd")


def manage(action, target, bundle=BUNDLE):
    target = ordinary(target.absolute())
    bundle = bundle.resolve()
    if target == Path(target.anchor) or target.resolve() in (bundle, *bundle.parents):
        raise ValueError("Choose a separate installation directory")
    if target.resolve().is_relative_to(bundle):
        raise ValueError("Do not install inside the package")
    versions = ordinary(target / "versions")
    ordinary(target / "state")
    if action == "install":
        version = verify(bundle)
        target.mkdir(exist_ok=True, parents=True)
        current = "none"
        if (target / "Jarvis.cmd").exists():
            current, _ = selection(target)
        elif any(entry.name != "state" for entry in target.iterdir()):
            raise ValueError("Use an empty directory or a managed Jarvis installation")
        versions.mkdir(exist_ok=True)
        dest = ordinary(versions / version)
        if not dest.exists():
            with tempfile.TemporaryDirectory(dir=versions) as tmp:
                staged = Path(tmp) / version
                shutil.copytree(bundle / "payload", staged / "payload")
                shutil.copyfile(bundle / "manifest.json", staged / "manifest.json")
                verify(staged, version)
                staged.rename(dest)
        else:
            verify(dest, version)
        if current != version:
            activate(target, version, current)
        return version

    current, previous = selection(target)
    if action == "check":
        return verify(versions / current, current)
    if action == "rollback":
        if previous == "none":
            raise ValueError("No previous version")
        verify(versions / previous, previous)
        activate(target, previous, current)
        return previous
    if action != "uninstall":
        raise ValueError("Unknown action")
    # Never delete an arbitrary target or a changed file. State is separate.
    builds = list(versions.iterdir())
    if versions / current not in builds:
        raise ValueError("Active version missing")
    for build in builds:
        if (not VERSION.fullmatch(build.name) or ordinary(build).resolve().parent != versions.resolve()
                or {p.name for p in build.iterdir()} != {"manifest.json", "payload"}):
            raise ValueError(f"Unrecognized entry in {versions}")
        verify(build, build.name)
    for build in builds:
        shutil.rmtree(build)
    versions.rmdir()
    (target / "Jarvis.cmd").unlink()
    return "Removed releases. Kept user state and drafts."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["verify", "install", "check", "rollback", "uninstall"])
    parser.add_argument("target", type=Path, nargs="?")
    args = parser.parse_args()
    if (args.action == "verify") != (args.target is None):
        parser.error("Supply the installation directory for all actions except verify")
    try:
        print(verify(BUNDLE) if args.action == "verify" else manage(args.action, args.target))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Jarvis setup: {error}\n")


if __name__ == "__main__":
    main()
