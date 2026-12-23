"""Advisory source review, independent of manifest versions and local approvals.

This is a negative compatibility check, never a grant to run code. Keep the
existing helpers, wallet protections, lifecycle guards and mod checks intact.
Only inspect bounded regular files under the selected root. The signatures
cover the reviewed preload and its actual guards, not a game release.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path, PurePosixPath

from ..i18n import format_ui_phrase, translate_ui_phrase
from .mod_api_manifest import _safe_path
from .mod_loader_state import resolve_loader_state


_MINER = "automining"
_BUYERS = "npc-market-buyers"
_LABELS = {_MINER: "AutoMining", _BUYERS: "NPC Market Buyers"}
# Raw package files. Never trust a mod's id, display name or version alone.
# Only complete reviewed combinations qualify for the player session checks.
# Loaders and helpers still apply their own checks at activation and start.
_PLAYER_BRIDGE = {
    "loader.js": "24fe615e887839594be77833adb92885983aa70e39c07cc42843972ffeb75f0d",
    "helper.js": "9cfd82bc5db0e8e599eea2b1663201fab3a85b7592b0f838fe0719d4329dfc63",
    "lib/miningCompatibility.js": "9c63960d6998a4d651c3899b028024c63456ddcb19e5b4b056a5d807340ca9b7",
    "lib/bridge.js": "5955f75c8399e727425089ba2568d984f17878b4011747a52bb51fb04d928147",
    "lib/controller.js": "42c94e3c92cf7f5538145f0b10bafbe1e47ec3363f292bf1156f7650ecf9237a",
    "lib/loginDelivery.js": "821f69571cc36ab966e3d1556ec12816c5d7aa6a1015f8abe8e0856a572fdd58",
    "lib/loginDeliveryRuntime.js": "82b7bbe8b43121c8f407aeb3eb576dd730fb40d1720028ac26717ad0cf3a21c5"
}
# Compare as complete records. Independent per-file lists would accept a
# mixture of the redirect-aware loader and older drone controls.
_BRIDGE_1246 = {
    **_PLAYER_BRIDGE,
    "loader.js": "5b5416753fb68431eca4e0d01c136ccb89b048274e785a35b477cc9f0cffd3b2",
    "lib/bridge.js": "ac82bc8586a08a12f104b572a6d79ef2689574acb7c285dbdb996aada267e255",
    "lib/controller.js": "df7260f7ea39f9bcedcfd8210399de5b64c7af5736bd51cf04b1f2df6fb9ec47",
}
_PLAYER_BRIDGES = (
    _PLAYER_BRIDGE,
    {
        **_PLAYER_BRIDGE,
        "lib/controller.js": "3bbd93fee6faf75c8d82e7020d71a1ff1aaaf4f885a1121c9df758d0c7401ba4",
    },
    _BRIDGE_1246,
)
_MINING_INPUTS = frozenset([
    "0a4a64ee74d915099dc268acd4ff0cf6eeb5de4e11011797ac04fd0372aa93b5",
    "11304872db23651713cf82c8389fb2058aa55f151a34ef5b0963668a12830d8f",
    "425b56f81bf398d79f67437f08f05b7746eca2f982e9a7c0ebc5b98a1307a8c0",
    "4459f8bf26e1c9852ece7d0789acbc2d6cc229feace739acce9305f661297da5",
    "4ccadc09f79398a7d267aadf67aee18293c6addc292a96a6913dd5320c60eb8c",
    "4def0084fe68b0eed725a0199e6072a9a8890b39e8a2da981a1af73326cc98ce",
    "4f06f4e62398174a4da19310fd3188940f479a70381af3e26300b326775bcd95",
    "4f32fb95e02227fac4fe24926858837b7366d6c9b193043865c6580f1cf97e64",
    "5144a44918d889e6be77f1aa61d14d2a25fdb1875d24050b650556c25ab637f5",
    "571cbb35007bdd23714066fde55aa3e8491f9aaa83785fd6b3128edfd1d46c4c",
    "579c29901ccf2e3ca8ecfda147a625e6b6706fc3e44f2eb2f17a37ebdb7b6004",
    "5af2edf63b185e9c101dc29043690390deec1fd7e9644aa147b0bb1a252a7c33",
    "5dd10f84fc18e3b75b069fe2476c5a4a2cf1a386503156df6067a3b6c1e3c283",
    "848023bf79d91806fb98f4cc1366482a99257edcacce19cedad62d9a6e16a496",
    "89cc161fd282f0d11fc11241c5ba6a21aeca3574795f036e545385e8dc1ae888",
    "90d5d2d44508c580ab49b65f1eed41b40035439181c2551f9e7caddba4952fd6",
    "9b8381b117b10126ec13f48b724e25d91f86c9cff2ddca9f80c1bb8aa1c713a3",
    "b2a8914b59c519220f9a8e8d67a192d4046da089e600fd36e5d560affe75db16",
    "c0dd13c0eade2acabf7261b99795b5ea0afbe481ae79da93ffa790f59cc89201",
    "f2438e3db2d0d920251cdf9908c093157b1bbd09629b290a2e581ab92b1bde69",
    "f427034b191b346d2eb8fd168199d1bf04f83e15fbf1d40e23230249423f1ca1"
])
# The current guard consumes the same data-only profiles as any other loader.
# Older guards enforce their own fixed inputs. Never widen them via metadata.
_MINING_GUARD = "lib/miningCompatibility.js"
_PROFILE_BRIDGE = {
    **_BRIDGE_1246,
    _MINING_GUARD: "26c2e6b781032d261cf3c36f8d3a7173076a545759ff921e7c940457427f2da1",
}
_GUARDS = {
    _MINER: {
        "loader.js": "24fe615e887839594be77833adb92885983aa70e39c07cc42843972ffeb75f0d",
        "lib/miningCompatibility.js": "dfbcce9369eb53de346db111d517399443004eb78c262e7d3c9e91d8d66f73e8",
    },
    _BUYERS: {
        "loader.js": "9c1b723583eb973862dd16d256478ba7a71d96c322bd8ad17e6089e256f88628",
        "lib/walletRecovery.js": "0a72e4db53a329a686c96201125c6f7ce1a7ae384a231024d3e839f340d3d4ea",
        "lib/walletRecoveryIdentities.json": "d70dbbdc9d2617273a9eff1de6fb04d7304fa9e26daeda62420a4ee7b5691ce4",
        "lib/walletSourceContracts.json": "f2e5a5e1aca135d639af937784cbe7b4d4b64960ed7a0be841d9003af9b92bfa",
        "lib/vendor/acorn/acorn.js": "fdb08546776ec6228b03e8d02b40d4ab3255bae5f401adba7ff5dad927ac5c9c",
        "lib/walletSourceContract.js": "5c40aaae54595c28de006691d8eb7afc20b9d6e02342b4ec9c6c3e152bbafe6e",
    },
}
# Match whole wallet profiles. Mixing a new identity file with an old source
# contract would let the server start with a wallet guard that cannot load.
_BUYERS_261223 = {
    **_GUARDS[_BUYERS],
    "lib/walletRecoveryIdentities.json": "fbf065007f124e78a994003c3914671b575877a50dd447d79f07328a3fb9a749",
    "lib/walletSourceContracts.json": "537bb0f1adbb9bb00513f831c6a908fae3542e704eaf9d466978718e3b4ad75d",
}
# Each independent failure was reproduced with the corresponding guard.
# Compare LF-normalized input as the guards do. Unknown inputs are not failures.
_REFUSALS = {
    _MINER: (
        ("mining/miningRuntime.js", "f2438e3db2d0d920251cdf9908c093157b1bbd09629b290a2e581ab92b1bde69",
         "miningRuntime.js (Game can start with AutoMining inactive)"),
    ),
    _BUYERS: (
        ("account/walletAuthorityReceiptState.js", "f986a8534e6bf86bf8e10ddb7e9c8e19a13add85ced76c68ae96028086650c9f",
         "wallet receipt (executeIdempotently)"),
        ("account/walletAuthorityTransport.js", "0d369f60c758e2063af992889a855e1a1b14c6ba863311204d155a84ea7f8817",
         "wallet transport (walletAuthorityMirror)"),
        ("account/walletAuthorityProcess.worker.js", "5e2cbcdc444d36f73c90ae286d2dd3518fabbf3eba7a31274a7468cf1a790d91",
         "wallet worker (cloneValue)"),
        ("account/walletState.js", "837aa5df4f7dcb7f0ff018bdbd6db04edbb3e8f2c7e4e4fae60844d9b19c1cdd",
         "legacy wallet recovery"),
    ),
}


_CLASSIC_ONLY = 'NPC Market Buyers is only available in EveJS Classic. Living Universe manages its own market.'


def is_buyers(item):
    name = getattr(item, "id", None) or getattr(item, "mod_id", None)
    return isinstance(name, str) and name.casefold() == _BUYERS


def review_subject(mod):
    # Legacy loaders and integrated declarations have a Mod ID but no API.
    # Pass that row only for the edition rule, never as a public descriptor.
    return mod.api_descriptor or (mod if is_buyers(mod) else None)


def buyers_restriction(root, *, selected_lu=False):
    from .lu_authors import lu_source_registration, native_selection
    if selected_lu or lu_source_registration(str(root)):
        return _CLASSIC_ONLY
    try:
        return _CLASSIC_ONLY if native_selection(root)[-1] else ""
    except ValueError:
        return "Mod blocked. The installation looks incomplete. Check the folder and edition, then retry."


def tracked(descriptor):
    return (descriptor is not None and (descriptor.id in _GUARDS or getattr(descriptor, "preload", None) is not None)
            and getattr(descriptor, "activation_strategy", None) == "loader_rename")


@dataclass(frozen=True)
class Review:
    name: str
    conflicts: tuple[tuple[str, str], ...] = ()
    reason: str = ""

    reviewed: bool = False
    restriction: str = ""
    player_bridge: bool = False

    def describe(self, docker=False):
        if self.restriction == _CLASSIC_ONLY:
            return translate_ui_phrase(_CLASSIC_ONLY)
        if self.restriction:
            detail = self._describe(docker) + " " if self.conflicts else (
                translate_ui_phrase("Docker image unverified.") + " " if docker else "")
            return detail + translate_ui_phrase(self.restriction)
        return self._describe(docker)

    def _describe(self, docker=False):
        if not self.conflicts:
            prefix = translate_ui_phrase("Docker image unverified.") + " " if docker else ""
            return prefix + translate_ui_phrase(self.reason)
        detail = ", ".join(translate_ui_phrase(label) for _, label in self.conflicts)
        if docker:
            return format_ui_phrase("Docker image unverified. Project files conflict with {mod} — {detail}.", mod=self.name, detail=detail)
        return format_ui_phrase("{mod} is incompatible with these server files — {detail}. Disable it or install a compatible package.", mod=self.name, detail=detail)


def _digest(root, relative, *, normalize=False):
    from .mod_runtime_state import ModRuntimeStateError, _read_stable_bounded_file
    file = _safe_path(root, PurePosixPath(relative), "Preload input", file=True)
    if file.lstat().st_nlink != 1:
        raise ValueError("Preload inputs must not be hard links.")
    data = _read_stable_bounded_file(file, 2 * 1024 * 1024, label="Preload input", error_type=ModRuntimeStateError)
    return hashlib.sha256(data.replace(b"\r\n", b"\n") if normalize else data).hexdigest()


# Destination-specific reviews stay separate from advisory manifest versions.
# Entries are complete file sets. Never combine matching files across profiles.
_TARGET_PROFILES = {
    "261223.2": {_BUYERS: (_BUYERS_261223,)},
}
_PACKAGE_PROFILES = {key: (files,) for key, files in _GUARDS.items()}
_PACKAGE_PROFILES[_BUYERS] += (_BUYERS_261223,)


def preload_update_warning(mods, target_version):
    """Check active loaders with a required destination profile before replacing Classic."""
    required = _TARGET_PROFILES.get(target_version, {})
    if not required:
        return ""
    for mod in mods:
        if not mod.active:
            continue
        descriptor = mod.api_descriptor
        names = (getattr(mod, "id", None), getattr(mod, "mod_id", None), getattr(descriptor, "id", None))
        key = next((name.casefold() for name in names if isinstance(name, str) and name.casefold() in required), None)
        if key is None:
            continue
        review = _inspect_source(descriptor, target_version=target_version) if getattr(descriptor, "id", None) == key else None
        if not review or not review.reviewed or review.restriction:
            return (f"Before updating Classic to {target_version}, update {_LABELS[key]} to a compatible "
                    "version or disable it in Mods. Your current package cannot be verified for this release.")
    return ""


def _inspect_source(descriptor, *, target_version=None):
    if not tracked(descriptor) or descriptor.id not in _GUARDS:
        return None
    name = _LABELS[descriptor.id]
    warning = "Preload unverified. This package has different or unreadable checks."
    # Missing or unreadable AutoMining inputs must also fail closed on Classic.
    unreviewed = Review(name, restriction=warning) if descriptor.id == _MINER else Review(name, reason=warning)
    if target_version is None and any(descriptor.id in rules for rules in _TARGET_PROFILES.values()):
        from .mod_evejs_compatibility import installed_evejs_version
        target_version = installed_evejs_version(descriptor.root)
    required = _TARGET_PROFILES.get(target_version, {}).get(descriptor.id)
    if required:
        unreviewed = Review(name, restriction=f"This package is not reviewed for EveJS {target_version}. "
                            f"Update {name} or leave it disabled before starting Game.")
    try:
        root = descriptor.root.resolve(strict=True)
        folder = descriptor.folder.relative_to(root)
        _safe_path(root, PurePosixPath(folder.as_posix()), "Mod folder")
        loader = resolve_loader_state(descriptor.folder, root=root).selected_path
        if not loader:
            return unreviewed
        guard = _MINING_GUARD
        guard_hash = _digest(root, (folder / guard).as_posix()) if descriptor.id == _MINER else None
        if guard_hash in (_PLAYER_BRIDGE[guard], _PROFILE_BRIDGE[guard]):
            # Compare exact bytes once per input, including the selected loader.
            actual = {guard: guard_hash}
            for path in _PLAYER_BRIDGE:
                if path != guard:
                    relative = folder / (loader.name if path == "loader.js" else path)
                    actual[path] = _digest(root, relative.as_posix())
            target = "server/src/services/mining/miningRuntime.js"
            if actual == _PROFILE_BRIDGE:
                spec = getattr(descriptor, "preload", None)
                if (spec is None or dict(spec.package) != actual
                        or any(len(row) != 1 or row[0][0] != target for row in spec.profiles)):
                    return unreviewed
                return Review(name, reason="Author file checks passed. Runtime activity is unconfirmed.",
                              reviewed=True, player_bridge=True)
            if actual not in _PLAYER_BRIDGES:
                return unreviewed
            try:
                supported = _digest(root, target) in _MINING_INPUTS
            except (OSError, ValueError, RuntimeError):
                return Review(name, restriction="Preload unverified. Required server files are missing or unreadable.",
                              reviewed=True, player_bridge=True)
            reason = "Preload unverified. File checks alone cannot confirm that this mod started."
            label = "miningRuntime.js (Game can start with AutoMining inactive)"
            return Review(name, () if supported else ((target, label),), reason,
                          reviewed=True, player_bridge=True)
        actual = {}
        for path in _GUARDS[descriptor.id]:
            relative = folder / (loader.name if path == "loader.js" else path)
            actual[path] = _digest(root, relative.as_posix())
        if actual not in (required or _PACKAGE_PROFILES[descriptor.id]):
            return unreviewed
    except (OSError, ValueError, RuntimeError):
        return unreviewed
    conflicts = []
    missing = False
    for path, refused, label in _REFUSALS[descriptor.id]:
        relative = "server/src/services/" + path
        try:
            if _digest(root, relative, normalize=True) == refused:
                conflicts.append((relative, label))
        except (OSError, ValueError, RuntimeError):
            missing = True
    reason = ("Preload unverified. Required server files are missing or unreadable." if missing else
              "Preload unverified. File checks alone cannot confirm that this mod started.")
    return Review(name, tuple(conflicts), reason, reviewed=True)

# Identify capabilities by the files consumed, independently of package and
# server versions. Do not mistake changed wallet profiles for a Market fix.
def _old_support(descriptor, source):
    def matches(path, expected):
        try:
            relative = descriptor.folder.relative_to(descriptor.root) / path
            return _digest(descriptor.root, relative.as_posix()) == expected
        except (OSError, ValueError, RuntimeError):
            return False

    if source.reviewed:
        return not source.player_bridge
    if descriptor.id == _MINER:
        return (matches("lib/miningCompatibility.js", _GUARDS[_MINER]["lib/miningCompatibility.js"])
                and matches("helper.js", "9cfd82bc5db0e8e599eea2b1663201fab3a85b7592b0f838fe0719d4329dfc63"))
    # The reviewed Native helper can replace the five Market files on first
    # install. The Docker recipe independently builds the old Market binary.
    if (matches("helper.js", "e29d3850669e8255dde90d438dde9f4494e8853163e90aab197817006e904fb3")
            and matches("lib/install.js", "27f8049100c322cdc594607c97f7b2d39299a5e4185201f047c5f7d7598578fb")):
        return True
    main_hash = "2d3235c978eabb1b982fda72ca06e7a643d3dd37773fc52354b93727c25854f2"
    if (matches("payload/native.json", "97f1c1367d74a02c786bbd1a80d0e8a5e71b7c815f93533de5fba1d741e4cde4")
            and matches("payload/native/2.bin", main_hash)):
        return True
    image = getattr(descriptor.docker, "image", None)
    if image is not None and image.service == "market":
        try:
            relative = image.source_directory.relative_to(descriptor.folder)
        except (AttributeError, ValueError):
            return False
        return matches(relative / "src/main.rs", main_hash)
    return False


def _legacy_review(descriptor, *, selected_lu=False):
    from dataclasses import replace
    from .lu_authors import lu_source_registration
    source = _inspect_source(descriptor)
    if is_buyers(descriptor):
        root = getattr(descriptor, "root", None) or getattr(descriptor, "evejs_root", None)
        restriction = buyers_restriction(root, selected_lu=selected_lu)
        if restriction:
            return replace(source or Review(_LABELS[_BUYERS]), restriction=restriction)
    if source is None:
        return None
    if descriptor.id == _MINER and (source.player_bridge or not source.reviewed):
        # The profile, package and files must continue to agree. A user
        # can replace a folder without changing its name or game version.
        from .lu_authors import native_selection
        incomplete = 'Mod blocked. The installation looks incomplete. Check the folder and edition, then retry.'
        try:
            detected = native_selection(descriptor.root)[-1]
        except ValueError:
            return replace(source, restriction=incomplete)
        if (selected_lu or lu_source_registration(str(descriptor.root))) and not detected:
            return replace(source, restriction=incomplete)
        if source.player_bridge or source.restriction:
            return source
        if detected:
            return replace(source, restriction="Preload unverified. This package has different or unreadable checks.")
    if not _old_support(descriptor, source):
        return source
    if not (source.conflicts or selected_lu or lu_source_registration(str(descriptor.root))):
        # A partial restore can leave only one edition marker. Apply the same
        # on-disk consistency check as startup before a known old helper or
        # Market image runs. This tells us nothing about an unseen image.
        from .lu_authors import native_selection
        try:
            detected = native_selection(descriptor.root)[-1]
        except ValueError:
            return replace(source, restriction='Mod blocked. The installation looks incomplete. Check the folder and edition, then retry.')
        if not detected:
            return source
    if descriptor.id == _BUYERS:
        reason = "NPC Market Buyers is blocked. This package cannot verify Living Universe wallet and Market safeguards before replacing Market. Leave it disabled or use a reviewed update."
    else:
        reason = "AutoMining is blocked. This package can leave mining inactive even when Game starts. Leave it disabled or use an update reviewed for Living Universe mining."
    return replace(source, restriction=reason)


def inspect_preload(descriptor, *, selected_lu=False):
    """Author checks may add a refusal, never override a protected review."""
    legacy = _legacy_review(descriptor, selected_lu=selected_lu)
    spec = getattr(descriptor, "preload", None)
    if spec is None or (legacy and (legacy.restriction or legacy.conflicts)):
        return legacy
    name = descriptor.display_name
    try:
        from .mod_api_manifest import read_api_manifest
        if read_api_manifest(descriptor.root, descriptor.folder) != descriptor:
            raise ValueError
        root = descriptor.root.resolve(strict=True)
        folder = descriptor.folder.relative_to(root)
        loader = resolve_loader_state(descriptor.folder, root=root).selected_path
        if not loader:
            raise ValueError
        for path, digest in spec.package:
            actual = loader.name if path == "loader.js" else path
            if _digest(root, (folder / actual).as_posix()) != digest:
                raise ValueError
    except (OSError, ValueError, RuntimeError):
        return Review(name, restriction=f"{name} package files differ from the author’s checks. Reinstall a matching package.")
    try:
        hashes = []
        for path, _ in spec.profiles[0]:
            hashes.append((path, _digest(root, path)))
    except (OSError, ValueError, RuntimeError):
        return Review(name, restriction=f"{name} could not check {path}. Check the selected server folder.")
    if tuple(hashes) not in spec.profiles:
        paths = ", ".join(path for path, _ in hashes)
        return Review(name, restriction=f"{name} is incompatible with this combination of server files ({paths}). "
                      "Disable the mod or install a compatible release.")
    return legacy or Review(name, reason="Author file checks passed. Runtime activity is unconfirmed.")


def require_safe_support(descriptor, *, docker=False, selected_lu=False):
    result = inspect_preload(descriptor, selected_lu=selected_lu)
    if result is not None and result.restriction:
        raise ValueError(result.describe(docker))


def require_safe_action(descriptor, action, *, docker=False, selected_lu=False):
    # Explicit cleanup, repair and transaction recovery remain available.
    # Initial prepare_update is reached after require_candidate. Recovery
    # may replay prepare_update to obtain the rollback handoff.
    if (action in {"install", "prepare_server_start", "prepare_profile", "apply_update"}
            or (action == "prepare_host" and is_buyers(descriptor))):
        require_safe_support(descriptor, docker=docker, selected_lu=selected_lu)



def active_reviews(mods, backend, *, selected_lu=False):
    key = "native" if backend == "native" else "docker"
    for mod in mods:
        if mod.valid and mod.active and key in mod.supported_backends:
            result = inspect_preload(review_subject(mod), selected_lu=selected_lu)
            if result is not None:
                yield result


def require_native(mods):
    issues = [r.describe() for r in active_reviews(mods, "native") if r.conflicts or r.restriction]
    if issues:
        raise ValueError("\n".join(issues))


def _project_bind(root, mounts, relative):
    """Only recognize a direct mapping back to this same reviewed file.

    Never open a source path obtained from Compose. Nested volumes shadow
    their parents. A different root, including another checkout, is unknown.
    """
    from .runtime.docker_compose import resolve_mount
    target = PurePosixPath("/app") / relative
    mount = resolve_mount(mounts, target.as_posix())
    if not mount or mount.type != "bind" or not mount.source:
        return False
    base = Path(mount.source)
    return (base.is_absolute() and ".." not in base.parts
            and base.joinpath(*target.relative_to(mount.target).parts) == root / relative)


def require_bound(descriptor, result, config, *, deployed):
    """Use only the freshly inspected local server's effective bind targets."""
    if result is None or not result.conflicts or config is None:
        return
    server = config.services.get("server")
    if server is None:
        return
    root = descriptor.root
    if deployed:
        # A local project can contain a loader that the service never sees.
        folder = descriptor.folder.relative_to(root)
        if not all(_project_bind(root, server.mounts, (folder / path).as_posix())
                   for path in (_PLAYER_BRIDGE if result.player_bridge else _GUARDS[descriptor.id])):
            return
    bound = tuple((path, label) for path, label in result.conflicts if _project_bind(root, server.mounts, path))
    if bound:
        raise ValueError(translate_ui_phrase("Docker server bind mount.") + " " + Review(result.name, bound).describe())


