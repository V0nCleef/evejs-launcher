"""Client-only routing for the Linux 3724492 unprivileged HTTPS profile."""
from pathlib import Path
import subprocess
import sys
import tempfile

from .linux_installation import LinuxSetupError

LIBRARY = 'libevejs_cdn_3724492.so'


def build_library(folder: Path) -> Path:
    """Build on the Linux build host only. Players need no compiler."""
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / LIBRARY
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        candidate = Path(temp) / LIBRARY
        subprocess.run(['cc', '-shared', '-fPIC', '-O2', '-Wall', '-Wextra', '-Werror',
                        '-Wl,-z,now,-z,relro', '-o', str(candidate),
                        str(Path(__file__).with_name('client') / 'proton_cdn.c'), '-ldl'], check=True)
        candidate.replace(output)
    return output


def library_folder() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(sys._MEIPASS) / 'runtime/cdn'
    return Path(__file__).resolve().parents[2] / '.qa/runtime/cdn'


def prepare_client_cdn(installation, env: dict) -> None:
    if sys.platform != 'linux' or installation.build != 3724492 or installation.cdn_port != 8443:
        return
    folder = library_folder()
    library = folder / LIBRARY
    if not library.is_file() or library.is_symlink() or folder.resolve() != folder:
        raise LinuxSetupError('The Proton HTTPS component is missing. Reinstall the complete Linux launcher package.')
    with library.open('rb') as stream:
        if stream.read(6) != b'\x7fELF\x02\x01':
            raise LinuxSetupError('The Proton HTTPS component is damaged. Reinstall the complete Linux launcher package.')
    if any(c in str(folder) for c in ':;$'):
        raise LinuxSetupError('Move the launcher to a folder without a colon, semicolon or dollar sign for Proton HTTPS.')
    # LD_PRELOAD splits on spaces. Refer to a dedicated directory through
    # LD_LIBRARY_PATH so paths such as "My Games" work without shell quoting.
    for key, value in (('LD_LIBRARY_PATH', str(folder)), ('LD_PRELOAD', LIBRARY)):
        existing = env.get(key)
        env[key] = value + (':' + existing if existing else '')


if __name__ == '__main__':
    build_library(library_folder())
