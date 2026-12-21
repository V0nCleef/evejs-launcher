import json
import sqlite3
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from src.core import lu_docker, lu_docker_records, lu_docker_sandbox, lu_offline_settings
from src.core.runtime.character_display import DISPLAY_SCRIPT
from src.core.runtime.data import DataSourceError, DockerExportDataSource, _map_roster_accounts
from src.core.runtime.character_roster import ROSTER_IDENTITIES_SCRIPT, ROSTER_SCRIPT
from src.core.runtime.docker_compose import ComposeTarget
from src.core.service_status import DockerControlPolicy
from test_docker_data_source import FakeRunner, _record


def _lu_export(root, layout, state="exited"):
    (root / "config").mkdir()
    (root / "_local/certs").mkdir(parents=True)
    (root / "package.json").write_text('{"version":"261130.2"}')
    identity = None
    if layout in {"sandbox", "override"}:
        identity = "a" * 32
        (root / lu_docker_sandbox.PROFILE).write_text("{}")
        (root / "config" / lu_docker_sandbox.RECORD).write_bytes(
            lu_docker_sandbox._encode(identity, None, None))
        (root / lu_docker_records.RECORDS / lu_docker_records.BUILD).mkdir(parents=True)
    ports = dict(game=43101, image=43102, proxy=43103, market=43104, monitor=43105)
    doc = lu_docker.compose_document(root, ports, cdn_port=8443, trading=True, sandbox_id=identity,
                                     client_records=bool(identity), legacy=layout == "legacy")
    if layout == "override":
        lu_offline_settings.apply_compose(doc, {lu_offline_settings.KEYS[0]: 15000}, identity)
    target = ComposeTarget(root / lu_docker.COMPOSE_NAME, root, doc["name"])
    target.compose_file.write_text(json.dumps(doc))
    account = dict(accountId=1, accountName="fixture", banned=False, isGM=False)
    player = dict(characterId="10", characterName="Pilot", **account)
    roster = json.dumps(dict(accounts=[account], players=[player]))
    runner = FakeRunner([roster, roster], display_payload='{"players":[{"characterId":"10","balance":42}]}')
    return DockerExportDataSource(target, _record(state), runner, "fixture",
                                  control_policy=DockerControlPolicy.MANAGED)


@pytest.mark.parametrize("layout,state", [
    ("legacy", "exited"), ("ordinary", "exited"), ("sandbox", "running"),
    ("sandbox", "exited"), ("sandbox", "created"), ("override", "exited"),
])
def test_offline_lu_queries_keep_the_image_guards_without_starting_sandbox(tmp_path, layout, state):
    source = _lu_export(tmp_path.resolve(), layout, state)
    target, runner = source.target, source.runner
    before = target.compose_file.read_bytes()
    prefix = ("exec", "-T") if state == "running" else ("run", "--rm", "--no-deps", "-T")
    if state != "running" and layout in {"sandbox", "override"}:
        prefix += ("--pull", "never", "--entrypoint", "/app/docker/entrypoint.sh")
    query = target.compose_args(runner.executable, *prefix, "-e", "NODE_OPTIONS=", "server", "node", "-e")
    assert source.load_accounts()[0].characters[0].isk == 42
    published = []
    source.load_accounts_progressively(lambda accounts: published.extend(accounts) or True)
    assert published[0].characters[0].name == "Pilot"
    assert source.get_character_detail(10) == {"balance": 42}
    assert [args for args, _, _ in runner.calls] == [
        (*query, ROSTER_SCRIPT), (*query, DISPLAY_SCRIPT),
        (*query, ROSTER_IDENTITIES_SCRIPT), (*query, DISPLAY_SCRIPT), (*query, DISPLAY_SCRIPT, "10"),
    ]
    assert target.compose_file.read_bytes() == before
    assert not (tmp_path / "config" / lu_docker_sandbox.RUNNING).exists()


@pytest.mark.parametrize("state", ["exited", "running"])
@pytest.mark.parametrize("metadata", ["unreadable", "newer"])
def test_lu_details_never_fall_back_to_missing_config_editor(tmp_path, state, metadata):
    source = _lu_export(tmp_path.resolve(), "sandbox", state)
    (tmp_path / "package.json").write_text("{" if metadata == "unreadable" else '{"version":"261220.3"}')
    assert source.get_character_detail(10) == {"balance": 42}
    (args, _, _), = source.runner.calls
    assert args[-4:] == ("node", "-e", DISPLAY_SCRIPT, "10")
    assert ("--entrypoint" in args) == (state == "exited")
    with pytest.raises(DataSourceError, match="read-only"):
        source._command(10)


