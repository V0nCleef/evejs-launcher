"""Update a launcher-managed LU Docker world by preparing a separate generation."""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import json
import os
from pathlib import Path
import re
import shutil
from uuid import uuid4

from .living_universe import inspect_path
from .lu_docker import (
    COMPOSE_NAME, DATA_ROOT, SERVICES, DockerClient, _check_volume_ownership, _compose_file, _project,
    _setup_lock, compose_document, BOOT_WAIT_SECONDS,
)
from .lu_installation import (
    RECEIPT_FILE, _check_plain, install_from_package, load_download, resolve_linux_parent,
)
from .lu_docker_update_journal import (
    PENDING, DockerUpdateRecord, activation_finished, canonical_key, docker_update_pending,
    finish_record, legacy_pending, profile_record_path, read_profile_record, require_candidate_stamp,
    sync_directory, write_candidate_stamp, write_profile_record,
)
from .lu_reviewed_files import ReviewedFiles
from .lu_compatibility import needs_move
from . import lu_docker_sandbox as sandbox
from . import lu_docker_records as records
from .lu_docker_inputs import bind_inputs, mounted_identity, require_inputs, require_original
from .lu_world_update import STAMP, VERSION, UpdatePlan, _read_json, read_world_version, require_release_order
from .runtime.docker_cli import DockerCommandError, DockerCommandRunner, redact_docker_diagnostic
from .runtime.docker_compose import ComposeInspector, ComposeTarget
from .runtime.endpoints import probe_endpoint, probe_http_health
from .save_migration_storage import SaveStorage, StorageMount, _mount_string, _require_local

_GENERATION = re.compile(r"LU-[0-9a-f]{12}")
_IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")
_UPDATE_TOOLS = "tools/lu-update"
_WORLD_STEPS = _UPDATE_TOOLS + "/migrations"
_MARKET_STEPS = _UPDATE_TOOLS + "/market-steps"
_STEP_NAME = re.compile(r"[0-9]{4}-[A-Za-z0-9][A-Za-z0-9_-]*\.js")
_MIGRATION_LABEL = "evejs.lu.migration.project"
_COPY_LABEL = "evejs.lu.copy.project"
_VERIFY_LABEL = "evejs.lu.verify.project"
_TRANSACTION_LABEL = "evejs.lu.update.transaction"
_NPC_RUNTIME = "server/src/space/npc/ambientTraffic/livingUniverseRuntime.js"
_POPULATION_REVISION = re.compile(r"const\s+POPULATION_REVISION\s*=\s*([0-9]+)\s*;")
_ISOLATED_JOB = ("run", "--rm", "--network", "none", "--pull", "never", "--read-only",
                 "--security-opt", "no-new-privileges", "--cap-drop", "ALL")
_MIGRATE_DATABASES = """
const fs = require("node:fs");
const { DatabaseSync } = require("node:sqlite");
const { loadSteps, runMigrations } = require("/app/tools/lu-update/worldLevel.js");
const { loadMarketSteps, MARKET_STEPS_TABLE } = require("/app/tools/lu-update/update.js");
const [root, from, to, addedWorldSteps] = process.argv.slice(1);
const worldFile = root + "/gameStore/gamestore.sqlite";
const marketFile = root + "/market/market.sqlite";

function migrateMarket(file) {
    const steps = loadMarketSteps("/app/tools/lu-update/market-steps");
    if (!steps.length) return;
    const db = new DatabaseSync(file);
    try {
        db.exec("PRAGMA busy_timeout = 5000");
        for (const step of steps) {
            db.exec("BEGIN IMMEDIATE");
            try {
                db.exec("CREATE TABLE IF NOT EXISTS " + MARKET_STEPS_TABLE +
                        " (id TEXT PRIMARY KEY, description TEXT NOT NULL, applied_at TEXT NOT NULL)");
                if (!db.prepare("SELECT 1 FROM " + MARKET_STEPS_TABLE + " WHERE id=?").get(step.id)) {
                    const verdict = step.check?.(db);
                    if (verdict === false || verdict?.ok === false) {
                        throw Error(verdict?.reason || "Its check failed.");
                    }
                    step.apply(db);
                    db.prepare("INSERT INTO " + MARKET_STEPS_TABLE +
                               " (id, description, applied_at) VALUES (?, ?, ?)")
                        .run(step.id, step.description, new Date().toISOString());
                }
                db.exec("COMMIT");
            } catch (error) {
                db.exec("ROLLBACK");
                throw Error("Market migration " + step.id + ": " + error.message);
            }
        }
    } finally {
        db.close();
    }
}

try {
    for (const file of [worldFile, marketFile]) {
        if (fs.realpathSync(file) !== file || !fs.statSync(file).isFile()) {
            throw Error("A migration database is missing or linked.");
        }
    }
    const steps = loadSteps();
    const added = new Set(JSON.parse(addedWorldSteps));
    if (steps.some(step => added.has(step.id) &&
            (step.level <= Number(from) || step.level > Number(to)))) {
        throw Error("A new save migration falls outside this update's data levels.");
    }
    runMigrations({ dbPath: worldFile, steps, targetLevel: Number(to) });
    migrateMarket(marketFile);
    console.log(JSON.stringify({ ok: true }));
} catch (error) {
    console.log(JSON.stringify({ ok: false, error: String(error.message).slice(0, 400) }));
}
"""
_CHECK_DATABASES = """
const {DatabaseSync} = require('node:sqlite');
const fs = require('node:fs');
const expected = Number(process.argv[1]);
const marketSteps = JSON.parse(process.argv[2]);
// quick_check visits B-tree pages out of order. A cold virtual disk can take
// minutes per 100 MiB of random reads. Warm large stores sequentially first.
function readAhead(path) {
    const stat = fs.lstatSync(path);
    if (!stat.isFile()) throw Error('Invalid database file');
    if (stat.size < 64 * 1024 * 1024) return;
    const block = Buffer.alloc(1024 * 1024);
    const fd = fs.openSync(path, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
    try {
        for (let left = stat.size; left > 0;) {
            const n = fs.readSync(fd, block, 0, Math.min(block.length, left), null);
            if (!n) throw Error('Database shortened during verification');
            left -= n;
        }
    } finally { fs.closeSync(fd); }
}
for (const rel of ['gameStore/gamestore.sqlite', 'market/market.sqlite']) {
    const file = '/data/' + rel;
    if (!fs.lstatSync(file).isFile() || !fs.statSync(file).size) throw Error('Missing database');
    const wal = file + '-wal';
    const journal = file + '-journal';
    const hasJournal = [wal, journal].some(path => fs.existsSync(path) && fs.statSync(path).size > 0);
    readAhead(file);
    if (fs.existsSync(wal)) readAhead(wal);
    // A cleanly stopped WAL database still asks for a writable sidecar unless
    // opened as immutable. Use normal SQLite handling whenever a journal exists.
    const db = new DatabaseSync(hasJournal ? file : 'file:' + file + '?immutable=1', {readOnly: true});
    try {
        const check = db.prepare('PRAGMA quick_check').all();
        if (check.length !== 1 || Object.values(check[0])[0] !== 'ok') throw Error('Database check failed');
        if (rel.startsWith('gameStore/')) {
            const hasLevel = db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='_lu_world_level'").get();
            const level = hasLevel ? db.prepare('SELECT level FROM _lu_world_level WHERE id=1').get()?.level : 0;
            if (level !== expected) throw Error('Wrong world data level');
        } else if (marketSteps.length) {
            const seen = new Set(db.prepare('SELECT id FROM _lu_market_steps').all().map(row => row.id));
            if (!marketSteps.every(step => seen.has(step))) throw Error('Missing market migration');
        }
    } finally {
        db.close();
    }
}
"""

