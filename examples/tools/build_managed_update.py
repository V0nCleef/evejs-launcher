"""Build the detached managed-host offer for two author-reviewed release ZIPs.

Usage: python build_managed_update.py OLD.zip NEW.zip [--input relative/path ...]
The helper entry is included automatically. List every other file it reads or
executes on the host. This tool hashes input bytes and never runs mod code.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import zipfile


def inspect_release(path, inputs):
    with path.open("rb") as stream:
        archive_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        descriptors = [entry for entry in entries if PurePosixPath(entry.filename).name == "evejs-launcher.mod.json"]
        if len(descriptors) != 1 or descriptors[0].file_size > 1024 * 1024:
            raise ValueError("Expected one public mod descriptor.")
        spec = json.loads(archive.read(descriptors[0]))
        if spec["schemaVersion"] != 3 or spec["updates"]["asset"].replace("{version}", spec["version"]) != path.name:
            raise ValueError("The release ZIP must match its schema-3 update declaration.")
        entry = spec["launcherApi"]["helper"]["path"]
        selected = set(inputs) | {entry}
        prefix = descriptors[0].filename.removesuffix("evejs-launcher.mod.json")
        members, helpers = {}, {}
        if len(entries) > 40000 or sum(item.file_size for item in entries) > 2 * 1024**3:
            raise ValueError("Package exceeds the Launcher import limit.")
        for item in entries:
            if item.filename.rstrip("/") == prefix.rstrip("/") and item.is_dir():
                continue
            if not item.filename.startswith(prefix):
                raise ValueError("All content must be under the package root.")
            name = item.filename[len(prefix):].rstrip("/")
            parts = PurePosixPath(name)
            if not name or parts.is_absolute() or ".." in parts.parts or "\\" in name:
                raise ValueError("Invalid archive path.")
            for parent in parts.parents:
                if parent.parts:
                    members[parent.as_posix()] = None
            if item.is_dir():
                members[name] = None
            else:
                if name in members or item.file_size > 512 * 1024**2:
                    raise ValueError("Duplicate or oversized package file.")
                with archive.open(item) as source:
                    digest = hashlib.file_digest(source, "sha256").digest()
                members[name] = digest
                if name in selected:
                    helpers[name] = digest.hex()
        if helpers.keys() != selected:
            raise ValueError("A declared host helper input is missing from this ZIP.")
        loaders = [name for name in ("loader.js", "loader.js.disabled", "loader.js.off", "loader.js.bak") if name in members]
        if len(loaders) != 1 or members[loaders[0]] is None:
            raise ValueError("Use one active or disabled loader.")
        members["loader.js"] = members.pop(loaders[0])
        tree = hashlib.sha256()
        for name, digest in sorted(members.items()):
            # Protocol v1 separates the UTF-8 path from its fixed-size digest
            # with a literal backslash and zero. Backslashes are invalid in paths.
            tree.update((b"D" if digest is None else b"F") + name.encode("utf-8") + rb"\0")
            if digest is not None:
                tree.update(digest)
    return spec, helpers, archive_hash, tree.hexdigest()


def same_lifecycle(old, new):
    def lifecycle(doc):
        return {k: v for k, v in doc.items() if k != "compatibility"}
    for spec in (old, new):
        if set(spec.get("compatibility", {})) - {"evejsVersions", "preload"}:
            raise ValueError("Unknown compatibility declaration.")
    if "preload" in old.get("compatibility", {}) and "preload" not in new.get("compatibility", {}):
        return False
    return lifecycle(old) == lifecycle(new)


def build(old_zip, new_zip, inputs):
    old, old_inputs, _, original = inspect_release(old_zip, inputs)
    new, new_inputs, archive, _ = inspect_release(new_zip, inputs)
    old_version, new_version = old.pop("version"), new.pop("version")
    if not same_lifecycle(old, new) or old_inputs != new_inputs or old_version == new_version:
        raise ValueError("Use distinct versions with identical declarations and host helper inputs.")
    result = dict(protocol="evejs-managed-host-update-v1", id=new["id"], fromVersion=old_version,
                  version=new_version, fromPackageFingerprint=original, zipSHA256=archive,
                  helperEntry=new["launcherApi"]["helper"]["path"], helperFiles=new_inputs)
    payload = json.dumps(result, sort_keys=True).encode("utf-8")
    if len(new_inputs) > 256 or len(payload) > 65536:
        raise ValueError("The declared host inputs exceed the managed update limit.")
    destination = new_zip.with_suffix(".managed-update.json")
    with destination.open("xb") as output:
        output.write(payload)
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old_zip", type=Path)
    parser.add_argument("new_zip", type=Path)
    parser.add_argument("--input", action="append", default=[], help="Additional unchanged host helper input")
    args = parser.parse_args()
    print(build(args.old_zip, args.new_zip, args.input))

