"""Use existing LU setup: accept LU folders recorded by LU's own update tool.

LU's update tool (tools/lu-update, fullTree.js) records a folder it installed or updated
in place with `_local/living-universe-direct-deploy/install.json` + `managed-install.json`
(the pair Linux Setup's LU compat reads). Those folders are accepted when the pair names
this folder, matches the installed LU stamp and every listed file; anything else is still
refused, and a present but damaged record never falls back to another one.

Standard unittest (pytest collects it too). Linux only. Scaled temp folders shaped like a
Linux Setup + lu-update play folder; no database, client, server or network is used.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
try:
    import PyQt6  # noqa: F401
    HAVE_QT = True
except ImportError:
    HAVE_QT = False
    import src
    _updater = types.ModuleType("src.updater")
    _updater.__path__ = [str(ROOT / "src" / "updater")]
    sys.modules.setdefault("src.updater", _updater)

from src.core import lu_linux_native as native  # noqa: E402
from src.core.host import IS_LINUX  # noqa: E402
from src.core.linux_installation import LinuxSetupError  # noqa: E402
from src.core.lu_setup_hold import link_feedback  # noqa: E402

COMMIT = "e3fee09d9138f2745a365d31a2981c032d56cfb7"
OTHER = "a" * 40
INSTALL = "_local/living-universe-direct-deploy/install.json"
MANAGED = "_local/living-universe-direct-deploy/managed-install.json"
MANAGED_FILES = {
    "server/src/config/schema/xeve.js": "// lu schema\n",
    "server/src/space/npc/ambientTraffic/livingUniverseState.js": "// lu state\n",
    "tools/lu-update.js": "// lu update\n",
    "tools/lu-update/marketProgram.js": "// market program\n",
    "config/version.json": json.dumps({"evejsVersion": "261130.2", "configSchemaVersion": 1}),
    "server/index.js": "// server\n",
    ".pkg-ok": "",
}
SEEDED_FILES = {"config/xeve.json": "{}\n", "evejs.config.x-eve.json": "{}\n"}


def _write(path: Path, data: bytes | str = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


def _sha(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest().upper()


def _tree(files):
    # tools/lu-update/fullTree.js: sha256Text(records.map(f => `${f.path}\0${f.sha256 || "config"}\n`).join(""))
    return hashlib.sha256("".join(f"{f['path']}\0{f.get('sha256') or 'config'}\n" for f in files)
                          .encode("utf-8")).hexdigest().upper()


def make_folder(base: Path) -> Path:
    """A scaled Linux Setup world that LU's update tool laid LU over."""
    root = base / "EveJS 261130.2 with LU 261205.1"
    for rel, text in {**MANAGED_FILES, **SEEDED_FILES}.items():
        _write(root / rel, text)
    _write(root / "config/lu-version.json", json.dumps({
        "format": 1, "luRelease": "261219.2", "bundle": 31, "commit": COMMIT,
        "evejsVersion": "261130.2", "worldDataLevel": 1}))
    _write(root / ".evejs-linux.conf", "EVEJS_REPO=x\n")
    for rel in ("_local/certs/xmpp-ca-cert.pem", "_local/certs/xmpp-ca-key.pem"):
        _write(root / rel, "pem\n")
    _write(root / "_local/gameStore/manifest.json", json.dumps({"clientBuild": 3724492}))
    (root / "_local/gameStore/data").mkdir(parents=True)
    for rel in ("_local/gameStore/gamestore.sqlite", native.BOOK):
        _write(root / rel, b"SQLite format 3\x00")
    write_records(root)
    return root