_VOLUME_SPACE = """
const fs = require("node:fs");
const path = require("node:path");

function copyBytes(directory) {
    let bytes = 0n;
    for (const entry of fs.readdirSync(directory, { withFileTypes: true })) {
        const file = path.join(directory, entry.name);
        if (entry.isDirectory()) bytes += copyBytes(file);
        else if (entry.isFile()) bytes += fs.lstatSync(file, { bigint: true }).size;
    }
    return bytes;
}

const disk = fs.statfsSync("/data", { bigint: true });
console.log(`${copyBytes("/data")} ${disk.bavail * disk.bsize}`);
"""


@dataclass(frozen=True)
class ManagedWorld:
    target: ComposeTarget
    ports: dict[str, int]
    trading: bool
    volume: str

    @property
    def root(self):
        return self.target.project_directory

    @property
    def project(self):
        return self.target.project_name

    def run(self, runner, *args, timeout=30):
        return runner.run(self.target.compose_args(runner.executable, *args), cwd=self.root, timeout=timeout)

    def require_offline(self, runner):
        mounts = (
            StorageMount("volume", self.volume),
            StorageMount("volume", self.project + "-logs"),
            StorageMount("bind", str(self.root / "config")),
            StorageMount("bind", str(self.root / "_local/certs")),
        )
        SaveStorage(self.root, {}, "", runner=runner, project=self.project, mounts=mounts).require_offline()


def _existing_world(root: Path) -> ManagedWorld:
    compose = inspect_path(root, COMPOSE_NAME)
    saved = _read_json(root, COMPOSE_NAME)
    try:
        services = saved["services"]
        server = services["server"]
        ports = {name: int(port["published"]) for name, port in zip(
            ("game", "image", "proxy", "monitor"), server["ports"]
        )}
        ports["market"] = int(services["market"]["ports"][0]["published"])
        cdn = int(server["ports"][6]["published"])
        trading = server["environment"]["EVEJS_LIVING_ECONOMY_STATION_TRADING_ENABLED"] == "1"
        _compose_file(root, DockerClient(root, cdn_port=cdn), trading, existing_only=True)
        if cdn not in (443, 8443):
            raise ValueError("Invalid CDN port.")
    except (KeyError, TypeError, ValueError, IndexError) as error:
        raise ValueError("The Docker project was changed or was set up outside the LU wizard.") from error
    project = _project(root)
    for path in (root / "config", root / "_local", root / "_local/certs"):
        _check_plain(path)
    return ManagedWorld(ComposeTarget(compose, root, project), {**ports, "cdn": cdn}, trading, project + "-world")


def _image_id(runner, world):
    image = runner.run(("image", "inspect", "--format", "{{.Id}}", world.project + ":local"),
                       cwd=world.root).stdout.strip()
    if not _IMAGE_ID.fullmatch(image):
        raise ValueError("The installed Docker image could not be verified.")
    return image


def _require_volume(runner, world):
    _check_volume_ownership(runner, world.root, world.project)
    owner = runner.run(("volume", "inspect", "--format",
                        '{{index .Labels "com.docker.compose.project"}} {{index .Labels "com.docker.compose.volume"}}',
                        world.volume), cwd=world.root).stdout.strip()
    if owner != world.project + " world":
        raise ValueError("The Living Universe world volume does not belong to this Docker project.")


def _require_unused_project(runner, root, project):
    queries = [
        ("ps", "-aq", "--filter", f"label=com.docker.compose.project={project}"),
        ("image", "ls", "-q", "--filter", f"reference={project}:local"),
        ("network", "ls", "-q", "--filter", f"name=^{project}-net$"),
    ]
    queries.extend(("volume", "ls", "-q", "--filter", f"name=^{project}-{suffix}$") for suffix in ("world", "logs"))
    if any(runner.run(query, cwd=root).stdout.strip() for query in queries):
        raise ValueError("A Docker project already uses the generated name. Review the update again.")


def _storage_job(runner, world, image, mounts, *command, timeout, identity=()):
    args = (*_ISOLATED_JOB, "--user", "0:0", "--cap-add", "DAC_OVERRIDE",
            "--cap-add", "CHOWN", "--cap-add", "FOWNER", "--cap-add", "FSETID")
    volume_args = tuple(arg for name, path, read_only in mounts
                        for arg in ("--mount", _mount_string("volume", name, path, read_only=read_only)))
    executable, *script = command
    return runner.run((*args, *identity, *volume_args, "--entrypoint", executable, image, *script),
                      cwd=world.root, timeout=timeout)


