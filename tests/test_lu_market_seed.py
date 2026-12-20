"""Market seed choice for a new Linux Native LU world (fake cargo, scaled fixtures).

Nothing here builds a real market, opens a world or touches the network.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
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
except ImportError:
    import src
    _updater = types.ModuleType("src.updater")
    _updater.__path__ = [str(ROOT / "src" / "updater")]
    sys.modules.setdefault("src.updater", _updater)

from src.core import lu_market_seed as seeds  # noqa: E402
from src.core import lu_linux_native as native  # noqa: E402
from src.core.linux_installation import LinuxSetupError  # noqa: E402

STANDARD = b"LU-STANDARD-MARKET" * 64
CRATES = {"v1": ("market-seed", ["market-seed.local.toml"]),
          "v2": ("market-seederv2", ["market-seederv2.local.toml"]),
          "v3": ("market-seederv3", ["market-seederv3.local.toml"]),
          "v4": ("market-seederv2", ["../../market-seederv4/config/market-seederv4.local.toml"])}
# The exact commands Linux Setup v1.23 runs for reseed-market v1..v4 (pinned).
EXPECTED = {
    "v1": [("tools/market-seed", "--config config/market-seed.local.toml build --force --preset jita_new_caldari")],
    "v2": [("tools/market-seederv2", "--config config/market-seederv2.local.toml build --yes --reuse-download")],
    "v3": [("tools/market-seederv3", "--config config/market-seederv3.local.toml doctor"),
           ("tools/market-seederv3", "--config config/market-seederv3.local.toml snapshot-info --download --reuse-download"),
           ("tools/market-seederv3", "--config config/market-seederv3.local.toml audit"),
           ("tools/market-seederv3", "--config config/market-seederv3.local.toml build --yes")],
    "v4": [("tools/market-seederv2", "--config ../market-seederv4/config/market-seederv4.local.toml build --yes "
                                     "--reuse-download --order-filter iron-man")],
}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _script(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="lu-seed step-"))
        self.addCleanup(shutil.rmtree, self.temp, True)
        self.root = self.temp / "LU world"
        std = self.root / "externalservices/market-server/standard-market"
        std.mkdir(parents=True)
        (std / "market.sqlite").write_bytes(STANDARD)
        (std / "SHA256SUMS").write_text(_sha(STANDARD) + "  market.sqlite\n")
        self.book = self.root / seeds.BOOK
        self.book.parent.mkdir(parents=True)
        self.book.write_bytes(STANDARD)
        for key, (_, _, crate, _, steps, _, extra) in seeds.PROFILES.items():
            (self.root / crate).mkdir(parents=True, exist_ok=True)
            (self.root / crate / "Cargo.toml").write_text("[package]\n")
            (self.root / crate / "config").mkdir(exist_ok=True)
            for step in steps:
                (self.root / crate / step[1]).resolve().parent.mkdir(parents=True, exist_ok=True)
                (self.root / crate / step[1]).resolve().write_text("x\n")
            if extra:
                (self.root / extra).parent.mkdir(parents=True, exist_ok=True)
                (self.root / extra).write_text("x\n")
        self.bin = self.temp / "bin"
        self.log = self.temp / "cargo.log"
        self.marketbin = self.temp / "market-server"
        _script(self.marketbin, 'echo "$@" >> "%s.doctor"; exit ${DOCTOR_EXIT:-0}' % self.log)
        # fake cargo: record cwd + args after '--', write a new book on 'build'
        _script(self.bin / "cargo", 'echo "$PWD|$*" >> "%s"\ncase "$*" in *" build "*) printf NEWSEED > "%s";; esac\n'
                'exit ${CARGO_EXIT:-0}' % (self.log, self.book))
        self.env = {"PATH": str(self.bin) + ":/usr/bin:/bin", "HOME": str(self.temp)}
        self.messages = []

    def apply(self, profile, env=None, std=None, **kw):
        return seeds.apply(self.root, env or self.env, profile, self.messages.append,
                           market_binary=self.marketbin, standard_sha256=std or _sha(STANDARD), **kw)


class ApplyTests(Base):
    def test_each_seed_runs_its_pinned_commands_and_is_recorded(self):
        for profile, expected in EXPECTED.items():
            with self.subTest(profile):
                self.book.write_bytes(STANDARD)
                if self.log.exists():
                    self.log.unlink()
                shutil.rmtree(self.root / "_local", True)
                self.apply(profile)
                lines = self.log.read_text().splitlines()
                got = [(Path(l.split("|")[0]).relative_to(self.root).as_posix(),
                        l.split("|", 1)[1].replace("run --release -- ", "")) for l in lines]
                self.assertEqual(got, expected)
                self.assertEqual(self.book.read_bytes(), b"NEWSEED")
                receipt = seeds.read_receipt(self.root)
                self.assertEqual(receipt["profile"], profile)
                self.assertEqual(receipt["bookSha256"], _sha(b"NEWSEED"))
                self.assertTrue(receipt["leftAsBuilt"])
                self.assertFalse(os.path.lexists(str(self.book) + ".lu-standard-backup"))
                self.assertIn("doctor", Path(str(self.log) + ".doctor").read_text())
                Path(str(self.log) + ".doctor").unlink()

    def test_unknown_or_default_profile_is_not_applied(self):
        for profile in ("v9", seeds.DEFAULT, ""):
            with self.assertRaises(LinuxSetupError):
                self.apply(profile)
        self.assertEqual(self.book.read_bytes(), STANDARD)

    def test_refusals_change_nothing(self):
        def check(profile, env=None):
            with self.assertRaises(LinuxSetupError):
                self.apply(profile, env=env)
            self.assertEqual(self.book.read_bytes(), STANDARD)
            self.assertFalse(self.log.exists())
            self.assertFalse(os.path.lexists(self.root / seeds.RECEIPT))
            self.assertFalse(os.path.lexists(str(self.book) + ".lu-standard-backup"))
        check("v1", env={"PATH": str(self.temp / "empty"), "HOME": str(self.temp)})      # no cargo
        shutil.rmtree(self.root / "tools/market-seederv3")
        check("v3")                                                                      # seeder missing
        (self.root / "tools/market-seederv4/config/market-seederv4.local.toml").unlink()
        check("v4")                                                                      # v4 not provided

    def test_wrong_standard_book_or_leftover_companion_is_refused(self):
        with self.assertRaises(LinuxSetupError):
            self.apply("v1", std=_sha(b"other"))
        (Path(str(self.book) + "-wal")).write_bytes(b"x")
        with self.assertRaises(LinuxSetupError):
            self.apply("v1")
        self.assertFalse(self.log.exists())

    def test_failed_seeder_puts_the_standard_market_back(self):
        for var in ("CARGO_EXIT", "DOCTOR_EXIT"):
            with self.subTest(var):
                self.book.write_bytes(STANDARD)
                env = dict(self.env, **{var: "3"})
                def run(command, **kw):
                    import subprocess
                    done = subprocess.run(command, cwd=kw["cwd"], env=env, capture_output=True)
                    if done.returncode:
                        raise RuntimeError("exit %d" % done.returncode)
                with self.assertRaises(LinuxSetupError) as caught:
                    self.apply("v1", env=env, run=run)
                self.assertIn("put back", str(caught.exception))
                self.assertEqual(self.book.read_bytes(), STANDARD)
                self.assertFalse(os.path.lexists(self.root / seeds.RECEIPT))
                self.assertFalse(os.path.lexists(str(self.book) + ".lu-standard-backup"))


class DefaultStaysLuTests(Base):
    def _settle(self, choice, apply=None):
        i = mock.Mock()
        with mock.patch.object(native, "market_binary", return_value=self.marketbin):
            native._settle_market(self.root, i, self.env, choice, self.messages.append, apply=apply)

    def test_default_checks_the_standard_digest_and_never_applies(self):
        never = mock.Mock(side_effect=AssertionError("default must not seed"))
        self._settle(seeds.DEFAULT, apply=never)
        never.assert_not_called()
        self.book.write_bytes(STANDARD + b"x")
        with self.assertRaises(LinuxSetupError) as caught:
            self._settle(seeds.DEFAULT, apply=never)
        self.assertIn("Standard Market has changed", str(caught.exception))
        self.assertFalse(os.path.lexists(self.root / seeds.RECEIPT))

    def test_other_seed_goes_through_apply_with_the_release_digest(self):
        seen = mock.Mock()
        self._settle("v2", apply=seen)
        args, kw = seen.call_args
        self.assertEqual(args[2], "v2")
        self.assertEqual(kw["standard_sha256"], _sha(STANDARD))
        self.assertEqual(kw["market_binary"], self.marketbin)

    def test_prepare_refuses_an_unusable_choice_before_building(self):
        donor = mock.Mock()
        donor.server_environment.return_value = {"PATH": str(self.temp / "empty")}
        with mock.patch.object(native, "validate_binding"):
            for choice in ("v9", "v1"):  # unknown / no cargo
                with self.assertRaises(LinuxSetupError):
                    native._prepare(self.root, donor, self.messages.append, choice)


class GateAcceptsTheChosenSeedTests(unittest.TestCase):
    """The pair gate reads the Market's own manifest; a restart reads the same identity."""

    def _market(self, folder, mode, seeder=None, filter_row=None):
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "market.sqlite"
        db = sqlite3.connect(path)
        db.execute("PRAGMA page_size=4096")
        db.execute("CREATE TABLE manifest(key TEXT PRIMARY KEY, value TEXT)")
        db.execute("CREATE TABLE seed_stock(x)")
        db.execute("CREATE TABLE seed_buy_orders(x)")
        db.executemany("INSERT INTO seed_stock VALUES (?)", [(i,) for i in range(300)])
        rows = [("manifest_json", json.dumps({"schema_version": 1, "selection_mode": mode})),
                ("selection_mode", mode)]
        if seeder:
            rows.append(("seeder", seeder))
        if filter_row:
            rows.append(("npc_overlay_order_filter", filter_row))
        db.executemany("INSERT INTO manifest VALUES (?,?)", rows)
        db.commit()
        db.close()
        return path

    def test_seed_identities(self):
        from src.core import lu_playthrough_gate as gate
        cases = {  # profile: (selection_mode, seeder row, filter row, expected other_seed)
            "v1": ("jita_new_caldari", None, None, True),
            "v2": ("tq_station_seed_liquidity_market_scope_with_npc", None, None, True),
            "v4": ("tq_station_seed_liquidity_iron_man", None, None, True),
            "v3": ("jita_index_seed", "market-seederv3", "npc_only", False),  # same path as LU's own v3 build
        }
        for profile, (mode, seeder, flt, other) in cases.items():
            with self.subTest(profile):
                with tempfile.TemporaryDirectory(prefix="lu-seed-gate-") as temp:
                    path = self._market(Path(temp), mode, seeder, flt)
                    first = gate._seed(path)
                    again = gate._seed(path)  # a restart reads the same identity
                    self.assertEqual(first[0], other)
                    self.assertEqual(first, again)

    def test_a_gate_check_bites_when_the_mode_is_not_recognised(self):
        from src.core import lu_playthrough_gate as gate
        with tempfile.TemporaryDirectory(prefix="lu-seed-gate-") as temp:
            path = self._market(Path(temp), "some_unknown_mode")
            self.assertFalse(gate._seed(path)[0])


