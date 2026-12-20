"""Own one loopback-only LU Monitor from the selected installation."""
from __future__ import annotations

from contextlib import contextmanager, suppress
from pathlib import Path
from queue import Empty, Queue
import re
import shutil
import socket
from socketserver import BaseRequestHandler, ThreadingTCPServer
import subprocess
from threading import BoundedSemaphore, Lock, Thread
import time

from src.core.host import IS_LINUX, external_process_environment
from src.core.living_universe import CURRENT_MARKERS, inspect_path
from src.core.lu_docker import COMPOSE_NAME, DATA_ROOT
from src.core.lu_installation import resolve_linux_parent
from src.core.runtime.docker_cli import DockerCommandRunner, local_docker_endpoint, pin_docker_runner
from src.core.runtime.docker_compose import ComposeInspector


PANEL = "tools/lu-monitor/panel.js"
LOOPBACK = "127.0.0.1"
CHUNK = 65536

# The installed panel owns its routes, browser assets and authorization. This
# only binds it to a free port, announces that port and owns its stdin lease.
PANEL_START = r"""
const path = require("node:path");
const [dbPath, handshakePath, imagePort] = process.argv.slice(1);
if (!/^[1-9][0-9]{0,4}$/.test(imagePort) || Number(imagePort) > 65535) process.exit(1);
// The installed panel reads this at import time. Never use an inherited
// endpoint or a token-bearing URL as a browser-visible portrait location.
for (const key of Object.keys(process.env)) {
    if (/^(EVEJS_|NODE_|GH_|GITHUB_|DOCKER_|COMPOSE_)/i.test(key)) delete process.env[key];
}
process.env.EVEJS_IMAGE_SERVER_URL = "http://127.0.0.1:" + imagePort + "/";
process.env.EVEJS_DATA_ROOT = path.dirname(path.dirname(dbPath));
process.env.EVEJS_GAMESTORE_DATA_DIR = path.join(path.dirname(dbPath), "data");
// Scope the installed bridge to this panel process and the selected handshake.
// The upstream default-port probe is ambiguous when several worlds exist.
const transport = require(path.resolve("tools/lu-monitor/bridge.js"));
const InstalledBridge = transport.Bridge;
if (typeof InstalledBridge.prototype._handshake !== "function") process.exit(1);
transport.Bridge = class SelectedBridge extends InstalledBridge {
    constructor() { super(handshakePath, {probePort:null}); }
    async _handshake() {
        const unavailable = [null, "The selected Game has no verified loopback bridge."];
        let entry;
        try {
            if (!require("node:fs").lstatSync(handshakePath).isFile()) return unavailable;
            [entry] = await super._handshake();
        } catch (_) { return unavailable; }
        if (!entry || !["127.0.0.1", "localhost", "::1"].includes(entry.host) ||
            !Number.isInteger(entry.port) || entry.port < 1 || entry.port > 65535)
            return unavailable;
        return [{...entry, host:entry.host === "localhost" ? "127.0.0.1" : entry.host}, null];
    }
};
const {buildServer} = require(path.resolve("tools/lu-monitor/panel.js"));
function serve(server) {
const handlers = server.listeners("request");
server.removeAllListeners("request");
server.on("request", (request, response) => {
    if (!/^127\.0\.0\.1:[0-9]{1,5}$/.test(request.headers.host || "")) {
        response.writeHead(403).end();
        return;
    }
    for (const handle of handlers) handle.call(server, request, response);
});
const stop = () => {
    server.close(() => process.exit(0));
    setTimeout(() => process.exit(0), 500).unref();
};
server.once("error", () => process.exit(1));
process.stdin.once("end", stop);
process.stdin.resume();
process.once("SIGTERM", stop);
server.listen(0, "127.0.0.1", () => {
    console.log("lu-monitor-port=" + server.address().port);
});
}
// Author-only bootstrap. Neither load worldData nor start any server-side writer.
// Read the launcher-owned static pack on stdin, which remains the panel's lease.
const fs = require("node:fs");
const root = path.resolve("tools/lu-monitor");
const fail = () => {
    console.log("lu-monitor-static-error");
    process.exitCode = 1;
    process.stdin.destroy();
};
function startWith(pack) {
    const {IconBook} = require(path.join(root, "icons.js"));
    const iconBook = new IconBook(); // no client autodiscovery
    if (require("node:crypto").createHash("sha256").update(pack).digest("hex") !==
        "0e57fb688e93a2ffb41a04477a1354a4f1c30c547b8efefa32bfa204e15b6a4c") throw Error();
    const data = JSON.parse(require("node:zlib").gunzipSync(pack, {maxOutputLength: 16777216}));
    if (data.version !== 1 || data.build !== 3724492 || data.map.sdeBuild !== data.build) throw Error();
    const {NameBook} = require(path.join(root, "names.js"));
    const {MarketTree} = require(path.join(root, "marketTree.js"));
    const nameBook = new NameBook(data.names);
    const marketTree = new MarketTree(data.tree);
    if (!nameBook.hasHulls || !marketTree.available || !marketTree.type(34)) throw Error();
    // The installed panel reads mapPath synchronously in buildServer. Remove it
    // before listening. The world and any existing generated files stay untouched.
    const temp = fs.mkdtempSync(path.join(require("node:os").tmpdir(), "evejs-atlas-"));
    const mapPath = path.join(temp, "map.json");
    let created = false;
    try {
        fs.writeFileSync(mapPath, JSON.stringify(data.map), {mode:0o600, flag:"wx"});
        created = true;
        const mapAPI = require(path.join(root, "map.js"));
        const view = mapAPI.describeMap(mapAPI.loadMap(mapPath), nameBook);
        if (!view?.namesLoaded || !view.regions?.length || !view.regions.every(r => r[4])) throw Error();
        return buildServer({dbPath, handshakePath, nameBook, marketTree, mapPath, iconBook});
    } finally {
        if (created) fs.unlinkSync(mapPath);
        fs.rmdirSync(temp);
    }
}
function boot() {
    const versionFile = path.resolve("server/package.json");
    const version = fs.existsSync(versionFile) && JSON.parse(fs.readFileSync(versionFile,"utf8")).version;
    const manifest = path.join(path.dirname(dbPath), "manifest.json");
    let build = null;
    try {
        const meta = fs.lstatSync(manifest);
        if (meta.isFile() && meta.size <= 8388608)
            build = JSON.parse(fs.readFileSync(manifest,"utf8")).clientBuild;
    } catch (_) {} // No build evidence means no injected display data.
    if (version !== "261130.2" || build !== 3724492) {
        // Keep the installed panel and its own optional caches. Never let a
        // mismatched build reach the launcher display pack or client search.
        const {IconBook} = require(path.join(root, "icons.js"));
        console.log("lu-monitor-static-local");
        serve(buildServer({dbPath, handshakePath, iconBook:new IconBook()}));
        return;
    }
    const expected = 766215;
    const pack = Buffer.alloc(expected);
    let offset = 0;
    function receive(chunk) {
        if (chunk.length > expected - offset) return fail();
        offset += chunk.copy(pack, offset);
        if (offset === expected) {
            process.stdin.removeListener("data", receive);
            clearTimeout(timeout);
            try { serve(startWith(pack)); } catch (_) { fail(); }
        }
    }
    const timeout = setTimeout(fail, 18000);
    timeout.unref();
    process.stdin.on("data", receive);
    console.log("lu-monitor-static-request=3724492");
}
try { boot(); } catch (_) { fail(); }

"""

