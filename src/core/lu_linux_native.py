"""Launcher-owned Linux Native setup using the selected LU server and EVE files."""
from dataclasses import replace
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sys
import tomllib

from .linux_installation import LinuxInstallation, LinuxSetupError, file_sha256, read_json
from .linux_process import run_bounded
from .living_universe import CURRENT_MARKERS, inspect_installation, inspect_path
from .lu_installation import load_download, setup_environment

from .lu_compatibility import EVEJS_VERSIONS, supported
from .mod_evejs_compatibility import installed_evejs_version

VERSION = EVEJS_VERSIONS[0]
BUILD = 3724492
RECEIPT = "_local/lu-launcher-setup/linux-native.json"
FULL_INSTALL = "_local/lu-install/install.json"
MARKET = "externalservices/market-server/target/release/market-server"
STORE = "_local/gameStore"
BOOK = "externalservices/market-server/data/generated/market.sqlite"


def _require(ok, message):
    if not ok:
        raise LinuxSetupError(message)


def _source(root):
    from .lu_docker import COMPOSE_NAME
    from .evejs_compatibility import require_completed_evejs_setup
    _require(sys.platform == "linux" and root.is_absolute() and root.resolve() == root,
             "Select a local Linux Native LU folder.")
    _require(not os.path.lexists(root / COMPOSE_NAME), "This world is managed by Docker.")
    info = inspect_installation(str(root))
    _require(info.kind == "current" and not info.recovery_pending and
             installed_evejs_version(root) in EVEJS_VERSIONS, "This LU source is incomplete or needs recovery.")
    for path in (*CURRENT_MARKERS, "config/xeve.json", "server/index.js",
                 "tools/lu-update.js", "tools/lu-update/marketProgram.js",
                 "tools/lu-monitor/panel.js", "server/src/gameStore/startupSharedStore.js"):
        inspect_path(root, path)
    require_completed_evejs_setup(root)
    _check_data_paths(root)


def _check_data_paths(root):
    """Do not let a local configuration seed or open another world's book."""
    for path, section, key, expected in (
        ("tools/market-seed/config/market-seed.local.toml", "input", "static_data_dir", STORE + "/data"),
        ("tools/market-seed/config/market-seed.local.toml", "output", "database_path", BOOK),
        ("externalservices/market-server/config/market-server.local.toml", "storage", "database_path", BOOK),
    ):
        config = inspect_path(root, path)
        _require(config.stat().st_size <= 65536, "Unexpected LU Market configuration.")
        values = tomllib.loads(config.read_text(encoding="utf-8"))
        raw = values.get(section, {}).get(key)
        _require(isinstance(raw, str) and raw and not Path(raw).is_absolute()
                 and (config.parent.parent / raw).resolve() == root / expected,
                 "Market must use this LU world's local data.")


def binding_kind(root):
    """The first present record must validate. Never fall back after failure."""
    from . import lu_direct_record
    for name, kind in ((RECEIPT, "launcher"), (FULL_INSTALL, "lu-installer"),
                       (lu_direct_record.INSTALL, "lu-update"), (lu_direct_record.MANAGED, "lu-update")):
        if os.path.lexists(root / name):
            return kind
    return None


def has_binding(root):
    return binding_kind(root) is not None


def _validate_full_install(root):
    """The LU install tool records the original bundle, not the current TQ location."""
    from .lu_archive_review import _object
    from .lu_world_update import read_world_version
    record = inspect_path(root, FULL_INSTALL)
    with record.open("rb") as stream:
        raw = stream.read(16385)
    _require(len(raw) <= 16384, "The LU installer record is too large.")
    data = _object(raw)
    version = read_world_version(root)
    bundle = data.get("bundle")
    commit = data.get("sourceCommit")
    _require(data.get("schema") == "lu.full-install.v1" and type(bundle) is int
             and 0 < bundle <= version.bundle and version.lu and supported(version.evejs, version.world_data_level)
             and isinstance(commit, str) and re.fullmatch("[0-9a-fA-F]{40}", commit)
             and (bundle < version.bundle or (
                 commit.lower() == version.commit and data.get("luRelease") == version.lu
                 and data.get("evejsVersion") == version.evejs)),
             "The LU installer record does not match the installed release.")
    inspect_path(root, ".evejs-linux.conf")


