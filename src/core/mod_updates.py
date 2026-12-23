"""Downloaded package replacement with retained originals and explicit recovery.

The existing lifecycle providers own runtime install/cleanup. This module owns
only package folders; it never guesses at or overwrites external client files.
"""
from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass, replace
import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
import time
import uuid

from .local_mod_packages import LocalModPackages, _fingerprint, _ordinary
from .mod_api_manifest import read_api_manifest, _relative_path, _safe_path
from . import managed_market_update as market
from .mod_lifecycle_lock import acquire_mod_lifecycle_lock
from .mod_activation_state import (ActivationPhase, read_mod_activation_state,
                                   rebind_pending_activation)
from .mod_runtime_state import mod_contract_sha256, mod_state_key
from .mod_manifest import ActivationKind, scan_mods, set_mod_active_locked
from .mod_operations import change_mod_state, cleanup_gate
from .managed_mod_update import PROTOCOL, PROTOCOL_V2, ManagedHostUpdate, host_helper as uses_host_helper, matches_entry, verify_helper_inputs, approved_tree_fingerprint, sha256_hex, package_fingerprint
from .mod_relationships import plan_mod_order
from .mod_settings_schema import parse_settings_schema
from .mod_evejs_compatibility import installed_evejs_version, supports_evejs
from .mod_update_source import ModRelease, ModUpdateError, Version, download_release
from .mod_enabled_updates import PHASES as ENABLED_PHASES, install_enabled_release, recover_enabled_release, _rename_package
from .mod_api_manifest import ENABLED_UPDATE_PROTOCOL

UPDATE_ROOT = Path('_local/launcher-mod-updates')
LOCAL_ZIP_SCHEMA = 'local-zip-v1'
_DOCKER_PACKAGE_UPDATE_SCHEMA = 3
_DOCKER_HOST_HELPER_SCHEMA = 5


def _directory_identity(path):
    if path is None:
        raise ModUpdateError('Select the original physical EVE client for this mod update.')
    root = path.resolve(strict=True)
    info = root.stat()
    if not root.is_dir() or not info.st_ino:
        raise ModUpdateError('The physical EVE client directory cannot be identified.')
    identity = f'{os.path.normcase(str(root))}\0{info.st_dev}\0{info.st_ino}'
    return hashlib.sha256(os.fsencode(identity)).hexdigest()


@dataclass(frozen=True)
class HostUpdateReview:
    offer: ModRelease
    enabled: bool
    target: str
    installation: str
    client_path: str
    client: str
    docker: str
    before: dict | None = None


def review_host_update(mod, offer, operation):
    if operation.backend != 'docker' or operation.docker_control_policy != 'managed':
        raise ModUpdateError('Choose a local managed Docker installation for this host operation.')
    mod = operation.current(mod)
    if not supports_docker_package_update(mod.api_descriptor, offer):
        raise ModUpdateError('A reviewed managed Docker host update is required.')
    contract = offer.managed_market if market.eligible(mod.api_descriptor) else offer.managed_host
    if not contract or package_fingerprint(mod.path, LocalModPackages(operation.evejs_root)) != contract.original:
        raise ModUpdateError('The installed package differs from the author-reviewed original.')
    if not offer.managed_market and contract.protocol == PROTOCOL_V2:
        verify_helper_inputs(mod.api_descriptor, contract)
    client = _directory_identity(operation.client_root)
    identity = _offline_docker_update_identity(operation, host_update=True)
    before = None
    if offer.managed_market:
        before = market.capture(mod, operation, offer)
        _require_docker_update_identity(operation, identity, host_update=True)
    return HostUpdateReview(offer, mod.active, str(mod.path.resolve(strict=True)),
                            _directory_identity(operation.evejs_root), str(operation.client_root.resolve(strict=True)),
                            client, identity, before)


def _guard_physical_client(guard, operation, expected):
    def checked():
        guard()
        if _directory_identity(operation.client_root) != expected:
            raise ModUpdateError('Return to the original physical EVE client to continue this Docker update.')
    return checked


def _update_lease(root):
    # Keep one transaction owner while the ordinary helper acquires and
    # releases its installation and physical-client leases at each phase.
    folder = _safe_path(root, _relative_path('_local/managed-host-update-lock', 'Update lock'), 'Update lock')
    folder.mkdir(parents=True, exist_ok=True)
    return acquire_mod_lifecycle_lock(folder, timeout_sec=0)


def _verify_host_package_locked(mod, packages, operation, expected, enabled):
    # The caller holds the installation lease. The verify helper may inspect
    # companion ownership under the selected physical client, as during install.
    from .mod_api_runtime import run_mod_helper_locked
    if (not mod.api_descriptor or not uses_host_helper(mod.api_descriptor)
            or package_fingerprint(mod.path, packages) != expected):
        raise ModUpdateError('The Docker helper package changed during the update.')
    if not enabled:
        return
    context = operation.capture(mod)
    lease = nullcontext() if context.client_root == packages.root else acquire_mod_lifecycle_lock(context.client_root)
    with lease:
        operation.before_host_helper(mod)
        result = run_mod_helper_locked(mod.api_descriptor, 'verify', context, backend='docker').require_ready()
        if (result.contributions or result.environment or result.arguments or result.restart_required
                or result.client_preparation is not None
                or (result.receipt is not None and result.receipt.state != 'active')):
            raise ModUpdateError('The Docker verification provider requested changes.')
        if operation.current(mod) != mod or package_fingerprint(mod.path, packages) != expected:
            raise ModUpdateError('The Docker helper package changed during verification.')