DOCKER_STREAM = r"""
const port = Number(process.argv[1]);
if (!Number.isInteger(port) || port < 1 || port > 65535) process.exit(2);
const client = require("node:net").connect(port, "127.0.0.1");
client.on("error", () => process.exit(1));
client.on("close", () => process.exit(0));
client.setTimeout(45000, () => client.destroy());
process.stdin.pipe(client);
client.pipe(process.stdout);
"""


class MonitorError(ValueError):
    pass


def _environment(*, docker=False):
    # No inherited game settings, bridge overrides, tokens, proxy or Node
    # preload options. Docker exec is already pinned to its local endpoint.
    keep = {
        "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC",
        "TMP", "TEMP", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "LD_LIBRARY_PATH",
    }
    if docker:
        keep.update(("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_RUNTIME_DIR", "DOCKER_CONFIG"))
    return {key: value for key, value in external_process_environment().items() if key.upper() in keep}


def _spawn(command, root):
    return subprocess.Popen(
        command, cwd=root, env=_environment(docker=("--host" in command[:2])),
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _stop(process):
    with suppress(OSError):
        process.stdin.close()
    if process.poll() is None:
        try:
            process.wait(2)
        except subprocess.TimeoutExpired:
            with suppress(ProcessLookupError):
                process.kill()
            process.wait(2)
    process.stdout.close()


def _panel_port(process, cancelled):
    ports = Queue(maxsize=1)

    def consume_output():
        sent = False
        try:
            for line in iter(lambda: process.stdout.readline(4096), b""):
                if line.strip() == b"lu-monitor-static-local":
                    import logging
                    logging.getLogger(__name__).info(
                        "LU Monitor build unverified or different. Using only installed data. "
                        "Atlas and Market depend on the installation's local display files."
                    )
                    continue
                if line.strip() == b"lu-monitor-static-error":
                    if ports.empty():
                        ports.put_nowait(0)
                    return
                if line.strip() == b"lu-monitor-static-request=3724492" and not sent:
                    sent = True
                    from base64 import b64decode
                    from monitor_static_3724492 import PACK
                    process.stdin.write(b64decode(PACK, validate=True))
                    process.stdin.flush()
                    continue
                match = re.fullmatch(rb"lu-monitor-port=([0-9]{1,5})\r?\n", line)
                if match and ports.empty():
                    ports.put_nowait(int(match[1]))
        except (OSError, ValueError, ImportError):
            if ports.empty():
                ports.put_nowait(0)

    reader = Thread(target=consume_output, name="LU Monitor output", daemon=True)
    reader.start()
    deadline = time.monotonic() + 25
    while not cancelled() and time.monotonic() < deadline:
        try:
            port = ports.get(timeout=0.1)
        except Empty:
            if process.poll() is not None:
                raise MonitorError("The installed LU Monitor did not start. Check its Node.js and LU setup.")
        else:
            if port == 0:
                raise MonitorError("The LU Monitor map and market data do not match this installation.")
            if 1 <= port <= 65535 and process.poll() is None:
                return port
            break
    raise MonitorError("The installed LU Monitor did not announce a listening port.")


def _native_image_port(root):
    from src.core.linux_installation import read_json

    try:
        source = inspect_path(root, "config/server.json")
    except FileNotFoundError:
        return "26001"  # upstream default for an older installation
    images = read_json(source).get("images", {})
    url = images.get("imageServerUrl", "http://127.0.0.1:26001/") if isinstance(images, dict) else None
    match = re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):([1-9][0-9]{0,4})/?", url) if isinstance(url, str) else None
    if not match or int(match[1]) > 65535:
        raise MonitorError("The selected LU image server must use a local loopback port.")
    return match[1]