def validate_binding(root):
    """A stock .conf, an incomplete wizard or a stray LU file never qualifies."""
    try:
        _source(root)
        kind = binding_kind(root)
        if kind == "launcher":
            # A damaged launcher-managed receipt must never fall back to another record.
            stamp = read_json(inspect_path(root, RECEIPT), limit=16384)
            _require(stamp.get("schema") == "orbit.lu-native.v1" and stamp.get("root") == str(root)
                     and stamp.get("version") == installed_evejs_version(root) and stamp.get("build") == BUILD
                     and stamp.get("config") == file_sha256(inspect_path(root, ".evejs-linux.conf"))
                     and stamp.get("ca") == file_sha256(inspect_path(root, "_local/certs/xmpp-ca-cert.pem")),
                     "The Linux Native setup no longer matches this world.")
        elif kind == "lu-installer":
            _validate_full_install(root)
            inspect_path(root, "_local/certs/xmpp-ca-cert.pem")
        else:
            from .lu_direct_record import verify_files
            _require(kind == "lu-update", "This release needs a verified Living Universe Linux setup.")
            verify_files(root)
            inspect_path(root, ".evejs-linux.conf")
            inspect_path(root, "_local/certs/xmpp-ca-cert.pem")
        _require(read_json(inspect_path(root, STORE + "/manifest.json"), limit=8*1024**2).get("clientBuild") == BUILD,
                 "The LU static data is for another client build.")
        inspect_path(root, STORE + "/data", directory=True)
        inspect_path(root, "_local/certs/xmpp-ca-key.pem")
        for path in (STORE + "/gamestore.sqlite", BOOK):
            _require(inspect_path(root, path).stat().st_size > 0, "The LU world needs recovery.")
    except (OSError, ValueError, AttributeError) as error:
        raise LinuxSetupError("Living Universe requires a completed LU Native setup. "
                              "Check this world’s client and server paths. " + str(error)) from error


def _cached_lu_market(installation):
    """Recognize the direct LU Linux installer's source-keyed Market runtime."""
    from .lu_archive_review import _object
    from src.updater.linux_package import validate_executable
    root = installation.root
    message = ("No verified Linux Market matches this LU world. In Linux maintenance, "
               "choose Build Market, then try again.")
    _require(sys.platform == "linux" and binding_kind(root) in ("lu-installer", "lu-update"), message)
    try:
        inspect_path(root.parent, ".evejs-linux-runtime", directory=True)
        _, digest, cache = installation.market_source_identity()
        relative = cache.relative_to(root.parent) / "market-builds" / digest.lower()
        # Derive paths from the selected root and sources, never from the receipt.
        path = inspect_path(root.parent, str(relative / "build.json"))
        binary = inspect_path(root.parent, str(relative / "market-server"))
        _require(path.stat().st_nlink == binary.stat().st_nlink == 1, message)
        for item in (path, binary, path.parent, path.parent.parent, cache, cache.parent):
            # Never execute from a cache another account can replace.
            info = item.stat()
            _require(info.st_uid == os.getuid() and not info.st_mode & 0o022, message)
        with path.open("rb") as stream:
            raw = stream.read(65537)
        _require(len(raw) <= 65536, message)
        record = _object(raw)
        _require(record.get("schema") == "evejs-linux-market-runtime/1"
                 and record.get("repo") == str(root)
                 and record.get("evejsVersion") == installation.version
                 and record.get("mode") == "integrated-lu"
                 and record.get("marketProfile") == f"direct-lu-dev-v{installation.version}-market"
                 and str(record.get("sourceDigest", "")).upper() == digest
                 and record.get("binary") == str(binary)
                 and os.access(binary, os.X_OK), message)
        validate_executable(binary)
        actual = file_sha256(binary)
        _require(str(record.get("binarySha256", "")).lower() == actual, message)
        native = root / MARKET
        if os.path.lexists(native):
            _require(file_sha256(inspect_path(root, MARKET)) == actual, message)
        return binary
    except (OSError, ValueError, RecursionError) as error:
        raise LinuxSetupError(message) from error


def market_binary(installation):
    """Prefer a native LU receipt. A broken receipt never authorizes fallback."""
    from src.updater.linux_package import validate_executable
    root = installation.root
    receipt = MARKET + ".lu-build.json"
    if not os.path.lexists(root / receipt):
        return _cached_lu_market(installation)
    try:
        binary = inspect_path(root, MARKET)
        record_path = inspect_path(root, receipt)
    except FileNotFoundError as error:
        raise LinuxSetupError("The verified LU Market build is missing. In the launcher, open Linux maintenance "
                              "and choose Build Market, then try again.") from error
    record = read_json(record_path)
    _, digest, _ = installation.market_source_identity()
    _require(record.get("schema") == "lu.market-build.v1" and record.get("platform") == "linux"
             and record.get("repo") == str(root) and record.get("evejsVersion") == installation.version
             and record.get("binary") == str(binary) and record.get("sourceDigest") == digest
             and record.get("binarySha256") == file_sha256(binary)
             and os.access(binary, os.X_OK), "Rebuild Market from the selected LU sources.")
    validate_executable(binary)
    return binary