@pytest.mark.parametrize("fault", ["connect-only", "pending", "entrypoint", "project", "override"])
def test_offline_lu_queries_refuse_unknown_or_busy_projects(tmp_path, fault):
    source = _lu_export(tmp_path.resolve(), "sandbox")
    if fault == "connect-only":
        source.control_policy = DockerControlPolicy.CONNECT_ONLY
    elif fault == "pending":
        (tmp_path / "config" / lu_docker_sandbox.RUNNING).write_text("a" * 32 + "\n", newline="")
    elif fault == "entrypoint":
        doc = json.loads(source.target.compose_file.read_bytes())
        doc["services"]["server"]["entrypoint"] = ["/bin/sh"]
        source.target.compose_file.write_text(json.dumps(doc))
    elif fault == "project":
        source.target = replace(source.target, project_name="other")
    else:
        source.target = replace(source.target, override_files=(tmp_path / "other.yaml",))
    with pytest.raises(DataSourceError) as error:
        source.load_accounts()
    assert error.value.code == ("connect_only_stopped" if fault == "connect-only" else "unsupported_layout")
    assert not source.runner.calls


def test_roster_requires_real_accounts_and_ignores_order_of_unmatched_rows():
    valid = dict(characterId="10", characterName="Pilot", accountId=1, accountName="real", banned=False, isGM=False)
    unmatched = dict(valid, characterId="11", accountId=99, accountName="Unknown account")
    for players in ([unmatched, valid], [valid, unmatched], [dict(unmatched, accountId=None), valid]):
        accounts = _map_roster_accounts({"accounts": [{"accountId": 1, "accountName": "real"}], "players": players})
        assert [(a.username, [c.char_id for c in a.characters]) for a in accounts] == [("real", [10])]
    assert _map_roster_accounts({"accounts": [], "players": [unmatched]}) == []
    with pytest.raises(DataSourceError):
        _map_roster_accounts({"players": [valid]})


@pytest.mark.parametrize("schema", [0, 35, 36])
def test_readonly_roster_script_uses_snapshot_join_and_never_requests_detail(tmp_path, schema):
    database = tmp_path / "gamestore.sqlite"
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE accounts (key TEXT PRIMARY KEY, json TEXT)")
        db.execute("CREATE TABLE characters (key TEXT PRIMARY KEY, json TEXT)")
        if schema:
            db.execute("PRAGMA application_id = 1163282244")
            db.execute(f"PRAGMA user_version = {schema}")
            db.execute("CREATE TABLE character_wallets (legacy_key TEXT PRIMARY KEY, balance_cents INTEGER)")
            db.execute("INSERT INTO character_wallets VALUES (?,?)", ("character:10", 12345600))
        else:
            db.execute("CREATE TABLE walletAuthorityState (key TEXT PRIMARY KEY, json TEXT)")
            db.execute("INSERT INTO walletAuthorityState VALUES (?,?)", ("character:10", '{"balance":123456}'))
        db.execute("CREATE TABLE solarSystems (key TEXT PRIMARY KEY, json TEXT)")
        db.execute("INSERT INTO solarSystems VALUES (?,?)",("30000142",'{"solarSystemName":"Jita"}'))
        db.execute("INSERT INTO accounts VALUES (?, ?)", ("real", json.dumps({"id": 1, "role": "0", "password": "not-exported"})))
        for identity, name, account in ((10, "Zulu Pilot", 1), (11, "AAA Bot", 99), (12, "Retired", None)):
            db.execute("INSERT INTO characters VALUES (?, ?)", (str(identity), json.dumps({"characterName": name, "accountId": account,"solarSystemID":30000142,"balance":1})))
    before = database.read_bytes()
    # Exercise the real SQL/JSON projection against Node's built-in SQLite.
    # Production uses better-sqlite3 inside the selected server container.
    harness = r'''
const vm=require('node:vm'),fs=require('node:fs');
const {DatabaseSync}=require('node:sqlite');
const source=JSON.parse(fs.readFileSync(0,'utf8'));
class Database extends DatabaseSync {
 constructor(){super(process.argv[1],{readOnly:true});}
 pragma(sql, options){
   if (options?.simple) return this.prepare('PRAGMA '+sql).get()[sql];
   this.exec('PRAGMA '+sql);
 }
}
vm.runInNewContext(source,{require:id=>id.endsWith('better-sqlite3')?Database:require(id),process:{stdout:process.stdout,argv:['node']},console});
'''
    result = subprocess.run(["node", "-e", harness, str(database)], input=json.dumps(ROSTER_SCRIPT), text=True, capture_output=True, check=True, timeout=10)
    payload = json.loads(result.stdout)
    assert "not-exported" not in result.stdout
    assert [p["characterName"] for p in payload["players"]] == ["Zulu Pilot"]
    assert payload["skippedRecords"] == 2
    assert payload["players"][0]["balance"] == 123456 and payload["players"][0]["solarSystemName"] == "Jita"
    assert _map_roster_accounts(payload)[0].username == "real"
    result = subprocess.run(
        ["node", "-e", harness, str(database)], input=json.dumps(ROSTER_IDENTITIES_SCRIPT),
        text=True, capture_output=True, check=True, timeout=10,
    )
    early = json.loads(result.stdout)
    assert early["accounts"] == payload["accounts"]
    assert early["players"] == [{
        "characterId": "10", "characterName": "Zulu Pilot", **early["accounts"][0],
    }]
    assert _map_roster_accounts(early)[0].characters[0].name == "Zulu Pilot"
    assert database.read_bytes() == before