def _published_image_port(inspector, target, record, container):
    publications = inspector.container_tcp_publications(target, record, container)
    images = [e for e in publications if e.service == "server" and e.target == 26001 and e.protocol == "tcp"]
    if not images:
        # A custom LU image listener uses its published port inside Game as
        # well. Require exact agreement with this project's resolved mapping.
        report = inspector.preflight(target)
        if (not report.ok or report.config is None or report.config.project_name != target.project_name):
            raise MonitorError("The selected LU Docker image mapping could not be verified.")
        image = report.config.endpoints.image
        if (image.service != "server" or image.target != image.port or image.protocol != "tcp"
                or type(image.target) is not int or not 1024 <= image.target <= 65535):
            raise MonitorError("The selected Docker image mapping is not a local LU listener.")
        images = [e for e in publications if e.target == image.target or e.port == image.port]
        if len(images) != 1 or images[0] != image:
            raise MonitorError("The running LU server does not match the selected Docker image mapping.")
    if (len(images) != 1 or images[0].host != LOOPBACK or type(images[0].port) is not int
            or not 1 <= images[0].port <= 65535):
        raise MonitorError("Could not verify the selected Docker image server's loopback port.")
    return str(images[0].port)


def _native_command(root):
    from src.core.linux_installation import read_setup_config

    node = shutil.which("node", path=_environment().get("PATH"))
    if IS_LINUX:
        try:
            setup = inspect_path(root, ".evejs-linux.conf")
        except FileNotFoundError:
            pass
        else:
            values = read_setup_config(setup)
            declared = Path(values.get("EVEJS_REPO", ""))
            binary = Path(values.get("NODE_BIN", ""))
            if not declared.is_absolute() or declared.resolve() != root or not binary.is_absolute():
                raise MonitorError("Check the saved Node.js path for the selected installation.")
            node = str(binary.resolve(strict=True))
    if node is None:
        raise MonitorError("Install the Node.js version required by the selected LU installation.")
    data = root / "_local"
    return (node, "-e", PANEL_START, str(data / "gameStore/gamestore.sqlite"),
            str(data / "luMonitor/bridge.json"), _native_image_port(root))


