"""LU fixes for launcher 2.1.1: offline package install, release-declared compatibility,
Sandbox file verification from the verified release.

Stdlib unittest (also collected by pytest). Uses the same Node zstd implementation as setup.
Uses small synthetic LU packages; no network, no GitHub, no EVE client. The launcher itself requires
4 GiB free in the folder it installs into (here: the system temp folder).

Every bad input is shown to be REFUSED, every genuine input accepted.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import types
import unittest
from pathlib import Path

SOURCE = Path(os.environ.get("LAUNCHER_SOURCE", Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(SOURCE))
try:
    import PyQt6  # noqa: F401
except ImportError:  # headless build box without Qt: load core modules without src.updater's Qt init
    import src
    pkg = types.ModuleType("src.updater")
    pkg.__path__ = [str(SOURCE / "src" / "updater")]
    sys.modules["src.updater"] = pkg

from src.core import public_install as pi, public_lu_release as feed, lu_sandbox, lu_installation as base  # noqa: E402

COMMIT = "a" * 40
COMMIT2 = "b" * 40


def j(obj):
    return (json.dumps(obj, indent=2) + "\n").encode()


def package_files(version, commit, *, evejs="261130.2", level=1, bundle=5, server_js=b"// monitor server\n", extra_stamp=None,
                  stamp_version=None):
    stamp = {"format": 1, "luRelease": stamp_version or version, "bundle": bundle, "commit": commit,
             "evejsVersion": evejs, "worldDataLevel": level}
    stamp.update(extra_stamp or {})
    market = b"market-bytes-" + version.encode()
    files = {
        "config/lu-version.json": j(stamp),
        "externalservices/market-server/standard-market/market.sqlite": market,
        "externalservices/market-server/standard-market/SHA256SUMS":
            (hashlib.sha256(market).hexdigest() + "  market.sqlite\n").encode(),
        "config/server.json": j({"host": "127.0.0.1"}),
        "config/gameplay.json": j({"skills": {}, "sandbox": {}, "characters": {}}),
        "config/world.json": j({"w": 1}),
        "config/mining.json": j({"industry": {}}),
        "config/npc.json": j({"n": 1}),
        "config/economy.json": j({"e": 1}),
        "config/xeve.json": j({"miningMissions": {}, "playerCorporations": {}, "livingUniverse": {}}),
        "config/version.json": j({"evejsVersion": evejs}),
        "evejs.config.x-eve.json": j({lu_sandbox.POPULATION: 10000}),
        "server/src/config/manager.js": b"// manager\n",
        "server/src/_secondary/luMonitor/server.js": server_js,
        "server/src/_secondary/luMonitor/featureSettings.js": b"// features\n",
        "server/src/_secondary/luMonitor/pilotCountChoices.js": b"// choices\n",
        "server/package.json": j({"name": "server"}),
        "tools/Setup/Setup-EvEJS.ps1": b"# setup\r\n",
        "SetupEveJS.bat": b"@echo off\r\n",
        "package.json": j({"name": "lu"}),
    }
    for name in ("index", "server", "gameplay", "world", "mining", "npc", "economy", "xeve"):
        files["server/src/config/schema/%s.js" % name] = ("// schema %s\n" % name).encode()
    assert set(lu_sandbox.INPUTS) <= set(files), set(lu_sandbox.INPUTS) - set(files)
    return files


def build_package(directory, version, commit=COMMIT, *, write_sha=True, **kwargs):
    """Write LU-<version>.tar.zst (+ .sha256) into directory; returns the archive path."""
    files = package_files(version, commit, **kwargs)
    top = "LU-" + version
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tar:
        info = tarfile.TarInfo(top)
        info.type = tarfile.DIRTYPE
        info.mode = 0o755
        tar.addfile(info)
        for rel, data in sorted(files.items()):
            for parent in {str(Path(rel).parents[i]) for i in range(len(Path(rel).parents) - 1)}:
                pass
            entry = tarfile.TarInfo(top + "/" + rel)
            entry.size = len(data)
            entry.mode = 0o644
            tar.addfile(entry, io.BytesIO(data))
    archive = Path(directory) / ("LU-%s.tar.zst" % version)
    compress(archive, raw)
    if write_sha:
        sha_for(archive)
    return archive


def compress(archive, raw):
    with archive.open('wb') as out:
        subprocess.run(["node", "-e", "process.stdout.write(require('node:zlib').zstdCompressSync(require('node:fs').readFileSync(0)))"],
                       input=raw.getvalue(), stdout=out, check=True)


def sha_for(archive, digest=None, name=None):
    archive = Path(archive)
    digest = digest or hashlib.sha256(archive.read_bytes()).hexdigest()
    sidecar = archive.with_name(archive.name + ".sha256")
    sidecar.write_text("%s  %s\n" % (digest, name or archive.name), encoding="ascii")
    return sidecar


class NoNetwork:
    """Any GitHub/network use fails the test."""
    def __enter__(self):
        self.saved = (feed.latest, feed.fetch, feed.response, feed.download)

        def boom(*a, **k):
            raise AssertionError("NETWORK USED")
        feed.latest = feed.fetch = feed.response = feed.download = boom
        return self

    def __exit__(self, *exc):
        feed.latest, feed.fetch, feed.response, feed.download = self.saved


class SandboxShim:
    """Same call chain as the wizard's Selection.apply: apply_fresh(source, values) after extraction."""
    backend = "native"

    def __init__(self, values, tamper=None):
        self.values, self.tamper = values, tamper

    def apply(self, source, target, commit):
        if self.tamper:
            self.tamper(source)
        lu_sandbox.apply_fresh(source, self.values)