def write_records(root: Path, *, deployment=None, managed=None, files=None, retree=True):
    if files is None:
        files = sorted([{"path": rel, "kind": "managed", "size": len(text.encode()), "sha256": _sha(text)}
                        for rel, text in MANAGED_FILES.items()]
                       + [{"path": rel, "kind": "seeded-operator-config"} for rel in SEEDED_FILES],
                       key=lambda f: f["path"])
    record = {
        "schema": "living-universe-direct-deployment/2", "installedAtUtc": "2026-12-19T19:19:09.785Z",
        "playableRoot": str(root), "evejsVersion": "261130.2",
        "source": {"repository": "Daghie/living-universe-dac", "candidateCommit": COMMIT,
                   "baselineTag": "stock-261130.2"},
        "method": "lu-update full-tree update (tools/lu-update/update.js)",
        "backup": str(root / "_backup/lu-data/2026-12-19_211830-pre-update"),
    }
    record.update(deployment or {})
    listing = {"schema": "living-universe-direct-managed-install/2", "sourceCommit": COMMIT,
               "sourceTreeSha256": _tree(files), "fileCount": len(files), "files": files}
    if not retree:
        listing["sourceTreeSha256"] = json.loads((root / MANAGED).read_text())["sourceTreeSha256"]
    listing.update(managed or {})
    _write(root / INSTALL, json.dumps(record, indent=2) + "\n")
    _write(root / MANAGED, json.dumps(listing, indent=2) + "\n")
    return files


def _good_files(root):
    return json.loads((root / MANAGED).read_text())["files"]


