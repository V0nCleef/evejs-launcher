"""Public test CAs only. No private keys, live client, network or system trust."""
from dataclasses import replace
import os
import stat
import sys

import pytest

from src.core import launcher, lu_client_trust as trust
from src.core.lu_installation import RECEIPT_FILE
from test_linux_installation import linux_installation

# Three independent self-issued CAs with the same subject and an unrelated CA.
OLD = b"""-----BEGIN CERTIFICATE-----
MIIBOzCB4qADAgECAgkA7Qqa1puLp4wwCgYIKoZIzj0EAwIwGTEXMBUGA1UEAxMO
RXZlSlMgTG9jYWwgQ0EwHhcNMjUwMTAxMDAwMDAwWhcNNDUwMTAxMDAwMDAwWjAZ
MRcwFQYDVQQDEw5FdmVKUyBMb2NhbCBDQTBZMBMGByqGSM49AgEGCCqGSM49AwEH
A0IABJSEHwI7hTETVGFq4y6mlScXsS31h4cE/1I+6bRKQl2xsgByKq/ao/L7Cej1
bjQmJazEWKkimeTj4gg45hTH5yijEzARMA8GA1UdEwEB/wQFMAMBAf8wCgYIKoZI
zj0EAwIDSAAwRQIgVo20HaAB5B3a0nH4IwLUsfpya8K+Ma9GOBCBrdsp1YMCIQDx
S6lyC9nEKhCSBRtFCF9M/zOrr4Vc6ZnjkOXj4b5QNQ==
-----END CERTIFICATE-----"""
NEW = b"""-----BEGIN CERTIFICATE-----
MIIBOjCB4aADAgECAghtFAWzS8VbnzAKBggqhkjOPQQDAjAZMRcwFQYDVQQDEw5F
dmVKUyBMb2NhbCBDQTAeFw0yNTAxMDEwMDAwMDBaFw00NTAxMDEwMDAwMDBaMBkx
FzAVBgNVBAMTDkV2ZUpTIExvY2FsIENBMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcD
QgAEsFluKehYhkr85+WL3+u8B5vfOW9XyFcOEdkxTprXzvsUp3zr0cqyII2ALJpB
ZDm9+/mmnvX2FgT+oajJKKe/AqMTMBEwDwYDVR0TAQH/BAUwAwEB/zAKBggqhkjO
PQQDAgNIADBFAiEAiTiZ+tRtoskhj6MSAb5MtfmF6o+3sbjlZzAZelN29Y0CIAV+
JRqpbglRYXXbJq4cdzEgRxwe2OxDKhN6CLUxFIyz
-----END CERTIFICATE-----"""
OTHER = b"""-----BEGIN CERTIFICATE-----
MIIBOzCB4qADAgECAgkAqnl7RGPhOyUwCgYIKoZIzj0EAwIwGTEXMBUGA1UEAxMO
RXZlSlMgTG9jYWwgQ0EwHhcNMjUwMTAxMDAwMDAwWhcNNDUwMTAxMDAwMDAwWjAZ
MRcwFQYDVQQDEw5FdmVKUyBMb2NhbCBDQTBZMBMGByqGSM49AgEGCCqGSM49AwEH
A0IABJfo7ZRYsvFCeXl853nZrY0+n0xOyOfocnFnScymrzP+ZAo1ZBwxo4Qv/HWo
eDIckjbaTY5FDOJGzmgs3wT4OlejEzARMA8GA1UdEwEB/wQFMAMBAf8wCgYIKoZI
zj0EAwIDSAAwRQIhALXIo5lK5c1nUH0KPcvnOjSpexJmCsLOk3t/LyHtZLWUAiAZ
spiuhnaX2ke3xLnqD2SW8QXnm/f7viHhgQ8TgGXTAg==
-----END CERTIFICATE-----"""
PUBLIC = b"""-----BEGIN CERTIFICATE-----
MIIBNzCB3qADAgECAgkAsAGkbSRxOMIwCgYIKoZIzj0EAwIwFzEVMBMGA1UEAxMM
VW5yZWxhdGVkIFFBMB4XDTI1MDEwMTAwMDAwMFoXDTQ1MDEwMTAwMDAwMFowFzEV
MBMGA1UEAxMMVW5yZWxhdGVkIFFBMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE
YtGXnc5lhMOtdr4qUe/zX9DiWPTh9dr7JPzJn7Xar2w6axcZ/gc55Z8+6tLpJYIo
hKh8HEM0dfGUQuBM+F5Y96MTMBEwDwYDVR0TAQH/BAUwAwEB/zAKBggqhkjOPQQD
AgNIADBFAiBkHEzz3tKlsYiVjBc4xRh9H7TisnAqmzsIx+9h/a1UowIhALeM+lE+
+VcY87KfzMSokNJNMmU161ccIND58iCW4vVO
-----END CERTIFICATE-----"""
CA = "_local/certs/xmpp-ca-cert.pem"