def _check_copy_space(runner, world, image, progress):
    """Check the Docker volume's copy demand on the engine's filesystem."""
    _require_volume(runner, world)
    world.require_offline(runner)
    try:
        output = _storage_job(runner, world, image, [(world.volume, "/data", True)],
                              "node", "-e", _VOLUME_SPACE, timeout=120).stdout
    except RuntimeError:
        output = ""
    counts = re.fullmatch(r"([0-9]{1,20}) ([0-9]{1,20})", output.strip())
    if counts is None:
        progress("Docker's free space could not be measured. The update still needs room for a second world.")
        return

    copy_bytes, free_bytes = map(int, counts.groups())
    sizes = f"World copy: about {copy_bytes / 1048576:.1f} MiB. Docker free space: {free_bytes / 1048576:.1f} MiB."
    if copy_bytes > free_bytes:
        raise ValueError(f"Docker does not have enough free space for another copy of this world. {sizes}")
    progress(sizes)


def _verify_data(runner, world, image, version, *, market_steps=()):
    _require_volume(runner, world)
    world.require_offline(runner)
    ticket = uuid4().hex
    job = "lu-verify-" + ticket
    try:
        _storage_job(runner, world, image, [(world.volume, "/data", True)],
                     "node", "-e", _CHECK_DATABASES, "--", str(version.world_data_level),
                     json.dumps(market_steps), timeout=900,
                     identity=("--name", job, "--label", f"{_VERIFY_LABEL}={world.project}",
                               "--label", f"{_TRANSACTION_LABEL}={ticket}"))
    except RuntimeError as error:
        if isinstance(error, DockerCommandError) and error.result.timed_out:
            # Timing out the Docker CLI does not end its container.
            _stop_job(runner, world, job, _VERIFY_LABEL, ticket)
            raise ValueError("The Docker database check timed out. Keep both worlds stopped "
                             "and retry when the drive is less busy.") from error
        raise ValueError("Could not verify the Docker databases, save format, or market migrations.") from error


def _copy_data(runner, source, candidate, image, transaction_id):
    _require_volume(runner, candidate)
    source.require_offline(runner)
    candidate.require_offline(runner)
    _storage_job(runner, source, image,
                 [(source.volume, "/original", True), (candidate.volume, "/copy", False)],
                 "/bin/sh", "-euc",
                 'entries=$(find /copy -mindepth 1 ! -type d -print -quit); test -z "$entries"; '
                 'cp -a /original/. /copy; sync', timeout=900,
                 identity=("--name", candidate.project + "-copy", "--label", f"{_COPY_LABEL}={candidate.project}",
                           "--label", f"{_TRANSACTION_LABEL}={transaction_id}"))
    source.require_offline(runner)
    candidate.require_offline(runner)


