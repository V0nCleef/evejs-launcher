"""Stop the verified LU World leader. Tini -g would interrupt all of its writers."""
from hashlib import sha256
import json
import re
import time

from .lu_archive_review import _object, _read
from .lu_stopped_volume import _host_path, pinned as pin_local
from .runtime.docker_cli import DockerCommandError
from .runtime.docker_compose import docker_container_runtime_identity


# No shell, environment dump, writable files or signal through PID 1. The
# second exec must find the same namespace, init, wrapper and World process.
_PROGRAM = rb"""
import hashlib, os, signal, stat, sys, time
from pathlib import Path

def need(ok):
    if not ok:
        raise ValueError()

def read(path):
    with path.open('rb') as stream:
        raw = stream.read(65537)
    need(0 < len(raw) <= 65536)
    return raw

def child(pid):
    children = read(Path('/proc')/str(pid)/'task'/str(pid)/'children').split()
    need(len(children) == 1 and children[0].isdigit())
    return int(children[0])

def inspect_process(pid, parent, image, cwd):
    proc = Path('/proc')/str(pid)
    fields = read(proc/'stat').rsplit(b')', 1)[1].split()
    need(fields[0] not in (b'Z', b'X') and int(fields[1]) == parent)
    need(proc.stat().st_uid == os.geteuid() and os.readlink(proc/'exe') == image)
    need(os.readlink(proc/'cwd') == cwd)
    return fields[19], read(proc/'cmdline')

def identify(expected):
    need(os.geteuid() == os.getuid() != 0)
    namespace = os.readlink('/proc/self/ns/pid')
    need(namespace == os.readlink('/proc/1/ns/pid'))
    start, argv = inspect_process(1, 0, '/usr/bin/tini', '/app')
    need(hashlib.sha256(argv).hexdigest() == expected)
    args = argv.split(b'\0')
    need(args[:3] == [b'/usr/bin/tini', b'-g', b'--'] and args[-2:] == [b'server', b''])
    parent = 1
    pins = [namespace, start]
    if args[3:5] == [b'node', b'-e']:
        parent = child(1)
        stamp, wrapper = inspect_process(parent, 1, '/usr/local/bin/node', '/app')
        need(wrapper == b'\0'.join(args[3:]))
        pins.extend((parent, stamp))
    else:
        need(args[3:-2] == [b'/app/docker/entrypoint.sh'])
    game = child(parent)
    stamp, command = inspect_process(game, parent, '/usr/local/bin/node', '/app/server')
    need(command == (b'node\0--report-on-fatalerror\0--report-uncaught-exception\0'
                     b'--report-dir=/var/lib/evejs/logs/node-reports\0--max-old-space-size=8192\0.\0'))
    pins.extend((game, stamp))
    return game, hashlib.sha256(repr(pins).encode()).hexdigest()

def warm_store(store, deadline):
    # A cold multi-GB database on rotating storage can leave the LU writer
    # faulting random pages throughout its entire bounded shutdown window.
    # Read regular files sequentially, before that window starts. Never
    # open SQLite, take a lock, change a file or rely on any data we read.
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    budget = 8192 * 1024**2
    for name in ('gamestore.sqlite', 'gamestore.sqlite-wal'):
        fd = os.open(name, flags, dir_fd=store)
        try:
            s = os.fstat(fd)
            if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_uid != os.geteuid():
                return
            if name == 'gamestore.sqlite' and s.st_size < 1024**3:
                return
            left = min(budget, s.st_size)
            while left > 0 and time.monotonic() < deadline:
                block = os.read(fd, min(left, 1024**2))
                if not block:
                    return
                left -= len(block)
                budget -= len(block)
        finally:
            os.close(fd)

def prepare_stop():
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    root = os.open('/var/lib/evejs', flags)
    try:
        store = os.open('gameStore', flags, dir_fd=root)
        try:
            warm_store(store, time.monotonic() + 150)
        finally:
            os.close(store)
    finally:
        os.close(root)

def main(expected, previous):
    game, token = identify(expected)
    if previous == 'probe':
        try:
            prepare_stop()
        except OSError:
            pass  # Optional cache hint. All process and exit checks still apply.
        need(identify(expected) == (game, token))
        print(token)
        return
    need(previous == token)
    fd = os.pidfd_open(game)
    try:
        need(identify(expected) == (game, token))
        signal.pidfd_send_signal(fd, signal.SIGTERM)
    finally:
        os.close(fd)
    print('sent')

if __name__ == '__main__':
    try:
        main(*sys.argv[1:])
    except Exception:
        sys.exit(1)
"""

