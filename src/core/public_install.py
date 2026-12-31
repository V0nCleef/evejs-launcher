"""Fresh installations from verified stable Living Universe assets."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading

from . import lu_installation as base
from . import public_lu_release as feed
from .public_lu_release import require, MARKET, STAMP
from .lu_compatibility import EVEJS_VERSIONS, WORLD_LEVELS, supported

BOOK = "externalservices/market-server/data/generated/market.sqlite"
# Bounds are diagnostic only. Never accept an unreviewed combination inside them.
SUPPORTED_EVEJS = (EVEJS_VERSIONS[0], EVEJS_VERSIONS[-1])
SUPPORTED_WORLD_LEVELS = (min(WORLD_LEVELS.values()), max(WORLD_LEVELS.values()))
# Public releases previously verified against the GitHub asset and tag.
KNOWN_ARCHIVES = {
    "LU-261223.1.tar.zst": "993cfb664b6f7e4e24fcaef341a2e47ced2ed934f69d6e4dfdc18bfe1ef6a253",
    "LU-261229.3.tar.zst": "d8e8c2cc57ef050bb4b914b638a7ccbe2af4d13cc7ec9979bd59e1acc174de13",
    "LU-261219.1.tar.zst": "ab153dc77f1c9320331a76dd2ca7a812bb378998f6ad49bcd64a5a0f78df2f6b",
    "LU-261219.2.tar.zst": "b7d0eeb8970548dc23305352bedc658731e9ee799c846c552da444bfee809800",
}
_VERSION_NAME = re.compile(r"\d{6}\.\d+|\d+\.\d+\.\d+")
DECODER = """require('node:stream').pipeline(process.stdin,
require('node:zlib').createZstdDecompress(),process.stdout,e=>{if(e)process.exitCode=1;})"""


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _version_key(text):
    """'261130.2' -> (261130, 2); None when it is not a plain dotted number."""
    if type(text) is not str or not re.fullmatch(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8}))+", text):
        return None
    return tuple(int(part) for part in text.split("."))


def compatibility_problem(stamp):
    """None when the release's own declaration lies inside the supported range, else the refusal text.

    A release that declares nothing (missing or malformed evejsVersion / worldDataLevel)
    is refused, exactly as before this check read ranges.
    """
    version, level = stamp.get("evejsVersion"), stamp.get("worldDataLevel")
    key, low, high = _version_key(version), _version_key(SUPPORTED_EVEJS[0]), _version_key(SUPPORTED_EVEJS[1])
    if key is None or type(level) is not int or isinstance(level, bool):
        return DIFFERENT
    if key > high or level > SUPPORTED_WORLD_LEVELS[1]:
        return ("This release is newer than this launcher supports (EveJS %s, world level %s; supported: EveJS %s to %s, "
                "world level %s to %s). Update the launcher first. Nothing was installed."
                % (version, level, SUPPORTED_EVEJS[0], SUPPORTED_EVEJS[1], *SUPPORTED_WORLD_LEVELS))
    if key < low or level < SUPPORTED_WORLD_LEVELS[0]:
        return ("This release is older than this launcher supports (EveJS %s, world level %s; supported: EveJS %s to %s, "
                "world level %s to %s). Nothing was installed."
                % (version, level, SUPPORTED_EVEJS[0], SUPPORTED_EVEJS[1], *SUPPORTED_WORLD_LEVELS))
    return None if supported(version, level) else DIFFERENT


DIFFERENT = "The public release needs a different launcher or game client."


def check_package(root, release):
    """Verify the extracted release stamp. Returns the stamp's commit (checked against release.commit when known)."""
    stamp = feed._object((root / STAMP).read_bytes())
    require(type(stamp.get("format")) is int and stamp["format"] == 1 and stamp.get("luRelease") == release.version
            and type(stamp.get("commit")) is str and re.fullmatch("[a-f0-9]{40}", stamp["commit"])
            and (release.commit is None or stamp["commit"] == release.commit)
            and type(stamp.get("bundle")) is int and stamp["bundle"] > 0, DIFFERENT)
    problem = compatibility_problem(stamp)
    require(problem is None, problem)
    require(feed._object((root / "config/version.json").read_bytes()).get("evejsVersion")
            == stamp["evejsVersion"], "The bundled EveJS version differs from the LU release stamp.")
    check_market(root)
    return stamp["commit"]


def check_market(root):
    from .living_universe import inspect_path
    source = inspect_path(root, MARKET)
    expected, name = inspect_path(root, MARKET.rsplit('/',1)[0] + '/SHA256SUMS').read_text('ascii').split()
    require(name == 'market.sqlite' and digest(source) == expected, "The included Standard Market failed verification.")
    return expected


