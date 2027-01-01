"""Run the upstream Living Universe updater against one verified native installation."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from .lu_reviewed_files import ReviewedFiles
from .lu_compatibility import needs_move
from . import lu_numbered_receipt as receipt_check
from .lu_archive_review import Review, verify_interruption, read_interruption
from .host import IS_LINUX, IS_WINDOWS, external_process_environment
from .living_universe import CURRENT_MARKERS, inspect_path
from .lu_installation import (
    GITHUB_SOURCE, RECEIPT_FILE, install_from_package, load_download, read_download_receipt, resolve_linux_parent,
)


STAMP = "config/lu-version.json"
TOOL = "tools/lu-update.js"
RECOVERY_STATE = "_backup/lu-data/.lu-update-state.json"
STATUS_TIMEOUT_SECONDS = 20
# After first boot, LU verifies the actual NPC population against the
# upgrade contract. This can take longer than a routine status query.
POPULATION_STATUS_TIMEOUT_SECONDS = 180
VERSION = re.compile(r"(?:[0-9]{6}\.[0-9]+|[0-9]+\.[0-9]+\.[0-9]+)")

# GitHub release titles use a separate numbering scheme from the LU stamp.
# These aliases are display-only. Never infer compatibility or order from them.
_PUBLIC_NAMES = {"261219.2": "1.0", "261221.2": "1.0.1", "261223.1": "1.0.2", "261229.3": "1.0.3"}


def release_label(build: str) -> str:
    name = _PUBLIC_NAMES.get(build)
    return f"LU {name} · {build}" if name else f"LU {build}"


@dataclass(frozen=True)
class WorldVersion:
    evejs: str
    lu: str | None = None
    bundle: int = 0
    commit: str | None = None
    world_data_level: int = 0
    snapshot_source: str | None = None

    @property
    def lu_label(self) -> str:
        if self.lu:
            return f"{release_label(self.lu)} (bundle {self.bundle})"
        if self.commit:
            source = "GitHub release" if self.snapshot_source == GITHUB_SOURCE else "local archive"
            return f"LU {source} {self.commit[:12]}"
        return "LU without a version stamp"

    @property
    def label(self) -> str:
        return f"{self.lu_label} · Bundled EveJS {self.evejs}"


def require_release_order(current: WorldVersion, candidate: WorldVersion) -> None:
    """Reject an older LU package before invoking any vendor tool or engine."""
    if current.lu and candidate.lu and current.lu.count(".") == candidate.lu.count("."):
        older = tuple(map(int, candidate.lu.split("."))) < tuple(map(int, current.lu.split(".")))
    else:
        older = candidate.bundle < current.bundle
    if older:
        raise ValueError('This LU release is older than the installed version. Choose a newer package.')


@dataclass(frozen=True)
class UpdatePlan:
    release: Path
    current: WorldVersion
    candidate: WorldVersion
    checksum_verified: bool
    report: str
    reviewed: ReviewedFiles | None = None
    receipt_before: receipt_check.Snapshot | None = field(default=None, repr=False)

    def verify_files(self):
        if self.reviewed is None:
            raise ValueError("Choose the archive and review the update again.")
        self.reviewed.verify(self.release)


@dataclass(frozen=True)
class NativeUpdateStatus:
    unfinished: bool
    operation: str | None
    phase: str | None
    message: str
    pending_backup: str | None
    ready: bool
    cleanup_pending: bool
    startup_message: str
    market_state: str | None
    archive_required: bool | None = None

    @property
    def can_confirm(self) -> bool:
        return not self.unfinished and self.pending_backup is not None and self.ready

    @property
    def needs_release_for_recovery(self) -> bool:
        if self.archive_required is not None:
            return self.unfinished and self.archive_required
        return self.unfinished and (
            self.operation is None or (self.operation == "update" and self.phase in ("applying", "dependencies", "migrating", "verifying", "rolling-back"))
        )

    @classmethod
    def parse(cls, output: str) -> NativeUpdateStatus:
        try:
            value = json.loads(output)
        except ValueError as error:
            raise ValueError("The installed LU tool did not return valid status JSON.") from error
        if not isinstance(value, dict) or type(value.get("unfinished")) is not bool:
            raise ValueError("The installed LU tool returned incomplete status.")

        def optional_text(record, key):
            result = record.get(key)
            if result is not None and not isinstance(result, str):
                raise ValueError(f"The installed LU tool returned an invalid {key} value.")
            return result

        unfinished = value["unfinished"]
        if not unfinished and not {"awaitingConfirm", "startup"} <= value.keys():
            raise ValueError("This LU tool does not report first-start verification.")
        backup = optional_text(value, "awaitingConfirm")
        startup = value.get("startup")
        ready = cleanup = False
        startup_message = ""
        if startup is not None:
            if (not isinstance(startup, dict) or not backup or startup.get("backup") != backup
                    or type(startup.get("ready")) is not bool or type(startup.get("cleanupPending", False)) is not bool):
                raise ValueError("The LU startup verdict does not match the pending backup.")
            cleanup = startup.get("cleanupPending", False)
            ready = startup["ready"] and startup.get("phase") == ("confirmed" if cleanup else "runtime_ready")
            startup_message = optional_text(startup, "message") or ""
        elif backup is not None and not unfinished:
            raise ValueError("The installed LU tool did not verify the pending backup's startup status.")
        market = value.get("market")
        return cls(unfinished, optional_text(value, "op"), optional_text(value, "phase"),
                   optional_text(value, "message") or "", backup, ready, cleanup and ready, startup_message,
                   optional_text(market, "state") if isinstance(market, dict) else None)


def _read_json(root, relative):
    path = inspect_path(root, relative)
    with path.open("rb") as stream:
        data = stream.read(65537)
    if len(data) > 65536:
        raise ValueError(f"Unusually large LU metadata file: {relative}.")
    value = json.loads(data.decode("utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {relative}.")
    return value


def read_world_version(root: Path) -> WorldVersion:
    evejs = _read_json(root, "config/version.json").get("evejsVersion")
    if not isinstance(evejs, str) or not evejs.strip() or not evejs.isprintable() or len(evejs) > 80:
        raise ValueError("The installed EveJS version could not be verified.")
    try:
        stamp = _read_json(root, STAMP)
    except FileNotFoundError:
        try:
            receipt = read_download_receipt(root)
        except (OSError, TypeError, ValueError):
            return WorldVersion(evejs)
        return WorldVersion(evejs, commit=receipt.commit, snapshot_source=receipt.source)
    lu = stamp.get("luRelease")
    bundle = stamp.get("bundle")
    commit = stamp.get("commit")
    level = stamp.get("worldDataLevel")
    if (type(stamp.get("format")) is not int or stamp["format"] != 1
            or not isinstance(lu, str) or not VERSION.fullmatch(lu)
            or type(bundle) is not int or bundle < 0 or type(level) is not int or level < 0
            or (commit is not None and (not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit)))
            or stamp.get("evejsVersion") != evejs):
        raise ValueError("The LU version stamp and installed EveJS version could not be verified.")
    return WorldVersion(evejs, lu, bundle, commit, level)


def recovery_pending(root: Path) -> bool:
    try:
        inspect_path(root, RECOVERY_STATE)
    except FileNotFoundError:
        return False
    return True


def validate_numbered_world(root: Path) -> bool:
    """Recognize an upstream numbered install after program files have changed."""
    if recovery_pending(root):
        raise ValueError("An LU update or restore was interrupted. Recover it before starting the server.")
    version = read_world_version(root)
    if version.bundle <= 0:
        return False
    for marker in (*CURRENT_MARKERS, TOOL):
        inspect_path(root, marker)
    return True



class WorldUpdateError(ValueError):
    """The upstream tool reported a refusal or failure."""

    def __init__(self, code, report):
        detail = "The LU tool refused this operation." if code == 2 else "The LU tool reported a failure."
        super().__init__(f"{detail}\n\n{report}" if report else detail)
        self.code = code
        self.report = report


_REVIEW_AGAIN = "The update review changed. Refresh the status and try again."


def _installed_tool(root):
    # The staged executable is already covered by ReviewedFiles. Detect a
    # replacement of the *installed* updater as well, even at the same version.
    from .lu_archive_review import _identity, _read
    import hashlib
    folder = _identity(root)
    try:
        entry = inspect_path(root, TOOL)
    except FileNotFoundError:
        entry = None
    if entry is not None:
        raw, file_id = _read(entry, 4 * 1024 * 1024)
        entry = (file_id, hashlib.sha256(raw).digest())
    try:
        directory = inspect_path(root, "tools/lu-update", directory=True)
    except FileNotFoundError:
        directory = None
    modules = ReviewedFiles.capture(directory) if directory is not None else None
    return folder, entry, modules


def _plan_option(release, report):
    # A release that advertises plan binding must give us one unambiguous
    # digest. Never retry a rejected --expect-plan command without the guard.
    from .lu_archive_review import _read
    announced = False
    for name in (TOOL, "tools/lu-update/updateCli.js", "tools/lu-update/update.js"):
        try:
            path = inspect_path(release, name)
        except FileNotFoundError:
            if name == TOOL:
                raise
            continue
        data, _ = _read(path, 4 * 1024 * 1024)
        if b"--expect-plan" in data or b"expectPlan" in data:
            announced = True
    lines = [line.strip() for line in report.splitlines() if line.strip().lower().startswith("plan hash")]
    if not announced and not lines and "--expect-plan" not in report:
        # Legacy updater. Its archive, staged files, installation and review
        # identity are still rechecked before it runs.
        return ()
    match = re.fullmatch(r"Plan hash ([a-f0-9]{64}) \(--expect-plan [^\r\n]*\)\.", lines[0]) if len(lines) == 1 else None
    if not announced or not match:
        raise ValueError(_REVIEW_AGAIN)
    return "--expect-plan", match[1]


class NativeMoveRequired(ValueError):
    def __init__(self, candidate):
        self.candidate = candidate
        super().__init__(
            "This release needs a new Native folder. Stop Game and Market and keep a copy of the old "
            "server folder. Choose Start fresh for Living Universe and install the new package into "
            "a different folder. After Native setup, choose Bring over a world before starting Game."
        )


def _require_in_place(current, candidate):
    if needs_move(current, candidate):
        raise NativeMoveRequired(candidate)


class LUWorldUpdater:
    def __init__(self, root: Path, backend: str):
        if backend != "native":
            raise ValueError("This update flow requires a Native LU installation.")
        if not root.is_absolute():
            raise ValueError("Choose a registered Living Universe installation.")
        self.root = resolve_linux_parent(root)
        self._reviewed_release = None
        self._archive_hash = None
        if (self.root / "compose.lu-public.json").exists():
            raise ValueError("This installation uses Docker. Its world and market live in Docker volumes.")
        if not recovery_pending(self.root):
            for marker in CURRENT_MARKERS:
                inspect_path(self.root, marker)

    def _node(self):
        if not IS_LINUX:
            return "node"
        from .linux_installation import read_setup_config

        # Updating EveJS can make the Linux runtime receipt stale. The pinned Node
        # still needs to work for recovery and undo while the runtime is offline.
        values = read_setup_config(inspect_path(self.root, ".evejs-linux.conf"))
        declared = Path(values.get("EVEJS_REPO", ""))
        node = Path(values.get("NODE_BIN", ""))
        if not declared.is_absolute() or declared.resolve() != self.root.resolve() or not node.is_absolute():
            raise ValueError("This installation needs a saved Node.js path.")
        return str(node.resolve(strict=True))

    def _check_update_receipt(self):
        try:
            data = _read_json(self.root, RECEIPT_FILE)
        except FileNotFoundError:
            return  # The upstream tool identifies other kinds of installation.
        if not {"source", "package_name", "package_sha256_verified"} <= data.keys():
            raise ValueError("The installed LU receipt is incomplete. Keep the installation and its backup.")
        try:
            load_download(self.root)
        except (OSError, TypeError, ValueError) as error:
            raise ValueError("The installed LU files do not match the setup receipt. Review the installation.") from error

    def recovery_review(self):
        return read_interruption(self.root)

    def _run(self, tool_root: Path, command: str, *options: str) -> str:
        script = inspect_path(tool_root, TOOL)
        env = external_process_environment()
        env.pop("NODE_OPTIONS", None)
        env.pop("NODE_PATH", None)
        node = self._node()
        if Path(node).is_absolute():
            env["PATH"] = str(Path(node).parent) + os.pathsep + env.get("PATH", "")
        node = shutil.which(node, path=env.get("PATH", ""))
        if node is None:
            raise ValueError("Install the Node.js version required by this LU release or use the runtime saved for this world.")
        args = [command, *options]
        if command != "move-world":  # move-world only accepts the current folder as destination
            args.extend(["--install", str(self.root)])
        entry = [str(script)]
        if command == "update":
            self._check_update_receipt()
        if IS_WINDOWS:
            helper = Path(__file__).with_name("helpers") / "lu-sqlite-long-paths.js"
            if not helper.is_file():
                raise FileNotFoundError("The launcher's Windows LU backup helper is missing.")
            entry = ["--require", str(helper), *entry]
        status_command = command == "status"
        status_timeout = STATUS_TIMEOUT_SECONDS
        if status_command and (self.root / "_local/lu-update/world-upgrade-ready.json").is_file():
            status_timeout = POPULATION_STATUS_TIMEOUT_SECONDS
        result = subprocess.run(
            [node, *entry, *args],
            cwd=self.root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE if status_command or command == "move-world" else subprocess.STDOUT,
            encoding="utf-8", errors="replace", check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            **({"timeout": status_timeout} if status_command else {}),
        )
        report = result.stdout.strip()
        if result.returncode:
            raise WorldUpdateError(result.returncode, (report or result.stderr or "")[-120000:])
        # A successful move includes the full backup manifest. Truncating it
        # breaks JSON decoding after the world is already in place.
        return report if status_command or command == "move-world" else report[-120000:]

    def stage(self, archive: Path, release: Path, *, progress, offer=None, trusted_digest=None, cancel=None):
        self._approved_plan = None
        self._reviewed_release = None
        self._archive_hash = None
        staged = install_from_package(release, archive, progress=progress, cancel=cancel,
                                      trusted_digest=trusted_digest, offer=offer,
                                      on_created=getattr(self, "review_created", None))
        # This is a source for the upstream updater, not an installation.
        (release / RECEIPT_FILE).unlink()
        candidate = read_world_version(release)
        if candidate.bundle <= 0 or candidate.commit != staged.commit:
            raise ValueError("Choose a numbered LU update archive whose version stamp matches its Git commit.")
        if offer is not None:
            offer.check_contents(candidate, staged)
        inspect_path(release, TOOL)
        progress("Verifying the extracted Living Universe files…")
        self._reviewed_release = ReviewedFiles.capture(release)
        self._archive_hash = staged.archive_sha256
        return candidate, staged.package_sha256_verified

    def preview(self, archive: Path, release: Path, *, progress=lambda _message: None, offer=None, trusted_digest=None,
                cancel=None):
        self._approved_plan = None
        if recovery_pending(self.root):
            raise ValueError("Recover the interrupted LU operation before updating again.")
        current = read_world_version(self.root)
        candidate, verified = self.stage(archive, release, progress=progress, offer=offer,
                                         trusted_digest=trusted_digest, cancel=cancel)
        require_release_order(current, candidate)
        _require_in_place(current, candidate)
        progress("Checking the installed LU files…")
        before = receipt_check.snapshot(self.root)
        installed = _installed_tool(self.root)
        progress("Previewing changes with the LU tool. This can take several minutes. No update is being applied.")
        report = self._run(release, "update", "--dry-run")
        progress("Verifying the update plan and rechecking the package…")
        option = _plan_option(release, report)
        if _installed_tool(self.root) != installed:
            raise ValueError(_REVIEW_AGAIN)
        if receipt_check.snapshot(self.root) != before:
            raise ValueError("The LU setup receipt changed during preview. Review the update again.")
        self._reviewed_release.verify(release)
        plan = UpdatePlan(release, current, candidate, verified, report, self._reviewed_release, before)
        self._approved_plan = (plan, installed, option)
        return plan

    def apply(self, plan: UpdatePlan, *, progress=lambda _message: None):
        approval = getattr(self, "_approved_plan", None)
        self._approved_plan = None
        if not approval or approval[0] is not plan:
            raise ValueError(_REVIEW_AGAIN)
        _, installed, option = approval
        if read_world_version(self.root) != plan.current or read_world_version(plan.release) != plan.candidate:
            raise ValueError("The installed or staged LU version changed. Review the update again.")
        require_release_order(plan.current, plan.candidate)
        _require_in_place(plan.current, plan.candidate)
        progress("Rechecking the approved package before backup…")
        plan.verify_files()
        if recovery_pending(self.root):
            raise ValueError("Recover the interrupted LU operation before updating again.")
        if plan.reviewed != self._reviewed_release or self._archive_hash is None:
            raise ValueError("Choose the original archive and review the update again.")
        previous = plan.receipt_before
        handoff = receipt_check.before_apply(self.root, plan.release, previous)
        claim = Review.save(self.root, plan.release, self._archive_hash, plan.reviewed)
        try:
            if recovery_pending(self.root) or not claim.unchanged():
                raise ValueError("The update review changed. Refresh the status and try again.")
            if _installed_tool(self.root) != installed:
                raise ValueError(_REVIEW_AGAIN)
            progress("LU is backing up, applying and checking the update. This can take several minutes. Keep the launcher open.")
            report = self._run(plan.release, "update", "--yes", *option)
        finally:
            if not recovery_pending(self.root):
                claim.retire()
        progress("Verifying the installed version and setup record…")
        if recovery_pending(self.root) or read_world_version(self.root) != plan.candidate:
            raise ValueError("The updater finished, but the installed version could not be verified. Check the LU update log.")
        receipt_check.after_apply(self.root, plan, previous, handoff)
        return report

    def rollback_review(self):
        from .lu_rollback_target import native
        return native(self.root)

    def rollback(self, *, expected=None):
        from .lu_rollback_target import CHANGED, restored
        if recovery_pending(self.root):
            raise ValueError("Recover the interrupted LU operation before rolling back.")
        target = self.rollback_review()
        if expected is not None and target != expected:
            raise ValueError(CHANGED)
        report = self._run(self.root, "undo-update", "--backup", target.name, "--yes")
        if recovery_pending(self.root):
            raise ValueError("Rollback still needs recovery before the server can start.")
        restored(self.root, target)
        return report

    def recover(self, release=None, *, expected=None):
        if not recovery_pending(self.root):
            raise ValueError("This world has no interrupted LU update or restore.")
        if release is not None:
            if self._reviewed_release is None:
                raise ValueError("Choose the original archive and review it again before recovery.")
            self._reviewed_release.verify(release)
        claim = verify_interruption(self.root, release, self._archive_hash, self._reviewed_release,
                                    read_world_version(release) if release is not None else None, expected)
        report = self._run(release or self.root, "recover")
        if recovery_pending(self.root):
            raise ValueError("Recovery is still pending. Check the LU update log before starting the server.")
        if claim is not None:
            claim.retire()
        return report

    def moved_world_ready(self) -> bool:
        """A world move can have a witness even when no in-place backup awaits confirmation."""
        folder = "_local/lu-update/"
        try:
            inspect_path(self.root, folder + "world-upgrade-pending.json")
        except FileNotFoundError:
            return True
        try:
            inspect_path(self.root, folder + "world-upgrade-ready.json")
        except FileNotFoundError:
            return False
        # Bind to this installation's database, never to a path supplied by a
        # copied receipt. Let LU validate the population in one SQLite snapshot.
        module = inspect_path(self.root, "tools/lu-update/worldReadiness.js")
        game = inspect_path(self.root, "_local/gameStore/gamestore.sqlite")
        env = external_process_environment()
        env.pop("NODE_PATH", None)
        env.pop("NODE_OPTIONS", None)
        node = shutil.which(self._node(), path=env.get("PATH", ""))
        if not node:
            raise ValueError("The installed Node.js runtime could not be found.")
        script = """
          const result = require(process.argv[1]).checkReady(process.cwd(), {
            snapshot: true, worldPath: process.argv[2]
          });
          if (result.ok !== true || result.ready !== true) process.exitCode = 1;
        """
        try:
            result = subprocess.run(
                [node, "-e", script, str(module), str(game)], cwd=self.root, env=env,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=POPULATION_STATUS_TIMEOUT_SECONDS,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired as error:
            raise ValueError("LU timed out checking the migrated NPC population.") from error
        if result.returncode:
            raise ValueError("LU could not verify the migrated NPC population for this Game database.")
        return True

    def status(self) -> NativeUpdateStatus:
        unfinished = False
        try:
            output = self._run(self.root, "status", "--json")
        except subprocess.TimeoutExpired as error:
            raise ValueError("The installed LU tool timed out while reading update status.") from error
        except WorldUpdateError as error:
            if error.code != 1:
                raise
            try:
                status = NativeUpdateStatus.parse(error.report)
            except ValueError:
                raise error from None
            unfinished = True
        else:
            status = NativeUpdateStatus.parse(output)
        if status.unfinished != unfinished:
            raise ValueError("The LU status and exit code disagree about unfinished work.")
        if status.unfinished and status.operation == "update" and status.phase == "migrating":
            ticket = self.recovery_review()
            if ticket.phase != status.phase or ticket.operation != status.operation:
                raise ValueError("The pending operation changed. Check its status and choose Recover again.")
            status = replace(status, archive_required=ticket.needs_archive)
        return status

    def confirm(self, expected_backup=None, *, after_trial=False):
        if expected_backup is not None or after_trial:
            status = self.status()
            if after_trial:
                # The verification boot may already have confirmed the move.
                # Check once, here, immediately before the vendor's locked
                # confirmation. Reading status re-audits the whole NPC roster.
                if status.unfinished or status.pending_backup not in (None, expected_backup):
                    raise ValueError("The update changed during verification. Check recovery before continuing.")
                if status.pending_backup is None:
                    return None
                if not status.can_confirm:
                    raise ValueError(status.startup_message or "The first start has not been verified. Backup kept.")
            elif not status.can_confirm or status.pending_backup != expected_backup:
                raise ValueError("The LU first-start verdict changed. Review the current status before confirming.")
        # The installed tool owns the run lock and verifies the durable startup
        # evidence again before it releases the pre-update backup.
        return self._run(self.root, "confirm-update")
