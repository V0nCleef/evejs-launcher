"""Run the in-container program against a simulated procfs and a recording CLI."""
from hashlib import sha256
import json
from pathlib import PurePosixPath
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.core import lu_docker_sandbox as sandbox, lu_docker_stop as stop
from src.core.runtime.docker_compose import ComposeTarget, docker_container_runtime_identity


def command(sandboxed):
    args = sandbox.entrypoint("a"*32) if sandboxed else ["/usr/bin/tini","-g","--","/app/docker/entrypoint.sh"]
    return args + ["server"]


def fingerprint(args):
    return sha256(("\0".join(args)+"\0").encode()).hexdigest()


@pytest.mark.parametrize("layout", ["legacy", "ordinary", "sandbox", "override"])
def test_recognizes_only_the_generated_server_command(tmp_path, layout):
    from src.core import lu_docker, lu_offline_settings
    root = tmp_path.resolve()
    (root / "config").mkdir()
    (root / "_local/certs").mkdir(parents=True)
    identity = None
    if layout in {"sandbox", "override"}:
        identity = "a" * 32
        (root / sandbox.PROFILE).write_text("{}")
        (root / "config" / sandbox.RECORD).write_bytes(sandbox._encode(identity, None, None))
        (root / "config" / sandbox.RUNNING).write_bytes((identity + "\n").encode())
    ports = dict(game=43101, image=43102, proxy=43103, market=43104, monitor=43105)
    doc = lu_docker.compose_document(root, ports, cdn_port=8443, trading=True,
        sandbox_id=identity, client_records=False, legacy=layout=="legacy")
    if layout == "override":
        lu_offline_settings.apply_compose(doc, {lu_offline_settings.KEYS[0]: 15000}, identity)
    compose = root / lu_docker.COMPOSE_NAME
    compose.write_text(json.dumps(doc))
    target = ComposeTarget(compose, root, doc["name"])
    expected = doc["services"]["server"].get("entrypoint", command(False)[:-1])
    assert stop._entrypoint(target) == [*expected, "server"]
    doc["services"]["server"]["entrypoint"] = ["/bin/sh"]
    compose.write_text(json.dumps(doc))
    with pytest.raises(ValueError):
        stop._entrypoint(target)


def program(sandboxed):
    scope = {"__name__": "fixture"}
    exec(compile(stop._PROGRAM, "lu_stop.py", "exec"), scope)
    argv = command(sandboxed)
    tree = {}
    links = {"/proc/self/ns/pid": "pid:[1122]", "/proc/1/ns/pid": "pid:[1122]"}

    def process(pid, ppid, exe, cwd, args, children):
        base = f"/proc/{pid}"
        tree[base+"/stat"] = (f"{pid} (proc) S {ppid} "+"0 "*17+"200").encode()
        tree[base+"/cmdline"] = ("\0".join(args)+"\0").encode()
        tree[base+f"/task/{pid}/children"] = children
        links[base+"/exe"] = exe
        links[base+"/cwd"] = cwd

    process(1, 0, "/usr/bin/tini", "/app", argv, b"7 " if sandboxed else b"12 ")
    if sandboxed:
        process(7, 1, "/usr/local/bin/node", "/app", argv[3:], b"12 ")
    process(12, 7 if sandboxed else 1, "/usr/local/bin/node", "/app/server",
            ["node","--report-on-fatalerror","--report-uncaught-exception",
             "--report-dir=/var/lib/evejs/logs/node-reports","--max-old-space-size=8192","."], b"19 20 ")
    class Proc(PurePosixPath):
        def stat(self):
            return SimpleNamespace(st_uid=1000)
    scope.update(Path=Proc, read=lambda path: tree[str(path)],
                 os=SimpleNamespace(getuid=lambda:1000, geteuid=lambda:1000, readlink=lambda p:links[str(p)],
                                    pidfd_open=Mock(return_value=112), close=Mock()),
                 signal=SimpleNamespace(SIGTERM=15, pidfd_send_signal=Mock()))
    return SimpleNamespace(**scope), fingerprint(argv), tree, links


