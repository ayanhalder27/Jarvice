"""Assemble the prepared embedded Windows runtime without fetching anything."""

import argparse
import base64
import hashlib
import importlib.metadata as metadata
import json
import os
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

from voice import MODELS, ROOT
from voice.setup import FILES, valid
from .installer import PYTHON, digest, inventory, ordinary

WORK = ROOT / ".benchmark-work"
RUNTIME = WORK / "python"
LOCK = ROOT / "release/runtime.lock"


def copy(source, dest):
    ordinary(source)
    dest.parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(source, dest)


def runtime(dest):
    if not Path(sys.executable).samefile(RUNTIME / "python.exe"):
        raise ValueError("Build with the prepared embedded Python")
    packages = [dist for dist in metadata.distributions() if dist.name.lower() != "pip"]
    pins = ["python==" + sys.version.split()[0]] + sorted(f"{d.name}=={d.version}" for d in packages)
    if pins != LOCK.read_text(encoding="utf-8").splitlines():
        raise ValueError("Installed dependencies differ from release/runtime.lock")
    for path in RUNTIME.iterdir():
        if path.is_file() and (path.suffix in {".dll", ".pyd", ".zip", ".cat"}
                               or path.name in ("LICENSE.txt", "python.exe", "pythonw.exe")):
            copy(path, dest / path.name)
    (dest / "python312._pth").write_text("python312.zip\n.\n..\\..\nimport site\n", encoding="ascii")
    # Only wheel-owned files, without workstation-specific script launchers.
    notices = {}
    for dist in packages:
        notices[dist.name] = {
            "version": dist.version,
            "declared": dist.metadata.get("License-Expression") or dist.metadata.get("License"),
            "notices": [],
        }
        if not dist.files:
            raise ValueError(f"Missing installation record for {dist.name}")
        for entry in dist.files:
            if entry.suffix == ".pyc" or "__pycache__" in entry.parts:
                continue
            path = Path(os.path.abspath(entry.locate()))
            relative = path.relative_to(RUNTIME)
            if relative.parts[0] == "Scripts" and path.suffix != ".dll":
                continue
            if not (relative.parts[:2] == ("Lib", "site-packages") or relative.parts[0] == "Scripts"):
                continue
            if entry.hash:
                with path.open("rb") as src:
                    value = hashlib.file_digest(src, entry.hash.mode).digest()
                if base64.urlsafe_b64encode(value).rstrip(b"=").decode() != entry.hash.value:
                    raise ValueError(f"Wheel content changed at {relative}")
            copy(path, dest / relative)
            if path.name.lower().startswith(("license", "licence", "notice", "copying")):
                notices[dist.name]["notices"].append(relative.as_posix())
    # COM wrappers depend on the host's UIA typelib. Generate them in memory.
    gen = dest / "Lib/site-packages/comtypes/gen"
    gen.mkdir(exist_ok=True)
    (gen / "__init__.py").write_text("", encoding="utf-8")
    return notices


def models(dest):
    dest.mkdir(parents=True)
    origins = {}
    for name, (prefix, expected) in FILES.items():
        path = MODELS / name
        if not valid(path, expected):
            raise ValueError(f"Missing or changed model {name}")
        origins[name] = {"sha256": expected, "source": prefix + name}
        if name.endswith(".tar.bz2"):
            # Reconstruct the distribution from the checked archive, never
            # from a directory which may contain unrelated local files.
            with tarfile.open(path) as archive:
                archive.extractall(dest, filter="data")
        else:
            copy(path, dest / name)
            if not valid(dest / name, expected):
                raise ValueError(f"Model copy failed for {name}")
    return origins


def sources(payload):
    # No user preferences, trials, generated reports, recordings or secrets.
    for directory in ("voice", "executor", "reasoning", "benchmark", "release"):
        for path in (ROOT / directory).glob("*.py"):
            copy(path, payload / directory / path.name)
    for relative in ("benchmark/fixtures.json", "benchmark/paraphrases.csv", "benchmark/routing-development.csv",
                     "executor/find.json", "release/runtime.lock", "release/NOTICES.md"):
        copy(ROOT / relative, payload / relative)
    for relative in ("benchmark/site", "benchmark/data", "benchmark/prompts"):
        for path in (ROOT / relative).rglob("*"):
            if path.is_file() and path.suffix in (".html", ".css", ".js", ".txt", ".wav"):
                copy(path, payload / path.relative_to(ROOT))


def reuse_runtime(base, payload):
    """Link a trusted local staging kit on the same volume, rechecking every hash."""
    base = ordinary(base.absolute()).resolve()
    manifest = base / "manifest.json"
    if base.name != "Jarvis-" + digest(manifest)[:20]:
        raise ValueError("Base kit ID mismatch")
    original = base / "payload"
    if (original / "release/runtime.lock").read_bytes() != LOCK.read_bytes():
        raise ValueError("The dependency lock changed. Do a fresh build.")
    origins = json.loads((original / "models.json").read_text(encoding="utf-8"))
    if {k: v["sha256"] for k, v in origins.items()} != {k: v[1] for k, v in FILES.items()}:
        raise ValueError("The model list changed. Do a fresh build.")
    for name in ("packages.json", "models.json"):
        copy(original / name, payload / name)
    shutil.copytree(ordinary(original / ".benchmark-work"), payload / ".benchmark-work",
                    symlinks=True, copy_function=os.link)
    return json.loads(manifest.read_text(encoding="utf-8"))["files"]


def assets(files):
    return {name: value for name, value in files.items()
            if name.startswith(".benchmark-work/") or name in {"models.json", "packages.json"}}


def build(output, reuse=None):
    output.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        folder = Path(temp) / "bundle"
        payload = folder / "payload"
        sources(payload)
        if reuse:
            original = reuse_runtime(reuse, payload)
        else:
            print("Checking locked Python and wheel records", flush=True)
            notices = runtime(payload / ".benchmark-work/python")
            print("Validating model hashes", flush=True)
            origins = models(payload / ".benchmark-work/voice")
            for name, data in (("packages", notices), ("models", origins)):
                (payload / f"{name}.json").write_text(json.dumps(data, sort_keys=True, indent=2) + "\n",
                                                       encoding="utf-8", newline="\n")
        print("Freezing manifest", flush=True)
        manifest = folder / "manifest.json"
        files = inventory(payload)
        if reuse and assets(files) != assets(original):
            raise ValueError("Staged runtime differs from the original manifest")
        command = (f'@echo off\r\n"%~dp0payload\\{PYTHON}" -B -m release.installer %*\r\n'
                   "exit /b %errorlevel%\r\n")
        (folder / "Manage.cmd").write_bytes(command.encode("ascii"))
        copy(ROOT / "release/OFFLINE.md", folder / "OFFLINE.md")
        bootstrap = {name: digest(folder / name) for name in ("Manage.cmd", "OFFLINE.md")}
        manifest.write_text(json.dumps({"format": 1, "channel": "experimental", "files": files,
                                        "bootstrap": bootstrap}, sort_keys=True, indent=2) + "\n",
                            encoding="utf-8", newline="\n")
        version = digest(manifest)[:20]
        result = output / f"Jarvis-{version}"
        folder.rename(result)
        print(result, len(files), "files. Manifest SHA-256", digest(result / "manifest.json"))
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=WORK / "offline")
    parser.add_argument("--reuse", type=Path, help="Hardlink immutable assets from a trusted local staging kit")
    args = parser.parse_args()
    build(args.output, args.reuse)
