"""Prepare an isolated, launcher-managed Docker world from the official LU source."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import socket

from .host import IS_LINUX
from . import lu_docker_sandbox as sandbox
from . import lu_docker_records as records
from .client_copy import COPY_MARKER, require_windows_docker_copy, trust_copied_client
from .lu_inputs import SetupCheck, check_install_inputs, require_separate_client
from .lu_installation import _check_plain, load_download, same_directory
from .runtime.docker_cli import DockerCommandError, DockerCommandRunner
from .runtime.docker_compose import ComposeInspector, ComposeTarget
from .runtime.endpoints import probe_http_health, probe_endpoint

COMPOSE_NAME = "compose.lu-public.json"
# Give slow migrated worlds time to preload. Compose can return immediately
# on an unhealthy result, even if --wait-timeout has not elapsed.
BOOT_WAIT_SECONDS = 1200
DATA_ROOT = "/var/lib/evejs"
SERVICES = ("init", "market-tools", "content-tools", "maintenance", "market", "server")


@dataclass(frozen=True)
class DockerClient:
    path: Path
    setup_root: Path | None = None
    cdn_port: int = 443


def docker_client(inputs) -> DockerClient:
    if IS_LINUX:
        from .linux_installation import LinuxInstallation
        from .linux_client import require_client_patches, require_client_trust
        from .linux_client_files import require_lu_blue
        installation = LinuxInstallation.load(inputs.client_path)
        require_separate_client(installation.client, inputs)
        from .lu_client_guard import check_client
        from .lu_setup_pair import BUILD
        check_client(installation.client, BUILD, installation.cache)
        require_lu_blue(installation.client)
        require_client_patches(installation)
        require_client_trust(installation)
        return DockerClient(installation.client, installation.root, installation.cdn_port)

    from .discovery import resolve_client_tq_path
    result = check_install_inputs(inputs, require_node=False)
    if not result.ok:
        raise ValueError(result.message)
    client = resolve_client_tq_path(inputs.client_path)
    from .lu_setup_pair import client_build, BUILD, check_windows_docker
    if client_build(client) == BUILD:
        try:
            check_windows_docker(client)
        except ValueError as error:
            if inputs.reuse is not None:
                raise
            from .stock_client_3724492 import _SETUP_MESSAGE
            reason = str(error).removesuffix(_SETUP_MESSAGE).strip()
            raise ValueError(f"{reason} For fresh EVE files, choose a New LU client folder "
                             "and click Check files again. The launcher will prepare a separate copy.") from error
    elif (client.parent / COPY_MARKER).is_file():
        require_windows_docker_copy(client)
    from configparser import ConfigParser
    config = ConfigParser(interpolation=None)
    config.read_string((client / "start.ini").read_text(encoding="utf-8-sig"))
    if config.get("main", "server", fallback="") != "127.0.0.1" or config.get("main", "cryptopack", fallback="") != "Placebo":
        raise ValueError("Choose a copied client already prepared for local EveJS.")
    return DockerClient(client)


def _require_local_docker(runner, root):
    endpoint = os.environ.get("DOCKER_HOST", "")
    if not endpoint or os.environ.get("DOCKER_CONTEXT"):
        endpoint = runner.run(("context", "inspect", "--format",
                               '{{(index .Endpoints "docker").Host}}'), cwd=root).stdout.strip()
    if not endpoint.startswith(("npipe://", "unix://")):
        raise ValueError("Select a local Docker context before setting up Living Universe.")
    platform = runner.run(("version", "--format", "{{.Server.Os}}"), cwd=root).stdout.strip()
    if platform != "linux":
        raise ValueError("Start Docker with a Linux container engine.")
    runner.run(("compose", "version"), cwd=root)


def check_docker_inputs(inputs) -> SetupCheck:
    try:
        if not inputs.client_path:
            raise ValueError("Choose a prepared Proton client setup folder." if IS_LINUX else
                             "Choose a separate EVE client copy prepared for local EveJS.")
        docker_client(inputs)
        if not IS_LINUX:
            records.windows_python()
        _require_local_docker(DockerCommandRunner(), Path.home())
        return SetupCheck(True, "Docker and the copied EVE client are ready for setup.")
    except (OSError, ValueError, RuntimeError) as error:
        return SetupCheck(False, str(error)[:500])


_LU_102_RECIPE = "71f7d7b44edf2cd160e8128d0775e5e73a9136b9869da1a958a21d7f66a83621"
_LU_103_RECIPE = "577223ccdf8b4cdc0cbdcdd625537c7165abf927032ad76ce51dce805a7e5bb5"
_LIVE_EVENTS = "server/src/gameStore/data/liveEventDefinitions/data.json"
_LIVE_EVENTS_HASH = "1c9d372b1e50402b59aec02401ab16459752a80e4f427df58c57635459814ff9"
_LU_IGNORE_HASH = "71b962a5b9dcf740d5238dd2a1edf2d88d94fb066b31a143c6665d357baf5a24"


@contextmanager
def build_options(root: Path):
    """Keep upstream release files untouched while building the two affected images."""
    import tempfile
    from .living_universe import inspect_path
    source = inspect_path(root, "Dockerfile").read_bytes()
    digest = hashlib.sha256(source).hexdigest()
    if digest not in (_LU_102_RECIPE, _LU_103_RECIPE):
        yield ()
        return
    recipe = source
    if digest == _LU_102_RECIPE:
        inspect_path(root, "tools/lu-update/fileHash.js")
        recipe = source.replace(b"atomicFile.js ./tools/lu-update/",
                                b"atomicFile.js tools/lu-update/fileHash.js ./tools/lu-update/")
    # LiveEvents reads this shipped catalogue directly, outside the generated
    # table store. Preserve every other exclusion, especially player data.
    if os.path.lexists(root / "Dockerfile.dockerignore"):
        raise ValueError("Unexpected LU Docker build exclusions. Verify the release before building.")
    ignore = inspect_path(root, ".dockerignore").read_bytes()
    include_events = hashlib.sha256(ignore).hexdigest() == _LU_IGNORE_HASH
    if include_events:
        catalog = inspect_path(root, _LIVE_EVENTS)
        if catalog.stat().st_size > 65536 or hashlib.sha256(catalog.read_bytes()).hexdigest() != _LIVE_EVENTS_HASH:
            raise ValueError("The LU live event catalogue differs from the release. Check your installation.")
    elif digest == _LU_103_RECIPE:
        yield ()
        return
    with tempfile.TemporaryDirectory(prefix="evejs-lu-build-") as folder:
        path = Path(folder) / "Dockerfile"
        path.write_bytes(recipe)
        if include_events:
            path.with_name("Dockerfile.dockerignore").write_bytes(ignore + b"\n!" + _LIVE_EVENTS.encode() + b"\n")
        override = path.with_name("build.json")
        override.write_text(json.dumps({"services": {"init": {"build": {
            "dockerfile": path.as_posix()}}}}), encoding="utf-8")
        yield ("-f", str(override))


def _project(root: Path) -> str:
    digest = hashlib.sha256(os.path.normcase(str(root)).encode("utf-8")).hexdigest()
    return "lu-public-" + digest[:16]


def _publication(host_port, target):
    return {"target": target, "published": str(host_port), "host_ip": "127.0.0.1", "protocol": "tcp"}


# The LU image edge listens on the URL port. Other services have
# fixed ports inside Game and must not share that socket.
_IMAGE_RESERVED = frozenset((443, 5222, 8443, 26000, 26002, 26003, 26400, 40110, 40111))


def compose_document(root: Path, ports: dict, *, cdn_port: int, trading: bool, sandbox_id=None,
                     client_records=True, legacy=False) -> dict:
    port = ports.get("image")
    if type(port) is not int or not 1024 <= port <= 65535 or port in _IMAGE_RESERVED:
        raise ValueError("Choose a separate local image port for the LU Docker server.")
    project = _project(root)
    image = project + ":local"
    services = {name: {"image": image, "pull_policy": "never",
                       "volumes": [{"type": "volume", "source": "world", "target": DATA_ROOT}]}
                for name in SERVICES}
    init = services["init"]
    init.update(build={"context": ".", "dockerfile": "Dockerfile"}, command=["init"])
    init.pop("pull_policy")
    for name in ("market-tools", "content-tools", "maintenance"):
        services[name].update(profiles=["tools"], command=["help"],
                              entrypoint=["/usr/bin/tini", "-g", "--", "/app/docker/entrypoint.sh", name])
    services["market"].update(
        command=["market"],
        depends_on={"init": {"condition": "service_completed_successfully"}},
        ports=[_publication(ports["market"], 40110)],
        healthcheck={"test": ["CMD", "curl", "-fSs", "http://127.0.0.1:40110/health"],
                     "interval": "10s", "timeout": "5s", "retries": 30, "start_period": "30s"},
        stop_grace_period="30s",
    )
    server = services["server"]
    server["volumes"].extend([
        {"type": "volume", "source": "logs", "target": DATA_ROOT + "/logs"},
        {"type": "bind", "source": "./config", "target": "/app/config"},
        {"type": "bind", "source": "./_local/certs", "target": DATA_ROOT + "/certs"},
    ])
    server.update(
        command=["server"],
        depends_on={"market": {"condition": "service_healthy"}},
        ports=[_publication(ports[name], target)
               for name, target in (("game",26000),("image",port),("proxy",26002),("monitor",26400))]
              + [_publication(26003, 26003), _publication(5222, 5222), _publication(cdn_port, 8443)],
        environment={
            "EVEJS_GAMESTORE_DATA_DIR": DATA_ROOT + "/gameStore/data",
            "EVEJS_GAME_SERVER_BIND_HOST": "0.0.0.0",
            "EVEJS_SERVER_PORT": "26000",
            "EVEJS_IMAGE_SERVER_BIND_HOST": "0.0.0.0",
            "EVEJS_IMAGE_SERVER_URL": f"http://127.0.0.1:{ports['image']}/",
            "EVEJS_MARKET_DAEMON_HOST": "market",
            "EVEJS_MARKET_DAEMON_PORT": "40111",
            "EVEJS_MICROSERVICES_BIND_HOST": "0.0.0.0",
            "EVEJS_MICROSERVICES_PORT": "26002",
            "EVEJS_MICROSERVICES_PUBLIC_URL": f"http://127.0.0.1:{ports['proxy']}/",
            "EVEJS_PROXY_LOCAL_INTERCEPT": "1",
            "EVEJS_PROXY_LOOPBACK_CDN_LISTEN_PORT": "8443",
            "EVEJS_REDSHIFT_MONITOR_HOST": "0.0.0.0",
            "EVEJS_XMPP_CONNECT_HOST": "localhost",
            "EVEJS_XMPP_SERVER_BIND_HOST": "0.0.0.0",
            "EVEJS_LU_MONITOR_BRIDGE_HANDSHAKE": DATA_ROOT + "/luMonitor/bridge.json",
            "EVEJS_LIVING_ECONOMY_STATION_TRADING_ENABLED": "1" if trading else "0",
            "EVEJS_LIVING_ECONOMY_MARKET_IMPORTS_ENABLED": "1" if trading else "0",
        },
        healthcheck={"test": ["CMD", "node", "/app/server/src/utils/deploymentHealthcheck.js"],
                     "interval": "15s", "timeout": "5s", "retries": 40, "start_period": "2m"},
        stop_grace_period="45s",
    )
    if not legacy:
        # LU's default eight-second retry window can close the worker with
        # pending writes on a migrated world. Only retry storage stalls.
        server["environment"]["EVEJS_SHUTDOWN_FLUSH_RETRY_MS"] = "300000"
        server["stop_grace_period"] = "600s"
        server["healthcheck"]["start_period"] = "12m"
    if client_records and not legacy:
        # The export belongs to this project. Never bind or relabel TQ or ResFiles.
        for role in ("init", "market-tools", "maintenance"):
            service = services[role]
            service["environment"] = {records.ENV_KEY: records.CONTAINER_RECORDS}
            service["volumes"].append({
                "type": "bind", "source": "./" + records.RECORDS,
                "target": records.CONTAINER_RECORDS, "read_only": True,
                "bind": {"create_host_path": False},
            })
    if sandbox_id is not None:
        server["entrypoint"] = sandbox.entrypoint(sandbox_id)
        for mount in server["volumes"]:
            if mount["target"] == "/app/config":
                mount["bind"] = {"create_host_path": False}
    if IS_LINUX and not legacy:
        for service in services.values():
            for mount in service["volumes"]:
                if mount["type"] == "bind":
                    # Compose v2 drops z/Z when it uses the Mount API. Only
                    # our prechecked project directories may use bind syntax.
                    mount["bind"] = {"create_host_path": True,
                                     "selinux": "z" if mount["target"] == records.CONTAINER_RECORDS else "Z"}
    return {"name": project, "services": services,
            "networks": {"default": {"name": project + "-net"}},
            "volumes": {"world": {"name": project + "-world"}, "logs": {"name": project + "-logs"}}}


def _available_ports(cdn_port):
    for port in (5222, 26003, cdn_port):
        try:
            with socket.socket(socket.AF_INET) as fixed:
                fixed.bind(("127.0.0.1", port))
        except OSError as exc:
            raise ValueError(f"Close the service using loopback port {port} before preparing LU Docker.") from exc
    sockets = []
    try:
        for name in ("game", "image", "proxy", "monitor", "market"):
            for _ in range(32):
                sock = socket.socket(socket.AF_INET)
                sockets.append((name, sock))
                sock.bind(("127.0.0.1", 0))
                number = sock.getsockname()[1]
                if number not in _IMAGE_RESERVED and number != cdn_port and number >= 1024:
                    break
            else:
                raise ValueError("Could not reserve separate local LU Docker ports.")
        return {name: sock.getsockname()[1] for name, sock in sockets}
    finally:
        for _, sock in sockets:
            sock.close()


def _require_bind_sources(root, *, client_records):
    if not IS_LINUX:
        return
    for path in (root / "config", root / "_local", root / "_local/certs"):
        _check_plain(path)
        if not path.is_dir() or path.is_mount():
            raise ValueError("The LU project's config and certificate folders must be local directories.")
    if client_records:
        records.records_dir(root)
        if (root / records.RECORDS).is_mount():
            raise ValueError("The EVE client records must be in the LU project folder.")


def _compose_file(root, client, trading, *, existing_only=False):
    sandbox_id = sandbox.profile(root, running=existing_only)
    filename = root / COMPOSE_NAME
    _check_plain(filename)
    if filename.is_file():
        if filename.stat().st_size > 64 * 1024:
            raise ValueError("The saved LU Docker configuration is too large.")
        from .lu_archive_review import _object, _read
        raw, _ = _read(filename, 65536)
        saved = _object(raw.decode("utf-8"))
        try:
            ports = {name: int(entry["published"]) for name, entry in zip(
                ("game", "image", "proxy", "monitor"), saved["services"]["server"]["ports"])}
            ports["market"] = int(saved["services"]["market"]["ports"][0]["published"])
            setting = saved["services"]["server"]["environment"]["EVEJS_LIVING_ECONOMY_STATION_TRADING_ENABLED"]
            has_records = os.path.lexists(root / records.RECORDS)
            if has_records:
                records.records_dir(root)
            expected = compose_document(root, ports, cdn_port=client.cdn_port, trading=setting == "1",
                                        sandbox_id=sandbox_id, client_records=has_records)
            # Recognise the exact earlier pair without rewriting a played
            # installation or accepting arbitrary environment overrides.
            if "EVEJS_SHUTDOWN_FLUSH_RETRY_MS" not in saved["services"]["server"]["environment"]:
                expected["services"]["server"]["environment"].pop("EVEJS_SHUTDOWN_FLUSH_RETRY_MS")
                expected["services"]["server"]["stop_grace_period"] = "45s"
                expected["services"]["server"]["healthcheck"]["start_period"] = "2m"
            from .lu_offline_settings import apply_compose, overrides
            apply_compose(expected, overrides(saved), sandbox_id)
        except (KeyError, TypeError, ValueError, IndexError) as error:
            raise ValueError("The saved LU Docker configuration is invalid.") from error
        matched = saved == expected
        if matched:
            _require_bind_sources(root, client_records=has_records)
        if existing_only and not matched and not has_records:
            expected = compose_document(root, ports, cdn_port=client.cdn_port, trading=setting == "1",
                                        sandbox_id=sandbox_id, legacy=True)
            apply_compose(expected, overrides(saved), sandbox_id)
            matched = saved == expected
        if not matched and existing_only and sandbox_id is None:
            # Previously generated setups and update copies are valid sources
            # for review, return and rollback. Never fix them while reading.
            from .lu_image_repair import legacy_bytes
            matched = legacy_bytes(raw, expected)
        if not matched or len(set(ports.values())) != 5 or any(not 1024 <= v <= 65535 for v in ports.values()):
            raise ValueError("The saved LU Docker configuration no longer matches this folder or client.")
        return filename

    if existing_only:
        raise ValueError("The saved LU Docker configuration disappeared.")
    if sandbox_id is None:
        raise ValueError(sandbox.PROBLEM)
    records.records_dir(root)
    _require_bind_sources(root, client_records=True)
    payload = compose_document(root, _available_ports(client.cdn_port),
                               cdn_port=client.cdn_port, trading=trading, sandbox_id=sandbox_id)
    with filename.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2)
    return filename


def _check_volume_ownership(runner, root, project):
    for suffix in ("world", "logs"):
        name = project + "-" + suffix
        names = runner.run(("volume", "ls", "-q", "--filter", f"name=^{name}$"), cwd=root).stdout.splitlines()
        if not names:
            continue
        owner = runner.run(("volume", "inspect", "--format",
                            '{{index .Labels "com.docker.compose.project"}}', name), cwd=root).stdout.strip()
        if names != [name] or owner != project:
            raise ValueError("A Docker volume name is already in use by a different project.")


def _prepare_proton_ca(root, client):
    certs = root / "_local/certs"
    for path in (root / "_local", certs):
        _check_plain(path)
    certs.mkdir(parents=True, exist_ok=True)
    if client.setup_root is None:
        return
    for name in ("xmpp-ca-cert.pem", "xmpp-ca-key.pem"):
        original = client.setup_root / "_local/certs" / name
        _check_plain(original)
        destination = certs / name
        _check_plain(destination)
        if destination.exists():
            if destination.read_bytes() != original.read_bytes():
                raise ValueError("This Docker world uses a different certificate from the prepared Proton client.")
        else:
            descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(original.read_bytes())


@contextmanager
def _setup_lock(root):
    path = root / ".lu-public-docker.lock"
    _check_plain(path)
    with path.open("a+b") as stream:
        try:
            if IS_LINUX:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:
                import msvcrt
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise ValueError("Another launcher is preparing this LU Docker installation.") from error
        yield


def setup_docker_world(root: Path, inputs, *, trading, progress):
    from .lu_setup_hold import HELD, refuse_setup
    if HELD:
        refuse_setup()
    load_download(root)
    if (root / "_local/gameStore").exists() or (root / "_local/lu-launcher-setup").exists():
        raise ValueError("Choose a new folder for Docker. This folder already has a Native LU world.")
    with _setup_lock(root):
        return _prepare_world(root, inputs, trading=trading, progress=progress)


def _check_proton_ca(root, project, runner):
    """Ask the actual LU image to verify the copied pair before creating a volume."""
    certs = root / "_local/certs"
    script = """const fs=require('node:fs');