def _local_files(source, candidate, *, migrating=False, mod_review=None):
    # Keep the export, settings and client trust inside the new project.
    if os.path.lexists(source / records.RECORDS):
        _check_plain(candidate / "_local")
        (candidate / "_local").mkdir(exist_ok=True)
        records.inherit_records(source, candidate)
    # Retain the candidate release's own version files.
    for rel in ("config", "_local/certs"):
        old, new = source / rel, candidate / rel
        for path in (old.parent, old, new.parent, new):
            _check_plain(path)
        if not old.is_dir():
            raise ValueError(f"The existing Docker world is missing {rel}.")
        new.mkdir(parents=True, exist_ok=True)
        for path in old.iterdir():
            _check_plain(path)
            if rel == "config" and path.name in {Path(STAMP).name, "version.json"}:
                continue
            # LU move-world preserves player LU settings, not the old server's
            # shipped schemas and defaults (notably npc.json and world.json).
            if migrating and rel == "config" and path.name not in {"xeve.json", sandbox.RECORD}:
                # Only carry extension-owned settings that passed the mod review.
                if mod_review is None or f"config/{path.name}" not in dict(mod_review.files):
                    continue
                if os.path.lexists(new / path.name):
                    raise ValueError("A mod setting conflicts with the new release. Your world was kept.")
            if not path.is_file():
                raise ValueError(f"Review custom files in {rel} before updating this Docker world.")
            _check_plain(new / path.name)
            if rel == "_local/certs":
                with os.fdopen(os.open(new / path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
                    stream.write(path.read_bytes())
            else:
                shutil.copy2(path, new / path.name)


def _migration_steps(root, relative):
    if not (root / relative).exists():
        return {}
    path = inspect_path(root, relative, directory=True)
    result = {}
    for entry in path.iterdir():
        numbered = _STEP_NAME.fullmatch(entry.name)
        if entry.suffix != ".js" or (relative == _MARKET_STEPS and not numbered):
            continue
        _check_plain(entry)
        if not numbered or not entry.is_file() or entry.stat().st_size > 1024 * 1024:
            raise ValueError(f"The migration file {entry.name} could not be verified.")
        result[entry.stem] = entry.read_bytes()
    return result


def _new_steps(source, release, relative):
    old = _migration_steps(source, relative)
    new = _migration_steps(release, relative)
    if any(new.get(name) != content for name, content in old.items()):
        raise ValueError("This package removes or changes a migration from the installed release.")
    return sorted(new.keys() - old.keys()), sorted(new)


def _population_revision(root):
    try:
        runtime = inspect_path(root, _NPC_RUNTIME)
    except FileNotFoundError:
        return None
    match = _POPULATION_REVISION.search(runtime.read_text(encoding="utf-8"))
    return int(match[1]) if match else None


def _require_compatible(source, current, release, candidate, mod_review=None):
    # Public patch releases can share a bundle (261218.2 and .3 both use 31).
    if candidate.bundle < current.bundle:
        raise ValueError("This package would downgrade the installed LU bundle.")
    if candidate.bundle == current.bundle:
        if (not current.lu or not candidate.lu or not current.commit or not candidate.commit
                or current.commit == candidate.commit or current.lu.count(".") != candidate.lu.count(".")
                or tuple(map(int, candidate.lu.split("."))) <= tuple(map(int, current.lu.split(".")))):
            raise ValueError("Choose a newer numbered LU release with a different commit.")
    require_release_order(current, candidate)
    if current.evejs != candidate.evejs:
        old, new = current.evejs.strip(), candidate.evejs.strip()
        if not VERSION.fullmatch(old) or not VERSION.fullmatch(new) or old.count(".") != new.count("."):
            raise ValueError("The installed and bundled EveJS versions cannot be compared.")
        if tuple(map(int, new.split("."))) <= tuple(map(int, old.split("."))):
            raise ValueError("This package would downgrade the bundled EveJS version.")
    if candidate.world_data_level < current.world_data_level:
        raise ValueError("The installed save uses a newer data format than this package.")
    old_population = _population_revision(source)
    new_population = _population_revision(release)
    if old_population is not None and new_population is not None and new_population > old_population:
        raise ValueError("This package requires a separate NPC population reset. The current world was kept.")
    world_steps, declared_world_steps = _new_steps(source, release, _WORLD_STEPS)
    _, market_steps = _new_steps(source, release, _MARKET_STEPS)
    format_change = candidate.world_data_level > current.world_data_level
    if format_change and not declared_world_steps:
        raise ValueError("The package changes the save format but contains no save migration.")
    if world_steps and not format_change:
        raise ValueError("The package adds save migrations without raising the save format level.")
    from .mod_manifest import scan_mods

    if mod_review is not None:
        from .lu_upgrade_mods import review
        if review(source, docker=True) != mod_review:
            raise ValueError("The installed Docker mods changed. Check for updates again.")
    elif scan_mods(source):
        raise ValueError("This Docker world has launcher mods. Updating modded Docker worlds is not supported yet.")
    return world_steps, market_steps


def _migrate_data(runner, world, image, current, candidate, world_steps, transaction_id):
    _require_volume(runner, world)
    world.require_offline(runner)
    # Some releases exclude these tools from the image via .dockerignore.
    # Expose the candidate's modules read-only for this job alone.
    modules = inspect_path(world.root, _UPDATE_TOOLS, directory=True)
    for module in ("worldLevel.js", "update.js"):
        inspect_path(world.root, f"{_UPDATE_TOOLS}/{module}")
    if os.name == "posix" and ":" in str(modules):
        raise ValueError("Choose a Docker project path without colons.")
    modules_mount = (("--volume", str(modules) + ":/app/tools/lu-update:ro,Z") if os.name == "posix" else
                     ("--mount", _mount_string("bind", str(modules), "/app/tools/lu-update", read_only=True)))
    args = (*_ISOLATED_JOB, "--user", "1000:1000",
            "--name", world.project + "-migrate", "--label", f"{_MIGRATION_LABEL}={world.project}",
            "--label", f"{_TRANSACTION_LABEL}={transaction_id}",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev",
            "--mount", _mount_string("volume", world.volume, DATA_ROOT),
            *modules_mount,
            "--entrypoint", "node", image, "-e", _MIGRATE_DATABASES, "--",
            DATA_ROOT, str(current.world_data_level), str(candidate.world_data_level), json.dumps(world_steps))

    def outcome(stdout):
        result = json.loads(stdout.splitlines()[-1])
        if result.get("ok") is True:
            return None
        return redact_docker_diagnostic(result.get("error") or "The migration failed.", limit=400)

    try:
        error = runner.run_parsed(args, cwd=world.root, parser=outcome, timeout=900)
    except (RuntimeError, ValueError) as exc:
        raise ValueError("Docker could not complete the save and market migrations on the copy.") from exc
    if error:
        raise ValueError(f"The update could not migrate the copied world. {error}")
    world.require_offline(runner)


def _refresh_copied_tables(runner, world, image, transaction_id):
    # init refuses stale tables. Use only the new image and its own copy of
    # the volume. Compose supplies the same read-only client records as init.
    _require_volume(runner, world)
    world.require_offline(runner)
    if _image_id(runner, world) != image:
        raise ValueError("The new LU image changed before the data rebuild. Keep your original world.")
    if not (world.root / records.RECORDS).is_dir():
        raise ValueError("Re-export the client records for this Docker installation before migrating.")
    for mode, timeout in (("--force", 3600), ("--check", 300)):
        world.run(runner, "run", "--rm", "--no-deps", "--pull", "never",
                  "--name", world.project + "-tables",
                  "--label", f"{_MIGRATION_LABEL}={world.project}",
                  "--label", f"{_TRANSACTION_LABEL}={transaction_id}",
                  "maintenance", "refresh-static-data", mode, timeout=timeout)
    world.require_offline(runner)


def _verified_stopping_ids(runner, world, ids, matches):
    if any(not re.fullmatch(r"[0-9a-f]{12,64}", identifier) for identifier in ids):
        raise ValueError("An interrupted Docker container could not be verified.")

    def verify(stdout):
        containers = json.loads(stdout)
        return (len(containers) == len(ids)
                and all(container["Id"].startswith(identifier) and matches(container)
                        for identifier, container in zip(ids, containers)))

    if not runner.run_parsed(("inspect", *ids), cwd=world.root, parser=verify):
        raise ValueError("A running Docker container does not belong to the interrupted update.")


def _stop_job(runner, world, job_name, owner_label, transaction_id=""):
    query = ("ps", "-q", "--filter", f"name=^/{job_name}$",
             "--filter", f"label={owner_label}={world.project}", "--filter", f"volume={world.volume}")
    if transaction_id:
        query += ("--filter", f"label={_TRANSACTION_LABEL}={transaction_id}")
    job = runner.run(query, cwd=world.root).stdout.strip()
    if not job:
        return

    def matches(container):
        labels = container["Config"]["Labels"]
        return (container["Name"] == "/" + job_name and labels.get(owner_label) == world.project
                and (not transaction_id or labels.get(_TRANSACTION_LABEL) == transaction_id)
                and any(mount["Type"] == "volume" and mount.get("Name") == world.volume
                        for mount in container["Mounts"]))

    _verified_stopping_ids(runner, world, (job,), matches)
    try:
        runner.run(("stop", "--time", "15", job), cwd=world.root, timeout=30)
    except RuntimeError:
        if runner.run(query, cwd=world.root).stdout.strip():
            raise


def _stop_candidate(runner, world, transaction_id="", *, stop_services=True):
    _check_volume_ownership(runner, world.root, world.project)
    if transaction_id:
        _stop_job(runner, world, world.project + "-copy", _COPY_LABEL, transaction_id)
        _stop_job(runner, world, world.project + "-tables", _MIGRATION_LABEL, transaction_id)
    _stop_job(runner, world, world.project + "-migrate", _MIGRATION_LABEL, transaction_id)
    if not stop_services:
        return
    active = runner.run(("ps", "-q", "--filter", "label=com.docker.compose.project=" + world.project),
                        cwd=world.root).stdout.split()
    if active:
        from .lu_docker_stop import stop_lu_game
        from .runtime.docker_compose import docker_container_runtime_identity

        games = []
        others = []

        def matches(container):
            labels = container["Config"]["Labels"]
            if labels.get("com.docker.compose.service") == "server":
                cid = container["Id"]
                epoch = docker_container_runtime_identity(
                    cid, container["State"]["StartedAt"], expected_short_id=cid[:12])
                games.append((cid, epoch))
            else:
                others.append(container["Id"])
            return (labels.get("com.docker.compose.project") == world.project
                    and labels.get("com.docker.compose.service") in SERVICES
                    and canonical_key(labels.get("com.docker.compose.project.working_dir", "")) == canonical_key(world.root)
                    and canonical_key(labels.get("com.docker.compose.project.config_files", "")) ==
                    canonical_key(world.target.compose_file))

        _verified_stopping_ids(runner, world, active, matches)
        # A plain docker stop signals the whole tini -g group, including the
        # save worker. Use Home's verified leader-only shutdown before Market.
        if len(games) > 1:
            raise ValueError("Multiple LU Game containers are running for the update.")
        if games:
            stop_lu_game(runner, world.target, games[0],
                         target_matches=lambda: _existing_world(world.root) == world)
        if others:
            runner.run(("stop", "--time", "50", *others), cwd=world.root, timeout=135)
    world.require_offline(runner)


def _validate_boot(runner, world, *, image=None, on_boot=None):
    from .lu_stopped_volume import Gate
    Gate(runner,world.target,image=image).verify(trial=True)
    if on_boot is not None:
        on_boot()
    # A migrated world can spend over ten minutes rebuilding the active
    # simulation. Keep the CLI alive for the full Compose health window.
    world.run(runner, "up", "-d", "--no-build", "--wait", "--wait-timeout",
              str(BOOT_WAIT_SECONDS), "market", "server", timeout=BOOT_WAIT_SECONDS + 30)
    report = ComposeInspector(runner).preflight(world.target)
    if not report.ok or report.config is None:
        raise ValueError("The updated Docker stack did not pass its readiness check.")
    endpoints = report.config.endpoints
    if not (probe_endpoint(endpoints.game, timeout=2)
            and probe_http_health(endpoints.market, timeout=12)
            and probe_http_health(endpoints.proxy, timeout=12)):
        raise ValueError("The updated Game, Market, or proxy did not respond on its local port.")


class DockerWorldUpdater:
    # Only the managed batch flow owns a complete mod review and lifecycle lease.
    mod_review = None

    def __init__(self, root, settings, *, profile_id: str, journal_dir: Path):
        self.root = resolve_linux_parent(Path(root))
        self.settings = settings
        self.profile_id = profile_id
        self.journal_dir = journal_dir
        profile_record_path(journal_dir, profile_id)
        self._return_review = None
        self._opened_record = self._record()
        if self._matches_selected_copy(self._opened_record):
            # The original can be independently verified even if the new
            # installation has a damaged Compose document or is unavailable.
            self.world = None
            self._candidate_at_open = self._candidate_identity(self._opened_record)
            return
        self.world = _existing_world(self.root)
        if (settings.get("docker_control_policy") != "managed"
                or Path(settings.get("docker_compose_file", "")) != self.world.target.compose_file
                or settings.get("docker_project_name") != self.world.project):
            raise ValueError("Docker updates require an LU Docker installation set up by the launcher.")
        load_download(self.root)

    @property
    def interrupted(self):
        return (self._record() is not None or docker_update_pending(self.root, self.journal_dir))

    @property
    def can_resume(self):
        record = self._record()
        return (record is not None and record.state == "ready" and bool(record.mount_digest)
                and canonical_key(self.root) == canonical_key(record.source_root))

    def _matches_selected_copy(self, record):
        return bool(record is not None and record.state == "ready" and record.profile_id == self.profile_id
                    and self.settings.get("active_installation_profile") == self.profile_id
                    and self.settings.get("installation_kind") == "living_universe"
                    and self.settings.get("runtime_backend") == "docker_compose"
                    and self.settings.get("docker_control_policy") == "managed"
                    and self.settings.get("lu_docker_transaction_id") == record.transaction_id
                    and self.settings.get("lu_docker_previous_image") == record.source_image
                    and self.settings.get("lu_docker_previous_root") == str(record.source_root)
                    and self.settings.get("evejs_root") == str(record.candidate_root)
                    and self.settings.get("docker_project_name") == _project(record.candidate_root)
                    and self.settings.get("docker_compose_file") == str(record.candidate_root / COMPOSE_NAME)
                    and self.root == record.candidate_root)

    @staticmethod
    def _candidate_identity(record):
        for parent in (*reversed(record.candidate_root.parents), record.candidate_root):
            _check_plain(parent)
        try:
            info = record.candidate_root.lstat()
        except FileNotFoundError:
            return None
        if not record.candidate_root.is_dir() or not info.st_ino:
            raise ValueError("The saved installation no longer matches this update. Both worlds were kept.")
        return (info.st_dev, info.st_ino)

    @property
    def can_return(self):
        record = self._record()
        return (self._matches_selected_copy(record) and self._opened_record == record
                and self._candidate_at_open == self._candidate_identity(record))

    @property
    def return_summary(self):
        from src.i18n import translate_ui_phrase as tr
        record = self._opened_record
        if not self._matches_selected_copy(record):
            return ""
        def label(value):
            parts = (value.get("lu"), value.get("evejs"))
            return " / ".join(part for part in parts if isinstance(part, str) and VERSION.fullmatch(part))
        lines = [tr("Original world") + " · " + label(record.source_version), str(record.source_root),
                 tr("Interrupted copy") + " · " + label(record.candidate_version), str(record.candidate_root)]
        if not record.source_mount_digest:
            lines += ["", tr("This older update cannot verify the original files against their earlier contents. Review the installation before returning.")]
        return chr(10).join(lines)

    def _require_selected(self):
        if not self.can_return:
            raise ValueError("The saved installation no longer matches this update. Both worlds were kept.")
        return self._opened_record

    @staticmethod
    def _check_unused_copy(record, runner):
        # Never pass the candidate's Compose document to a process. Filter
        # using only the profile-derived project name and the two fixed mounts.
        folder = record.candidate_root
        for path in (folder, folder / "config", folder / "_local", folder / "_local/certs"):
            _check_plain(path)
        project = _project(folder)
        mounts = (StorageMount("volume", project + "-world"), StorageMount("volume", project + "-logs"),
                  StorageMount("bind", str(folder / "config")), StorageMount("bind", str(folder / "_local/certs")))
        SaveStorage(record.source_root, {}, "", runner=runner, project=project, mounts=mounts).require_offline()

    @staticmethod
    def _verify_original_folder(record):
        signature = require_original(record)
        load_download(record.source_root)
        if asdict(read_world_version(record.source_root)) != record.source_version:
            raise ValueError("The original installation has changed. Check its files before returning. Both worlds were kept.")
        return signature

    def return_original(self, *, progress):
        self._return_review = None
        with self._journal_lock():
            record = self._require_selected()
            expected = self._verify_original_folder(record)
            original = _existing_world(record.source_root)
            with _setup_lock(original.root):
                runner = _require_local(DockerCommandRunner(), original.root)
                self._check_unused_copy(record, runner)
                original.require_offline(runner)
                if _image_id(runner, original) != record.source_image:
                    raise ValueError("The previous Docker image is missing or has changed.")
                progress("Checking the original Docker world…")
                _verify_data(runner, original, record.source_image, read_world_version(original.root))
                self._check_unused_copy(record, runner)
                original.require_offline(runner)
                if (_image_id(runner, original) != record.source_image or expected != self._verify_original_folder(record)
                        or self._require_selected() != record):
                    raise ValueError("The original installation has changed. Check its files before returning. Both worlds were kept.")
                self._return_review = (record, expected)
                return {"evejs_root": str(original.root), "docker_compose_file": str(original.target.compose_file),
                        "docker_project_name": original.project, "lu_source_mode": "downloaded",
                        "lu_docker_previous_root": "", "lu_docker_previous_image": "",
                        "lu_docker_transaction_id": "", "lu_recovery_return": record.transaction_id}

    def validate_return(self, root, transaction_id):
        record = self._require_selected()
        if (self._return_review is None or self._return_review[0] != record
                or root != record.source_root or transaction_id != record.transaction_id
                or self._verify_original_folder(record) != self._return_review[1]):
            raise ValueError("The saved installation no longer matches this update. Both worlds were kept.")

    def finalize_return(self, persisted_root, transaction_id):
        with self._journal_lock():
            self.validate_return(persisted_root, transaction_id)
            sync_directory(self.journal_dir.parent)
            getattr(self, "confirm_persisted_selection", lambda: None)()
            finish_record(self.journal_dir, self._opened_record, "retained")
            self._return_review = None

    def _record(self):
        return read_profile_record(self.journal_dir, self.profile_id)

    def _journal_lock(self):
        profile_record_path(self.journal_dir, self.profile_id)
        self.journal_dir.mkdir(parents=True, exist_ok=True)
        return _setup_lock(self.journal_dir)


    def preview(self, archive, release, *, progress, offer=None, trusted_digest=None, cancel=None):
        if self.interrupted:
            raise ValueError("Recover the interrupted Docker update first.")
        current = read_world_version(self.root)
        downloaded = install_from_package(release, archive, progress=progress, cancel=cancel,
                                          trusted_digest=trusted_digest, offer=offer,
                                          on_created=getattr(self, "review_created", None))
        candidate = read_world_version(release)
        if candidate.bundle <= 0 or candidate.commit != downloaded.commit:
            raise ValueError("Choose a numbered LU archive whose version stamp matches its Git commit.")
        if offer is not None:
            offer.check_contents(candidate, downloaded)
        progress("Checking Docker world and Market compatibility. No update is being applied.")
        _, market_steps = _require_compatible(self.root, current, release, candidate, getattr(self, "mod_review", None))
        report = ("The launcher will copy this Docker world, including its market, into a separate volume "
                  "and check that Game and Market start. The current world stays available for rollback. "
                  "The launcher checks Docker free space for the world copy. The image, database migrations, "
                  "and host disk may need extra room.")
        if candidate.world_data_level != current.world_data_level or market_steps:
            report += "\n\nAny save and market migrations run on the copy before Game and Market start."
        if needs_move(current, candidate):
            if not (self.root / records.RECORDS).is_dir():
                raise ValueError("Re-export the client records for this Docker installation before migrating.")
            records.validate_records(self.root, records.records_dir(self.root))
            report += ("\n\nThis move also rebuilds the game tables. LU settings are kept. Other server "
                       "configuration uses the new release defaults. Your original project stays intact.")
        progress("Verifying the extracted Living Universe files…")
        reviewed = ReviewedFiles.capture(release)
        return UpdatePlan(release, current, candidate, downloaded.package_sha256_verified, report, reviewed)

    def apply(self, plan, *, progress):
        with self._journal_lock(), _setup_lock(self.root):
            return self._apply(plan, progress)

    def _apply(self, plan, progress):
        self.world = _existing_world(self.root)
        if self.interrupted:
            raise ValueError("Recover the interrupted Docker update first.")
        plan.verify_files()
        receipt = load_download(plan.release)
        if (read_world_version(self.root) != plan.current or read_world_version(plan.release) != plan.candidate
                or receipt.commit != plan.candidate.commit):
            raise ValueError("The installed or staged version changed. Review the package again.")
        world_steps, market_steps = _require_compatible(
            self.root, plan.current, plan.release, plan.candidate, mod_review=self.mod_review)
        runner = _require_local(DockerCommandRunner(), self.root)
        self.world.require_offline(runner)
        sandbox_id = sandbox.profile(self.root)
        source_inputs = mounted_identity(self.root)
        previous_image = _image_id(runner, self.world)
        progress("Checking the current Game and Market databases.")
        _verify_data(runner, self.world, previous_image, plan.current)
        _check_copy_space(runner, self.world, previous_image, progress)
        record = DockerUpdateRecord(
            self.profile_id, uuid4().hex, str(self.root), previous_image,
            asdict(plan.current), asdict(plan.candidate), list(market_steps),
        )
        root = record.candidate_root
        _check_plain(root)
        if root.exists() or docker_update_pending(root, self.journal_dir):
            raise ValueError("The generated Docker update folder is already in use. Review the update again.")
        project = _project(root)
        _require_unused_project(runner, self.root, project)
        # Database and free-space checks may have taken a while.
        plan.verify_files()
        if getattr(self, "before_reserve", None):
            self.before_reserve(record)
        write_profile_record(self.journal_dir, record)
        root.mkdir()
        write_candidate_stamp(record)
        sync_directory(root.parent)
        # Move the review tree on the same drive, preserving the ownership stamp.
        for item in plan.release.iterdir():
            _check_plain(item)
            destination = root / item.name
            if destination.exists():
                raise ValueError("The reviewed package conflicts with the reserved Docker update folder.")
            item.rename(destination)
        if getattr(self, "review_transferred", None):
            self.review_transferred()
        (root / RECEIPT_FILE).write_text(json.dumps(asdict(replace(receipt, target=str(root)))), encoding="utf-8")
        if sandbox.inherit_seed(self.root, root) != sandbox_id:
            raise ValueError(sandbox.PROBLEM)
        migrating = needs_move(plan.current, plan.candidate)
        _local_files(self.root, root, migrating=migrating, mod_review=self.mod_review)
        if migrating:
            from .lu_upgrade_sandbox import carry_docker
            carry_docker(self.root, root)
        if sandbox.profile(root) != sandbox_id:
            raise ValueError(sandbox.PROBLEM)
        document = compose_document(root, self.world.ports, cdn_port=self.world.ports["cdn"],
                                    trading=self.world.trading, sandbox_id=sandbox_id,
                                    client_records=(root / records.RECORDS).is_dir())
        from .lu_offline_settings import apply_compose, overrides
        apply_compose(document, overrides(_read_json(self.root, COMPOSE_NAME)), sandbox_id)
        (root / COMPOSE_NAME).write_text(json.dumps(document), encoding="utf-8")
        candidate = _existing_world(root)
        require_candidate_stamp(record)
        record = bind_inputs(replace(record, state="preparing"), source_inputs)
        write_profile_record(self.journal_dir, record)
        started_trial = False
        def mark_trial():
            nonlocal started_trial
            started_trial = True
        try:
            progress("Building the new Living Universe Docker image.")
            from .lu_docker import build_options
            with build_options(candidate.root) as options:
                candidate.run(runner, *options, "build", "init", timeout=1800)
            _check_copy_space(runner, self.world, previous_image, progress)
            candidate.run(runner, "create", "--no-build", "market", timeout=120)
            progress("Copying your world and market to a separate Docker volume.")
            _copy_data(runner, self.world, candidate, previous_image, record.transaction_id)
            image = _image_id(runner, candidate)
            if plan.candidate.world_data_level != plan.current.world_data_level or market_steps:
                progress("Applying save and market migrations to the copied world.")
                _migrate_data(runner, candidate, image, plan.current, plan.candidate, world_steps, record.transaction_id)
            if migrating:
                progress("Rebuilding and checking game data on the copied Docker world…")
                _refresh_copied_tables(runner, candidate, image, record.transaction_id)
            _verify_data(runner, candidate, image, plan.candidate, market_steps=market_steps)
            progress("Checking that the updated Game, Market and proxy start.")
            _validate_boot(runner, candidate, image=image, on_boot=mark_trial)
        finally:
            _stop_candidate(runner, candidate, record.transaction_id, stop_services=started_trial)

        _verify_data(runner, candidate, image, plan.candidate, market_steps=market_steps)
        self.world.require_offline(runner)
        if _image_id(runner, candidate) != image or _image_id(runner, self.world) != previous_image:
            raise ValueError("A Docker image changed during the update. Both worlds were kept.")
        self._require_inputs(record)
        if self.mod_review is not None and self.mod_review.has_mods:
            # Keep third-party code out of the stock image build and database trial.
            # The normal launcher still owns compatibility approval on first play.
            from .lu_docker_upgrade import carry_mods
            progress("Checking mods and preparing the new Docker loader settings.")
            carry_mods(self.world, candidate, self.mod_review)
            if mounted_identity(root, include_mods=False) != record.candidate_mount_digest:
                raise ValueError("The copied Docker configuration changed before activation.")
            record = bind_inputs(record, source_inputs)
        record = replace(record, state="ready", candidate_image=image)
        write_profile_record(self.journal_dir, record)
        return self._activation_settings(record, candidate)

    @staticmethod
    def _activation_settings(record, candidate):
        return {
            "evejs_root": str(candidate.root), "docker_compose_file": str(candidate.target.compose_file),
            "docker_project_name": candidate.project, "lu_source_mode": "downloaded",
            "lu_docker_previous_root": record.source, "lu_docker_previous_image": record.source_image,
            "lu_docker_transaction_id": record.transaction_id,
        }

    def _candidate(self, record):
        require_candidate_stamp(record)
        if (load_download(record.candidate_root).commit != record.candidate_version["commit"]
                or asdict(read_world_version(record.candidate_root)) != record.candidate_version):
            raise ValueError("The Docker candidate no longer matches the reviewed update.")
        return _existing_world(record.candidate_root)

    def _require_source(self, record):
        if (canonical_key(self.root) != canonical_key(record.source_root)
                or asdict(read_world_version(self.root)) != record.source_version
                or self.settings.get("lu_docker_transaction_id") == record.transaction_id):
            raise ValueError("The installation selected for the Docker update has changed. Both worlds were kept.")

    def _require_inputs(self, record):
        require_inputs(record)
        if self._record() != record:
            raise ValueError("The Docker update review changed. Both worlds were kept.")

    def resume(self, *, progress):
        with self._journal_lock(), _setup_lock(self.root):
            record = self._record()
            if record is None or record.state != "ready":
                raise ValueError("There is no verified Docker update to resume.")
            self._require_source(record)
            self._require_inputs(record)
            candidate = self._candidate(record)
            if candidate.ports != self.world.ports:
                raise ValueError("The Docker candidate uses different ports. Both worlds were kept.")
            runner = _require_local(DockerCommandRunner(), self.root)
            self.world.require_offline(runner)
            candidate.require_offline(runner)
            if _image_id(runner, self.world) != record.source_image or _image_id(runner, candidate) != record.candidate_image:
                raise ValueError("An image for the interrupted Docker update has changed. Both worlds were kept.")
            progress("Checking the previously verified Docker world and market.")
            _verify_data(runner, candidate, record.candidate_image, read_world_version(candidate.root),
                         market_steps=record.market_steps)
            self._require_inputs(record)
            return self._activation_settings(record, candidate)

    def validate_activation(self, candidate_root, transaction_id):
        record = self._record()
        self._check_ready_identity(record, candidate_root, transaction_id)
        self._require_source(record)
        self._require_inputs(record)
        self._candidate(record)

    @staticmethod
    def _check_ready_identity(record, candidate_root, transaction_id):
        if (record is None or record.state != "ready" or record.transaction_id != transaction_id
                or canonical_key(record.candidate_root) != canonical_key(candidate_root)):
            raise ValueError("The saved Docker update no longer matches the verified candidate. Both worlds were kept.")

    def finalize_activation(self, persisted_root, persisted_transaction_id):
        with self._journal_lock():
            record = self._record()
            if record is None and activation_finished(self.journal_dir, self.profile_id,
                                                        persisted_root, persisted_transaction_id):
                return
            self._finalize(record, persisted_root, persisted_transaction_id)

    def _finalize(self, record, persisted_root, persisted_transaction_id):
        self._check_ready_identity(record, persisted_root, persisted_transaction_id)
        self._require_inputs(record)
        self._candidate(record)
        # Config already fsynced its contents and replaced its file. Persist the
        # directory entry before releasing the interlock after a profile switch.
        sync_directory(self.journal_dir.parent)
        getattr(self, "confirm_persisted_selection", lambda: None)()
        finish_record(self.journal_dir, record, "activated")


    def rollback_review(self):
        from .lu_rollback_target import docker
        return docker(self)

    def rollback(self, *, progress, expected=None):
        from .lu_rollback_target import CHANGED
        with self._journal_lock(), _setup_lock(self.root):
            if self.interrupted:
                raise ValueError("Recover the interrupted Docker update first.")
            from .lu_rollback_target import docker
            runner = _require_local(DockerCommandRunner(), self.root)
            target = docker(self, runner)
            if expected is not None and target != expected:
                raise ValueError(CHANGED)
            self.world = _existing_world(self.root)
            load_download(self.root)
            previous = resolve_linux_parent(Path(self.settings.get("lu_docker_previous_root", "")))
            if previous.parent != self.root.parent or previous == self.root:
                raise ValueError("No previous Docker world is registered for this installation.")
            load_download(previous)
            previous_world = _existing_world(previous)
            if previous_world.ports != self.world.ports:
                raise ValueError("The previous Docker world uses different ports.")
            self.world.require_offline(runner)
            _require_volume(runner, self.world)
            image = _image_id(runner, previous_world)
            if image != self.settings.get("lu_docker_previous_image"):
                raise ValueError("The previous Docker image is missing or has changed.")
            progress("Checking the previous Docker world and market.")
            _verify_data(runner, previous_world, image, read_world_version(previous))
            if docker(self, runner) != target:
                raise ValueError(CHANGED)
            return {
                "evejs_root": str(previous), "docker_compose_file": str(previous_world.target.compose_file),
                "docker_project_name": previous_world.project, "lu_docker_previous_root": str(self.root),
                "lu_docker_previous_image": _image_id(runner, self.world), "lu_docker_transaction_id": "",
            }

    def recover(self, *, expected=None):
        # A missing candidate does not grant permission to create files under
        # its name. Verification must succeed before clearing either interlock.
        if self._matches_selected_copy(self._opened_record):
            with self._journal_lock():
                record = self._require_selected()
                if expected is not None and record != expected:
                    raise ValueError("The Docker update review changed. Both worlds were kept.")
                self.world = self._candidate(record)
                self._finalize(record, self.root, self.settings.get("lu_docker_transaction_id", ""))
                return "The verified Docker update was already selected. Recovery is complete."
        with self._journal_lock(), _setup_lock(self.root):
            record = self._record()
            if expected is not None and record != expected:
                raise ValueError("The Docker update review changed. Both worlds were kept.")
            if record is None:
                return self._recover_legacy()
            if canonical_key(self.root) == canonical_key(record.candidate_root):
                raise ValueError("The saved installation no longer matches this update. Both worlds were kept.")

            self._require_source(record)
            if record.state != "reserved":
                runner = _require_local(DockerCommandRunner(), self.root)
                if record.state == "preparing":
                    _stop_candidate(runner, self._candidate(record), record.transaction_id)
                else:
                    self._check_unused_copy(record, runner)
                    self._verify_original_folder(record)
                    if _image_id(runner, self.world) != record.source_image:
                        raise ValueError("The previous Docker image is missing or has changed.")
                    _verify_data(runner, self.world, record.source_image, read_world_version(self.root))
                self.world.require_offline(runner)
            if self._record() != record:
                raise ValueError("The Docker update review changed. Both worlds were kept.")
            getattr(self, "confirm_persisted_selection", lambda: None)()
            finish_record(self.journal_dir, record, "retained")
            return "The previous Docker world is still selected. Any update files were kept in " + str(record.candidate_root)

    def _recover_legacy(self):
        record = _read_json(self.root, PENDING)
        folder = record.get("folder", "")
        if not isinstance(folder, str) or not _GENERATION.fullmatch(folder):
            raise ValueError("The interrupted Docker update record is invalid.")
        root = self.root.with_name(folder)
        if root == self.root or load_download(root).commit != record.get("commit"):
            raise ValueError("The interrupted update folder no longer matches its record.")
        candidate = _existing_world(root)
        runner = _require_local(DockerCommandRunner(), self.root)
        self.world.require_offline(runner)
        _stop_candidate(runner, candidate)
        getattr(self, "confirm_persisted_selection", lambda: None)()
        (self.root / PENDING).unlink()
        sync_directory(self.root)
        return "The previous Docker world is still selected. The interrupted copy was kept in " + str(root)