def seed_native(root):
    expected = check_market(root)
    dest = root / BOOK
    for p in (dest, *dest.parents):
        base._check_plain(p)
    require(not any(os.path.lexists(str(dest)+s) for s in ('','-wal','-shm','-journal')), "Choose a fresh market folder.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with (root / MARKET).open('rb') as source, dest.open('xb') as out:
        shutil.copyfileobj(source, out, 1024*1024)
        out.flush()
        os.fsync(out.fileno())
    require(digest(dest) == expected, "The fresh market copy could not be verified.")


# Sandbox input hashes of the VERIFIED release, keyed by the stage's source folder.
# Filled by extract() from the archive stream after the package sha256 check passed;
# read by lu_sandbox. Nothing here is pinned in code.
_VERIFIED_INPUTS = {}
_VERIFIED_LOCK = threading.Lock()


def verified_inputs(root):
    """{relative path: LF-normalised sha256} taken from the verified package, or None."""
    with _VERIFIED_LOCK:
        found = _VERIFIED_INPUTS.pop(str(root), None)
        return dict(found) if found else None


def extract(archive, output, release, cancel):
    """Verify the package digest, unpack it, check the stamp. Returns the stamp commit."""
    with _VERIFIED_LOCK:
        _VERIFIED_INPUTS.pop(str(output), None)
    node = shutil.which("node")
    require(node, "Install Node.js 26.13.1 or later in the 26.x series to unpack LU.")
    with archive.open('rb') as source:
        require(source.seek(0, 2) == release.size)
        source.seek(0)
        require(hashlib.file_digest(source,'sha256').hexdigest() == release.digest)
        source.seek(0)
        from .lu_sandbox import INPUTS
        record = dict.fromkeys(INPUTS)
        with subprocess.Popen([node, '-e', DECODER], stdin=source, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env=base.setup_environment(output),
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
            try:
                with tarfile.open(fileobj=proc.stdout, mode='r|') as stream:
                    base.extract_tree(stream, output, {'LU-' + release.version}, cancel, record)
                while proc.stdout.read(65536):
                    base._cancelled(cancel)
                require(proc.wait(timeout=10) == 0, "Could not decode the Living Universe package.")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
    commit = check_package(output, release)
    with _VERIFIED_LOCK:
        _VERIFIED_INPUTS.pop(str(output), None)
        while len(_VERIFIED_INPUTS) >= 8:
            _VERIFIED_INPUTS.pop(next(iter(_VERIFIED_INPUTS)))
        _VERIFIED_INPUTS[str(output)] = {k: v for k, v in record.items() if v}
    return commit


def read_checksum_file(sha_file, name):
    """The digest from <package>.sha256. Accepts 'digest', 'digest  name' or 'digest *name'; any other name is refused."""
    base._check_plain(sha_file)
    require(sha_file.is_file(), "Choose a regular .sha256 file.")
    with sha_file.open('rb') as stream:
        raw = stream.read(4097)
    require(len(raw) <= 4096, "The .sha256 file is too large.")
    words = raw.decode('utf-8-sig', errors='replace').split()
    if words:
        words[0] = words[0].lower()   # PowerShell Get-FileHash / certutil print upper-case hex
    require(words and re.fullmatch('[0-9a-f]{64}', words[0]) and len(words) in (1, 2)
            and (len(words) == 1 or words[1] in (name, '*' + name)),
            "The .sha256 file does not hold a SHA-256 checksum for " + name + ".")
    return words[0]


def local_release(archive, sha256_file=None, *, trusted_digest=None, offer=None):
    """Release facts for a local package, from the file name, its .sha256 file and the package bytes. No network.

    The commit is unknown until the stamp is read (commit=None); extract() then takes it from the verified package.
    """
    archive = Path(archive)
    base._check_plain(archive)
    require(archive.is_file(), "Choose a regular LU package file.")
    name = archive.name
    require(name.startswith("LU-") and name.endswith(".tar.zst") and _VERSION_NAME.fullmatch(name[3:-8]),
            "Choose a numbered LU package named LU-<version>.tar.zst.")
    sha = Path(sha256_file) if sha256_file else base.package_sha256_path(archive)
    require(sha is not None, "Put the package's .sha256 file next to it (" + name + ".sha256). Nothing was installed.")
    expected = read_checksum_file(sha, name)
    size = archive.stat().st_size
    require(0 < size <= feed.MAX, "The LU package has an unsupported size.")
    with archive.open('rb') as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    require(actual == expected, "The LU package does not match its .sha256 file. It may be corrupted or modified. Nothing was installed.")
    if offer is not None:
        offer.check_offer()
        require(offer.name == name and offer.size == size and offer.digest == "sha256:" + actual,
                "The archive differs from the selected GitHub release.")
        return feed.Release(offer.version, name, offer.commit, actual, size, offer.url)
    # A checksum supplied alongside an archive alone cannot establish its origin.
    trusted = KNOWN_ARCHIVES.get(name, trusted_digest)
    require(trusted == actual, "The package does not match an independently verified release checksum. "
            "Use the official release or check the published SHA-256.")
    return feed.Release(name[3:-8], name, None, expected, size, "")


def install(target, *, progress, cancel=None, sandbox=None, on_created=None, archive=None, sha256_file=None,
            trusted_digest=None, offer=None, prepare_client=None):
    cancel = cancel or threading.Event()
    target = base.resolve_linux_parent(target)
    base.validate_destination(target, empty=getattr(sandbox, 'empty', None))
    if archive is None:
        progress("Checking the latest public Living Universe release…")
        release = feed.latest()
    else:
        # Local package: verified against its own .sha256 file and its stamp. No network call.
        progress("Checking the local Living Universe package…")
        release = local_release(archive, sha256_file, trusted_digest=trusted_digest, offer=offer)
    base._cancelled(cancel)
    stage = Path(tempfile.mkdtemp(prefix='.evejs-lu-download-', dir=target.parent))
    identity = base._stage_identity(stage)
    try:
        base._check_publication(stage, identity)
        if archive is None:
            archive = stage / release.name
            feed.download(release, archive, progress, cancel)
        require(archive.name == release.name)
        return base._publish_archive(stage, archive, release.commit, release.digest, target, cancel,
            progress, on_created, identity=identity, sandbox=sandbox, public_release=release, prepare_client=prepare_client,
            extra=dict(source=base.GITHUB_SOURCE if release.url else base.PACKAGE_SOURCE,
                       package_name=release.name, package_sha256_verified=True))
    except base._StagingChanged:
        # A replaced folder may belong to somebody else.
        stage = None
        raise
    finally:
        if stage is not None:
            base._remove_stage(stage, target.parent, identity)