def supports_docker_package_update(descriptor, release=None):
    """Only supported loader and reviewed helper contracts are eligible."""
    if getattr(release, 'managed_market', None) is not None:
        return market.supports(descriptor, release)
    contract = getattr(release, 'managed_host', None)
    if contract is not None:
        if not (isinstance(contract, ManagedHostUpdate)
                and contract.protocol in (PROTOCOL, PROTOCOL_V2)
                and uses_host_helper(descriptor)
                and contract.mod_id == release.mod_id == descriptor.id
                and contract.version == release.version
                and release.digest == 'sha256:' + contract.archive):
            return False
    return (
        descriptor is not None
        and descriptor.kind == 'loader'
        and descriptor.activation_strategy == ActivationKind.LOADER_RENAME.value
        and 'docker' in descriptor.supported_backends
        and descriptor.docker is None
        and (descriptor.launcher_api is None or (release is not None and release.metadata_verified
            and release.source == descriptor.updates and matches_entry(descriptor, release.managed_host) and release.managed_host.from_version == descriptor.version))
    )


def _offline_docker_update_identity(operation, *, host_update=False):
    from .runtime.data import docker_project_identity
    from .runtime.docker_cli import DockerCommandRunner, local_docker_endpoint, pin_docker_runner
    from .runtime.docker_compose import ComposeInspector

    factory = operation.docker_base_target_factory
    if not callable(factory):
        raise ModUpdateError('A managed Docker installation is required to update this package.')
    target = factory()
    if target.project_directory != operation.evejs_root.resolve(strict=True):
        raise ModUpdateError('The Docker project belongs to a different EveJS installation.')
    try:
        runner = DockerCommandRunner()
        endpoint = local_docker_endpoint(runner, target.project_directory)
        if endpoint:
            runner = pin_docker_runner(runner, endpoint)
            # The daemon's read-only system information can take several seconds on
            # Docker Desktop and WSL. Every host handoff still requires a fresh identity.
            options = {'timeout': 30.0} if host_update else {}
            engine_id = runner.run(('info', '--format', '{{.ID}}'), cwd=target.project_directory, **options).stdout.strip()
    except (OSError, RuntimeError, ValueError) as error:
        raise ModUpdateError('Docker could not verify the local engine. Open Docker Desktop and check the installation.') from error
    if endpoint is None:
        raise ModUpdateError('Mod updates need the local Docker engine.')
    report = ComposeInspector(runner).preflight(target)
    if not report.ok or report.config is None or report.records is None:
        raise ModUpdateError('Docker could not verify the selected project. Open Docker Desktop and check the installation.')
    if any(record.exists and record.raw_state not in {'created', 'exited', 'dead'}
           for record in report.records.values()):
        raise ModUpdateError('Stop Game, Market and any other services in this Docker project before updating the mod.')
    if not engine_id:
        raise ModUpdateError('The local Docker engine identity is unavailable.')
    project_id = docker_project_identity(target, report.config.project_name, config=report.config)
    return hashlib.sha256(f'{endpoint}\0{engine_id}\0{project_id}'.encode()).hexdigest()


def _require_docker_update_identity(operation, identity, *, host_update=False):
    options = {'host_update': True} if host_update else {}
    if operation.backend != 'docker' or _offline_docker_update_identity(operation, **options) != identity:
        raise ModUpdateError('Return to the original managed Docker project before continuing this mod update.')


def _guarded_host_operation(operation, packages, data, guard):
    expected = {data['oldVersion']: data['hostOriginal'], data['newVersion']: data['hostCandidate']}
    def check(mod):
        if operation.docker_control_policy != 'managed':
            raise ModUpdateError('Return to the original local managed Docker installation.')
        guard()
        _require_docker_update_identity(operation, data['dockerTargetIdentity'], host_update=True)
        if (_directory_identity(packages.root) != data['hostRootIdentity']
                or _directory_identity(operation.client_root) != data['hostClientIdentity']
                or mod.path != packages.root / data['target'] or mod.id != data['modId']
                or not uses_host_helper(mod.api_descriptor)
                or mod.api_descriptor.updates.repository != data['hostRepository']
                or package_fingerprint(mod.path, packages) != expected.get(mod.version)):
            raise ModUpdateError('The reviewed host package or its installation changed.')
    return replace(operation, before_host_helper=check)


def _grant_path(journal):
    from .host import state_directory
    root = state_directory()
    # Read-only lookups during legacy recovery should not create a new state root.
    if not root.exists():
        return root / 'managed-mod-updates' / (journal.parent.name + '.json')
    name = _relative_path('managed-mod-updates/' + journal.parent.name + '.json', 'Host update approval')
    return _safe_path(root, name, 'Host update approval')


def _grant_fields(journal, data):
    if data['schemaVersion'] == market.SCHEMA:
        return market.approval(journal, data)
    fields = ('schemaVersion', 'packageKind', 'target', 'recordId', 'modId', 'oldVersion', 'newVersion',
              'enabled', 'dockerTargetIdentity', 'hostProtocol', 'hostClientIdentity', 'hostRootIdentity',
              'hostOriginal', 'hostCandidate', 'hostApprovedArchive', 'hostRepository')
    return dict(journal=str(journal.resolve()), **{key: data.get(key) for key in fields})


def _write_grant(journal, data):
    path = _grant_path(journal)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as stream:
        json.dump(_grant_fields(journal, data), stream)
        stream.flush()
        os.fsync(stream.fileno())