def require_candidate(descriptor, operation=None):
    """Called under the lifecycle lock, before install/image build or update."""
    result = inspect_preload(descriptor, selected_lu=getattr(operation, "living_universe", False))
    if result is not None and result.restriction:
        raise ValueError(result.describe(getattr(operation, "backend", "native") == "docker"))
    if result is None or not result.conflicts:
        return
    if operation is None or operation.backend == "native":
        raise ValueError(result.describe())
    factory = operation.docker_base_target_factory
    if not callable(factory):
        return
    from .runtime.docker_cli import DockerCommandRunner
    from .runtime.docker_compose import ComposeInspector
    target = factory()
    if target.project_directory != descriptor.root:
        raise ValueError(translate_ui_phrase("Refresh Mods after changing Docker projects."))
    inspector = ComposeInspector(DockerCommandRunner())
    if inspector.local_publication_endpoint(target):
        report = inspector.preflight(target)
        if report.ok:
            require_bound(descriptor, result, report.config, deployed=False)


def capture_docker_check(target, *, market_only=False, selected_lu=False):
    """Game-start worker hook. Do not run helpers or probe inside containers."""
    from .mod_manifest import scan_mods

    def current():
        return tuple(review_subject(m) for m in scan_mods(target.project_directory)
                     if m.active and m.valid and "docker" in m.supported_backends
                     and (is_buyers(m) or (not market_only and tracked(m.api_descriptor))))

    expected = current()
    if not expected:
        return None

    def check(config, inspector):
        if current() != expected:
            raise ValueError(translate_ui_phrase("Mod selection changed before Docker startup. Refresh Mods."))
        for descriptor in expected:
            result = inspect_preload(descriptor, selected_lu=selected_lu)
            if not market_only and config is not None and inspector.local_publication_endpoint(target):
                require_bound(descriptor, result, config, deployed=True)
            if result is not None and result.restriction:
                raise ValueError(result.describe(True))
    return check


