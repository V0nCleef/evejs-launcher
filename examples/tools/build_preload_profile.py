"""Print compatibility.preload from final package bytes and tested server roots."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat


def digest(root, key):
    path = root
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.\-/]{0,239}", key):
        raise ValueError(f"Invalid relative path {key!r}")
    for part in key.split("/"):
        if (not part or part.startswith(".") or part.endswith(".")
                or re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])", part.split(".")[0])):
            raise ValueError(f"Invalid component in {key!r}")
        path /= part
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"Linked path {path}")
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 2 * 1024**2:
        raise ValueError(f"Expected a single regular file up to 2 MiB at {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(folder, roots, inputs, files):
    loaders = [p.name for p in folder.iterdir()
               if p.name in ("loader.js", "loader.js.disabled", "loader.js.off", "loader.js.bak")]
    if len(loaders) != 1:
        raise ValueError("Select one package with exactly one loader.")
    package = {"loader.js": digest(folder, loaders[0])}
    if len(inputs) > 31 or not 1 <= len(files) <= 8 or not 1 <= len(roots) <= 64:
        raise ValueError("Use up to 31 extra package inputs, 1–8 server files and 1–64 tested roots.")
    keys = ("loader.js", *inputs, *files)
    if len({k.casefold() for k in keys}) != len(keys):
        raise ValueError("Duplicate input path.")
    for key in inputs:
        if (PurePosixPath(key).suffix not in (".js", ".cjs", ".mjs", ".json")
                or key.casefold() == "evejs-launcher.mod.json"):
            raise ValueError("Use JS or JSON package inputs and omit the manifest.")
        package[key] = digest(folder, key)
    if any(not key.startswith("server/src/") or not key.endswith(".js") for key in files):
        raise ValueError("Use .js files under server/src/.")
    profiles = []
    for root in roots:
        profile = {key: digest(root, key) for key in files}
        if profile not in profiles:
            profiles.append(profile)
    return dict(schemaVersion=1, package=package, profiles=profiles)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--root", type=Path, action="append", required=True)
    parser.add_argument("--server", action="append", required=True)
    parser.add_argument("--input", action="append", default=[])
    args = parser.parse_args()
    print(json.dumps(build(args.folder, args.root, args.input, args.server), indent=2))
