"""Automated Native LU upgrade for a stopped, registered public playthrough.

The caller owns profile selection and persistence. A migration publishes no
profile and starts no services. Until this function returns successfully the
launcher can keep using the old folder and its prepared client.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
import shutil
import subprocess
from threading import Event
from typing import Callable
import uuid

from . import lu_installation as install, lu_upgrade_mods as mods
from .discovery import resolve_client_tq_path
from .edition_clients import Choice
from .host import IS_LINUX, IS_WINDOWS
from .living_universe import inspect_path
from .lu_archive_review import _identity
from .lu_compatibility import needs_move, supported
from .lu_inputs import InstallationInputs, prepare_development, require_separate_client, verify_prepared_install
from .lu_native_snapshot import backup, check_space
from .lu_playthrough_gate import check_native
from .lu_release_archive import LUReleaseAsset
from .lu_review_workspace import ReviewWorkspace
from .lu_setup_pair import BUILD
from .lu_upgrade_sandbox import FreshOptions, options
from .lu_world_move import NativeWorldMove
from .lu_world_update import (
    LUWorldUpdater, NativeMoveRequired, read_world_version, recovery_pending, require_release_order,
)
from .public_context import check_location
from .public_install import KNOWN_ARCHIVES


def _offline():
    if install.setup_busy_ports():
        raise ValueError("Stop Game and Market before updating this playthrough.")


def _inputs(root, settings):
    client = resolve_client_tq_path(settings.get("client_path", ""), root)
    if not client or not client.is_absolute():
        raise ValueError("Select this playthrough’s prepared EVE client before updating.")
    if IS_LINUX:
        from .linux_installation import LinuxInstallation
        if not install.same_directory(client, LinuxInstallation.load(root).client):
            raise ValueError("The saved Linux client differs from this playthrough's Proton setup.")
    choice = Choice("Living Universe", str(root), str(client), str(root), BUILD)
    inputs = InstallationInputs(client_path=choice.selection, reuse=choice,
                                living_universe_clients=((choice.name, choice.tq, choice.setup),))
    require_separate_client(client, inputs)
    return inputs


def _build_windows_market(target, node, setup_env, stream, cancel):
    # PowerShell needs explicit roots for database generation. LU maintenance
    # derives those paths from its own installation and rejects even a matching
    # EVEJS_DATA_ROOT. Keep the sanitized toolchain, never the setup bindings.
    env = {k: v for k, v in setup_env.items() if not k.upper().startswith("EVEJS_")}
    install._cancelled(cancel)
    _offline()
    result = subprocess.run(
        [node, str(inspect_path(target, "tools/lu-update.js")), "build-market", "--json"],
        cwd=target, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=stream,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    stream.write(result.stdout)
    try:
        report = json.loads(result.stdout)
    except (ValueError, RecursionError):
        report = None
    if not isinstance(report, dict):
        report = {}
    refusals = report.get("refusals", [])
    if result.returncode == 0 and report.get("ok") is True and refusals == []:
        return
    # Keep compiler output and local paths in the log. Surface only a short
    # diagnostic identifier from the upstream tool in the update dialog.
    issue = refusals[0] if isinstance(refusals, list) and refusals else None
    code = issue.get("code") if isinstance(issue, dict) else None
    if not isinstance(code, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", code):
        code = f"exit {result.returncode}" if result.returncode else "invalid build report"
    raise ValueError(f"Market preparation failed ({code}). Your save has not been moved. Check {stream.name}")


def _windows_setup(target, inputs, progress, cancel):
    """Run only the official server steps. No client, trust or firewall prompts here."""
    prepare_development(target, inputs, progress=progress, cancel=cancel)
    script = inspect_path(target, install.SETUP_SCRIPT)
    ps = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = install.windows_setup_environment(target, ps)
    env["EVEJS_DATABASE_CLIENT_ROOT"] = inputs.client_path
    node = shutil.which("node", path=env.get("PATH", ""))
    if not ps.is_file() or not node:
        raise ValueError("Install Windows PowerShell and the required Node.js version before updating.")
    log = target / "_local/lu-launcher-setup/latest.log"
    install._check_plain(log.parent.parent)
    log.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _identity(log.parent)
    with log.open("xb", buffering=0) as stream:
        progress("Preparing the new LU server and rebuilding the game data…")
        install._cancelled(cancel)
        _offline()
        code = subprocess.run(
            [str(ps), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script),
             "-Mode", "native", "-SkipClient", "-SkipMarket", "-Skip", "firewall", "-NonInteractive"],
            cwd=target, env=env, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).returncode
        install.record_setup_exit(target, code)
        if code:
            raise ValueError(f"Native server preparation failed. Check {log}")
        verify_prepared_install(target, inputs)
        progress("Building the Market for this LU release…")
        _build_windows_market(target, node, env, stream, cancel)


def _prepare(target, inputs, progress, cancel):
    install.load_download(target)
    install._cancelled(cancel)
    _offline()
    if IS_LINUX:
        from .lu_linux_native import setup
        setup(target, inputs, progress)
    elif IS_WINDOWS:
        _windows_setup(target, inputs, progress, cancel)
    else:
        raise ValueError("Living Universe requires Windows or Linux.")


def _migrate(root, settings, archive, offer, current, expected, progress, cancel):
    if offer.version != "261229.3" or KNOWN_ARCHIVES.get(offer.name) != offer.digest[7:]:
        raise ValueError("The automatic world transfer needs the reviewed LU 1.0.3 package.")
    inputs = _inputs(root, settings)
    progress("Checking free space for the new installation and your saved game…")
    check_space(root, cancel)
    target = root.with_name(f"{root.name}-LU-{offer.version}-{uuid.uuid4().hex[:8]}")
    check_location(target)
    progress("Preparing a separate LU installation. Your existing world stays in its original folder.")
    sandbox = FreshOptions("linux_native" if IS_LINUX else "native", options(root))
    staged = install.install_from_package(target, archive, offer=offer, progress=progress, cancel=cancel,
                                          sandbox=sandbox)
    identity = _identity(target)
    try:
        candidate = read_world_version(target)
        offer.check_contents(candidate, staged)
        require_release_order(current, candidate)
        if (not needs_move(current, candidate) or candidate.bundle <= 0 or candidate.commit != staged.commit):
            raise ValueError("The new release does not match the reviewed world transfer.")
        _prepare(target, inputs, progress, cancel)
        install._cancelled(cancel)
        _offline()
        if (read_world_version(root) != current or _identity(target) != identity
                or options(root) != sandbox.changes):
            raise ValueError("The installation changed during preparation. Check both playthrough folders.")
        with backup(root, target, progress, cancel) as snapshot:
            progress("Checking the copied world and Market with the LU migration tool…")
            mover = NativeWorldMove(target)
            plan = mover.preview(snapshot)
            install._cancelled(cancel)
            _offline()
            progress("Transferring your saved game, Market and settings to the new release…")
            mover.apply(plan)
        progress("Verifying the migrated Game and Market and restoring local mods…")
        check_native(target, cancelled=cancel.is_set)
        mods.carry(root, target, expected, docker=False)
        install._cancelled(cancel)
        changes = dict(evejs_root=str(target), lu_source_mode="downloaded", client_path=inputs.reuse.tq)
        if IS_LINUX:
            from .linux_installation import imported_settings
            endpoints = imported_settings(target)
            changes.update(game_port=endpoints["game_port"], proxy_url=endpoints["proxy_url"],
                           linux_setup_root=str(target))
        else:
            # Adds the new CA to the existing bundles and checks *both* worlds.
            # The original TQ never goes through the vendor's certificate installer.
            from .lu_reuse import enroll
            enroll(target, inputs, progress)
        if (_identity(target) != identity or read_world_version(target) != candidate or
                read_world_version(root) != current or recovery_pending(target) or recovery_pending(root)
                or options(root) != sandbox.changes or options(target) != sandbox.changes):
            raise ValueError("The installation changed during transfer. Keep both playthrough folders.")
        return changes
    except Exception as error:
        progress(f"The original playthrough was kept. The new installation is at {target}")
        error.add_note(f"Native LU transfer destination: {target}")
        raise


def upgrade(root: Path, settings: dict, archive: Path, offer: LUReleaseAsset,
            progress: Callable[[str], None], cancel: Event) -> dict:
    """Return only the profile changes for a successfully verified generation."""
    install._cancelled(cancel)
    offer.check_offer()
    updater = LUWorldUpdater(Path(root), "native")
    root = updater.root
    _identity(root)
    check_location(root)
    if (settings.get("installation_kind") != "living_universe" or settings.get("runtime_backend") != "native"
            or not install.same_directory(settings.get("evejs_root", ""), root) or recovery_pending(root)):
        raise ValueError("Choose a stopped Native Living Universe playthrough with no pending recovery.")
    current = read_world_version(root)
    if not supported(current.evejs, current.world_data_level):
        raise ValueError("This playthrough does not have a supported Living Universe release stamp.")
    if current.lu == offer.version and current.commit == offer.commit:
        return {}
    updater._check_update_receipt()
    _offline()
    progress("Checking installed mods and their settings…")
    expected = mods.review(root, docker=False)
    install._cancelled(cancel)
    if current.world_data_level == 1 and offer.version == "261229.3":
        return _migrate(root, settings, archive, offer, current, expected, progress, cancel)

    workspace = ReviewWorkspace()
    updater.review_created = workspace.created
    try:
        try:
            plan = updater.preview(archive, workspace.release, offer=offer, progress=progress, cancel=cancel)
        except NativeMoveRequired:
            raise ValueError("This release requires a world transfer the launcher cannot verify yet.") from None
        if (not supported(plan.candidate.evejs, plan.candidate.world_data_level)
                or plan.current != current or plan.candidate.world_data_level != current.world_data_level
                or mods.review(root, docker=False) != expected):
            raise ValueError("The selected release, world or mods changed. Check for updates again.")
        install._cancelled(cancel)
        _offline()
        updater.apply(plan, progress=progress)
        if mods.review(root, docker=False) != expected:
            raise ValueError("The update changed local mods. Keep the pre-update backup and review the Mods page.")
        return {}
    finally:
        if not recovery_pending(root):
            try:
                workspace.remove()
            except (OSError, ValueError):
                progress(f"The review folder changed and was kept at {workspace.path}")