def _docker_command(root, target_factory):
    from json import loads

    target = target_factory()
    if target.project_directory != root or target.compose_file != inspect_path(root, COMPOSE_NAME):
        raise MonitorError("Select the launcher-managed Docker project for this LU installation.")
    if not target.project_name:
        raise MonitorError("The selected LU Docker project has no stable project name.")
    runner = DockerCommandRunner()
    endpoint = local_docker_endpoint(runner, root)
    if endpoint is None:
        raise MonitorError("LU Monitor needs a local Docker Engine for this installation.")
    runner = pin_docker_runner(runner, endpoint)
    inspector = ComposeInspector(runner)
    records = inspector.status(target)
    record = records["server"]
    current = inspector.container_runtime_id_and_identity(target, record)
    if current is None:
        raise MonitorError("Start Game in the selected Docker installation before opening LU Monitor.")
    container, identity = current
    labels = runner.run_parsed(
        ("inspect", "--type", "container", "--format", "{{json .Config.Labels}}", container),
        cwd=root, parser=loads,
    )
    if (not isinstance(labels, dict) or labels.get("com.docker.compose.project") != target.project_name
            or labels.get("com.docker.compose.service") != "server"
            or str(labels.get("com.docker.compose.oneoff", "")).lower() == "true"
            or inspector.container_runtime_id_and_identity(target, record) != current):
        raise MonitorError("The running Game container could not be matched to the selected LU project.")
    image_port = _published_image_port(inspector, target, record, container)
    if inspector.container_runtime_id_and_identity(target, record) != current:
        raise MonitorError("The selected Game container changed while opening LU Monitor.")
    prefix = (runner.executable, "--host", endpoint, "exec", "-i", "--workdir", "/app",
              "--env", "NODE_OPTIONS=", "--env", "NODE_PATH=")
    node = (container, "node", "-e")
    # LU's Fit Finder and Inventory Pricer otherwise open the Native paths under
    # /app. Only the selected world's volume contains the running Docker market.
    handshake = DATA_ROOT + "/luMonitor/bridge.json"
    command = (*prefix, "--env", "MARKET_DB_PATH=" + DATA_ROOT + "/market/market.sqlite",
               "--env", "MARKET_BRIDGE_HANDSHAKE=" + handshake, *node, PANEL_START,
               DATA_ROOT + "/gameStore/gamestore.sqlite", handshake, image_port)
    return command, (*prefix, *node)


class _DockerRelay(ThreadingTCPServer):
    """Translate only this panel's local browser connections into Docker exec streams."""

    def __init__(self, root, command):
        self.root = root
        self.command = command
        self.connection_limit = BoundedSemaphore(16)
        self.active = set()
        self.guard = Lock()
        self.closing = False
        super().__init__((LOOPBACK, 0), _RelayConnection)

    def close_connections(self):
        with self.guard:
            self.closing = True
            active = tuple(self.active)
        for connection in active:
            with suppress(OSError):
                connection.shutdown(socket.SHUT_RDWR)


class _RelayConnection(BaseRequestHandler):
    def handle(self):
        if not self.server.connection_limit.acquire(blocking=False):
            return
        try:
            with self.server.guard:
                if self.server.closing:
                    return
                self.server.active.add(self.request)
            with suppress(OSError, subprocess.SubprocessError):
                self.forward()
        finally:
            with self.server.guard:
                self.server.active.discard(self.request)
            self.server.connection_limit.release()

    def forward(self):
        connection = self.request
        connection.settimeout(45)
        process = _spawn(self.server.command, self.server.root)

        def upload():
            try:
                while data := connection.recv(CHUNK):
                    process.stdin.write(data)
                    process.stdin.flush()
            except (OSError, ValueError):
                pass
            finally:
                with suppress(OSError):
                    process.stdin.close()

        writer = Thread(target=upload, name="LU Monitor Docker upload", daemon=True)
        writer.start()
        try:
            while data := process.stdout.read1(CHUNK):
                connection.sendall(data)
        finally:
            with suppress(OSError):
                connection.shutdown(socket.SHUT_RDWR)
            writer.join(1)
            _stop(process)


@contextmanager
def panel_session(root, target_factory, cancelled):
    root = resolve_linux_parent(root)
    for marker in (*CURRENT_MARKERS, PANEL):
        inspect_path(root, marker)
    prefix = None
    if target_factory is None:
        command = _native_command(root)
    else:
        command, prefix = _docker_command(root, target_factory)
    panel = _spawn(command, root)
    relay = None
    try:
        try:
            port = _panel_port(panel, cancelled)
        except BaseException:
            # Release an in-flight static writer before closing a buffered stdin.
            if panel.poll() is None:
                with suppress(ProcessLookupError):
                    panel.kill()
            raise
        if prefix is None:
            yield panel, f"http://{LOOPBACK}:{port}/"
        else:
            relay = _DockerRelay(root, (*prefix, DOCKER_STREAM, str(port)))
            thread = Thread(target=relay.serve_forever, name="LU Monitor Docker relay", daemon=True)
            thread.start()
            try:
                yield panel, f"http://{LOOPBACK}:{relay.server_address[1]}/"
            finally:
                relay.close_connections()
                relay.shutdown()
                thread.join()
    finally:
        try:
            _stop(panel)
        finally:
            if relay is not None:
                relay.server_close()