def bundle(first, second, *, third=b""):
    return (b"# test\r\n" + PUBLIC + b"\r\n\n" + first + b"\n# separator\n"
            + second + b"\r\n" + third + b"\n# end\n")


def world(root, pem):
    (root / CA).parent.mkdir(parents=True, exist_ok=True)
    (root / CA).write_bytes(pem + b"\n")
    (root / RECEIPT_FILE).write_text("{}")
    return root


def bundles(tq, data):
    paths = [tq / name for name in trust.CA_BUNDLES]
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return paths


def contents(paths):
    return [p.read_bytes() for p in paths]


@pytest.fixture(autouse=True)
def closed(monkeypatch):
    monkeypatch.setattr(trust, "is_eve_client_running", lambda: False)


def test_order_changes_only_conflicting_blocks_and_keeps_each_file_format(tmp_path):
    root, tq = world(tmp_path / "LU", NEW), tmp_path / "tq"
    paths = bundles(tq, bundle(OLD, NEW, third=OTHER))
    paths[1].write_bytes(bundle(OTHER, NEW, third=OLD).replace(b"\n", b"\r\n"))
    if os.name == "posix":
        paths[0].chmod(0o640)
        paths[1].chmod(0o600)
    modes = [stat.S_IMODE(path.stat().st_mode) for path in paths]
    trust.prefer_lu_client_ca(root, tq)
    assert contents(paths) == [bundle(NEW, OLD, third=OTHER),
                               bundle(NEW, OTHER, third=OLD).replace(b"\n", b"\r\n")]
    assert [stat.S_IMODE(path.stat().st_mode) for path in paths] == modes
    assert (root / CA).read_bytes() == NEW + b"\n"


@pytest.mark.parametrize("names", [
    ["bin64/cacert.pem"],
    ["bin64/cacert.pem", "bin64/packages/certifi/cacert.pem", "bin/cacert.pem", "bin/packages/certifi/cacert.pem"],
])
def test_proton_switches_all_and_only_prepared_bundles(tmp_path, names):
    root, tq = world(tmp_path / "LU", NEW), tmp_path / "tq"
    for name in names:
        path = tq / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(bundle(OLD, NEW))
    trust.prefer_lu_client_ca(root, tq, proton=True)
    assert {p.relative_to(tq).as_posix(): p.read_bytes() for p in tq.rglob("*.pem")} == {
        name: bundle(NEW, OLD) for name in names}


def test_repeated_launch_and_correctly_ordered_multibox_are_read_only(tmp_path, monkeypatch):
    root, tq = world(tmp_path / "LU", NEW), tmp_path / "tq"
    paths = bundles(tq, bundle(NEW, OLD))
    paths[1].write_bytes(PUBLIC + b"\n" + NEW)
    before = contents(paths)
    monkeypatch.setattr(trust, "_swap", lambda *a: pytest.fail("unnecessary bundle write"))
    monkeypatch.setattr(trust, "is_eve_client_running", lambda: True)
    trust.prefer_lu_client_ca(root, tq)
    assert contents(paths) == before