def _node(installation, env):
    node = installation.node
    selected = shutil.which("node", path=env["PATH"])
    _require(selected and Path(selected).resolve() == node, "The selected Node executable differs from this installation.")
    version = run_bounded([str(node), "--version"], cwd=installation.root, env=env, timeout=10)
    match = re.fullmatch(r"v26\.(\d+)\.(\d+)", version.strip())
    _require(match and tuple(map(int, match.groups())) >= (13, 1), "LU needs Node.js 26.13.1 or later in the 26.x series.")
    return str(node)


def _donor(inputs):
    from .linux_client import require_client_trust, require_client_patches
    from .linux_client_files import require_lu_blue
    from .lu_inputs import require_separate_client
    from .evejs_compatibility import require_completed_evejs_setup
    _require(sys.platform == "linux" and Path(inputs.client_path).is_absolute(),
             "Select a separate prepared EVE client or create a copy from extracted files.")
    donor = LinuxInstallation.load(inputs.client_path)
    _require(donor.version in EVEJS_VERSIONS and donor.build == BUILD and
             (inspect_installation(str(donor.root)).kind == "stock" or
              (inputs.reuse and donor.root == Path(inputs.reuse.root) and has_binding(donor.root))),
             "Choose a separate LU client with EVE build 3724492.")
    require_completed_evejs_setup(donor.root)
    require_separate_client(donor.client, inputs)
    from .lu_client_guard import check_client
    check_client(donor.client, str(BUILD), donor.cache)
    require_lu_blue(donor.client)
    require_client_trust(donor)
    require_client_patches(donor)
    for name in ("xmpp-ca-cert.pem", "xmpp-ca-key.pem"):
        inspect_path(donor.root, "_local/certs/" + name)
    env = donor.server_environment()
    _node(donor, env)
    for name in ("python3", "npm", "cargo", "cc", "make"):
        _require(shutil.which(name, path=env["PATH"]), f"Install {name} before preparing LU Native.")
    return donor


def _check_ca(i, donor, env):
    builder = inspect_path(i.root, "tools/ClientSETUP/scripts/build-gateway-cert.js")
    certs = donor.root / "_local/certs"
    try:
        _run([i.node, builder, "--ca-only", "--check-only", "--ca-cert", certs/"xmpp-ca-cert.pem",
              "--ca-key", certs/"xmpp-ca-key.pem"], i.root, env, 25)
    except RuntimeError as error:
        raise LinuxSetupError("The dedicated client's local CA failed EveJS validation. "
                              "Prepare a fresh client copy in the launcher first.") from error


def check_inputs(inputs):
    from .lu_inputs import SetupCheck
    try:
        _donor(inputs)
        return SetupCheck(True, "Dedicated Linux client verified.")
    except (ValueError, RuntimeError, OSError) as exc:
        return SetupCheck(False, str(exc)[:500])


