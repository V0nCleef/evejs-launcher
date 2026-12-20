"""Private LU Native setup. Use Linux Setup for the independent Proton client
and data tools. Only LU builds the server, Market and a new world's databases.
"""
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

VERSION = "261130.2"
BUILD = 3724492
RECEIPT = "_local/lu-launcher-setup/linux-native.json"
FULL_INSTALL = "_local/lu-install/install.json"
# Written by LU's own update tool (tools/lu-update/fullTree.js) for a folder it installed or
# updated in place, e.g. a Linux Setup world that LU was laid over. Linux Setup's LU compat reads
# the same pair. Both files are required; neither is ever written by this launcher.
DIRECT_INSTALL = "_local/living-universe-direct-deploy/install.json"
DIRECT_MANAGED = "_local/living-universe-direct-deploy/managed-install.json"
_DIRECT_CORE = ("server/src/config/schema/xeve.js", "server/src/space/npc/ambientTraffic/livingUniverseState.js",
                "tools/lu-update.js", "config/version.json", "server/index.js")
DIRECT_FILES_CHANGED = "An LU file differs from the record of LU's update tool: "
PREFLIGHT = "evejs-linux-client-preflight.py"
STATIC = "evejs-linux-static-data.py"
MARKET = "externalservices/market-server/target/release/market-server"
STORE = "_local/gameStore"
BOOK = "externalservices/market-server/data/generated/market.sqlite"
DEFAULT_SEED = "lu-standard"


def _require(ok, message):
    if not ok:
        raise LinuxSetupError(message)


def _source(root):
    from .mod_evejs_compatibility import installed_evejs_version
    from .lu_docker import COMPOSE_NAME
    from .evejs_compatibility import require_completed_evejs_setup
    _require(sys.platform == "linux" and root.is_absolute() and root.resolve() == root,
             "Select a local Linux Native LU folder.")
    _require(not os.path.lexists(root / COMPOSE_NAME), "This world is managed by Docker.")
    info = inspect_installation(str(root))
    _require(info.kind == "current" and not info.recovery_pending and
             installed_evejs_version(root) == VERSION, "This LU source is incomplete or needs recovery.")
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


def _helper(root, name):
    from .linux_maintenance import SETUP_TOOL_HASHES
    path = inspect_path(root, ".evejs-linux-tools/" + name)
    _require(file_sha256(path) == SETUP_TOOL_HASHES[name], "Recheck the original Linux Setup v1.23 tools.")
    return path


def has_binding(root):
    """Route every kind of LU record to LU validation, even if a record is broken."""
    return any(os.path.lexists(root / path) for path in (RECEIPT, FULL_INSTALL, DIRECT_INSTALL, DIRECT_MANAGED))


def binding_kind(root):
    """The record that decides. A present but damaged record never falls back to another one."""
    if os.path.lexists(root / RECEIPT):
        return "launcher"
    if os.path.lexists(root / FULL_INSTALL):
        return "lu-installer"
    if os.path.lexists(root / DIRECT_INSTALL) or os.path.lexists(root / DIRECT_MANAGED):
        return "lu-update"
    return None


def _bounded_object(root, relative, limit):
    from .lu_archive_review import _object
    with inspect_path(root, relative).open("rb") as stream:
        raw = stream.read(limit + 1)
    _require(len(raw) <= limit, DIRECT_RECORD_MISMATCH)
    return _object(raw)


DIRECT_RECORD_MISMATCH = "The install record of LU's update tool does not match this folder."


def direct_deploy_entries(root):
    """Check the receipt pair of LU's update tool against this folder. Reads small JSON files only."""
    try:
        return _direct_deploy_entries(root)
    except LinuxSetupError:
        raise
    except (OSError, ValueError, AttributeError, TypeError) as error:
        raise LinuxSetupError(DIRECT_RECORD_MISMATCH) from error