def require_lu_market_isolation(root):
    """Check the current installation again, even if it had no mods at capture.

    A restore can bring back the Market component after removal of its loader.
    Allow inert package records and completed cleanup. Nothing here changes a
    mod, its recovery journal, a playthrough or an order.
    """
    import json
    from .living_universe import inspect_path
    from .mod_manifest import scan_mods
    from .mod_runtime_state import ModRuntimeStateError, _read_stable_bounded_file

    def unique(pairs):
        record = dict(pairs)
        if len(record) != len(pairs):
            raise ValueError
        return record

    root = Path(root)
    try:
        # Match the declared ID even if the package folder was renamed.
        for mod in scan_mods(root):
            if is_buyers(mod) or mod.path.name.casefold() == _BUYERS:
                if mod.active or not mod.valid:
                    raise ValueError
        prefix = ''
        for part in ('_local', _BUYERS, 'install'):
            prefix += part + '/'
            try:
                (root / prefix).lstat()
            except FileNotFoundError:
                return
            inspect_path(root, prefix, directory=True)
        for name in ('pending.json', 'active-update.json', 'receipt.json',
                     'docker-receipt.json', 'docker-update.json'):
            relative = prefix + name
            try:
                (root / relative).lstat()
            except FileNotFoundError:
                continue
            if name in ('pending.json', 'active-update.json'):
                raise ValueError
            path = inspect_path(root, relative)
            if path.lstat().st_nlink != 1:
                raise ValueError
            data = _read_stable_bounded_file(path, 1024 * 1024,
                label="Market registration", error_type=ModRuntimeStateError)
            record = json.loads(data.decode('utf-8-sig'), object_pairs_hook=unique)
            if not isinstance(record, dict):
                raise ValueError
            if name == 'receipt.json':
                if (type(record.get('schema')) is not int or record['schema'] not in (1, 2, 3)
                        or record.get('state') != 'restored'
                        or not isinstance(record.get('files'), list) or not record['files']):
                    raise ValueError
            elif type(record.get('schemaVersion')) is not int or record['schemaVersion'] != 1:
                raise ValueError
            elif name == 'docker-receipt.json':
                if record.get('state') != 'disabled' or record.get('modId') != _BUYERS:
                    raise ValueError
            elif record.get('state') not in ('committed', 'rolled_back'):
                raise ValueError
    except (OSError, ValueError, RuntimeError, TypeError):
        raise ValueError(translate_ui_phrase(_CLASSIC_ONLY)) from None