@unittest.skipUnless(IS_LINUX, "Linux LU Native")
class LuUpdateToolFolderTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="lu-accept with space-"))
        self.addCleanup(shutil.rmtree, self.temp, True)
        self.root = make_folder(self.temp).resolve()

    def validate(self):
        # _source and the Linux Setup helper hash are unchanged checks; they need a full tree.
        with mock.patch.object(native, "_source"), mock.patch.object(native, "_helper"):
            native.validate_binding(self.root)

    def refused(self, *, hashes=True):
        with self.assertRaises(LinuxSetupError):
            native.verify_direct_deploy_files(self.root, hashes=hashes)
        with self.assertRaises(LinuxSetupError):
            self.validate()

    # Acceptance ---------------------------------------------------------------------------
    def test_folder_recorded_by_lu_update_tool_is_bound_and_accepted(self):
        self.assertTrue(native.has_binding(self.root))
        self.assertEqual(native.binding_kind(self.root), "lu-update")
        self.assertEqual(len(native.direct_deploy_entries(self.root)), len(MANAGED_FILES) + len(SEEDED_FILES))
        native.verify_direct_deploy_files(self.root, hashes=True)
        self.validate()

    def test_player_settings_may_change(self):
        _write(self.root / "config/xeve.json", '{"livingUniverseEnabled": true, "edited": 1}\n')
        native.verify_direct_deploy_files(self.root, hashes=True)
        self.validate()

    def test_link_time_check_hashes_lu_update_folders(self):
        from src.core.lu_authors import verify_existing_lu_contents
        verify_existing_lu_contents(str(self.root))
        _write(self.root / "server/index.js", "// SERVER\n")  # same size, other content
        with self.assertRaises(LinuxSetupError) as caught:
            verify_existing_lu_contents(str(self.root))
        self.assertTrue(str(caught.exception).endswith("server/index.js"))

    @unittest.skipUnless(HAVE_QT, "needs PyQt6")
    def test_link_dialog_worker_hashes_the_folder_before_accepting(self):
        # The content hashes run in the link dialog's worker thread. Drive that worker itself:
        # a same-size edit is refused there, and an untouched folder still goes through.
        from src.widgets import lu_existing_dialog as dialog
        found = types.SimpleNamespace(root=str(self.root), client="/client")

        def run_worker():
            seen = []
            worker = dialog._CheckExistingLU(str(self.root), "/client", None)
            worker.result_ready.connect(seen.append)
            with mock.patch.object(dialog, "require_managed_pair"), \
                    mock.patch.object(dialog, "validate_existing_lu", return_value=found), \
                    mock.patch.object(dialog, "link_stamp", return_value="stamp"):
                worker.run()
            self.assertEqual(len(seen), 1)
            return seen[0]

        result, line = run_worker()
        self.assertIs(result, found)
        self.assertIsNone(line)
        _write(self.root / "server/index.js", "// SERVER\n")  # same size, other content
        result, line = run_worker()
        self.assertIsNone(result)
        self.assertEqual(line.key, "luFiles")
        self.assertIn("server/index.js", line)

    # Refusals: the record -------------------------------------------------------------------
    def test_one_receipt_alone_is_refused(self):
        (self.root / MANAGED).unlink()
        self.assertEqual(native.binding_kind(self.root), "lu-update")
        self.refused()

    def test_managed_list_alone_is_refused(self):
        (self.root / INSTALL).unlink()
        self.assertTrue(native.has_binding(self.root))
        self.refused()

    def test_wrong_schema_is_refused(self):
        write_records(self.root, deployment={"schema": "living-universe-direct-deployment/1"})
        self.refused()

    def test_receipts_naming_different_commits_are_refused(self):
        write_records(self.root, managed={"sourceCommit": OTHER})
        self.refused()

    def test_commit_other_than_installed_lu_stamp_is_refused(self):
        write_records(self.root, deployment={"source": {"candidateCommit": OTHER}}, managed={"sourceCommit": OTHER})
        self.refused()

    def test_copied_folder_naming_another_path_is_refused(self):
        write_records(self.root, deployment={"playableRoot": str(self.temp / "EveJS original")})
        self.refused()

    def test_record_without_folder_is_refused(self):
        write_records(self.root, deployment={"playableRoot": ""})
        self.refused()

    def test_other_evejs_version_is_refused(self):
        write_records(self.root, deployment={"evejsVersion": "261126.2"})
        self.refused()

    def test_hand_edited_record_is_refused(self):
        files = _good_files(self.root)
        files[0]["sha256"] = "0" * 64
        write_records(self.root, files=files, retree=False)
        self.refused()

    def test_wrong_file_count_is_refused(self):
        write_records(self.root, managed={"fileCount": len(_good_files(self.root)) + 1})
        self.refused()

    def test_duplicate_or_unsafe_paths_are_refused(self):
        good = _good_files(self.root)
        for bad in ("../outside.js", "/etc/passwd", "server\\index.js", "server//index.js", "./server/index.js"):
            with self.subTest(bad=bad):
                write_records(self.root, files=good + [{"path": bad, "kind": "seeded-operator-config"}])
                with self.assertRaises(LinuxSetupError):
                    native.direct_deploy_entries(self.root)  # the record itself, before any file is opened
                self.refused()
        write_records(self.root, files=good + [dict(good[0])])
        self.refused()

    def test_unknown_entry_kind_is_refused(self):
        files = _good_files(self.root)
        files[0] = {"path": files[0]["path"], "kind": "ignored"}  # an unknown kind may not skip the file check
        write_records(self.root, files=files)
        self.refused()

    def test_record_that_skips_lu_core_files_is_refused(self):
        files = [f for f in _good_files(self.root) if f["path"] != "tools/lu-update.js"]
        write_records(self.root, files=files)
        self.refused()

    def test_core_file_listed_as_player_setting_is_refused(self):
        files = [({"path": f["path"], "kind": "seeded-operator-config"} if f["path"] == "server/index.js" else f)
                 for f in _good_files(self.root)]
        write_records(self.root, files=files)
        self.refused()

    def test_missing_or_unstamped_lu_version_is_refused(self):
        stamp = self.root / "config/lu-version.json"
        data = json.loads(stamp.read_text())
        _write(stamp, json.dumps({**data, "bundle": 0}))
        self.refused()
        stamp.unlink()
        self.refused()

    def test_oversized_record_is_refused(self):
        record = (self.root / INSTALL).read_text()
        _write(self.root / INSTALL, record + " " * (16385 - len(record.encode())))  # valid JSON, one byte too big
        self.refused()

    # Refusals: the files -------------------------------------------------------------------
    def test_missing_listed_file_is_refused(self):
        (self.root / "tools/lu-update/marketProgram.js").unlink()
        self.refused()

    def test_resized_file_is_refused_on_every_load(self):
        _write(self.root / "tools/lu-update.js", "// lu update, edited\n")
        self.refused(hashes=False)

    def test_same_size_edit_is_refused_at_link_time(self):
        _write(self.root / "tools/lu-update.js", "// LU UPDATE\n")
        native.verify_direct_deploy_files(self.root, hashes=False)
        with self.assertRaises(LinuxSetupError):
            native.verify_direct_deploy_files(self.root, hashes=True)

    def test_symlinked_listed_file_is_refused(self):
        target = self.temp / "elsewhere.js"
        _write(target, MANAGED_FILES["server/index.js"])
        (self.root / "server/index.js").unlink()
        (self.root / "server/index.js").symlink_to(target)
        self.refused()

    # No fallback between records -----------------------------------------------------------
    def test_damaged_launcher_receipt_never_falls_back_to_lu_update_record(self):
        _write(self.root / native.RECEIPT, json.dumps({"schema": "orbit.lu-native.v1"}))
        self.assertEqual(native.binding_kind(self.root), "launcher")
        with self.assertRaises(LinuxSetupError):
            self.validate()

    def test_damaged_installer_record_never_falls_back_to_lu_update_record(self):
        _write(self.root / native.FULL_INSTALL, json.dumps({"schema": "lu.full-install.v1", "bundle": 99}))
        self.assertEqual(native.binding_kind(self.root), "lu-installer")
        with self.assertRaises(LinuxSetupError):
            self.validate()

    def test_folder_without_any_record_is_still_refused(self):
        for rel in (INSTALL, MANAGED):
            (self.root / rel).unlink()
        self.assertFalse(native.has_binding(self.root))
        self.assertIsNone(native.binding_kind(self.root))
        with self.assertRaises(LinuxSetupError):
            self.validate()

    # What the player is told ---------------------------------------------------------------
    def test_changed_file_names_the_file_and_the_repair(self):
        _write(self.root / "tools/lu-update.js", "// LU UPDATE\n")
        with self.assertRaises(LinuxSetupError) as caught:
            native.verify_direct_deploy_files(self.root, hashes=True)
        line = link_feedback(caught.exception, "linuxCheck")
        self.assertEqual(line.key, "luFiles")
        self.assertIn("tools/lu-update.js", line)
        _write(self.root / "tools/lu-update.js", "// lu update, edited\n")
        with self.assertRaises(LinuxSetupError) as caught:
            self.validate()
        self.assertEqual(link_feedback(caught.exception, "linuxCheck").key, "luFiles")

    def test_record_refusal_names_lu_update_tool(self):
        write_records(self.root, managed={"sourceCommit": OTHER})
        with self.assertRaises(LinuxSetupError) as caught:
            self.validate()
        line = link_feedback(caught.exception, "linuxCheck")
        self.assertEqual(line.key, "luRecord")
        self.assertIn("LU's update tool", line)

    def test_missing_market_build_record_says_how_to_build_it(self):
        _write(self.root / native.MARKET, b"\x7fELF")
        installation = types.SimpleNamespace(root=self.root, version="261130.2")
        with self.assertRaises(LinuxSetupError) as caught:
            native.market_binary(installation)
        self.assertIn("build-market", str(caught.exception))

    def test_linking_and_checking_write_nothing_into_the_folder(self):
        def snapshot():
            return sorted((str(p.relative_to(self.root)), p.lstat().st_mtime_ns, p.lstat().st_size)
                          for p in self.root.rglob("*"))
        before = snapshot()
        from src.core.lu_authors import verify_existing_lu_contents
        verify_existing_lu_contents(str(self.root))
        self.validate()
        self.assertEqual(snapshot(), before)


if __name__ == "__main__":
    unittest.main()
