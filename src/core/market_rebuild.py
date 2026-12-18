"""Official stock seed generation in a detached location only. No live swap."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from . import market_engine as engine
from . import market_fork as fork
from . import new_playthrough as factory
from .market_engine import require

PRESETS = {
    "jita_new_caldari": ("Jita + New Caldari", [30000142, 30000145]),
    "jita_only": ("Jita only", [30000142]),
    "new_caldari_only": ("New Caldari only", [30000145]),
}
TOOL = "tools/market-seed/"
COMMON = "externalservices/market-server/crates/market-common/"
CONFIG = TOOL + "config/market-seed.local.toml"
FILES = (TOOL+"Cargo.toml", TOOL+"Cargo.lock", TOOL+"src/main.rs", TOOL+"src/config.rs",
         COMMON+"Cargo.toml", COMMON+"src/lib.rs", CONFIG)
STATIC = ("stations", "solarSystems", "itemTypes")


def _sources(identity):
    return {key: factory._stock(Path(identity["root"]), key, identity["version"]) for key in FILES}


def capabilities(settings):
    """Report source compatibility only. The caller must not infer write eligibility."""
    identity = fork._identity(settings)
    fork._definitions(identity)
    _sources(identity)
    return dict(version=identity["version"], backend=identity["backend"], tool="market-seed v1",
                presets={key: spec[0] for key, spec in PRESETS.items()}, can_install=False)


def _config(original, data, output):
    text = original.decode("utf8").replace("\r\n", "\n")
    for old, new in (("../../_local/gameStore/data", data),
                     ("../../externalservices/market-server/data/generated/market.sqlite", output)):
        require(text.count('"'+old+'"') == 1, "The stock seed configuration differs.")
        text = text.replace('"'+old+'"', json.dumps(str(new), ensure_ascii=False))
    return text


def _native(root, work, sources, preset):
    # Keep MSVC's nested build paths short, including for deep backup locations.
    if os.name == "nt" and len(str(work)) > 145:
        parent = factory._directory(Path(tempfile.gettempdir()))
        require(not parent.is_relative_to(root), "Use a temporary folder outside EveJS.")
        with tempfile.TemporaryDirectory(dir=parent, prefix="ms-") as name:
            short = Path(name)
            _compile_seed(root, short, sources, preset)
            book = short/"book.sqlite"
            original = engine.digest(book)
            with book.open("rb") as src, (work/"book.sqlite").open("xb") as dst:
                shutil.copyfileobj(src,dst,1024**2)
            require(engine.digest(work/"book.sqlite")==original)
        return
    _compile_seed(root, work, sources, preset)


def _compile_seed(root, work, sources, preset):
    from .native_seed import verified_binary
    binary = verified_binary(root, work)
    for key, body in sources.items():
        dest = work/key
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as f:
            f.write(body)
    stamps = {}
    for key in STATIC:
        source = root/"_local/gameStore/data"/key/"data.json"
        stamps[source] = engine.stamp(source)
        target = work/"static"/key/"data.json"
        target.parent.mkdir(parents=True)
        with source.open("rb") as src, target.open("xb") as dst:
            require(os.path.samestat(engine.ordinary(source), os.fstat(src.fileno())))
            shutil.copyfileobj(src, dst, 1024**2)
    with (work/"detached.toml").open("x", encoding="utf8") as f:
        f.write(_config(sources[CONFIG], "static", "book.sqlite"))
    # Do not execute Cargo from the installation, inherit custom Rust wrappers,
    # use a live target folder, or modify the user's Cargo lockfile.
    env = {k:v for k,v in factory.external_process_environment().items()
           if not k.upper().startswith(("EVEJS_", "RUST", "CARGO_", "SQLITE_", "LIBSQLITE3_"))}
    env.update(TEMP=str(work), TMP=str(work), TMPDIR=str(work), CARGO_NET_OFFLINE="true")
    if binary:
        command = [str(binary)]
    else:
        cargo = shutil.which("cargo")
        require(cargo and Path(cargo).is_absolute() and not Path(cargo).resolve().is_relative_to(root),
                "Install Rust and Cargo and prepare the stock dependencies before rebuilding.")
        command = [cargo, "run", "--release", "--offline", "--locked", "--jobs", "2",
                   "--target-dir", str(work/"target"), "--manifest-path", TOOL+"Cargo.toml","--"]
    command += ["--config", "detached.toml", "build", "--preset", preset]
    result = subprocess.run(command, cwd=work, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    require(result.returncode == 0,
            "Official market-seed failed. Check the offline Cargo cache, build tools and generated static records.")
    require(all(engine.stamp(path) == old for path, old in stamps.items()),
            "Static records changed during generation.")


def _docker(store, work, sources, preset):
    from .pilot_docker_store import _stream
    from .save_migration_storage import _mount_string
    storage = store.storage
    text = _config(sources[CONFIG], "/var/lib/evejs/gameStore/data", "/tmp/book.sqlite")
    checks = "".join(hashlib.sha256(body).hexdigest()+"  /app/"+key+"\n" for key,body in sources.items())
    # No host bind and no writable world. Stream only the detached book out of the container.
    script = """set -eu
