"""Use a preinstalled Linux v1 seeder only if it matches the reviewed stock executable."""
from __future__ import annotations
import hashlib
import os
from pathlib import Path
import sys
from . import new_playthrough as factory

# Both 261126.2 and 261130.2 stock Linux images have this exact executable.
# A local Cargo build may differ. Never execute it on the basis of filename alone.
LINUX_SEED = "57c7411da075c57a59213f76262e87c5314ed5d1fc12a3c08e3dc88f78b64bd0"


def verified_binary(root: Path, work: Path) -> Path | None:
    if sys.platform != "linux":
        return None
    candidate = root / "tools/market-seed/target/release/market-seed"
    try:
        factory._directory(candidate.parent)
        raw = factory._read(candidate, 32*1024**2)
    except FileNotFoundError:
        return None
    if hashlib.sha256(raw).hexdigest()!=LINUX_SEED:
        return None
    out = work/"market-seed"
    with out.open("xb") as writer:
        writer.write(raw)
        writer.flush()
        os.fchmod(writer.fileno(),0o500)
    if hashlib.sha256(factory._read(out,32*1024**2)).hexdigest()!=LINUX_SEED:
        raise ValueError("The detached Market seeder changed.")
    return out

