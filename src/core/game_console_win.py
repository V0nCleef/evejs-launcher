"""Give the direct Windows Game process its own keyboard shutdown path.

EveJS can read Ctrl+C from a raw terminal and delegate shutdown to Scheduler
and Wallet. Broadcasting Ctrl+Break to their shared console instead can tear
down those children before Game asks them to commit outstanding work.
"""
import base64
import ctypes
from ctypes import wintypes as wt
import os
from pathlib import Path
import time


# Popen redirects both output streams to the launcher log file. The child
# must open its new console's input after creation. This fixed prelude runs
# before index.js, never in the worker threads or forks inheriting execArgv.
# Queue early cancellation in raw mode until EveJS attaches its Ctrl+C reader.
# Only EveJS handles the input and dispatches its normal shutdown hooks.
_INPUT = r"""
import {openSync} from "node:fs";
import {ReadStream} from "node:tty";
import {isMainThread} from "node:worker_threads";
if (isMainThread && process.ppid === PARENT_PID) {
  const input = new ReadStream(openSync("\\\\.\\CONIN$", "r+"));
  if (!input.isTTY) throw new Error("Missing private EveJS console input");
  input.setRawMode(true);
  Object.defineProperty(process, "stdin", {value: input, configurable:true});
  process.env.EVEJS_CONSOLE_CTRL_C_SHUTDOWN = "1";
}
"""


def terminal_argument():
    code = _INPUT.replace("PARENT_PID", str(os.getpid())).encode("ascii")
    return "--import=data:text/javascript;base64," + base64.b64encode(code).decode("ascii")


def supports_terminal(entry: Path) -> bool:
    # Preserve the old process contract for builds without the Ctrl+C reader.
    with entry.open("rb") as stream:
        script = stream.read(65536)
    return all(token in script for token in (
        b"EVEJS_CONSOLE_CTRL_C_SHUTDOWN", b"setRawMode(true)",
        b"shutdownAndExit", b"chunk.includes(0x03)",
    ))


class _Key(ctypes.Structure):
    _fields_ = [
        ("down", wt.BOOL), ("repeat", wt.WORD), ("vk", wt.WORD),
        ("scan", wt.WORD), ("char", wt.WCHAR), ("state", wt.DWORD),
    ]


class _Input(ctypes.Structure):
    _fields_ = [("event", wt.WORD), ("key", _Key)]


def send_ctrl_c(owns_target) -> bool:
    """Write the raw key to the already attached, verified private console."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID,
                                   wt.DWORD, wt.DWORD, wt.HANDLE]
    kernel.CreateFileW.restype = wt.HANDLE
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    kernel.GetConsoleMode.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    kernel.WriteConsoleInputW.argtypes = [
        wt.HANDLE, ctypes.POINTER(_Input), wt.DWORD, ctypes.POINTER(wt.DWORD),
    ]
    handle = kernel.CreateFileW("CONIN$", 0xC0000000, 3, None, 3, 0, None)
    if not handle or handle == wt.HANDLE(-1).value:
        return False
    try:
        # A user can cancel startup before the entry point has installed its
        # reader. Never inject input into a cooked console or broadcast a signal.
        deadline = time.monotonic() + 10
        mode = wt.DWORD()
        while True:
            if not owns_target() or not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
                return False
            if not mode.value & 3:  # ENABLE_PROCESSED_INPUT | ENABLE_LINE_INPUT
                break
            if time.monotonic() >= deadline:
                return False
            time.sleep(.05)
        events = (_Input * 2)(*(_Input(1, _Key(down, 1, 0x43, 0x2E, "\x03", 8))
                                for down in (True, False)))
        count = wt.DWORD()
        return bool(owns_target() and kernel.WriteConsoleInputW(
            handle, events, len(events), ctypes.byref(count)) and count.value == len(events))
    finally:
        kernel.CloseHandle(handle)