printf '%s' "$1" | sha256sum --check --status -
printf '%s' "$2" > /tmp/seed.toml
/usr/local/bin/market-seed --config /tmp/seed.toml build --preset "$3" >&2
for ext in -wal -shm -journal; do test ! -e "/tmp/book.sqlite$ext"; done
cat /tmp/book.sqlite"""
    args = (store._runner.executable, "--host", store._endpoint, "run", "--rm", "--pull", "never",
            "--network", "none", "--read-only", "--security-opt", "no-new-privileges",
            "--cap-drop", "ALL", "--user", "node", "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=2g",
            "--label", "evejs.market-seed="+storage.project,
            "--mount", _mount_string("volume",storage.mounts[0].source,"/var/lib/evejs",read_only=True),
            "--entrypoint", "/bin/sh", storage.node, "-c", script, "seed", checks, text, preset)
    store.require_offline()
    with (work/"book.sqlite").open("xb") as target:
        require(_stream(args, storage.root, target=target)==0, "The isolated Docker seed build failed.")
    store.require_offline()


def _verify(book, ddl, preset):
    before = engine.stamp(book)
    with engine.read(book) as db:
        stats, metadata = engine.inspect_market(db, ddl, 0)
        record = json.loads(metadata)
        require(record["selection_mode"] == preset and record["selected_solar_system_ids"] == PRESETS[preset][1]
                and record["seed_buy_orders_enabled"] and record["history_days_seeded"] == 30
                and stats["sell_rows"] == stats["buy_rows"] == record["seed_row_count"]
                == record["station_count"] * record["market_type_count"]
                and stats["history_rows"] == 30 * record["market_type_count"]
                and not any(stats[k] for k in engine.COUNT[3:]), "The generated Market does not match the reviewed preset.")
        for table, field in (("stations", "station_count"), ("market_types","market_type_count"),
                             ("solar_systems","solar_system_count"), ("regions","region_count")):
            require(db.execute("SELECT COUNT(*) FROM "+table).fetchone()[0] == record[field])
        require([r[0] for r in db.execute("SELECT solar_system_id FROM solar_systems ORDER BY 1")] == PRESETS[preset][1])
    require(engine.stamp(book)==before)
    return dict(stats, sha256=engine.digest(book), preset=preset)


def generate(settings, output, preset="jita_new_caldari"):
    """Generate to a new detached file in a private, empty directory. Never replace a Market."""
    require(type(preset) is str and preset in PRESETS, "Select a supported stock Market preset.")
    identity = fork._identity(settings)
    root = Path(identity["root"])
    output = Path(output)
    folder = factory._directory(output.parent)
    require(not folder.is_relative_to(root) and not root.is_relative_to(folder)
            and not any(folder.iterdir()) and output.name == "seed.sqlite",
            "Use an empty, separate staging directory and the filename seed.sqlite.")
    for item in (settings, *(p["settings"] for p in settings.get("installation_profiles", []))):
        for key in ("evejs_root", "client_path", "linux_setup_root", "shared_settings_folder"):
            if item.get(key):
                require(not folder.is_relative_to(Path(item[key]).resolve()))
    require(shutil.disk_usage(folder).free > 2*1024**3, "At least 2 GiB free is required for staging.")
    ddl = fork._definitions(identity)
    sources = _sources(identity)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".seed-") as tmp:
        work = Path(tmp)
        if identity["backend"] == "native":
            from .save_migration_storage import resolve_storage
            storage = resolve_storage(root, settings)
            storage.require_offline()
            _native(root, work, sources, preset)
        else:
            from .pilot_docker_store import PilotDockerStore
            storage = PilotDockerStore(root, settings)
            _docker(storage, work, sources, preset)
        book = work/"book.sqlite"
        info = _verify(book, ddl, preset)
        storage.require_offline()
        require(fork._identity(settings)==identity and _sources(identity)==sources)
        require(not any(os.path.lexists(str(output)+suffix) for suffix in ("","-wal","-shm","-journal")))
        factory._publish(book, output)
        require(engine.digest(output)==info["sha256"])
    return dict(info, version=identity["version"], installed=False)

