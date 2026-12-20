"""Market seed choice for a new Linux Native LU world.

The default is LU's own Standard Market, exactly as before: it is copied into the
release by the package and verified against its SHA256SUMS. The four EveJS seeds
(v1-v4) can be chosen instead. They are built with the seeder crates that ship in
the LU release, with the same commands Linux Setup's `reseed-market` runs. Linux
Setup's own helper cannot be used on an LU folder (its compatibility check refuses
LU trees), so the command lists live here.

A non-LU seed is left exactly as built. LU does not claim it is the Standard
Market: a small receipt records which seed was applied.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil

from .linux_installation import LinuxSetupError, file_sha256
from .linux_process import run_bounded

DEFAULT = "lu-standard"
BOOK = "externalservices/market-server/data/generated/market.sqlite"
RECEIPT = "_local/lu-launcher-setup/market-seed.json"
SCHEMA = "lu.market-seed-choice.v1"
SIDECARS = ("", "-wal", "-shm", "-journal")
NOTE = ("This seed comes from EveJS and is not tuned for Living Universe factions. "
        "LU leaves it exactly as built: no LU opening stock or shop is added.")

# id: (label, one line, crate folder, program name, steps, needs internet, extra file)
# Steps are the ones in Linux Setup v1.23 (evejs-linux-update.py MARKET_PROFILES).
PROFILES = {
    "v1": ("v1 - Synthetic Jita + New Caldari",
           "Small synthetic market for Jita and New Caldari. No snapshot download; needs Rust, which downloads its build crates.",
           "tools/market-seed", "market-seed",
           (("--config", "config/market-seed.local.toml", "build", "--force", "--preset", "jita_new_caldari"),),
           False, None),
    "v2": ("v2 - Live Tranquility Jita market + NPC catalog",
           "Real Tranquility Jita orders and the NPC catalog. Downloads the Tranquility snapshot.",
           "tools/market-seederv2", "market-seederv2",
           (("--config", "config/market-seederv2.local.toml", "build", "--yes", "--reuse-download"),),
           True, None),
    "v3": ("v3 - Cost-priced Jita 4-4 + authentic NPC catalog",
           "Jita 4-4 priced from material cost plus the NPC catalog. Downloads the Tranquility snapshot.",
           "tools/market-seederv3", "market-seederv3",
           (("--config", "config/market-seederv3.local.toml", "doctor"),
            ("--config", "config/market-seederv3.local.toml", "snapshot-info", "--download", "--reuse-download"),
            ("--config", "config/market-seederv3.local.toml", "audit"),
            ("--config", "config/market-seederv3.local.toml", "build", "--yes")),
           True, None),
    "v4": ("v4 - Iron Man: authentic NPC station orders only",
           "Only real NPC station orders; everything else comes from play. Downloads the Tranquility snapshot.",
           "tools/market-seederv2", "market-seederv2",
           (("--config", "../market-seederv4/config/market-seederv4.local.toml", "build", "--yes",
             "--reuse-download", "--order-filter", "iron-man"),),
           True, "tools/market-seederv4/config/market-seederv4.local.toml"),
}


def label(profile):
    return "LU Standard Market" if profile == DEFAULT else PROFILES[profile][0]


def _entry(profile):
    if profile not in PROFILES:
        raise LinuxSetupError("Select a supported Market seed.")
    return PROFILES[profile]


def host_problem(profile, path=None):
    """Reason this machine cannot build the seed, or None. Needs only Rust (cargo)."""
    if profile == DEFAULT:
        return None
    _entry(profile)
    if shutil.which("cargo", path=path) is None:
        return "Install Rust (cargo) to build this Market seed."
    return None


def package_problem(root, profile):
    """Reason the extracted LU release cannot build the seed, or None."""
    if profile == DEFAULT:
        return None
    _, _, crate, _, _, _, extra = _entry(profile)
    root = Path(root)
    if not (root / crate / "Cargo.toml").is_file():
        return "This LU release does not include the " + crate.rsplit("/", 1)[1] + " Market seeder."
    for name in {s[1] for s in _entry(profile)[4] if s[0] == "--config"}:
        if not (root / crate / name).resolve().is_file():
            return "This LU release has no seeder configuration for " + PROFILES[profile][0].split(" - ")[0] + "."
    if extra and not (root / extra).is_file():
        return "This LU release does not provide Market " + profile + "."
    return None


def require_ready(root, profile, path=None):
    """Raise before anything is built when the choice cannot be applied."""
    for problem in (host_problem(profile, path), package_problem(root, profile)):
        if problem:
            raise LinuxSetupError(problem)


def _commands(root, profile, cargo):
    _, _, crate, program, steps, _, _ = PROFILES[profile]
    binary = Path(root) / crate / "target/release" / program
    for step in steps:
        yield ([str(binary), *step] if binary.is_file() and os.access(binary, os.X_OK)
               else [cargo, "run", "--release", "--", *step]), Path(root) / crate


def _sidecars_absent(path):
    return not any(os.path.lexists(str(path) + s) for s in SIDECARS[1:])


def _restore(book, backup, expected):
    for suffix in SIDECARS[1:]:
        try:
            os.unlink(str(book) + suffix)
        except FileNotFoundError:
            pass
    os.replace(backup, book)
    if file_sha256(book) != expected:
        raise LinuxSetupError("The LU Standard Market could not be restored. Keep this folder and report it.")


def apply(root, env, profile, progress, *, market_binary, standard_sha256, run=run_bounded):
    """Replace the fresh Standard Market with the chosen EveJS seed, or put the Standard Market back.

    The folder is a fresh world that has never been started: the book has no companion files.
    market_binary is LU's verified Market program; its `doctor` must accept the new book.
    """
    _entry(profile)   # the default is never "applied": it is the release copy
    require_ready(root, profile, env.get("PATH"))
    root = Path(root)
    book = root / BOOK
    if not book.is_file() or not _sidecars_absent(book) or file_sha256(book) != standard_sha256:
        raise LinuxSetupError("The fresh Market is not in its expected state. Use a fresh LU folder.")
    cargo = shutil.which("cargo", path=env.get("PATH"))
    backup = book.with_name(book.name + ".lu-standard-backup")
    if os.path.lexists(backup):
        raise LinuxSetupError("An earlier Market seed attempt left a backup. Use a fresh LU folder.")
    with book.open("rb") as source, backup.open("xb") as out:
        shutil.copyfileobj(source, out, 1024 * 1024)
        out.flush()
        os.fsync(out.fileno())
    if file_sha256(backup) != standard_sha256:
        backup.unlink()
        raise LinuxSetupError("The Standard Market backup could not be verified.")
    name = PROFILES[profile][0]
    try:
        progress("Building Market seed " + name + ". This can take a long time...")
        for command, cwd in _commands(root, profile, cargo):
            run(command, cwd=cwd, env=env, timeout=6 * 3600, limit=4 * 1024 ** 2)
        if not book.is_file() or book.stat().st_size == 0:
            raise LinuxSetupError("The seeder did not produce a Market database.")
        progress("Checking the new Market with the LU Market program...")
        run([str(market_binary), "--config", "config/market-server.local.toml", "doctor"],
            cwd=root / "externalservices/market-server", env=env, timeout=1800, limit=4 * 1024 ** 2)
    except BaseException as error:
        _restore(book, backup, standard_sha256)
        if isinstance(error, LinuxSetupError):
            raise
        if isinstance(error, (RuntimeError, OSError, ValueError)) or type(error).__name__ == "TimeoutExpired":
            raise LinuxSetupError("Market seed " + name + " failed. The LU Standard Market was put back. "
                                  + str(error)[:300]) from error
        raise
    backup.unlink()
    write_receipt(root, profile)


def write_receipt(root, profile):
    root = Path(root)
    path = root / RECEIPT
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    data = {"schema": SCHEMA, "profile": profile, "label": PROFILES[profile][0],
            "bookSha256": file_sha256(root / BOOK), "leftAsBuilt": True,
            "appliedAt": datetime.now(timezone.utc).isoformat()}
    with path.open("xb") as stream:
        stream.write(json.dumps(data, indent=2).encode())
        stream.flush()
        os.fsync(stream.fileno())


def read_receipt(root):
    """The recorded non-default seed, or None for LU's Standard Market."""
    path = Path(root) / RECEIPT
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and data.get("schema") == SCHEMA and data.get("profile") in PROFILES:
        return data
    return None