@pytest.mark.parametrize("sandboxed", [False, True])
def test_process_tree_only_signals_world(sandboxed):
    script, signature, tree, _ = program(sandboxed)
    game, token = script.identify(signature)
    assert game == 12 and tree["/proc/12/task/12/children"] == b"19 20 "
    script.main(signature, token)
    script.os.pidfd_open.assert_called_once_with(12)
    script.signal.pidfd_send_signal.assert_called_once_with(112, 15)
    script.os.close.assert_called_once_with(112)


@pytest.mark.parametrize("kind", ["regular", "linked", "other-owner", "pipe", "small", "deadline", "unreadable"])
def test_large_store_read_ahead_is_bounded_and_read_only(kind):
    script, _, _, _ = program(False)
    calls = []
    def open_file(name, flags, *, dir_fd=None):
        calls.append((name, flags, dir_fd))
        return len(calls)
    page = b"x" * 1024**2
    def read_file(fd, size):
        assert 0 < size <= 1024**2
        if kind == "unreadable":
            raise OSError("permission denied")
        return page
    api = script.os
    api.O_DIRECTORY, api.O_RDONLY, api.O_NOFOLLOW, api.O_NONBLOCK = 16, 1, 2, 4
    api.open = open_file
    api.read = Mock(side_effect=read_file)
    api.fstat = lambda fd: SimpleNamespace(
        st_mode=0o010600 if kind == "pipe" else 0o100600,
        st_nlink=2 if kind == "linked" else 1,
        st_uid=2000 if kind == "other-owner" else 1000,
        st_size=512 if kind == "small" else (1024**3 if fd == 3 else 1024**2))
    if kind == "deadline":
        script.prepare_stop.__globals__["time"] = SimpleNamespace(monotonic=iter([0,151,152]).__next__)
    if kind == "unreadable":
        with pytest.raises(OSError):
            script.prepare_stop()
    else:
        script.prepare_stop()
    assert calls[:3] == [("/var/lib/evejs", 19, None), ("gameStore", 19, 1), ("gamestore.sqlite", 7, 2)]
    assert api.read.call_count == {"regular": 1025, "unreadable": 1}.get(kind, 0)
    if kind == "regular":
        assert calls[3] == ("gamestore.sqlite-wal", 7, 2)
    assert sorted(x.args[0] for x in api.close.call_args_list) == list(range(1, len(calls)+1))


@pytest.mark.parametrize("changed", [False, True])
def test_read_ahead_never_signals_or_masks_replacement(changed, capsys):
    script, signature, tree, _ = program(True)
    _, token = script.identify(signature)
    def prepare():
        if changed:
            path = "/proc/12/stat"
            tree[path] = tree[path].replace(b"200", b"201")
        raise OSError("cache unavailable")
    script.main.__globals__["prepare_stop"] = prepare
    if changed:
        with pytest.raises(ValueError):
            script.main(signature, "probe")
    else:
        script.main(signature, "probe")
        assert capsys.readouterr().out.strip() == token
    script.signal.pidfd_send_signal.assert_not_called()


@pytest.mark.parametrize("fault", ["wrong-init", "wrapper", "wrong-parent", "ambiguous", "image",
                                    "cwd", "namespace", "argv", "uid", "after-pin", "changed"])
def test_tree_drift_never_signals_a_process(fault):
    script, signature, tree, links = program(True)
    _, token = script.identify(signature)
    if fault == "wrong-init":
        tree["/proc/1/cmdline"] += b"x"
    if fault == "wrapper":
        tree["/proc/7/cmdline"] += b"x"
    if fault == "wrong-parent":
        tree["/proc/12/stat"] = tree["/proc/12/stat"].replace(b"S 7", b"S 1")
    if fault == "ambiguous":
        tree["/proc/7/task/7/children"] += b"22 "
    if fault == "image":
        links["/proc/12/exe"] = "/usr/local/bin/other"
    if fault == "cwd":
        links["/proc/12/cwd"] = "/app"
    if fault == "namespace":
        links["/proc/1/ns/pid"] = "pid:[888]"
    if fault == "argv":
        tree["/proc/12/cmdline"] = b"node\0worker.js\0"
    if fault == "uid":
        script.os.geteuid = lambda: 0
    if fault == "after-pin":
        def replace(pid):
            tree["/proc/12/stat"] += b"1"
            return 112
        script.os.pidfd_open.side_effect = replace
    if fault == "changed":
        tree["/proc/1/stat"] += b"1"
    with pytest.raises(ValueError):
        script.main(signature, token)
    script.signal.pidfd_send_signal.assert_not_called()