def test_wrong_order_cannot_change_while_a_client_is_open(tmp_path, monkeypatch):
    root, tq = world(tmp_path / "LU", NEW), tmp_path / "tq"
    paths = bundles(tq, bundle(OLD, NEW))
    monkeypatch.setattr(trust, "is_eve_client_running", lambda: True)
    with pytest.raises(ValueError, match="Close all EVE clients"):
        trust.prefer_lu_client_ca(root, tq)
    assert contents(paths) == [bundle(OLD, NEW)] * 2


@pytest.mark.parametrize("bad", [b"", b"bad", OLD, bundle(NEW, NEW), OLD + b"\n-----BEGIN CERTIFICATE-----"])
def test_missing_ambiguous_or_malformed_second_bundle_prevents_either_write(tmp_path, monkeypatch, bad):
    root, tq = world(tmp_path / "LU", NEW), tmp_path / "tq"
    paths = bundles(tq, bundle(OLD, NEW))
    paths[1].write_bytes(bad)
    monkeypatch.setattr(trust, "_swap", lambda *a: pytest.fail("wrote before checking both files"))
    with pytest.raises(ValueError, match="certificate"):
        trust.prefer_lu_client_ca(root, tq)
    assert contents(paths) == [bundle(OLD, NEW), bad]


@pytest.mark.parametrize("change", ["write", "ca", "external"])
def test_rollback_of_either_file_and_never_clobber_external_edit(tmp_path, monkeypatch, change):
    root, tq = world(tmp_path / "LU", NEW), tmp_path / "tq"
    paths = bundles(tq, bundle(OLD, NEW))
    swap = trust._swap

    def interrupt(path, original, updated):
        if path == paths[1] and original == bundle(OLD, NEW):
            assert paths[0].read_bytes() == bundle(NEW, OLD)
            if change == "write":
                raise OSError("second bundle locked")
            if change == "external":
                path.write_bytes(b"edited")
            else:
                (root / CA).write_bytes(OTHER)
        swap(path, original, updated)

    monkeypatch.setattr(trust, "_swap", interrupt)
    with pytest.raises(ValueError, match="switch"):
        trust.prefer_lu_client_ca(root, tq)
    assert contents(paths) == [bundle(OLD, NEW), b"edited" if change == "external" else bundle(OLD, NEW)]
    assert not list(tq.rglob(".lu-trust-*"))


def test_linked_bundle_is_never_replaced(tmp_path):
    root, tq = world(tmp_path / "LU", NEW), tmp_path / "tq"
    paths = bundles(tq, bundle(OLD, NEW))
    os.link(paths[1], tmp_path / "other-client.pem")
    with pytest.raises(ValueError, match="certificate"):
        trust.prefer_lu_client_ca(root, tq)
    assert contents(paths) == [bundle(OLD, NEW)] * 2


def test_classic_is_untouched_and_lu_docker_needs_its_own_donor(tmp_path):
    tq = tmp_path / "tq"
    paths = bundles(tq, bundle(OLD, NEW))
    root = world(tmp_path / "LU", NEW)
    donor = world(tmp_path / "donor", OLD)
    trust.prefer_lu_client_ca(tmp_path / "Classic", tq)
    with pytest.raises(ValueError, match="certificate"):
        trust.prefer_lu_client_ca(root, tq, donor=donor)
    assert contents(paths) == [bundle(OLD, NEW)] * 2