const tls=require('/app/server/src/_secondary/express/localTlsCertificate');
const read=k=>fs.readFileSync('/mnt/certs/xmpp-ca-'+k+'.pem');
if (!tls.certificateAuthorityPemPairIsValid(read('cert'),read('key'))) process.exit(23);"""
    try:
        runner.run(("run", "--rm", "--pull", "never", "--network", "none", "--read-only",
                    "--volume", str(certs) + ":/mnt/certs:ro,Z", "--entrypoint", "node",
                    project + ":local", "-e", script), cwd=root, timeout=60)
    except RuntimeError as error:
        # Only the validation script's explicit mismatch warrants a new copy.
        if isinstance(error, DockerCommandError) and error.result.returncode == 23 and not error.result.timed_out:
            raise ValueError("LU could not verify the Proton client's local certificate. "
                             "Create a fresh, separate client copy in the launcher. "
                             "No Docker world was created.") from error
        detail = f" {error}" if isinstance(error, DockerCommandError) else ""
        raise ValueError("Docker could not complete the Proton certificate check." + detail +
                         " Keep your client copy. Check the Docker engine and retry setup. "
                         "No Docker world was created.") from error


def _prepare_world(root, inputs, *, trading, progress):
    from .lu_setup_hold import HELD, refuse_setup
    if HELD:
        refuse_setup()
    # Use the supported image and entrypoint layout without inheriting the
    # author Compose file's fixed resource names or host bindings.
    from .living_universe import inspect_path
    for name in ("Dockerfile", "docker/entrypoint.sh", "config/version.json"):
        inspect_path(root, name)
    client = docker_client(inputs)
    from .lu_setup_pair import require_pair, generated_inputs
    modern = require_pair(root, client.path)
    generated_inputs(root)
    runner = DockerCommandRunner()
    _require_local_docker(runner, root)
    project = _project(root)
    _check_volume_ownership(runner, root, project)
    if modern and client.setup_root is None:
        from .lu_windows_client import prepare_certificate_tools
        prepare_certificate_tools(root, progress)
    _prepare_proton_ca(root, client)
    records.prepare_records(root, client, progress)
    path = _compose_file(root, client, trading)
    target = ComposeTarget(path, root, project)
    prefix = ("compose", "--project-directory", str(root), "-p", project, "-f", str(path))
    inspector = ComposeInspector(runner)
    report = inspector.preflight(target)
    if not report.ok:
        raise ValueError("Docker rejected the generated LU project. Check Docker and the chosen folder.")

    from .public_install import check_market, MARKET
    expected = check_market(root)
    if IS_LINUX and ":" in str(root):
        raise ValueError("Choose a Docker project folder without colons.")
    for suffix in ("world", "logs"):
        name = project + "-" + suffix
        if runner.run(("volume", "ls", "-q", "--filter", f"name=^{name}$"), cwd=root).stdout.strip():
            raise ValueError("This project already has Docker data. Choose a new folder for a fresh world.")
    progress("Building the public Living Universe image…")
    with build_options(root) as options:
        runner.run((*prefix, *options, "build", "init"), cwd=root, timeout=1800)
    _require_bind_sources(root, client_records=True)
    records.validate_records(root, records.records_dir(root), client.path)
    if client.setup_root is not None:
        progress("Checking the copied certificate with the Living Universe image…")
        _check_proton_ca(root, project, runner)
    progress("Verifying and installing the included Standard Market…")
    script = """const fs=require('node:fs'), crypto=require('node:crypto');