# Limit inspection to the public launch contract and runtime identity.
_FIELDS = (
    '.Id', '.State.StartedAt', '.State.Status', '.State.ExitCode', '.State.OOMKilled',
    '.Config.User', '.Config.WorkingDir', '.HostConfig.PidMode', '.HostConfig.Privileged',
    '.HostConfig.RestartPolicy.Name', '.Path', '.Args',
    *(f'(index .Config.Labels "com.docker.compose.{key}")'
      for key in ('service', 'project', 'oneoff', 'project.working_dir', 'project.config_files')),
)
_INSPECT = '[' + ','.join('{{json ' + field + '}}' for field in _FIELDS) + ']'
_UNVERIFIED = "Could not verify the LU Docker Game process. Check the selected project and Game console. Market was not stopped."
_UNCLEAN = "LU Docker Game did not confirm a clean exit. Check the Game console before retrying. Market was not stopped."


def _need(condition):
    if not condition:
        raise ValueError(_UNVERIFIED)


def _entrypoint(target):
    from .lu_docker_update import _existing_world
    # Includes the validated legacy, Sandbox and explicit population layouts.
    _need(_existing_world(target.project_directory).target == target)
    service = _object(_read(target.compose_file, 65536)[0])["services"]["server"]
    return service.get("entrypoint", ["/usr/bin/tini", "-g", "--", "/app/docker/entrypoint.sh"]) + ["server"]


def _status(raw, target, binding, argv):
    (cid, started, state, code, oom, user, cwd, namespace, privileged, restart,
     path, args, service, project, oneoff, root, files) = json.loads(raw)
    epoch = docker_container_runtime_identity(cid, started, expected_short_id=cid[:12])
    _need((cid, epoch) == binding and state in ("running", "exited") and type(code) is int and oom is False)
    _need(user == "node" and cwd == "/app" and not namespace and privileged is False and restart in ("", "no"))
    _need([path, *args] == argv and service == "server" and project == target.project_name and oneoff.lower() == "false")
    _need(_host_path(root, target.project_directory) and _host_path(files.removesuffix(",-"), target.compose_file))
    return state, code


def stop_lu_game(runner, target, binding, *, target_matches, pinned=False):
    """Check the container and its PID namespace twice, then wait for the same epoch to exit 0."""
    try:
        cid, _ = binding
        _need(re.fullmatch("[0-9a-f]{64}", cid))
        argv = _entrypoint(target)
        fingerprint = sha256(("\0".join(argv) + "\0").encode()).hexdigest()
        if not pinned:
            runner = pin_local(runner, target)

        def inspect():
            return runner.run_parsed(("inspect", "--type", "container", "--format", _INSPECT, cid),
                cwd=target.project_directory, timeout=8,
                parser=lambda raw: _status(raw, target, binding, argv))

        def execute(previous):
            result = runner.run_with_input(
                ("exec", "-i", cid, "/usr/bin/python3", "-I", "-S", "-B", "-", fingerprint, previous),
                cwd=target.project_directory, input_bytes=_PROGRAM, timeout=175 if previous == "probe" else 10)
            _need(result.ok and not result.truncated)
            return result.stdout.strip()

        _need(inspect()[0] == "running")
        token = execute("probe")
        _need(re.fullmatch("[0-9a-f]{64}", token))
        _need(inspect()[0] == "running" and target_matches())
        _need(execute(token) == "sent")
    except (DockerCommandError, OSError, ValueError, TypeError, KeyError, AttributeError):
        raise ValueError(_UNVERIFIED) from None

    # The first synchronous pass alone can take 5s per dirty table before
    # LU starts its storage retries, worker drain and final hooks.
    deadline = time.monotonic() + 600
    detail = "Timed out waiting for the save to finish."
    while time.monotonic() < deadline:
        try:
            state, code = inspect()
        except DockerCommandError as error:
            if error.result.timed_out:
                # The engine can miss a single inspect deadline during heavy
                # writes. Only repeat the read. Never signal the process twice.
                detail = "Docker timed out checking the Game process."
                time.sleep(.5)
                continue
            detail = "Docker could not inspect the Game process."
            break
        except (OSError, ValueError):
            detail = "The original Game process could no longer be verified."
            break
        if state == "exited":
            if code == 0 and target_matches():
                return
            detail = f"Game exited with code {code}." if code else "The selected project changed."
            break
        time.sleep(.5)
    raise ValueError(f"{_UNCLEAN} {detail}")