@pytest.mark.parametrize("docker", [False, True], ids=["native", "docker"])
def test_windows_client_path_update_relaunch_and_rollback(tmp_path, monkeypatch, docker):
    from test_launcher import _accept_fixture_cache, _prepared_copy, _docker_context, _docker_endpoints
    _accept_fixture_cache(monkeypatch)
    root, tq = tmp_path / "LU", tmp_path / "client" / "tq"
    exe = _prepared_copy(root, tq, monkeypatch)
    previous = world(root, OLD)
    current = world(tmp_path / "new", NEW)
    (current / "package.json").write_text('{"version":"261223.2"}')
    paths = bundles(tq, bundle(OLD, NEW))
    ctx = _docker_context(_docker_endpoints()) if docker else launcher.ClientLaunchContext.native()
    events = []
    monkeypatch.setattr(launcher, "check_stock_firewall", lambda *_: None)
    monkeypatch.setattr(launcher, "check_stock_certificate", lambda *_: events.append("valid"))
    monkeypatch.setattr(launcher, "check_stock_offline_backend", lambda *_: events.append("backend"))
    monkeypatch.setattr(launcher, "get_client_exe_path", lambda _: exe)
    monkeypatch.setattr(launcher, "get_eve_settings_path", lambda _: tmp_path / "prefs")
    monkeypatch.setattr(launcher, "launch_eve_client", lambda *a, **k: events.append(contents(paths)))
    for selected, first, second in [(previous, OLD, NEW), (current, NEW, OLD), (current, NEW, OLD), (previous, OLD, NEW)]:
        launcher.launch_client(str(selected), tq, client_path=str(tq), launch_context=ctx)
        assert events[-3:] == ["valid", "backend", [bundle(first, second)] * 2]

    def offline(*_):
        raise RuntimeError("no backend")
    monkeypatch.setattr(launcher, "check_stock_offline_backend", offline)
    with pytest.raises(RuntimeError, match="no backend"):
        launcher.launch_client(str(current), tq, client_path=str(tq), launch_context=ctx)
    assert contents(paths) == [bundle(OLD, NEW)] * 2
    assert events[-1] == "valid"


@pytest.mark.skipif(sys.platform != "linux", reason="Proton profile aliases")
@pytest.mark.parametrize("docker", [False, True], ids=["native", "docker"])
def test_proton_client_path_switches_chat_ca_before_spawn(linux_installation, tmp_path, monkeypatch, docker):
    from test_linux_client_launch import prepare_linux_launch
    from test_docker_autologin import _fixture
    from src.core import linux_client, linux_docker_client, lu_linux_native

    check = linux_client.require_client_trust
    request, calls = prepare_linux_launch(linux_installation, monkeypatch, tmp_path, 3724492)
    monkeypatch.setattr(linux_client, "require_client_trust", check)
    donor = linux_installation.root
    if docker:
        root = tmp_path / "docker"
        root.mkdir()
        _, _, _, ctx, probe = _fixture(root)
        request = replace(request, evejs_root=str(root), linux_setup_root=str(donor),
                          launch_context=ctx, docker_auto_login_probe=probe, auto_login_enabled=False)
        monkeypatch.setattr(linux_docker_client, "require_docker_runtime", lambda *_: None)
    else:
        root = donor
        monkeypatch.setattr(lu_linux_native, "has_binding", lambda path: path == root)
        monkeypatch.setattr(lu_linux_native, "validate_binding", lambda *_: None)
    paths = bundles(linux_installation.client, bundle(OLD, NEW))
    for selected, other in [(OLD, NEW), (NEW, OLD), (NEW, OLD), (OLD, NEW)]:
        world(root, selected)
        if docker:
            (donor / CA).parent.mkdir(parents=True, exist_ok=True)
            (donor / CA).write_bytes(selected + b"\n")
        linux_client.perform_linux_client_launch(request)
        assert contents(paths) == [bundle(selected, other)] * 2
    assert len(calls) == 4
    if docker:
        (root / CA).write_bytes(NEW)
        with pytest.raises(ValueError, match="certificate"):
            linux_client.perform_linux_client_launch(request)
        assert len(calls) == 4
        assert contents(paths) == [bundle(OLD, NEW)] * 2