def _direct_deploy_entries(root):
    import hashlib
    from .lu_world_update import read_world_version
    mismatch = DIRECT_RECORD_MISMATCH
    deployment = _bounded_object(root, DIRECT_INSTALL, 16384)
    managed = _bounded_object(root, DIRECT_MANAGED, 32 * 1024 ** 2)
    version = read_world_version(root)
    source = deployment.get("source")
    commit = source.get("candidateCommit") if isinstance(source, dict) else None
    recorded = deployment.get("playableRoot")
    _require(deployment.get("schema") == "living-universe-direct-deployment/2"
             and managed.get("schema") == "living-universe-direct-managed-install/2"
             and isinstance(commit, str) and re.fullmatch("[0-9a-f]{40}", commit)
             and managed.get("sourceCommit") == commit
             and isinstance(recorded, str) and Path(recorded).is_absolute()
             and Path(recorded).resolve() == root
             and deployment.get("evejsVersion") == VERSION and version.evejs == VERSION
             and version.lu and type(version.bundle) is int and version.bundle > 0
             and version.commit == commit, mismatch)
    files = managed.get("files")
    _require(type(files) is list and files and type(managed.get("fileCount")) is int
             and managed["fileCount"] == len(files), mismatch)
    entries, seen, lines = [], set(), []
    for item in files:
        _require(type(item) is dict, mismatch)
        rel, kind = item.get("path"), item.get("kind")
        parts = rel.split("/") if isinstance(rel, str) else ()
        _require(isinstance(rel, str) and rel.isprintable() and len(rel) <= 1024 and "\\" not in rel
                 and parts and all(part not in ("", ".", "..") for part in parts)
                 and rel not in seen, mismatch)
        seen.add(rel)
        if kind == "managed":
            size, sha = item.get("size"), item.get("sha256")
            _require(type(size) is int and size >= 0 and isinstance(sha, str)
                     and re.fullmatch("[0-9a-fA-F]{64}", sha), mismatch)
            entries.append((rel, size, sha.lower()))
            lines.append(f"{rel}\0{sha}\n")
        elif kind == "seeded-operator-config":
            entries.append((rel, None, None))
            lines.append(f"{rel}\0config\n")
        else:
            raise LinuxSetupError(mismatch)
    digest = managed.get("sourceTreeSha256")
    _require(isinstance(digest, str)
             and hashlib.sha256("".join(lines).encode("utf-8")).hexdigest() == digest.lower(), mismatch)
    core = {rel for rel, size, _ in entries if size is not None}
    _require(all(path in core for path in _DIRECT_CORE), mismatch)
    return entries


def verify_direct_deploy_files(root, *, hashes=False):
    """Every listed file is present with its recorded size; with hashes, also its sha256. Read-only."""
    import stat
    for rel, size, sha in direct_deploy_entries(root):
        try:
            path = inspect_path(root, rel)
            info = path.lstat()
            ok = stat.S_ISREG(info.st_mode) and (size is None or (
                info.st_size == size and (not hashes or file_sha256(path) == sha)))
        except (OSError, ValueError):
            ok = False
        if not ok:
            raise LinuxSetupError(DIRECT_FILES_CHANGED + rel)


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
             and 0 < bundle <= version.bundle and version.lu and version.evejs == VERSION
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
                     and stamp.get("version") == VERSION and stamp.get("build") == BUILD
                     and stamp.get("config") == file_sha256(inspect_path(root, ".evejs-linux.conf"))
                     and stamp.get("ca") == file_sha256(inspect_path(root, "_local/certs/xmpp-ca-cert.pem")),
                     "The Linux Native setup no longer matches this world.")
        elif kind == "lu-installer":
            _validate_full_install(root)
            inspect_path(root, "_local/certs/xmpp-ca-cert.pem")
        else:
            # LU's update tool: its receipt pair must name this folder, the installed LU stamp and
            # every listed file at its recorded size. Content hashes are checked when linking.
            _require(kind == "lu-update", "No LU install record.")
            verify_direct_deploy_files(root)
            inspect_path(root, ".evejs-linux.conf")
            inspect_path(root, "_local/certs/xmpp-ca-cert.pem")
        _helper(root, PREFLIGHT)
        _require(read_json(inspect_path(root, STORE + "/manifest.json"), limit=8*1024**2).get("clientBuild") == BUILD,
                 "The LU static data is for another client build.")
        inspect_path(root, STORE + "/data", directory=True)
        inspect_path(root, "_local/certs/xmpp-ca-key.pem")
        for path in (STORE + "/gamestore.sqlite", BOOK):
            _require(inspect_path(root, path).stat().st_size > 0, "The LU world needs recovery.")
    except (OSError, ValueError, AttributeError) as error:
        raise LinuxSetupError("Living Universe requires a completed LU Native setup. "
                              "A stock Linux Setup alone cannot prepare this world. " + str(error)) from error


