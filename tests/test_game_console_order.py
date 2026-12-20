"""Game drives its children's save order. Console broadcast must stay disabled."""
from pathlib import Path
import os
import shutil
import subprocess
from types import SimpleNamespace
import time
from unittest.mock import Mock

import pytest

from src.core import game_console_win as control
from src.workers.server_worker import ServiceStopWorker


def test_only_select_the_supported_terminal_protocol(tmp_path):
    entry = tmp_path / "index.js"
    markers = (b"EVEJS_CONSOLE_CTRL_C_SHUTDOWN", b"setRawMode(true)",
               b"shutdownAndExit", b"chunk.includes(0x03)")
    for missing in markers:
        entry.write_bytes(b" ".join(part for part in markers if part != missing))
        assert not control.supports_terminal(entry)
    entry.write_bytes(b" ".join(markers))
    assert control.supports_terminal(entry)


@pytest.mark.parametrize("binding", ["windows", "linux"])
def test_refused_or_delayed_console_never_forces_a_shared_save(tmp_path, binding):
    for request in (False, True):
        game = SimpleNamespace(poll=lambda: None)
        if binding == "windows":
            game.game_console_input = tmp_path / "node.exe"
        else:
            game.shared_store_game = True
        market = SimpleNamespace(poll=lambda: None)
        force = Mock()
        clock = [0.]

        def advance(delay):
            clock[0] += delay

        stop = ServiceStopWorker(game, market, graceful_game_stop_fn=lambda _: request,
                                 game_graceful_timeout_sec=1, force_kill_fn=force, allow_force_game_kill=True,
                                 clock_fn=lambda: clock[0], sleep_fn=advance)
        stop._stop_market = Mock()
        observed = []
        stop.completed.connect(observed.append)
        stop.run()
        assert len(observed) == 1 and observed[0].game_error
        assert not observed[0].game_stopped and not observed[0].market_stopped
        force.assert_not_called()
        stop._stop_market.assert_not_called()


@pytest.mark.skipif(os.name != "nt", reason="Private console and pinned Windows handle")
@pytest.mark.parametrize("handoff", [False, True])
def test_actual_win32_terminal_reaches_only_the_owned_node_parent(tmp_path, handoff):
    from src.core import platform_win as windows
    from src.core.process_identity_win import capture_process_identity, ReconnectedProcess
    from src.core.runtime_handoff import _validate_records

    binary = shutil.which("node")
    if not binary:
        pytest.skip("This Windows test requires Node.js")
    node = Path(binary).resolve()
    child = tmp_path / "helper.cjs"
    child.write_text("""
        for (const name of ['SIGBREAK','SIGINT']) process.on(name,()=>process.exit(6));
        process.on('message',x=>{console.log('child saved');process.exit(x==='save'?0:5)});
        process.on('disconnect',()=>process.exit(5));
        process.send('ready');
    """)
    (tmp_path / "index.js").write_text("""
        if (process.env.EVEJS_CONSOLE_CTRL_C_SHUTDOWN !== '1' || !process.stdin.isTTY) process.exit(2);
        const child = require('node:child_process').fork('helper.cjs',{stdio:['ignore','inherit','inherit','ipc']});
        if (!process.stdin.isRaw) process.exit(3);
        process.stdin.setRawMode(true);
        // Early cancel can precede the entry point's console listener.
        setTimeout(() => {
            process.stdin.on('data',data=>{if(data.includes(3)) child.send('save')});
        }, 500);
        process.stdin.unref();
        child.on('message',()=>console.log('started'));
        child.on('exit',code=>process.exit(code));
        setTimeout(()=>process.exit(4),15000);
    """)
    log = tmp_path / "output"
    with log.open("wb") as stream:
        process = subprocess.Popen(
            [node, control.terminal_argument(), "."], cwd=tmp_path, stdin=subprocess.DEVNULL,
            stdout=stream, stderr=subprocess.STDOUT, **windows.get_graceful_server_process_flags())
    target = process
    try:
        until = time.monotonic() + 10
        while b"started" not in log.read_bytes() and process.poll() is None and time.monotonic() < until:
            time.sleep(.025)
        assert b"started" in log.read_bytes(), log.read_text(errors="replace")[-512:]
        if handoff:
            identity = capture_process_identity(process)
            record = {"kind": "game", "process": identity.payload(), "game_console_input": True}
            assert _validate_records([record]) == [record]
            with pytest.raises(ValueError):
                _validate_records([dict(record, kind="market")])
            with pytest.raises(ValueError):
                _validate_records([dict(record, game_console_input=1)])
            target = ReconnectedProcess(identity)
        target.game_console_input = tmp_path / "wrong" / "node.exe"
        assert not windows.request_game_console_input(target)
        assert process.poll() is None
        target.game_console_input = node
        assert ServiceStopWorker._default_graceful_game_stop(target)
        assert process.wait(timeout=12) == 0
        assert log.read_text().splitlines() == ["started", "child saved"]
    finally:
        if process.poll() is None:
            process.wait(timeout=20)
        if handoff and target is not process:
            target.poll()
