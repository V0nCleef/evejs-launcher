"""Read-only evidence for leaving an unavailable profile in the edition chooser."""
from enum import Enum
from pathlib import Path
import re
import stat
import sys

from .runtime.docker_cli import DockerCommandRunner, local_docker_endpoint, pin_docker_runner


class MissingProject(Enum):
    STOPPED = "stopped"
    BUSY = "busy"
    UNVERIFIED = "unverified"


def missing_folder(value):
    """Only absence counts. Never treat a permissions error as a removed installation."""
    if not isinstance(value, str) or not value:
        return False
    try:
        path = Path(value)
        if not path.is_absolute() or not path.name or ".." in path.parts or path.drive.startswith("\\\\"):
            return False
        path.lstat()
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        return False
    return False


def navigation_directory(value):
    """Bind the chooser's fallback to an existing directory, never a link or file."""
    if not isinstance(value, str) or not value:
        return None
    try:
        path = Path(value)
        if not path.is_absolute() or not path.name or ".." in path.parts or path.drive.startswith("\\\\"):
            return None
        info = path.lstat()
        if (stat.S_ISDIR(info.st_mode) and info.st_ino
                and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            return info.st_dev, info.st_ino
    except (OSError, ValueError):
        pass
    return None


def check_missing_project(root, project, *, directory=None):
    """Run on the monitor worker. Never change the Compose status or authorize a write."""
    def same_selection():
        return missing_folder(root) if directory is None else navigation_directory(root) == directory

    if not same_selection():
        return None
    if project and not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project):
        return MissingProject.UNVERIFIED
    try:
        # A missing or unreadable Compose definition need not strand the chooser.
        # Inspect labels without running Compose, loading an .env or touching world files.
        # A packaged module may only exist in the PyInstaller archive.
        cwd = Path(sys.executable).resolve().parent
        runner = DockerCommandRunner()
        endpoint = local_docker_endpoint(runner, cwd)
        if not endpoint:
            return MissingProject.UNVERIFIED
        pinned = pin_docker_runner(runner, endpoint)

        def engine():
            info = pinned.run(("info", "--format", "{{.OSType}}|{{.ID}}"), cwd=cwd, timeout=4.0)
            identity = info.stdout.strip()
            if (not info.ok or info.truncated or info.stderr.strip()
                    or not re.fullmatch(r"linux\|[A-Za-z0-9:-]{12,128}", identity)):
                raise ValueError("Unverified Linux container engine")
            return identity

        before = engine()
        label = "label=com.docker.compose.project"
        template = '{{.State}}\t{{.Label "com.docker.compose.service"}}'
        if directory is not None:
            # An incomplete registration can name the wrong project. Check
            # both its own containers and possible EveJS services elsewhere.
            template += '\t{{.Label "com.docker.compose.project"}}'
        elif project:
            label += "=" + project
        result = pinned.run(
            ("ps", "--all", "--filter", label, "--format", template), cwd=cwd, timeout=4.0,
        )
        if not result.ok or result.truncated or result.stderr.strip():
            return MissingProject.UNVERIFIED
        for line in result.stdout.splitlines():
            selected = bool(project)
            if directory is not None:
                line, sep, owner = line.rpartition("\t")
                if not sep or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", owner):
                    return MissingProject.UNVERIFIED
                selected = owner == project
            state, sep, service = line.partition("\t")
            if not sep or not service or "\t" in service or state not in {
                "created", "restarting", "running", "removing", "paused", "exited", "dead"
            }:
                return MissingProject.UNVERIFIED
            # A legacy registration may leave the project name to compose.yaml.
            # In that case any active matching service could belong to it.
            if selected or service in {"server", "market", "init", "market-tools", "content-tools", "maintenance"}:
                if state not in {"created", "exited", "dead"}:
                    return MissingProject.BUSY
        if engine() != before or local_docker_endpoint(runner, cwd) != endpoint or not same_selection():
            return MissingProject.UNVERIFIED
        return MissingProject.STOPPED
    except (OSError, ValueError, RuntimeError):
        return MissingProject.UNVERIFIED