const dir='/var/lib/evejs/market', file=dir+'/market.sqlite', src='/mnt/standard.sqlite';
function check(p){if(crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex')!==process.argv[1]) throw Error('Market checksum mismatch')}
check(src);
// The upstream image creates these empty paths before Docker copies it to a new volume.
const skeleton = new Set(['_backup','logs','logs/node-reports']);
function verifyEmpty(relative) {
  for (const entry of fs.readdirSync('/var/lib/evejs/'+relative,{withFileTypes:true})) {
    const child = relative ? relative+'/'+entry.name : entry.name;
    if (!entry.isDirectory() || !skeleton.has(child)) throw Error('Fresh Docker data volume required');
    verifyEmpty(child);
  }
}
verifyEmpty('');
fs.mkdirSync(dir);
fs.copyFileSync(src,file,fs.constants.COPYFILE_EXCL);
check(file);"""
    runner.run((*prefix, "run", "--rm", "--no-deps", "-T", "--entrypoint", "node",
                "--volume", str(root/MARKET)+":/mnt/standard.sqlite:ro"+(",Z" if IS_LINUX else ""),
                "market-tools", "-e", script, expected), cwd=root, timeout=120)
    progress("Starting the game server and market, then checking readiness.")
    _require_bind_sources(root, client_records=True)
    runner.run((*prefix, "up", "-d", "--no-build", "--wait", "--wait-timeout",
                str(BOOT_WAIT_SECONDS), "market", "server"), cwd=root, timeout=BOOT_WAIT_SECONDS + 30)
    ready = inspector.preflight(target)
    if not ready.ok or ready.config is None:
        raise ValueError("The LU stack started, but the launcher could not verify its Docker status.")
    settings = _responsive_settings(ready, path, project, client, inputs=inputs, progress=progress)
    if settings is None:
        raise ValueError("The LU game, market or proxy did not respond on its reserved local port.")
    return settings


def _responsive_settings(report, path, project, client, *, inputs=None, progress=lambda text:None):
    if report.config is None:
        return None
    endpoints = report.config.endpoints
    if not probe_endpoint(endpoints.game, timeout=2) or not probe_http_health(endpoints.market, timeout=3) or not probe_http_health(endpoints.proxy, timeout=3):
        return None
    if client.setup_root is None:
        from .lu_setup_pair import require_pair
        if require_pair(path.parent, client.path):
            from .lu_reuse import enroll
            from .discovery import resolve_client_tq_path
            selected = inputs and resolve_client_tq_path(inputs.client_path)
            if not selected or not same_directory(selected, client.path):
                raise ValueError("The selected LU client changed. Verify its TQ folder before continuing.")
            progress("Checking Windows trust and the selected LU client's certificate bundles…")
            if inputs.reuse:
                enroll(path.parent, inputs, progress)
            else:
                enroll(path.parent, inputs, progress, new_client=client.path)
        elif (client.path.parent / COPY_MARKER).is_file():
            trust_copied_client(client.path, path.parent / '_local/certs/xmpp-ca-cert.pem')
    return {
        "runtime_backend": "docker_compose",
        "docker_compose_file": str(path),
        "docker_project_name": project,
        "docker_control_policy": "managed",
        "docker_keep_running_on_exit": True,
        "docker_readiness_timeout_sec": 600,
        "client_path": str(client.path),
        "linux_setup_root": str(client.setup_root) if client.setup_root else "",
        "game_port": endpoints.game.port,
        "proxy_url": f"http://127.0.0.1:{endpoints.proxy.port}",
    }
