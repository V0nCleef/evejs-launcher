"""Version-specific checks for the private LU installer."""
from pathlib import Path
import json
import re
from .living_universe import inspect_path
from .mod_evejs_compatibility import installed_evejs_version
from .lu_compatibility import EVEJS_VERSIONS

BUILD = "3724492"
VERSION = EVEJS_VERSIONS[0]  # baseline for a standalone Linux client, before selecting a world


def client_build(client):
    ini = client / "start.ini"
    if ini.stat().st_size > 65536 or ini.is_symlink():
        raise ValueError("Invalid EVE client settings.")
    values = re.findall(r"(?im)^[ \t]*build[ \t]*=[ \t]*([^\r\n]*)", ini.read_text(encoding="utf-8-sig"))
    if len(values) != 1 or values[0].strip() not in ("3396210", BUILD):
        raise ValueError("Choose a supported EVE client copy (3724492 for current LU releases).")
    return values[0].strip()


def require_pair(root, client):
    from .lu_client_guard import world_build
    from .lu_setup_hold import LinkLine
    expected = world_build(root)
    actual = client_build(client)
    new = expected == BUILD
    if actual != expected:
        raise ValueError(LinkLine("luClientMismatch", actual=actual, expected=expected))
    if new and installed_evejs_version(root) not in EVEJS_VERSIONS:
        raise ValueError("The LU release metadata is inconsistent.")
    return new


def check_windows_docker(client):
    from .stock_client_3724492 import validate_stock_client_files
    try:
        validate_stock_client_files(client)
    except RuntimeError as error:
        raise ValueError(str(error)) from error


def generated_inputs(root):
    # The expanded profile generates the three tables from CCP data and client records.
    # Older builtAgainst identifiers on packaged encounters are not client builds.
    paths = [inspect_path(root, "tools/DatabaseCreator/" + name) for name in (
        "client-static-profile.json", "setup-inputs.js", "database-creator.js",
        "client-static-resources.js", "CreateDatabase.bat")]
    if paths[0].stat().st_size > 1024**2:
        raise ValueError("The LU extraction profile is too large.")
    profile = json.loads(paths[0].read_bytes())
    if (not isinstance(profile, dict) or profile.get("profile") != "expanded"
            or profile.get("version") != 1 or not isinstance(profile.get("tables"), list)
            or not {"missionAuthority","dungeonAuthority","agentAuthority"}.issubset(profile["tables"])):
        raise ValueError("The expanded LU data profile is incomplete.")
    if not re.search(r'(?im)^\s*set\s+"CLIENT_BUILD=3724492"\s*$', paths[-1].read_text(encoding="utf-8-sig")):
        raise ValueError("The LU database creator does not match the client build.")
    for name in ("blue_patch_recipe.json","launchdarkly_patch_recipe.json","crash_upload_patch_recipe.json"):
        recipe=inspect_path(root, "tools/ClientSETUP/"+name)
        if recipe.stat().st_size>1024**2 or json.loads(recipe.read_bytes()).get("supportedBuild") != int(BUILD):
            raise ValueError("The LU client preparation files are for another build.")
        paths.append(recipe)
    return paths
