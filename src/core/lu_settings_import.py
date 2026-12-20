"""Read the regular launcher registry without importing another edition."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import stat
def normal_config_directory() -> Path:
    if os.name=='nt':
        return Path(os.environ.get('APPDATA',''))/'EveJS-Launcher'
    from .host import linux_config_base
    return linux_config_base()/'evejs-launcher'


def _plain(path: Path):
    for item in (path,*path.parents):
        if not item.exists() and not item.is_symlink():
            continue
        info=item.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('Redirected launcher metadata was not imported.')


def read_normal_config(source: Path) -> tuple[dict, bytes] | None:
    config_path=source/'config.json'
    if not config_path.is_file():
        return None
    _plain(config_path)
    if config_path.stat().st_size>8*1024*1024:
        raise ValueError('The previous launcher configuration is too large to import.')
    raw=config_path.read_bytes()
    value=json.loads(raw.decode('utf-8-sig'))
    if not isinstance(value,dict):
        raise ValueError('The previous launcher configuration is not a JSON object. It was kept untouched.')
    return value, raw


