"""Build/package in owned scratch; promote current output and one archive rollback."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import posixpath
import sys
import tarfile
import zipfile

from project_runs import Run, digest, lock, owned, redirected, remove_owned, write_json

RELEASE_KIND = "evejs-launcher-owned-delivery-v1"


def bundle_name(project, platform):
    if (project / "PROTOTYPE_VERSION").is_file():
        if platform == "windows":
            version = (project / "PROTOTYPE_VERSION").read_text().strip()
            if not version or any(char not in "0123456789.-abcdefghijklmnopqrstuvwxyz" for char in version):
                raise ValueError("Invalid Authors version")
            return "EveJS-Launcher-LU-Authors-" + version
        return "EveJS-Launcher-LU-Authors-Linux-x86_64"
    return "EveJS-Launcher-V1" if platform == "windows" else "EveJS-Launcher-Linux-x86_64"


def members(directory):
    """Inventory without traversing links. Linux permits internal relative symlinks."""
    result = {}
    def walk(folder):
        for path in sorted(folder.iterdir()):
            name = path.relative_to(directory.parent).as_posix()
            if redirected(path):
                if not path.is_symlink() or path.readlink().is_absolute() or not path.resolve(strict=True).is_relative_to(directory.resolve()):
                    raise ValueError(f"Escaping or unsupported package link: {path}")
                result[name] = ["link", path.readlink().as_posix()]
            elif path.is_dir():
                walk(path)
            elif path.is_file():
                result[name] = ["file", digest(path)]
            else:
                raise ValueError(f"Non-regular package member: {path}")
    walk(directory)
    return result


def package(directory, platform):
    records = members(directory)
    suffix = ".zip" if platform == "windows" else ".tar.gz"
    archive = directory.with_name(directory.name + suffix)
    if platform == "windows":
        if any(kind == "link" for kind, _ in records.values()):
            raise ValueError("Windows bundle must contain ordinary files")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            for name in records:
                output.write(directory.parent / name, name)
        with zipfile.ZipFile(archive) as output:
            import hashlib
            actual = {name: ["file", hashlib.sha256(output.read(name)).hexdigest()] for name in output.namelist()}
    else:
        def mode(entry):
            if not entry.issym():
                entry.mode &= 0o755
            entry.uid = entry.gid = 0
            entry.uname = entry.gname = ""
            return entry
        with tarfile.open(archive, "w:gz", dereference=False) as output:
            output.add(directory, arcname=directory.name, filter=mode)
        import hashlib
        actual = {}
        with tarfile.open(archive, "r:gz") as output:
            for entry in output:
                if entry.isdir():
                    continue
                if entry.issym():
                    target = posixpath.normpath(posixpath.join(posixpath.dirname(entry.name), entry.linkname))
                    if not target.startswith(directory.name + "/"):
                        raise ValueError("Escaping archived link")
                    actual[entry.name] = ["link", entry.linkname]
                elif entry.isfile():
                    actual[entry.name] = ["file", hashlib.file_digest(output.extractfile(entry), "sha256").hexdigest()]
                else:
                    raise ValueError("Unsupported archived member")
    if actual != records:
        raise ValueError("Package verification did not match the expanded build")
    return archive


def leaf(value):
    if not isinstance(value, str) or Path(value).name != value or value in ("", ".", "..") or "/" in value or "\\" in value:
        raise ValueError("Invalid retained artifact name")
    return value


def promote(run, directory, archive, platform):
    project = run.project
    dist = owned(project, project / "dist")
    dist.mkdir(exist_ok=True)
    catalog = owned(project, dist / (".managed-" + platform + ".json"))
    previous_dir = owned(project, dist / ".previous" / platform)
    current = None
    previous = None
    if catalog.exists():
        record = json.loads(catalog.read_text(encoding="utf-8"))
        if record.get("kind") != RELEASE_KIND or record.get("platform") != platform:
            raise ValueError("Unrecognised delivery catalog")
        current, previous = record["current"], record.get("previous")
        for value, base in [(current, dist), (previous, previous_dir)]:
            if value:
                retained = owned(project, base / leaf(value["archive"]))
                if digest(retained) != value["sha256"]:
                    raise ValueError(f"Retained package was changed: {retained}")
        owned(project, dist / leaf(current["bundle"]))
    for candidate in (directory.name, archive.name, archive.name + ".sha256"):
        target = owned(project, dist / candidate)
        allowed = current and candidate in (current["bundle"], current["archive"], current["archive"] + ".sha256")
        if os.path.lexists(target) and not allowed:
            raise ValueError(f"Existing output has no ownership receipt: {target}")
    old_expansion = None
    if current:
        # A local edit to the expansion must not be discarded just because its
        # original archive remains valid.
        if members(dist / current["bundle"]) != current["members"]:
            raise ValueError("Current expanded build changed; preserve it for inspection")
        old_expansion = run.payload / "previous-expanded"
        (dist / current["bundle"]).rename(old_expansion)
    moved_directory = False
    moved_archive = False
    new_archive_moved = False
    previous_backup = None
    checksum_backup = None
    try:
        directory.rename(dist / directory.name)
        moved_directory = True
        # Archive rotation occurs only after the new package has been read back
        # and checked. One rollback archive is enough to reconstruct old output.
        if previous:
            previous_backup = run.payload / "previous-archive"
            (previous_dir / previous["archive"]).rename(previous_backup)
        if current:
            previous_dir.mkdir(parents=True, exist_ok=True)
            (dist / current["archive"]).rename(previous_dir / current["archive"])
            moved_archive = True
            checksum = owned(project, dist / (current["archive"] + ".sha256"))
            if checksum.exists():
                checksum_backup = run.payload / "previous-checksum"
                checksum.rename(checksum_backup)
        archive.rename(dist / archive.name)
        new_archive_moved = True
        checksum = digest(dist / archive.name)
        (dist / (archive.name + ".sha256")).write_text(checksum + "  " + archive.name + "\n", encoding="utf-8")
        value = dict(bundle=directory.name, archive=archive.name, sha256=checksum,
                     members=members(dist / directory.name))
        write_json(catalog, dict(kind=RELEASE_KIND, platform=platform, current=value,
                                previous={k: current[k] for k in ("archive", "sha256")} if current else None))
    except BaseException:
        # Normal I/O errors restore the last good expansion. An abrupt wrapper
        # death leaves its unclosed, marked scratch untouched for recovery.
        try:
            if new_archive_moved:
                (dist / archive.name).rename(archive)
                remove_owned(project, dist / (archive.name + ".sha256"))
            if moved_directory and (dist / directory.name).exists():
                (dist / directory.name).rename(directory)
            if old_expansion and old_expansion.exists():
                old_expansion.rename(dist / current["bundle"])
            if moved_archive:
                (previous_dir / current["archive"]).rename(dist / current["archive"])
            if previous_backup and previous_backup.exists():
                previous_backup.rename(previous_dir / previous["archive"])
            if checksum_backup and checksum_backup.exists():
                checksum_backup.rename(dist / (current["archive"] + ".sha256"))
        except BaseException:
            # These backups may be the only copies of the known good output.
            # An I/O failure during recovery must not turn them into evictable
            # failed scratch on the next three builds.
            run.record["keep"] = "promotion rollback failed; inspect retained known-good output"
            run.save()
            raise
        raise
    return dist / directory.name


def build(project, platform, *, minimum_free=2 * 1024**3, keep="", invoke=None):
    run = Run(project, "build-" + platform, keep=keep, minimum_free=minimum_free)
    with lock(project, run.root / ("build-" + platform + ".lock")):
        code = 1
        try:
            command = [sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm",
                       "--distpath", str(run.payload / "dist"), "--workpath", str(run.payload / "build"),
                       "build.spec" if platform == "windows" else "build_linux.spec"]
            code = (invoke or run.execute)(command)
            if code:
                return code
            directory = run.payload / "dist" / bundle_name(project, platform)
            executable = directory / ("evejs-launcher" if platform == "linux" else
                                      "EveJS-Launcher-LU-Authors.exe" if (project / "PROTOTYPE_VERSION").exists() else
                                      "EveJS-Launcher-V1.exe")
            owned(project, executable)
            with executable.open("rb") as stream:
                if stream.read(4)[:2 if platform == "windows" else 4] != (b"MZ" if platform == "windows" else b"\x7fELF"):
                    raise ValueError("Built executable has the wrong native header")
            archive = package(directory, platform)
            promoted = promote(run, directory, archive, platform)
            print(f"Verified package and current expansion: {promoted}", flush=True)
            code = 0
            return 0
        except BaseException:
            code = 1
            import traceback
            (run.path / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
            raise
        finally:
            if not run.record["children"]:
                run.finish(code)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", choices=("windows", "linux"), required=True)
    parser.add_argument("--keep", default="", metavar="REASON")
    args = parser.parse_args()
    return build(Path(__file__).resolve().parent.parent, args.platform, keep=args.keep)


if __name__ == "__main__":
    raise SystemExit(main())