def _save(path, data):
    # Until a Docker operation is finished, older launchers must refuse its
    # journal instead of treating it as a Native recovery.
    host_terminal = data['schemaVersion'] in {_DOCKER_HOST_HELPER_SCHEMA, market.SCHEMA} and data['phase'] in {'complete', 'rolled_back'}
    if host_terminal and data['schemaVersion'] == market.SCHEMA:
        data['schemaVersion'] = 2
    if data['schemaVersion'] in {_DOCKER_PACKAGE_UPDATE_SCHEMA, _DOCKER_HOST_HELPER_SCHEMA} and data['phase'] in {'complete', 'rolled_back'}:
        data['schemaVersion'] = 1
    temporary = path.with_suffix('.tmp')
    with temporary.open('w', encoding='utf-8') as stream:
        json.dump(data, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    # Windows readers can briefly prevent replacement. Keep the last complete
    # journal intact and retry only the rename, never the mod operation.
    for attempt in range(5):
        try:
            os.replace(temporary, path)
            break
        except PermissionError as exc:
            if attempt == 4 or getattr(exc, "winerror", None) not in (5, 32):
                raise
            time.sleep(0.025 * (2 ** attempt))
    if host_terminal:
        try:
            _grant_path(path).unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).warning('Could not retire the completed approval for %s.', path)


def _jobs(root):
    base = _safe_path(root, _relative_path(UPDATE_ROOT.as_posix(), 'Update storage'), 'Update storage')
    if not base.exists():
        return []
    jobs = []
    for folder in base.iterdir():
        _ordinary(folder, directory=True)
        if len(folder.name) != 32 or any(c not in '0123456789abcdef' for c in folder.name):
            raise ModUpdateError('Unknown entry in mod update storage; preserve it for review.')
        path = folder / 'update.json'
        if not path.exists():
            continue  # A download/staging failure never touched the installed mod.
        _ordinary(path, directory=False)
        if path.stat().st_size > 65536:
            raise ModUpdateError('The mod update recovery record is too large.')
        data = json.loads(path.read_text(encoding='utf-8'))
        ordinary_schema = data.get('schemaVersion') == 1 or (
            data.get('schemaVersion') == _DOCKER_PACKAGE_UPDATE_SCHEMA
            and data.get('packageKind') == 'loader'
            and isinstance(data.get('dockerTargetIdentity'), str)
        )
        if data.get('schemaVersion') == _DOCKER_HOST_HELPER_SCHEMA:
            ordinary_schema = data.get('packageKind') == 'loader' and data.get('hostProtocol') in (PROTOCOL, PROTOCOL_V2) and all(
                sha256_hex(data.get(key))
                for key in ('hostRootIdentity', 'dockerTargetIdentity', 'hostClientIdentity', 'hostOriginal', 'hostCandidate', 'hostApprovedArchive')
            )
        ordinary = ordinary_schema and data.get('phase') in {'prepared', 'disabled', 'swapping', 'installed', 'complete', 'rolled_back', 'recovering'}
        if data.get('hostProtocol') and data.get('phase') not in {'complete', 'rolled_back'}:
            ordinary = (data.get('schemaVersion') == _DOCKER_HOST_HELPER_SCHEMA and ordinary_schema
                        and (ordinary or data.get('phase') == 'disabling'))
        enabled = data.get('schemaVersion') == 2 and data.get('mode') == ENABLED_UPDATE_PROTOCOL and data.get('phase') in ENABLED_PHASES
        if 'marketApproval' in data and 'hostProtocol' in data:
            raise ModUpdateError('Conflicting managed update approvals.')
        if data.get('schemaVersion') == market.SCHEMA:
            enabled = (data.get('mode') == ENABLED_UPDATE_PROTOCOL and data.get('phase') in ENABLED_PHASES
                       and isinstance(data.get('marketApproval'), dict)
                       and data['marketApproval'].get('protocol') == market.PROTOCOL)
        elif 'marketApproval' in data and data.get('phase') not in {'complete','rolled_back'}:
            raise ModUpdateError('The Market update schema changed.')
        local_zip = (data.get('schemaVersion') == LOCAL_ZIP_SCHEMA and data.get('packageKind') == 'loader'
                     and data.get('phase') == 'swapping' and not {'hostProtocol', 'marketApproval'}.intersection(data))
        if not ordinary and not enabled and not local_zip:
            raise ModUpdateError('Unsupported mod update recovery record.')
        jobs.append((path, data))
    return jobs


def pending_updates(root):
    return [(path, data) for path, data in _jobs(Path(root).resolve(strict=True))
            if data['phase'] not in {'complete', 'rolled_back'}]


def _current(root, target):
    matches = [mod for mod in scan_mods(root) if mod.path == target]
    if len(matches) != 1 or not matches[0].valid:
        raise ModUpdateError('The mod package cannot be identified safely. Its files were retained for recovery.')
    return matches[0]


def install_release(mod, release, operation, *, guard, downloader=download_release, progress=None, approved_host_release=None, check_original=None):
    """Called by the reserved mod worker, with an immutable target context.

    Every runtime mutation is preceded by the caller's stop/reachability guard.
    The package remains disabled until the final provider install succeeds.
    """
    descriptor = mod.api_descriptor
    scoped = uses_host_helper(descriptor) or (operation.backend == "docker" and market.eligible(descriptor))
    lease = _update_lease(operation.evejs_root) if scoped else nullcontext()
    with lease:
        return _install_release(mod, release, operation, guard=guard, downloader=downloader, progress=progress, approved_host_release=approved_host_release,
                                check_original=check_original)


