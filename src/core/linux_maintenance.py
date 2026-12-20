"""Launcher-native Linux setup, backup and maintenance. No external setup wizard."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
import os
import sys

from .linux_installation import LinuxInstallation, LinuxSetupError, read_json, read_setup_config


class LinuxMaintenanceAction(str, Enum):
    PREVIEW_UPDATE = 'preview_update'
    UPDATE = 'update'
    LIST_BACKUPS = 'list_backups'
    RESTORE = 'restore'
    RESTORE_PROGRAM = 'restore_program'
    RESTORE_DATA = 'restore_data'
    PRUNE_BACKUPS = 'prune_backups'
    RESEED_MARKET = 'reseed_market'
    PREPARE_CDN_8443 = 'prepare_cdn_8443'
    RECOVER_CDN = 'recover_cdn'
    BUILD_MARKET = 'build_market'


@dataclass(frozen=True)
class LinuxMaintenanceRequest:
    action: LinuxMaintenanceAction
    root: Path
    release_zip: Path | None = None
    backup: str = ''
    keep: int = 3
    market_profile: str = 'v1'
    expected_release: str = ''
    expected_installed: str = ''

    @property
    def mutates(self):
        return self.action not in (LinuxMaintenanceAction.PREVIEW_UPDATE, LinuxMaintenanceAction.LIST_BACKUPS)


def _selected_root(request: LinuxMaintenanceRequest) -> Path:
    if not isinstance(request, LinuxMaintenanceRequest) or not isinstance(request.action, LinuxMaintenanceAction):
        raise LinuxSetupError('Choose a supported Linux maintenance action.')
    root = request.root.expanduser().resolve(strict=True)
    if not root.is_dir():
        raise LinuxSetupError('Select an existing EveJS installation.')
    values = read_setup_config(root / '.evejs-linux.conf')
    recorded = Path(values.get('EVEJS_REPO', ''))
    if not recorded.is_absolute() or recorded.resolve() != root:
        raise LinuxSetupError('These Linux settings belong to a different installation.')
    if not request.root.is_absolute() or request.root != root or (root / '.evejs-linux.conf').is_symlink():
        raise LinuxSetupError("Select the original server directory.")
    return root


def assert_maintenance_stopped(request: LinuxMaintenanceRequest):
    if not request.mutates:
        return
    from .overview_patch import is_eve_client_running
    from .server_launcher import is_server_running
    ports = {26000, 40110, 40111, 5222, 26002, 26003, 26400}
    try:
        data = read_json(request.root / 'config/server.json')
        port = data.get('network', {}).get('serverPort', 26000)
        if type(port) is int and 1 <= port <= 65535:
            ports.add(port)
    except (ValueError, OSError, AttributeError):
        pass  # The caller also checks the configured service ports and ownership.
    if is_eve_client_running() or any(is_server_running(port=p) for p in sorted(ports)):
        raise LinuxSetupError('Stop Game, Market and EVE clients before changing this installation. No processes were stopped automatically.')


def run_maintenance(request: LinuxMaintenanceRequest) -> str:
    from contextlib import ExitStack
    from .linux_client import client_launch_lock
    from .mod_lifecycle_lock import acquire_mod_lifecycle_lease
    if not isinstance(request, LinuxMaintenanceRequest) or not isinstance(request.action, LinuxMaintenanceAction):
        raise LinuxSetupError('Choose a supported Linux maintenance action.')
    _selected_root(request)
    if request.action is LinuxMaintenanceAction.RESEED_MARKET:
        from .linux_classic_update import reseed
        with client_launch_lock(timeout_seconds=1):
            _selected_root(request)
            assert_maintenance_stopped(request)
            return reseed(request)
    with ExitStack() as locks:
        if request.mutates:
            locks.enter_context(acquire_mod_lifecycle_lease(request.root))
            locks.enter_context(client_launch_lock(timeout_seconds=1))
        # Revalidate after acquiring both locks, including the final live check.
        from .lu_linux_native import has_binding, build_lu_market
        if has_binding(request.root):
            if request.action is not LinuxMaintenanceAction.BUILD_MARKET:
                raise LinuxSetupError("Use Living Universe maintenance for this installation.")
            assert_maintenance_stopped(request)
            from .lu_installation import setup_environment
            installation = LinuxInstallation.load(request.root)
            build_lu_market(installation, setup_environment(installation.root, installation.server_environment()))
            return "Living Universe Market rebuilt and verified."
        root = _selected_root(request)
        assert_maintenance_stopped(request)
        if request.action is LinuxMaintenanceAction.BUILD_MARKET:
            from .linux_market import build_market
            return build_market(LinuxInstallation.load(root))
        if request.action in (LinuxMaintenanceAction.PREPARE_CDN_8443, LinuxMaintenanceAction.RECOVER_CDN):
            values = read_setup_config(root / '.evejs-linux.conf')
            client = Path(values.get('TQ_PATH', ''))
            if not client.is_absolute() or not client.is_dir():
                raise LinuxSetupError('The copied client path is unavailable.')
            locks.enter_context(acquire_mod_lifecycle_lease(client))
            from .linux_cdn import prepare_unprivileged_cdn, recover_cdn_profile
            return (prepare_unprivileged_cdn(root) if request.action is LinuxMaintenanceAction.PREPARE_CDN_8443
                    else recover_cdn_profile(root))
        from .linux_classic_update import maintain
        return maintain(request)


class LinuxSetupMode(str, Enum):
    INSTALL = 'install'
    PREPARE = 'compat'
    PREFIX = 'prefix'


@dataclass(frozen=True)
class LinuxSetupRequest:
    mode: LinuxSetupMode = LinuxSetupMode.INSTALL
    root: Path | None = None
    release: Path | None = None
    source_client: Path | None = None
    extracted: object = None
    client_root: Path | None = None
    docker: bool = False
    project: str = ""
    skip_market: bool = False
    version: str = "261130.2"


def run_installer(request: LinuxSetupRequest, progress=lambda message: None) -> str:
    if not isinstance(request, LinuxSetupRequest) or not isinstance(request.mode, LinuxSetupMode):
        raise LinuxSetupError('Choose a supported Linux setup operation.')
    if sys.platform != "linux" or os.geteuid() == 0:
        raise LinuxSetupError('Run the launcher as your normal Linux desktop user.')
    from .linux_classic_setup import install
    return install(request, progress)
