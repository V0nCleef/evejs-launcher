"""Owned, bounded build/test scratch. Never adopts historical QA directories."""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time
import uuid

KIND = "evejs-launcher-owned-run-v1"


def write_json(path: Path, value):
    temporary = path.with_name(path.name + ".new-" + uuid.uuid4().hex)
    with temporary.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(value, indent=2) + "\n")
    temporary.replace(path)


def redirected(path: Path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def owned(project: Path, target: Path):
    project, target = Path(os.path.abspath(project)), Path(os.path.abspath(target))
    if project.resolve(strict=True) != project:
        raise ValueError(f"Redirected project ancestor: {project}")
    if target == project or not target.is_relative_to(project):
        raise ValueError(f"Outside project: {target}")
    # Check every existing ancestor; resolve() alone silently follows junctions.
    if redirected(project):
        raise ValueError(f"Redirected project: {project}")
    entry = project
    for part in target.relative_to(project).parts:
        entry /= part
        if os.path.lexists(entry) and redirected(entry):
            raise ValueError(f"Redirected output: {entry}")
    return target


def remove_owned(project: Path, target: Path):
    """Remove ordinary entries only; leave reparse entries and their targets alone."""
    target = owned(project, target)
    if not target.exists():
        return
    if os.name == "nt":
        helper = Path(__file__).with_name("remove_owned_tree.ps1")
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-File", str(helper), "-Boundary", str(project), "-Target", str(target)],
                       check=True, capture_output=True, text=True)
    else:
        def walk(entry):
            if redirected(entry):
                return
            if entry.is_dir():
                for child in entry.iterdir():
                    walk(child)
                if not any(entry.iterdir()):
                    entry.rmdir()
            else:
                entry.unlink()
        walk(target)
    if target.exists():
        raise OSError(f"Protected links or open files remain: {target}")


def digest(path: Path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@contextlib.contextmanager
def lock(project: Path, path: Path):
    owned(project, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Never steal a lock after a crash: its child may still be using the files.
    with path.open("x", encoding="utf-8") as stream:
        stream.write(str(os.getpid()))
    try:
        yield
    finally:
        path.unlink()


class Run:
    def __init__(self, project: Path, scenario: str, *, keep: str = "", minimum_free=1024**3):
        self.project = Path(os.path.abspath(project))
        self.root = owned(self.project, self.project / ".qa/managed")
        self.root.mkdir(parents=True, exist_ok=True)
        prune(self.project)
        if shutil.disk_usage(self.root).free < minimum_free:
            raise OSError(f"Less than {minimum_free / 1024**3:g} GiB free; refusing a new {scenario} run")
        self.path = self.root / ("run-" + uuid.uuid4().hex)
        self.path.mkdir()
        self.payload = self.path / "payload"
        self.payload.mkdir()
        self.record = dict(kind=KIND, project=str(self.project), run=self.path.name,
                           scenario=scenario, pid=os.getpid(), started=time.time(), keep=keep,
                           closed=False, children=[])
        self.save()

    def save(self):
        write_json(self.path / "run.json", self.record)

    def execute(self, command, *, env=None):
        temp = self.payload / "temp"
        temp.mkdir(exist_ok=True)
        environment = dict(os.environ if env is None else env)
        environment.update(TMP=str(temp), TEMP=str(temp), TMPDIR=str(temp))
        log = self.path / "output.log"
        self.record["command"] = [str(value) for value in command]
        print(f"Owned run: {self.path}", flush=True)
        with log.open("ab") as output:
            child = subprocess.Popen(command, cwd=self.project, env=environment,
                                     stdout=output, stderr=subprocess.STDOUT)
            self.record["children"].append(child.pid)
            self.save()
            try:
                code = child.wait()
            except BaseException:
                # Do not mark the lease closed or delete its payload. The child
                # may still be alive, including on an interrupted wrapper.
                self.record["interrupted"] = True
                self.save()
                raise
        self.record["children"].remove(child.pid)
        self.save()
        print(f"Exit {code}; log: {log}", flush=True)
        return code

    def finish(self, code, **details):
        if self.record["children"]:
            raise RuntimeError("Cannot clean while a child owns the run")
        self.record.update(closed=True, exit_code=code, finished=time.time(), **details)
        log = self.path / "output.log"
        if log.exists() and log.stat().st_size > 8 * 1024**2:
            with log.open("rb") as stream:
                stream.seek(-8 * 1024**2, 2)
                tail = stream.read()
            log.write_bytes(b"[Retained final 8 MiB of command output]\n" + tail)
        self.save()
        prune(self.project)


def prune(project: Path):
    root = owned(project, project / ".qa/managed")
    if not root.exists():
        return
    groups = {}
    for entry in root.iterdir():
        try:
            owned(project, entry)
            marker = owned(project, entry / "run.json")
            value = json.loads(marker.read_text(encoding="utf-8"))
            if (value.get("kind") != KIND or value.get("project") != str(project)
                    or value.get("run") != entry.name or not value.get("closed")
                    or value.get("children") or value.get("keep")):
                continue
            groups.setdefault(value["scenario"], []).append((entry, value))
        except (OSError, ValueError, KeyError):
            continue
    for runs in groups.values():
        failures = 0
        for index, (entry, value) in enumerate(sorted(runs, key=lambda item: item[1]["finished"], reverse=True)):
            if value["exit_code"]:
                failures += 1
            keep_payload = value["exit_code"] and failures <= 2
            try:
                with lock(project, entry / ".cleanup.lock"):
                    if not keep_payload:
                        remove_owned(project, entry / "payload")
                    # Preserve the latest 20 compact reports/logs per scenario.
                    # A pinned/active/unrecognised run is never counted or touched.
                    value["cleanup"] = "retained-failure" if keep_payload else "payload-removed"
                    write_json(entry / "run.json", value)
                if index >= 20 and not keep_payload:
                    remove_owned(project, entry)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                print(f"Cleanup deferred for {entry}: {error}", file=sys.stderr)