def _install_release(mod, release, operation, *, guard, downloader, progress, approved_host_release, check_original=None):
    def report(phase, done=0, total=0):
        # Qt signal emitters require all three arguments, including during
        # phases that have no byte counts yet.
        if progress is not None:
            progress(phase, done, total)

    report("Checking update")
    current = operation.current(mod)
    descriptor = current.api_descriptor
    if not current.valid or descriptor is None or descriptor.updates != release.source:
        raise ModUpdateError('The mod update source changed. Refresh Mods before retrying.')
    if not release.metadata_verified or release.mod_id != descriptor.id:
        raise ModUpdateError('The mod update has no matching release metadata.')
    if not supports_evejs(release.evejs_versions, installed_evejs_version(operation.evejs_root)):
        logging.getLogger(__name__).warning('Installing mod %s with unconfirmed EveJS compatibility.', current.id)
    if Version.parse(release.version) <= Version.parse(current.version):
        raise ModUpdateError('The selected mod release is not newer than the installed version.')
    docker_identity = None
    if operation.backend == 'docker' and descriptor.kind != 'client-package':
        if not supports_docker_package_update(descriptor, release):
            raise ModUpdateError('This mod does not support in-launcher Docker updates.')
        if descriptor.launcher_api:
            if not isinstance(approved_host_release, HostUpdateReview):
                raise ModUpdateError('Confirm the source, exact ZIP and author host helper before updating.')
            if approved_host_release != review_host_update(current, release, operation):
                raise ModUpdateError('The selected release, installation, client or Docker project changed after review.')
            docker_identity = approved_host_release.docker
        else:
            docker_identity = _offline_docker_update_identity(operation)
    market_update = bool(docker_identity and market.supports(descriptor, release))
    host_helper = bool(docker_identity and descriptor.launcher_api and not market_update)
    if market_update:
        guard = market.guard_for(operation, guard, dict(root=approved_host_release.installation,
            client=approved_host_release.client, docker=docker_identity))
    packages = LocalModPackages(operation.evejs_root)
    if pending_updates(packages.root):
        raise ModUpdateError('Recover the previous mod update before installing another update.')
    folder = _safe_path(packages.root, _relative_path((UPDATE_ROOT / uuid.uuid4().hex).as_posix(), 'Update folder'), 'Update folder')
    folder.mkdir(parents=True)
    archive, stage, backup = folder / 'download.zip', folder / 'package', folder / 'previous'
    journal = folder / 'update.json'
    try:
        report("Downloading mod update", 0, release.size)
        if progress and downloader is download_release:
            downloader(release, archive, progress=lambda done, total: report("Downloading mod update", done, total))
        else:
            downloader(release, archive)
        report("Checking package")
        preview = packages.inspect(archive, folder_name=current.path.name)
        packages._copy_package(preview, stage)
        candidate = read_api_manifest(packages.root, stage)
        if (candidate.id, candidate.version, candidate.kind, candidate.activation_strategy) != (
                descriptor.id, release.version, descriptor.kind, descriptor.activation_strategy):
            raise ModUpdateError('The downloaded mod identity, version or activation kind does not match this update.')
        if candidate.updates != descriptor.updates:
            raise ModUpdateError('The update changes its source or preservation contract. Review and install it manually.')
        if candidate.evejs_versions != release.evejs_versions:
            raise ModUpdateError('The package EveJS compatibility differs from its release metadata.')
        if operation.backend not in candidate.supported_backends:
            raise ModUpdateError('The update does not support the selected backend.')
        if market_update:
            candidate_tree = market.validate_candidate(current, candidate, release, packages, archive, preview)
        elif docker_identity and not (uses_host_helper(candidate) if host_helper else supports_docker_package_update(candidate)):
            raise ModUpdateError('The new version needs a Docker update procedure from the mod author.')
        if docker_identity and not market_update and bool(candidate.launcher_api) != host_helper:
            raise ModUpdateError('The release changes the Docker lifecycle contract. Review it manually.')
        if host_helper:
            contract = release.managed_host
            try:
                candidate_tree = approved_tree_fingerprint(archive, preview, packages.limits, contract.archive)
            except ValueError as exc:
                raise ModUpdateError(str(exc)) from exc
            if contract.protocol == PROTOCOL_V2 and candidate_tree != contract.destination:
                raise ModUpdateError('The staged package differs from the approved archive.')
            if package_fingerprint(stage, packages) != candidate_tree:
                raise ModUpdateError('The staged package differs from the approved archive.')
            if package_fingerprint(current.path, packages) != contract.original:
                raise ModUpdateError('The installed package differs from the author-reviewed original.')
            try:
                for item in (descriptor, candidate):
                    verify_helper_inputs(item, contract)
            except ValueError as exc:
                raise ModUpdateError(str(exc)) from exc
            old_manifest = json.loads(descriptor.manifest_path.read_bytes())
            new_manifest = json.loads(candidate.manifest_path.read_bytes())
            # Both descriptors have already passed strict schema validation.
            # Archive and tree fingerprints still cover all compatibility data.
            def lifecycle(doc):
                return {k: v for k, v in doc.items() if k not in ('version', 'compatibility')}
            if (lifecycle(old_manifest) != lifecycle(new_manifest)
                    or (descriptor.preload and not candidate.preload)):
                raise ModUpdateError('The author host lifecycle or package declaration changed.')
            client_identity = approved_host_release.client
            guard = _guard_physical_client(guard, operation, client_identity)
        if candidate.launcher_api:
            from src.constants import MOD_COMPATIBILITY_VERSION
            if Version.parse(candidate.launcher_api.min_launcher_version) > Version.parse(MOD_COMPATIBILITY_VERSION):
                raise ModUpdateError('Update the launcher before installing this mod release.')
        # Review relationships before disabling the currently working package.
        prospective = replace(current, api_descriptor=candidate, version=candidate.version)
        plan_mod_order([prospective if item.path == current.path else item for item in scan_mods(packages.root)],
                       backend=operation.backend).require_valid()
        preserved = set(descriptor.updates.preserve_files)
        if descriptor.settings:
            preserved.update(file.path for file in parse_settings_schema(descriptor.settings).files if file.base == 'mod')
        if candidate.settings:
            parse_settings_schema(candidate.settings)
        if any(Path(name).name.casefold().startswith('evejs-launcher.') for name in preserved):
            raise ModUpdateError('Package settings cannot preserve or overwrite a mod descriptor during an update.')
        guard()
        if docker_identity:
            _require_docker_update_identity(operation, docker_identity, host_update=host_helper)
        if not supports_evejs(candidate.evejs_versions, installed_evejs_version(packages.root)):
            logging.getLogger(__name__).warning('EveJS support for mod %s is unconfirmed; proceeding with user-requested update.', current.id)
        current = operation.current(mod)
        if check_original is not None:
            check_original(current)
        # A disabled loader must remain eligible to activate after the swap.
        # Keep the user's pending OFF intent tied to the exact package contract.
        disabled_loader = not current.active and candidate.activation_strategy == "loader_rename"
        if current.active or disabled_loader:
            from .mod_preload_review import require_candidate
            with acquire_mod_lifecycle_lock(packages.root):
                require_candidate(candidate, operation)
                if disabled_loader:
                    previous_contract = mod_contract_sha256(current)
                    intent = read_mod_activation_state(packages.root).for_mod(mod_state_key(current))
                    if intent and (intent.phase is not ActivationPhase.PENDING_RESTART or intent.desired
                                   or intent.contract_sha256 != previous_contract):
                        raise ModUpdateError("Resolve the pending activation error before replacing this mod.")
        if market_update:
            return install_enabled_release(current, candidate, stage, journal, packages, operation,
                    preserved, guard=guard, report=report, market_review=approved_host_release,
                    approved_tree=candidate_tree)
        if current.active and candidate.launcher_api and candidate.launcher_api.enabled_update is not None:
            return install_enabled_release(current, candidate, stage, journal, packages, operation,
                                           preserved, guard=guard, report=report)
        report("Backing up mod")
        record = packages.adopt(current)
        data = dict(schemaVersion=1, phase='prepared', target=current.path.relative_to(packages.root).as_posix(),
                    modId=current.id, packageKind=descriptor.kind, oldVersion=current.version, newVersion=release.version,
                    enabled=current.active, recordId=record.record_id, oldFingerprint='')
        if docker_identity:
            data.update(schemaVersion=_DOCKER_PACKAGE_UPDATE_SCHEMA, dockerTargetIdentity=docker_identity)
        if host_helper:
            data.update(schemaVersion=_DOCKER_HOST_HELPER_SCHEMA, hostClientIdentity=client_identity,
                        hostProtocol=contract.protocol, hostApprovedArchive=contract.archive,
                        hostRootIdentity=approved_host_release.installation, hostRepository=release.source.repository,
                        hostOriginal=contract.original,
                        hostCandidate=candidate_tree)
            operation = _guarded_host_operation(operation, packages, data, guard)
            operation.before_host_helper(current)
            _write_grant(journal, data)
        _save(journal, data)
        if current.active:
            if host_helper:
                guard()
                _require_docker_update_identity(operation, docker_identity, host_update=host_helper)
                data['phase'] = 'disabling'
                _save(journal, data)
            # The complete replacement relationship plan was checked above.
            # Dependents stay configured while the stopped target is replaced.
            packages.disable(current, cleanup_gate=cleanup_gate(operation), for_update=True)
        data['phase'] = 'disabled'
        _save(journal, data)
        guard()
        with acquire_mod_lifecycle_lock(packages.root):
            if docker_identity:
                _require_docker_update_identity(operation, docker_identity, host_update=host_helper)
            disabled = _current(packages.root, current.path)
            if disabled.active or disabled.version != current.version:
                raise ModUpdateError('The installed mod changed during the update. Recover before retrying.')
            if host_helper and package_fingerprint(current.path, packages) != data['hostOriginal']:
                raise ModUpdateError('The original Docker package changed before replacement.')
            for filename in preserved:
                old = _safe_path(current.path, _relative_path(filename, 'Preserved file'), 'Preserved file')
                new = _safe_path(stage, _relative_path(filename, 'Preserved file'), 'Preserved file')
                if old.exists():
                    _ordinary(old, directory=False)
                    if old.stat().st_size > packages.limits.max_file_bytes:
                        raise ModUpdateError('A preserved configuration file exceeds the package limit.')
                    new.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(old, new)
            if read_api_manifest(packages.root, stage) != candidate:
                raise ModUpdateError('Preserving settings changed the candidate declaration; the update was refused.')
            if preview.has_loader:
                set_mod_active_locked(replace(disabled, path=stage, api_descriptor=None), False)
            if host_helper and package_fingerprint(stage, packages) != data['hostCandidate']:
                raise ModUpdateError('Preservation changed the reviewed Docker host package.')
            data.update(phase='swapping', oldFingerprint=_fingerprint(current.path, packages.limits))
            _save(journal, data)
            _rename_package(current.path, backup)
            report("Installing mod update")
            _rename_package(stage, current.path)
            data['phase'] = 'installed'
            if disabled_loader:
                # The pending OFF request belongs to the old manifest. Persist
                # the reverse transition before updating that request.
                swapped = _current(packages.root, current.path)
                if swapped.id != current.id or swapped.active or swapped.version != release.version:
                    raise ModUpdateError('The installed mod changed during the update. Recover before retrying.')
                data['newContract'] = mod_contract_sha256(swapped)
            _save(journal, data)
            if disabled_loader:
                rebind_pending_activation(swapped, previous_contract)
        replacement = _current(packages.root, current.path)
        if data['enabled']:
            guard()
            if docker_identity:
                _require_docker_update_identity(operation, docker_identity, host_update=host_helper)
            if host_helper and package_fingerprint(replacement.path, packages) != data['hostCandidate']:
                raise ModUpdateError('The Docker host package changed before activation.')
            change_mod_state(replacement, True, operation)
        report("Verifying installation")
        verified = _current(packages.root, current.path)
        if verified.version != release.version or verified.active != data['enabled']:
            raise ModUpdateError('The updated package did not retain its expected version and enabled state.')
        if host_helper:
            guard()
            with acquire_mod_lifecycle_lock(packages.root):
                _require_docker_update_identity(operation, docker_identity, host_update=host_helper)
                _verify_host_package_locked(verified, packages, operation, data['hostCandidate'], data['enabled'])
        data['phase'] = 'complete'
        _save(journal, data)
        return 'Update complete.'
    except Exception as error:
        if journal.exists():
            try:
                report("Restoring previous version")
                outcome = _recover_update(journal, operation, guard=guard)
                if json.loads(journal.read_text(encoding='utf-8'))['phase'] == 'complete':
                    return 'Update complete.'
            except Exception as recovery:
                raise ModUpdateError(f'{error}\nRecovery is pending; transaction files were retained. {recovery}') from error
            if isinstance(outcome, RestoredDisabled):
                raise ModUpdateError(f'{error}\n{outcome.message}') from error
            raise ModUpdateError(f'{error}\nThe previous mod version and enabled state were restored.') from error
        raise
    finally:
        archive.unlink(missing_ok=True)