def _write(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _client_config(i):
    values = dict(EVEJS_REPO=i.root, EVEJS_VERSION=i.version, TQ_PATH=i.client,
                  CACHE_ROOT=i.cache, PROTON_BIN=i.proton, PROTON_PREFIX=i.prefix,
                  STEAM_ROOT=i.steam, NODE_BIN=i.node, SUPPORTED_BUILD=i.build,
                  EVEJS_CDN_PORT=i.cdn_port, EVEJS_PLATFORM_MODE=i.platform_mode)
    _require(all(not any(c in str(v) for c in "\r\n\x00") for v in values.values()),
             "Invalid path in the prepared Linux installation.")
    return "".join(f"{key}={shlex.quote(str(value))}\n" for key,value in values.items()).encode()


def _run(args, directory, env, timeout=1800):
    return run_bounded([str(v) for v in args], cwd=directory, env=env, timeout=timeout, limit=4*1024**2)


def _fresh_data(i, donor, env, progress):
    from .linux_static_data import prepare_world_data
    prepare_world_data(i, donor, env, progress)


def build_lu_market(i, env):
    # Same builder as LU's Dockerfile. It also checks the SQLite writer capability.
    script = """const m=require('./tools/lu-update/marketProgram');
    m.buildNativeMarket(process.cwd(),{onOutput:s=>process.stdout.write(s)}).then(r=>{
      if(!r.ok){console.error(r.message);process.exitCode=1}
    })"""
    env = dict(env)
    for key in ("RUSTC_WRAPPER","RUSTC_WORKSPACE_WRAPPER","RUSTFLAGS","CARGO_ENCODED_RUSTFLAGS","CARGO_TARGET_DIR"):
        env.pop(key, None)
    _run([_node(i, env), "-e", script], i.root, env, 3600)
    return market_binary(i)


def setup(root, inputs, progress):
    if os.path.lexists(root / RECEIPT):
        validate_binding(root)
    from .linux_client import client_launch_lock
    from .linux_maintenance import assert_maintenance_stopped, LinuxMaintenanceRequest, LinuxMaintenanceAction
    from .mod_lifecycle_lock import acquire_mod_lifecycle_lease
    from .lu_docker import _setup_lock
    _source(root)
    with _setup_lock(root), acquire_mod_lifecycle_lease(root), client_launch_lock(timeout_seconds=1):
        assert_maintenance_stopped(LinuxMaintenanceRequest(LinuxMaintenanceAction.UPDATE, root))
        donor = _donor(inputs)
        return _prepare(root, donor, progress)


def _prepare(root, donor, progress):
    if os.path.lexists(root / RECEIPT):
        validate_binding(root)
    from .lu_docker import _prepare_proton_ca, DockerClient
    from .linux_client import require_client_trust, require_client_patches
    from .native_config_preflight import validate_native_server_config
    from .lu_installation import PACKAGE_SOURCE
    _source(root)
    receipt = load_download(root)
    from .lu_setup_pair import generated_inputs, require_pair
    require_pair(root, donor.client)
    generated_inputs(root)
    _require(receipt.source != PACKAGE_SOURCE or receipt.package_sha256_verified,
             "Use the LU package with its matching checksum file.")
    for source in (donor.root, donor.client, donor.cache, donor.prefix):
        _require(not root.is_relative_to(source) and not source.is_relative_to(root),
                 "Choose a separate folder for the LU world.")
    i = replace(donor, root=root, version=installed_evejs_version(root))
    if os.path.lexists(root / RECEIPT):
        existing = LinuxInstallation.load(root)
        _require(existing == i, "This LU world already belongs to another client.")
        require_client_patches(existing)
        require_client_trust(existing)
        existing.verified_market_binary()
        return
    from .mod_lifecycle_lock import LOCK_RELATIVE_PATH
    local = inspect_path(root, "_local", directory=True)
    _require(all(p == root / LOCK_RELATIVE_PATH for p in local.iterdir()),
             "Existing world or incomplete setup detected. Select a fresh LU destination.")
    for path in (".evejs-linux.conf", ".evejs-linux-tools",
                 "externalservices/market-server/target", "server/node_modules"):
        _require(not os.path.lexists(root / path), "Use a fresh LU folder. Existing setup or world files were left untouched.")
    for name in ("externalservices/market-server/config/market-server.local.toml",
                 "tools/market-seed/config/market-seed.local.toml", "server/package-lock.json",
                 "tools/DatabaseCreator/database-creator.js", "tools/market-seed/Cargo.lock"):
        inspect_path(root, name)
    env = setup_environment(root, i.server_environment())
    for key in ("RUSTC_WRAPPER","RUSTC_WORKSPACE_WRAPPER","RUSTFLAGS","CARGO_ENCODED_RUSTFLAGS","CARGO_TARGET_DIR"):
        env.pop(key, None)
    node = _node(i, env)
    require_client_patches(i)
    progress("Installing LU server dependencies…")
    from .linux_static_data import install_node_dependencies
    install_node_dependencies(i, env)
    _check_ca(i, donor, env)
    checked = validate_native_server_config(root, env=env)
    _require(checked.supported and checked.valid is True, checked.message)
    progress("Building and verifying the LU Market…")
    build_lu_market(i, env)
    _fresh_data(i, donor, env, progress)
    _run([node, "server/src/gameStore/startupSharedStore.js", root/STORE/"gamestore.sqlite"], root, env)
    _run([node, "tools/moon-data/generate-moon-composition-pack.js", "--if-missing",
          "--out", root/STORE/"moon-compositions.json"], root, dict(env, EVEJS_GAMESTORE_DATA_DIR=str(root/STORE/"data")))
    from .public_install import check_market, digest
    _require(digest(root/BOOK) == check_market(root), "The Standard Market has changed.")
    for path in (BOOK, STORE + "/gamestore.sqlite"):
        _require(inspect_path(root, path).stat().st_size > 0, "LU setup did not initialize both databases.")
    # Keep secrets out of the installation during dependency/build steps.
    _source(root)
    require_client_trust(donor)
    (local / "certs").mkdir(mode=0o700)
    _prepare_proton_ca(root, DockerClient(i.client, donor.root, i.cdn_port))
    _check_ca(i, i, env)
    require_client_trust(i)
    i.client_endpoints()
    market_binary(i)
    _write(root/".evejs-linux.conf", _client_config(i))
    stamp = dict(schema="orbit.lu-native.v1", root=str(root), version=i.version, build=BUILD,
                 config=file_sha256(root/".evejs-linux.conf"), ca=file_sha256(root/"_local/certs/xmpp-ca-cert.pem"))
    (root/RECEIPT).parent.mkdir(mode=0o700, exist_ok=True)
    _write(root/RECEIPT, json.dumps(stamp).encode())
    _require(LinuxInstallation.load(root) == i, "Linux Native LU registration failed.")