class Base(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="lu211-")).resolve()
        self.addCleanup(shutil.rmtree, self.work, True)
        self.pkgs = self.work / "pkgs"
        self.pkgs.mkdir()
        self.n = 0

    def target(self):
        self.n += 1
        return self.work / ("world%d" % self.n)

    def install(self, archive, **kw):
        target = self.target()
        kw.setdefault("trusted_digest", hashlib.sha256(archive.read_bytes()).hexdigest())
        with NoNetwork():
            try:
                return pi.install(target, progress=lambda m: None, archive=archive, **kw), target
            except Exception:
                self.assertFalse(target.exists(), "a refused install must leave no target")
                self.assertEqual([p.name for p in self.work.iterdir() if p.name.startswith(".evejs-lu-download-")], [],
                                 "a refused install must leave no stage")
                raise


class OfflineInstall(Base):
    def test_unknown_pair_needs_independent_confirmation(self):
        archive = build_package(self.pkgs, "261230.1")
        for approved in (None, "0"*64):
            with self.assertRaisesRegex(ValueError, "independently verified"):
                self.install(archive, trusted_digest=approved)

    def test_replaced_known_pair_refused(self):
        archive = build_package(self.pkgs, "261219.1", server_js=b"changed")
        with self.assertRaisesRegex(ValueError, "independently verified"):
            self.install(archive)

    @unittest.skipUnless(os.name == "nt", "Windows handle fallback")
    def test_incomplete_windows_path_ids_on_default_and_custom_sandbox(self):
        from unittest.mock import patch
        from src.widgets.lu_sandbox_flow import Selection

        class Incomplete:
            st_ino = 0

            def __init__(self, value):
                self.value = value

            def __getattr__(self, name):
                return getattr(self.value, name)

        stat = Path.stat

        def partial(path, **kw):
            info = stat(path, **kw)
            return Incomplete(info) if path.is_relative_to(self.work) else info

        archive = build_package(self.pkgs, "261230.1")
        for backend in ("native", "docker"):
            for pilots in (10000, 15000):
                with self.subTest(backend=backend, pilots=pilots):
                    target = self.target()
                    changes = lu_sandbox.validate({lu_sandbox.POPULATION: pilots})
                    selection = Selection(target, "package", backend, None, tuple(changes.items()))
                    with NoNetwork(), patch.object(Path, "stat", partial):
                        receipt = pi.install(target, progress=lambda m: None, archive=archive,
                                             sandbox=selection, trusted_digest=hashlib.sha256(archive.read_bytes()).hexdigest())
                        self.assertTrue(receipt.package_sha256_verified)
                        self.assertTrue((target / base.RECEIPT_FILE).is_file())
                    if pilots != 10000:
                        self.assertEqual(json.loads((target / lu_sandbox.PROFILE).read_bytes())[lu_sandbox.POPULATION], pilots)

    def test_genuine_offline_install(self):
        archive = build_package(self.pkgs, "261230.1")
        receipt, target = self.install(archive)
        self.assertEqual(receipt.source, "package")
        self.assertTrue(receipt.package_sha256_verified)
        self.assertEqual(receipt.commit, COMMIT)                  # from the verified stamp
        self.assertEqual(receipt.archive_sha256, hashlib.sha256(archive.read_bytes()).hexdigest())
        self.assertTrue((target / "config/lu-version.json").is_file())

    def test_explicit_sha_file_elsewhere(self):
        archive = build_package(self.pkgs, "261230.1", write_sha=False)
        other = self.work / "elsewhere.sha256"
        other.write_text(hashlib.sha256(archive.read_bytes()).hexdigest() + " *" + archive.name + "\n")
        receipt, _ = self.install(archive, sha256_file=other)
        self.assertTrue(receipt.package_sha256_verified)

    def test_uppercase_sha256_file_accepted(self):
        archive = build_package(self.pkgs, "261230.1")
        sidecar = archive.with_name(archive.name + ".sha256")
        sidecar.write_text(hashlib.sha256(archive.read_bytes()).hexdigest().upper() + "\n")   # Get-FileHash style
        receipt, _ = self.install(archive)
        self.assertTrue(receipt.package_sha256_verified)
        sha_for(archive, digest="F" * 64)                                                       # upper case but wrong
        with self.assertRaisesRegex(ValueError, "does not match its .sha256"):
            self.install(archive)

    def test_online_wrong_digest_refused(self):
        # archive=None path: the digest GitHub reported is checked again at extraction (extract() re-hash)
        archive = build_package(self.pkgs, "261230.1")
        rel = feed.Release("261230.1", archive.name, COMMIT, "0" * 64, archive.stat().st_size, "")
        saved = feed.latest, feed.download
        feed.latest = lambda: rel
        feed.download = lambda release, path, progress, cancel: shutil.copyfile(archive, path)
        try:
            with self.assertRaises(ValueError):
                pi.install(self.target(), progress=lambda m: None)
        finally:
            feed.latest, feed.download = saved

    def test_stamp_bundle_and_format_refused(self):
        for extra, kw in (({"format": 2}, {}), ({}, {"bundle": 0})):
            archive = build_package(self.pkgs, "261230.1", extra_stamp=extra, **kw)
            with self.assertRaisesRegex(ValueError, "different launcher or game client"):
                self.install(archive)

    def test_corrupted_package_refused(self):
        archive = build_package(self.pkgs, "261230.1")
        data = bytearray(archive.read_bytes())
        data[len(data) // 2] ^= 0xFF                              # .sha256 still names the original bytes
        archive.write_bytes(bytes(data))
        with self.assertRaisesRegex(ValueError, "does not match its .sha256"):
            self.install(archive)

    def test_truncated_package_refused(self):
        archive = build_package(self.pkgs, "261230.1")
        archive.write_bytes(archive.read_bytes()[:-20])
        with self.assertRaisesRegex(ValueError, "does not match its .sha256"):
            self.install(archive)

    def test_wrong_sha256_file_refused(self):
        archive = build_package(self.pkgs, "261230.1")
        sha_for(archive, digest="0" * 64)
        with self.assertRaisesRegex(ValueError, "does not match its .sha256"):
            self.install(archive)

    def test_sha256_file_for_other_name_refused(self):
        archive = build_package(self.pkgs, "261230.1")
        sha_for(archive, name="LU-261230.2.tar.zst")
        with self.assertRaisesRegex(ValueError, "does not hold a SHA-256 checksum for"):
            self.install(archive)

    def test_missing_or_garbage_sha256_file_refused(self):
        archive = build_package(self.pkgs, "261230.1", write_sha=False)
        with self.assertRaisesRegex(ValueError, "Put the package's .sha256 file next to it"):
            self.install(archive)
        archive.with_name(archive.name + ".sha256").write_text("not a digest\n")
        with self.assertRaisesRegex(ValueError, "does not hold a SHA-256 checksum"):
            self.install(archive)

    def test_stamp_version_mismatch_refused(self):
        # file name and top folder say .2, the package's own stamp says .1 (digest file regenerated, so only the stamp can catch it)
        archive = build_package(self.pkgs, "261230.2", stamp_version="261230.1")
        with self.assertRaisesRegex(ValueError, "different launcher or game client"):
            self.install(archive)

    def test_stamp_bad_commit_refused(self):
        archive = build_package(self.pkgs, "261230.1", commit="not-a-commit")
        with self.assertRaisesRegex(ValueError, "different launcher or game client"):
            self.install(archive)

    def test_online_path_unchanged_checks_github_tag_commit(self):
        # archive=None still asks GitHub; a stamp whose commit differs from the tag's commit is still refused.
        archive = build_package(self.pkgs, "261230.1")
        rel = feed.Release("261230.1", archive.name, COMMIT2, hashlib.sha256(archive.read_bytes()).hexdigest(),
                           archive.stat().st_size, "")
        saved = feed.latest, feed.download
        feed.latest = lambda: rel
        feed.download = lambda release, path, progress, cancel: shutil.copyfile(archive, path)
        try:
            with self.assertRaisesRegex(ValueError, "different launcher or game client"):
                pi.install(self.target(), progress=lambda m: None)
            rel_ok = feed.Release("261230.1", archive.name, COMMIT, rel.digest, rel.size, "")
            feed.latest = lambda: rel_ok
            self.assertTrue(pi.install(self.target(), progress=lambda m: None).package_sha256_verified)
        finally:
            feed.latest, feed.download = saved


class Compatibility(Base):
    def test_range_function(self):
        ok = {"evejsVersion": "261130.2", "worldDataLevel": 1}
        self.assertIsNone(pi.compatibility_problem(ok))
        for bad, text in (
                ({"evejsVersion": "261130.3", "worldDataLevel": 1}, "different launcher"),
                ({"evejsVersion": "270101.1", "worldDataLevel": 1}, "newer than this launcher supports"),
                ({"evejsVersion": "261130.2", "worldDataLevel": 2}, "different launcher"),
                ({"evejsVersion": "261223.2", "worldDataLevel": 1}, "different launcher"),
                ({"evejsVersion": "261223.2", "worldDataLevel": 3}, "newer than this launcher supports"),
                ({"evejsVersion": "261125.3", "worldDataLevel": 1}, "older than this launcher supports"),
                ({"evejsVersion": "261130.2", "worldDataLevel": 0}, "older than this launcher supports"),
                ({"worldDataLevel": 1}, "different launcher"), ({"evejsVersion": "261130.2"}, "different launcher"),
                ({}, "different launcher"),
                ({"evejsVersion": "261130.2", "worldDataLevel": True}, "different launcher"),
                ({"evejsVersion": "261130.2", "worldDataLevel": "1"}, "different launcher"),
                ({"evejsVersion": "latest", "worldDataLevel": 1}, "different launcher"),
                ({"evejsVersion": 261130.2, "worldDataLevel": 1}, "different launcher")):
            self.assertRegex(pi.compatibility_problem(bad) or "ACCEPTED", text, bad)

    def test_newer_release_refused_clear_message(self):
        archive = build_package(self.pkgs, "261230.1", evejs="261230.1")
        with self.assertRaisesRegex(ValueError, "newer than this launcher supports.*Update the launcher"):
            self.install(archive)

    def test_unreviewed_pair_inside_bounds_refused(self):
        archive = build_package(self.pkgs, "261230.1", evejs="261201.1", level=2)
        with self.assertRaisesRegex(ValueError, "different launcher"):
            self.install(archive)

    def test_level_two_release_accepted(self):
        archive = build_package(self.pkgs, "261230.1", evejs="261223.2", level=2, bundle=36)
        receipt, _ = self.install(archive)
        self.assertTrue(receipt.package_sha256_verified)

    def test_release_declaring_nothing_refused(self):
        archive = build_package(self.pkgs, "261230.1")
        # rebuild without the two declaration fields
        files = package_files("261230.1", COMMIT)
        stamp = json.loads(files["config/lu-version.json"])
        del stamp["evejsVersion"], stamp["worldDataLevel"]
        bare = self.work / "bare"
        bare.mkdir()
        archive2 = build_package(bare, "261230.1")
        # patch via helper: build with explicit missing fields
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w") as tar:
            for rel, data in package_files("261230.1", COMMIT).items():
                data = j(stamp) if rel == "config/lu-version.json" else data
                entry = tarfile.TarInfo("LU-261230.1/" + rel)
                entry.size = len(data)
                tar.addfile(entry, io.BytesIO(data))
        compress(archive2, raw)
        sha_for(archive2)
        with self.assertRaisesRegex(ValueError, "different launcher or game client"):
            self.install(archive2)


class SandboxFromVerifiedRelease(Base):
    VALUES = {"skillTrainingSpeed": 2.0}

    def test_genuine_release_passes_and_applies(self):
        archive = build_package(self.pkgs, "261230.1")
        receipt, target = self.install(archive, sandbox=SandboxShim(self.VALUES))
        doc = json.loads((target / "config/gameplay.json").read_text())
        self.assertEqual(doc["skills"]["skillTrainingSpeed"], 2.0)

    def test_other_genuine_release_with_different_server_js_passes(self):
        # the pin of 261218.3 would refuse this; hashes now come from each verified release
        archive = build_package(self.pkgs, "261231.1", commit=COMMIT2, server_js=b"// a newer monitor server, other bytes\n")
        _, target = self.install(archive, sandbox=SandboxShim(self.VALUES))
        self.assertEqual(json.loads((target / "config/gameplay.json").read_text())["skills"]["skillTrainingSpeed"], 2.0)

    def test_server_js_modified_after_verification_refused(self):
        archive = build_package(self.pkgs, "261230.1")

        def tamper(source):
            path = source / "server/src/_secondary/luMonitor/server.js"
            path.write_bytes(path.read_bytes() + b"// evil\n")
        with self.assertRaisesRegex(ValueError, "Sandbox options require a new, unchanged Living Universe download"):
            self.install(archive, sandbox=SandboxShim(self.VALUES, tamper))

    def test_other_pinned_file_modified_refused(self):
        archive = build_package(self.pkgs, "261230.1")

        def tamper(source):
            (source / "config/server.json").write_bytes(b'{"host": "0.0.0.0"}\n')
        with self.assertRaisesRegex(ValueError, "unchanged Living Universe download"):
            self.install(archive, sandbox=SandboxShim(self.VALUES, tamper))

    def test_crlf_checkout_of_genuine_file_still_passes(self):
        archive = build_package(self.pkgs, "261230.1")

        def crlf(source):
            path = source / "config/world.json"
            path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        self.install(archive, sandbox=SandboxShim(self.VALUES, crlf))

    def test_no_verified_release_no_sandbox(self):
        # apply_fresh on a stage that never went through the verified extract: refused (fails closed)
        stage = self.work / ".evejs-lu-download-abc" / "source"
        for rel, data in package_files("261230.1", COMMIT).items():   # a complete, untouched-looking stage
            (stage / rel).parent.mkdir(parents=True, exist_ok=True)
            (stage / rel).write_bytes(data)
        with self.assertRaisesRegex(ValueError, "unchanged Living Universe download"):
            lu_sandbox.apply_fresh(stage, self.VALUES)

    def test_corrupted_package_never_reaches_sandbox(self):
        archive = build_package(self.pkgs, "261230.1")
        data = bytearray(archive.read_bytes())
        data[len(data) // 3] ^= 0x01
        archive.write_bytes(bytes(data))
        with self.assertRaisesRegex(ValueError, "does not match its .sha256"):
            self.install(archive, sandbox=SandboxShim(self.VALUES))


if __name__ == "__main__":
    unittest.main(verbosity=2)