def market_binary(installation):
    """Accept only LU's own source- and binary-bound Linux build record."""
    from src.updater.linux_package import validate_executable
    root = installation.root
    try:
        binary = inspect_path(root, MARKET)
        record_path = inspect_path(root, MARKET + ".lu-build.json")
    except FileNotFoundError as error:
        # Never start another Market build. Name LU's own builder; it writes only the binary
        # and this record, and runs only when asked.
        raise LinuxSetupError("This LU folder has no Market built by LU. Build it with LU's update tool "
                              "(node tools/lu-update.js build-market) or Linux maintenance > Build Market, "
                              "then start again.") from error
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
    _require(selected and Path(selected).resolve() == node, "Linux Setup selected a different Node executable.")
    version = run_bounded([str(node), "--version"], cwd=installation.root, env=env, timeout=10)
    match = re.fullmatch(r"v26\.(\d+)\.(\d+)", version.strip())
    _require(match and tuple(map(int, match.groups())) >= (13, 1), "LU needs Node.js 26.13.1 or later in the 26.x series.")
    return str(node)


def _donor(inputs):
    from .linux_client import require_client_trust, require_client_patches
    from .lu_inputs import require_separate_client
    from .evejs_compatibility import require_completed_evejs_setup
    _require(sys.platform == "linux" and Path(inputs.client_path).is_absolute(),
             "Choose a separate client prepared by Linux Setup v1.23.")
    donor = LinuxInstallation.load(inputs.client_path)
    _require(donor.version == VERSION and donor.build == BUILD and
             (inspect_installation(str(donor.root)).kind == "stock" or
              (inputs.reuse and donor.root == Path(inputs.reuse.root) and has_binding(donor.root))),
             "Use a separate stock 261130.2 Linux Setup with client 3724492.")
    require_completed_evejs_setup(donor.root)
    require_separate_client(donor.client, inputs)
    from .lu_client_guard import check_client
    check_client(donor.client, str(BUILD), donor.cache)
    require_client_trust(donor)
    require_client_patches(donor)
    _helper(donor.root, PREFLIGHT)
    for name in ("xmpp-ca-cert.pem", "xmpp-ca-key.pem"):
        inspect_path(donor.root, "_local/certs/" + name)
    env = donor.server_environment()
    _node(donor, env)
    for name in ("python3", "npm", "cargo", "cc"):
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
                              "Repair the dedicated client with Linux Setup first.") from error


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
    from .linux_maintenance import download_setup_bundle
    root = i.root
    node = str(i.node)
    progress("Preparing static data with EveJS Linux Setup…")
    static = donor.root / ".evejs-linux-tools" / STATIC
    runner = static.parent / "winpy-runner.py"
    if static.exists() and runner.is_file():
        static = _helper(donor.root, STATIC)
        from .linux_maintenance import SETUP_TOOL_HASHES
        _require(not runner.is_symlink() and file_sha256(runner) == SETUP_TOOL_HASHES["tools/winpy-runner.py"],
                 "Repair the Linux Setup data tools first.")
    else:
        static = download_setup_bundle() / STATIC
    records = donor.root / "_local/client-records" / str(BUILD)
    args = ["python3", static, "prepare", "--repo", root, "--node", node,
            "--supported-build", BUILD, "--proton", i.proton, "--prefix", i.prefix,
            "--steam-root", i.steam, "--cache-root", i.cache, "--shell"]
    if records.is_dir():
        args.extend(["--client-records", records])
    output = _run(args, root, env)
    # Parse the official helper's assignments as data. Never evaluate shell text.
    from .linux_installation import _assignment_value
    values = {}
    for line in output.splitlines():
        key, sep, value = line.partition("=")
        if sep and key in ("SDE_DIR","SDE_BUILD","SDE_URL","CLIENT_RECORDS_BUILD","CLIENT_RECORDS_DIR"):
            _require(key not in values, "Ambiguous Linux Setup data.")
            values[key] = _assignment_value(value)
    _require(values.get("SDE_BUILD") == values.get("CLIENT_RECORDS_BUILD") == str(BUILD)
             and all(Path(values.get(k,"")).is_absolute() and Path(values[k]).is_dir()
                     for k in ("SDE_DIR","CLIENT_RECORDS_DIR")) and values.get("SDE_URL"),
             "The Linux Setup static data does not match the LU client build.")
    store = root / STORE
    _run([node, "--max-old-space-size=8192", "tools/DatabaseCreator/database-creator.js",
          "--sde-dir", values["SDE_DIR"], "--out", store/"data", "--build", BUILD,
          "--sde-url", values["SDE_URL"], "--client-build", BUILD,
          "--client-records", values["CLIENT_RECORDS_DIR"]], root, env)
    _require(read_json(store/"manifest.json", limit=8*1024**2).get("clientBuild") == BUILD,
             "LU static data validation failed.")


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