@pytest.mark.parametrize("sandboxed", [True, False])
@pytest.mark.parametrize("fault", [None, "role", "pid-mode", "project", "label", "restart", "nonzero",
                                    "changed", "bad-probe", "refused", "timeout", "slow-inspect",
                                    "slow-inspect-replaced", "inspect-failed"])
def test_only_the_same_clean_runtime_permits_completion(tmp_path, monkeypatch, sandboxed, fault):
    target = ComposeTarget(tmp_path / "compose.lu-public.json", tmp_path, "lu-public-test")
    argv = command(sandboxed)
    cid, when = "c"*64, "2026-12-19T12:31:00Z"
    binding = (cid, docker_container_runtime_identity(cid, when, expected_short_id=cid[:12]))
    monkeypatch.setattr(stop, "_entrypoint", lambda t: argv)
    calls = []
    inspected = []

    def inspect(args, *, cwd, timeout, parser):
        assert args == ("inspect","--type","container","--format",stop._INSPECT,cid)
        state = "exited" if len(calls)==2 else "running"
        if state == "exited":
            inspected.append(cid)
            if len(inspected) == 1 and fault in ("slow-inspect", "slow-inspect-replaced", "inspect-failed"):
                raise stop.DockerCommandError("inspect", SimpleNamespace(
                    timed_out=fault != "inspect-failed", returncode=1))
        row = [cid, when, state, int(fault=="nonzero"), False, "node", "/app", "", False, "no",
               argv[0], argv[1:], "server", target.project_name, "False", str(tmp_path), str(target.compose_file)]
        if (fault == "restart" and calls) or (fault == "slow-inspect-replaced" and inspected):
            row[1] = "2026-12-19T12:31:01Z"
        for name, pos, value in [("role",12,"market"), ("pid-mode",7,"host"),
                                 ("project",13,"other"), ("label",14,"True")]:
            if fault == name:
                row[pos] = value
        return parser(json.dumps(row))

    def invoke(args, *, cwd, timeout, input_bytes):
        assert input_bytes == stop._PROGRAM and len(input_bytes) <= 16384
        assert args == ("exec","-i",cid,"/usr/bin/python3","-I","-S","-B","-",
                        fingerprint(argv), "probe" if not calls else "a"*64)
        calls.append(args)
        response = ("a"*64 if fault != "bad-probe" else "bad") if len(calls)==1 else "sent"
        return SimpleNamespace(ok=not (fault=="refused" and len(calls)==2), truncated=False, stdout=response)

    runner = SimpleNamespace(run_parsed=inspect, run_with_input=invoke)
    pin = Mock(return_value=runner)
    monkeypatch.setattr(stop, "pin_local", pin)
    if fault == "timeout":
        monkeypatch.setattr(stop, "time", SimpleNamespace(monotonic=iter([0,601]).__next__))
    def attempt():
        stop.stop_lu_game(runner, target, binding, target_matches=lambda: fault!="changed")
    if fault in (None, "slow-inspect"):
        attempt()
    else:
        with pytest.raises(ValueError):
            attempt()
    pin.assert_called_once_with(runner, target)
    if fault in ("slow-inspect", "slow-inspect-replaced"):
        assert inspected == [cid, cid]
    if fault == "inspect-failed":
        assert inspected == [cid]
    assert len(calls) == (0 if fault in {"role","pid-mode","project","label"}
                          else 1 if fault in {"restart","changed","bad-probe"} else 2)