try:
    from PyQt6.QtWidgets import QApplication, QWidget
    _QT = True
except ImportError:
    _QT = False


@unittest.skipUnless(_QT, "needs PyQt6")
class SeedPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _page(self, backend):
        from src.widgets.lu_install_wizard import AuthorSetupPage
        class Owner(QWidget):
            def start_author_setup(self):
                pass
        owner = Owner()
        owner.backend = backend
        owner.setup_succeeded = False
        owner.busy = False
        page = AuthorSetupPage(owner)
        self.addCleanup(owner.deleteLater)
        return owner, page

    def test_default_is_lu_and_choice_is_read(self):
        owner, page = self._page("linux_native")
        self.assertEqual(page.market_seed(), seeds.DEFAULT)
        self.assertTrue(page.seed_note.isHidden())
        page.seed_buttons["v1"].setChecked(True)
        self.assertEqual(page.market_seed(), "v1")
        self.assertFalse(page.seed_note.isHidden())
        self.assertIn("not tuned for Living Universe", page.seed_note.text())

    def test_other_backends_always_get_the_default(self):
        for backend in ("docker", "native"):
            owner, page = self._page(backend)
            page.seed_buttons["v3"].setChecked(True)
            self.assertEqual(page.market_seed(), seeds.DEFAULT)

    def test_missing_cargo_disables_the_seeds_not_the_default(self):
        with mock.patch.object(seeds.shutil, "which", return_value=None):
            owner, page = self._page("linux_native")
        self.assertTrue(page.seed_buttons[seeds.DEFAULT].isEnabled())
        for key in seeds.PROFILES:
            self.assertFalse(page.seed_buttons[key].isEnabled())


if __name__ == "__main__":
    unittest.main()