@dataclass(frozen=True)
class RestoredDisabled:
    message: str


def _finish_blocked_restore(journal, data, operation, packages, restored, guard):
    """Only close a fully restored, still-disabled loader blocked by package policy."""
    from .mod_preload_review import inspect_preload
    from .mod_activation_state import (ActivationPhase, read_mod_activation_state,
                                       prepare_mod_activation, mark_mod_activation_pending)
    from .mod_runtime_state import mod_state_key
    from .mod_relationships import validate_mod_change
    from ..i18n import format_ui_phrase

    host = data["schemaVersion"] == _DOCKER_HOST_HELPER_SCHEMA
    if (data["phase"] != "recovering" or data["packageKind"] != "loader"
            or data["enabled"] is not True or restored.active
            or restored.activation_kind is not ActivationKind.LOADER_RENAME
            or restored.api_descriptor is None or restored.api_descriptor.launcher_api is None
            or operation.backend != ("docker" if host else "native")
            or type(data["schemaVersion"]) is not int or data["schemaVersion"] not in (1, _DOCKER_HOST_HELPER_SCHEMA)):
        return None

    def blocked(mod):
        check = inspect_preload(mod.api_descriptor, selected_lu=getattr(operation, "living_universe", False))
        return check is not None and bool(check.restriction)

    if not blocked(restored):
        return None

    with acquire_mod_lifecycle_lock(packages.root):
        guard()
        current = operation.current(restored)
        if current.active or current != restored or current.version != data["oldVersion"]:
            raise ModUpdateError("The restored package changed. Keep the recovery files and retry.")
        if host:
            # The normal recovery path has already verified the approval,
            # bound the original physical client and captured this callback.
            operation.before_host_helper(current)
            _verify_host_package_locked(current, packages, operation, data["hostOriginal"], False)
        registry = packages._load()
        packages._no_pending(registry)
        record = packages._standalone_mod(current, registry)
        cleanup = record.cleanup if record else None
        if (record is None or record.record_id != data["recordId"]
                or record.relative_path != data["target"] or record.mod_id != data["modId"]
                or record.package_kind != "loader" or record.status != "installed"
                or not cleanup or cleanup.get("action") != "disable"
                or cleanup.get("ready") is not True or cleanup.get("state") != "ready"):
            raise ModUpdateError("The original mod registration or cleanup could not be verified.")
        validate_mod_change(current, False)
        intent = read_mod_activation_state(packages.root).for_mod(mod_state_key(current))
        if (intent is None or intent.desired or intent.phase not in
                (ActivationPhase.PENDING_RESTART, ActivationPhase.PREPARED)):
            raise ModUpdateError("The disabled activation request changed. Recovery stopped.")
        guard()
        if host:
            _require_docker_update_identity(operation, data["dockerTargetIdentity"], host_update=True)
            grant = _grant_path(journal)
            _ordinary(grant, directory=False)
            if grant.stat().st_size > 8192 or json.loads(grant.read_bytes()) != _grant_fields(journal, data):
                raise ModUpdateError("The reviewed host update and recovery record no longer match.")
        if (dict(_jobs(packages.root)).get(journal) != data or (journal.parent / "previous").exists()
                or not sha256_hex(data["oldFingerprint"])
                or _fingerprint(current.path, packages.limits) != data["oldFingerprint"]
                or packages._load() != registry or not blocked(current)):
            raise ModUpdateError("The restored package changed. Keep the recovery files and retry.")
        # The last disabled activation may describe the failed candidate.
        # Rebind that intent to the restored files without installing anything.
        notice = RestoredDisabled(format_ui_phrase('Restored {mod} {version} and kept it disabled. This installation blocks activation. Review the warning in Mods.', mod=current.name, version=current.version))
        prepare_mod_activation(current, False)
        mark_mod_activation_pending(current, False)
        data["restoredDisabled"] = True
        data["phase"] = "rolled_back"
        _save(journal, data)
        return notice


