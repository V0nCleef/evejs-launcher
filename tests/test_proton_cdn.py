"""Regression coverage for the portless build 3724492 content URL."""
import os
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

from src.core import proton_cdn as cdn
from src.core.linux_installation import LinuxSetupError


@pytest.mark.parametrize('platform,build,port', [
    ('win32', 3724492, 443), ('win32', 3724492, 8443),
    ('linux', 3396210, 8443), ('linux', 3724492, 443),
])
def test_unaffected_profiles_preserve_environment(monkeypatch, platform, build, port):
    env = {'LD_PRELOAD': 'original'}
    monkeypatch.setattr(cdn, 'sys', SimpleNamespace(platform=platform))
    monkeypatch.setattr(cdn, 'library_folder', lambda: pytest.fail('unexpected component lookup'))
    cdn.prepare_client_cdn(SimpleNamespace(build=build, cdn_port=port), env)
    assert env == {'LD_PRELOAD': 'original'}


def test_missing_or_damaged_component_fails_before_launch(monkeypatch, tmp_path):
    monkeypatch.setattr(cdn, 'sys', SimpleNamespace(platform='linux', frozen=True, _MEIPASS=tmp_path))
    folder = cdn.library_folder()
    folder.mkdir(parents=True)
    env = {}
    for data in (None, b'broken'):
        if data:
            (folder / cdn.LIBRARY).write_bytes(data)
        with pytest.raises(LinuxSetupError, match='Proton HTTPS component'):
            cdn.prepare_client_cdn(SimpleNamespace(build=3724492, cdn_port=8443), env)
        assert not env


@pytest.mark.skipif(sys.platform != 'linux' or not shutil.which('cc'), reason='Linux builder')
def test_client_only_loopback_route(monkeypatch, tmp_path):
    folder = tmp_path / 'My Games' / 'runtime' / 'cdn'
    cdn.build_library(folder)
    monkeypatch.setattr(cdn, 'library_folder', lambda: folder)
    env = os.environ.copy()
    env['LD_LIBRARY_PATH'] = '/usr/lib'
    env['LD_PRELOAD'] = 'libm.so.6'
    cdn.prepare_client_cdn(SimpleNamespace(build=3724492, cdn_port=8443), env)
    assert env['LD_PRELOAD'] == cdn.LIBRARY + ':libm.so.6'
    assert env['LD_LIBRARY_PATH'] == str(folder) + ':/usr/lib'
    # Inspect the destination given to the OS without sending any traffic.
    # A test stand-in for the next connect() lets the suite run on busy hosts.
    source = tmp_path / 'destination.c'
    source.write_text(r'''
#include <arpa/inet.h>
#include <errno.h>
int connect(int fd, const struct sockaddr *addr, socklen_t len) {
    errno = addr->sa_family == AF_INET ?
        ntohs(((const struct sockaddr_in*)addr)->sin_port) :
        ntohs(((const struct sockaddr_in6*)addr)->sin6_port);
    return -1;
}
''')
    subprocess.run(['cc', '-shared', '-fPIC', str(source), '-o', str(folder / 'destination.so')], check=True)
    env['LD_PRELOAD'] += ':destination.so'
    probe = """
import ctypes, socket
libc = ctypes.CDLL(None)
def destination(host='127.0.0.1', port=443, kind=socket.SOCK_STREAM):
    family = socket.AF_INET6 if ':' in host else socket.AF_INET
    with socket.socket(family, kind) as s:
        return s.connect_ex((host, port))
assert destination() == 443
assert libc.prctl(15, b'exefile.exe', 0, 0, 0) == 0
assert destination() == 8443
assert destination('::ffff:127.0.0.1') == 8443
assert destination('127.0.0.2') == 443
assert destination('192.0.2.1') == 443
assert destination(port=5222) == 5222
assert destination(kind=socket.SOCK_DGRAM) == 443
"""
    subprocess.run([sys.executable, '-I', '-B', '-c', probe], env=env, check=True, timeout=15)