def _settle_market(root, i, env, choice, progress, apply=None):
    """The default keeps the Standard Market check as it was. Another seed replaces the book, never the check."""
    from .public_install import check_market, digest
    expected = check_market(root)
    if choice == DEFAULT_SEED:
        _require(digest(root/BOOK) == expected, "The Standard Market has changed.")
        return
    from . import lu_market_seed
    (apply or lu_market_seed.apply)(root, env, choice, progress, market_binary=market_binary(i), standard_sha256=expected)


def setup(root, inputs, progress, market_seed=None):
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
        return _prepare(root, donor, progress, market_seed or getattr(inputs, "market_seed", DEFAULT_SEED))


def _prepare(root, donor, progress, market_seed=DEFAULT_SEED):
    if os.path.lexists(root / RECEIPT):
        validate_binding(root)
    from . import lu_market_seed
    _require(market_seed == DEFAULT_SEED or market_seed in lu_market_seed.PROFILES, "Select a supported Market seed.")
    lu_market_seed.require_ready(root, market_seed, donor.server_environment().get("PATH"))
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
    i = replace(donor, root=root)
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
    (root/".evejs-linux-tools").mkdir(mode=0o700)
    _write(root/".evejs-linux-tools"/PREFLIGHT, _helper(donor.root, PREFLIGHT).read_bytes())
    require_client_patches(i)
    progress("Installing LU server dependencies…")
    _run(["npm", "ci", "--omit=dev", "--no-audit", "--no-fund"], root/"server", env)
    _check_ca(i, donor, env)
    checked = validate_native_server_config(root, env=env)
    _require(checked.supported and checked.valid is True, checked.message)
    progress("Building and verifying the LU Market…")
    build_lu_market(i, env)
    _fresh_data(i, donor, env, progress)
    _run([node, "server/src/gameStore/startupSharedStore.js", root/STORE/"gamestore.sqlite"], root, env)
    _run([node, "tools/moon-data/generate-moon-composition-pack.js", "--if-missing",
          "--out", root/STORE/"moon-compositions.json"], root, dict(env, EVEJS_GAMESTORE_DATA_DIR=str(root/STORE/"data")))
    _settle_market(root, i, env, market_seed, progress)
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
    stamp = dict(schema="orbit.lu-native.v1", root=str(root), version=VERSION, build=BUILD,
                 config=file_sha256(root/".evejs-linux.conf"), ca=file_sha256(root/"_local/certs/xmpp-ca-cert.pem"))
    (root/RECEIPT).parent.mkdir(mode=0o700, exist_ok=True)
    _write(root/RECEIPT, json.dumps(stamp).encode())
    _require(LinuxInstallation.load(root) == i, "Linux Native LU registration failed.")