def recover_update(journal, operation, *, guard):
    jobs = dict(_jobs(operation.evejs_root))
    if journal not in jobs:
        raise ModUpdateError('The update recovery record is not registered in this root.')
    scoped = jobs[journal].get('schemaVersion') in {_DOCKER_HOST_HELPER_SCHEMA, market.SCHEMA, LOCAL_ZIP_SCHEMA}
    lease = _update_lease(operation.evejs_root) if scoped else nullcontext()
    with lease:
        return _recover_update(journal, operation, guard=guard)


def _recover_update(journal, operation, *, guard):
    packages = LocalModPackages(operation.evejs_root)
    matches = [(path, data) for path, data in _jobs(packages.root) if path == journal]
    if len(matches) != 1:
        raise ModUpdateError('The update recovery record is not registered in this root.')
    journal, data = matches[0]
    if data['phase'] in {'complete', 'rolled_back'}:
        return
    if data['schemaVersion'] == LOCAL_ZIP_SCHEMA:
        from .local_mod_replace import recover_local_zip
        return recover_local_zip(journal, data, operation, guard)
    grant = _grant_path(journal)
    if data.get('schemaVersion') == market.SCHEMA:
        _ordinary(grant, directory=False)
        if grant.stat().st_size > 65536 or json.loads(grant.read_bytes()) != market.approval(journal, data):
            raise ModUpdateError('The approved Market transaction no longer matches the recovery record.')
        guard = market.guard_for(operation, guard, data['marketApproval'])
        guard()
        return recover_enabled_release(journal, data, operation, guard=guard)
    if grant.exists() or data.get('schemaVersion') == _DOCKER_HOST_HELPER_SCHEMA:
        if data.get('schemaVersion') != _DOCKER_HOST_HELPER_SCHEMA or not grant.is_file():
            raise ModUpdateError('The managed Docker recovery record has no matching user approval.')
        _ordinary(grant, directory=False)
        if grant.stat().st_size > 8192 or json.loads(grant.read_bytes()) != _grant_fields(journal, data):
            raise ModUpdateError('The reviewed host update and recovery record no longer match.')
    if data.get('schemaVersion') == 2:
        if ('dockerImageBefore' in data) != (operation.backend == 'docker'):
            raise ModUpdateError('Return to the original runtime before continuing this enabled mod update.')
        return recover_enabled_release(journal, data, operation, guard=guard)
    host_helper = data['schemaVersion'] == _DOCKER_HOST_HELPER_SCHEMA
    if host_helper:
        if operation.docker_control_policy != 'managed' or _directory_identity(packages.root) != data['hostRootIdentity']:
            raise ModUpdateError('Return to the original local managed Docker installation for recovery.')
        guard = _guard_physical_client(guard, operation, data['hostClientIdentity'])
        operation = _guarded_host_operation(operation, packages, data, guard)
    docker_identity = data.get('dockerTargetIdentity')
    if docker_identity is not None:
        if not isinstance(docker_identity, str) or data.get('packageKind') != 'loader':
            raise ModUpdateError('Invalid Docker update recovery record.')
        _require_docker_update_identity(operation, docker_identity, host_update=host_helper)
    elif operation.backend == 'docker' and data.get('packageKind') != 'client-package':
        raise ModUpdateError('Return to Native mode to recover this mod update.')
    target = _safe_path(packages.root, _relative_path(data['target'], 'Update target'), 'Update target')
    if target.parent != packages.root / 'mods' or type(data.get('enabled')) is not bool:
        raise ModUpdateError('Invalid update recovery target.')
    def require_recovery_contract(descriptor):
        if docker_identity and (not (uses_host_helper(descriptor) if host_helper else supports_docker_package_update(descriptor))
                                or bool(descriptor.launcher_api) != host_helper):
            raise ModUpdateError('The Docker mod declaration changed during recovery.')

    backup = journal.parent / 'previous'
    guard()
    if data['phase'] in {'prepared', 'disabling'} and not backup.exists() and data.get('packageKind') == 'loader':
        # A refused old cleanup has not swapped the package. Prove the exact
        # original is still active/owned and verify it without installing again.
        from .mod_api_runtime import run_mod_helper_locked
        with acquire_mod_lifecycle_lock(packages.root):
            if docker_identity:
                _require_docker_update_identity(operation, docker_identity, host_update=host_helper)
            restored = _current(packages.root, target)
            record = next((row for row in packages.records() if row.record_id == data.get('recordId')), None)
            if (record is None or record.relative_path != data['target'] or record.mod_id != data['modId']
                    or restored.id != data['modId'] or restored.version != data['oldVersion']
                    or not host_helper and (restored.active != data['enabled']
                        or _fingerprint(target, packages.limits) != record.fingerprint)):
                raise ModUpdateError('The original prepared update changed; automatic no-op recovery stopped.')
            descriptor = restored.api_descriptor
            require_recovery_contract(descriptor)
            api = descriptor.launcher_api if descriptor else None
            if host_helper:
                if restored.active and not data['enabled']:
                    raise ModUpdateError('The prepared Docker package was enabled by another operation.')
                from .mod_api_runtime import ModApiRuntimeError
                from .mod_operations import _helper_locked
                try:
                    _verify_host_package_locked(restored, packages, operation, data['hostOriginal'], restored.active)
                except ModApiRuntimeError:
                    if data['phase'] != 'disabling' or not restored.active:
                        raise
                    # An interrupted prepare_disable may have changed companion state
                    # before the loader rename. Repair only through the approved original.
                    _helper_locked(restored, 'recover', operation).require_ready()
                    _verify_host_package_locked(restored, packages, operation, data['hostOriginal'], True)
            elif data['enabled'] and api and {'install', 'prepare_disable', 'prepare_remove'}.intersection(api.capabilities):
                if 'verify' not in api.capabilities:
                    raise ModUpdateError('The unchanged original package needs its verification provider before recovery.')
                if operation.backend == "docker":
                    from .mod_operations import run_docker_helper_locked
                    result = run_docker_helper_locked(descriptor, 'verify', operation.capture(restored), operation)
                else:
                    result = run_mod_helper_locked(descriptor, 'verify', operation.capture(restored), backend=operation.backend)
                result.require_ready()
                if (result.contributions or result.environment or result.arguments or result.restart_required
                        or result.client_script_delivery is not None or result.client_preparation is not None
                        or (result.receipt is not None and result.receipt.state != 'active')):
                    raise ModUpdateError('Prepared update verification requested changes instead of proving the original state.')
                if operation.current(restored) != restored or _fingerprint(target, packages.limits) != record.fingerprint:
                    raise ModUpdateError('The original package changed during prepared update recovery.')
            # A crash may leave the original loader disabled just before the
            # journal records the completed cleanup. Restore its enabled intent.
            data['phase'] = 'disabled' if restored.active != data['enabled'] else 'rolled_back'
            _save(journal, data)
        if data['phase'] == 'rolled_back':
            return
    if backup.exists():
        if _fingerprint(backup, packages.limits) != data['oldFingerprint']:
            raise ModUpdateError('The retained previous package changed; automatic recovery stopped.')
        if target.exists():
            installed = _current(packages.root, target)
            if installed.id != data['modId'] or installed.version != data['newVersion']:
                raise ModUpdateError('The installed folder changed identity; automatic recovery stopped.')
            require_recovery_contract(installed.api_descriptor)
            if host_helper and package_fingerprint(target, packages) != data['hostCandidate']:
                raise ModUpdateError('The installed Docker helper package changed. Recovery is pending.')
            # Cleanup is required even if install failed before recording ON.
            api = installed.api_descriptor.launcher_api if installed.api_descriptor else None
            if installed.active or (api and 'prepare_disable' in api.capabilities):
                packages.disable(installed, cleanup_gate=cleanup_gate(operation), for_update=True)
        with acquire_mod_lifecycle_lock(packages.root):
            if docker_identity:
                _require_docker_update_identity(operation, docker_identity, host_update=host_helper)
            if _fingerprint(backup, packages.limits) != data['oldFingerprint']:
                raise ModUpdateError('The previous package changed during recovery.')
            if target.exists():
                if host_helper and package_fingerprint(target, packages) != data['hostCandidate']:
                    raise ModUpdateError('The Docker candidate changed during cleanup. Recovery is pending.')
                _rename_package(target, journal.parent / ('failed-' + uuid.uuid4().hex))
            _rename_package(backup, target)
            data['phase'] = 'recovering'
            _save(journal, data)
    restored = _current(packages.root, target)
    if restored.id != data['modId'] or restored.version != data['oldVersion']:
        raise ModUpdateError('Recovery could not identify the previous package.')
    require_recovery_contract(restored.api_descriptor)
    if host_helper and package_fingerprint(target, packages) != data['hostOriginal']:
        raise ModUpdateError('The restored Docker helper package changed. Recovery is pending.')
    if not data['enabled'] and 'newContract' in data:
        with acquire_mod_lifecycle_lock(packages.root):
            if (not sha256_hex(data['newContract']) or restored.active
                    or _current(packages.root, target) != restored
                    or _fingerprint(target, packages.limits) != data['oldFingerprint']):
                raise ModUpdateError('The previous package changed during recovery.')
            rebind_pending_activation(restored, data['newContract'])
    if data['enabled']:
        guard()
        if docker_identity:
            _require_docker_update_identity(operation, docker_identity, host_update=host_helper)
        notice = _finish_blocked_restore(journal, data, operation, packages, restored, guard)
        if notice is not None:
            return notice
        change_mod_state(restored, True, operation)
    if host_helper:
        guard()
        with acquire_mod_lifecycle_lock(packages.root):
            _require_docker_update_identity(operation, docker_identity, host_update=host_helper)
            final = _current(packages.root, target)
            if final.active != data['enabled']:
                raise ModUpdateError('The restored Docker package has an unexpected activation state.')
            _verify_host_package_locked(final, packages, operation, data['hostOriginal'], data['enabled'])
    data['phase'] = 'rolled_back'
    _save(journal, data)
