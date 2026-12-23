"""Offline upgrade smoke. Temporary regular profiles, no server, client or engine."""
import os,sys,json,logging,traceback
from pathlib import Path
from unittest.mock import patch
root=Path(__file__).absolute().parents[1]
sys.path.insert(0,str(root))
os.chdir(root)
from tools.project_runs import Run,remove_owned
lane=Path(os.environ.get("EVEJS_TEST_LANE",root))
mode=sys.argv[1]
assert mode in ("native","docker_compose")
job=Run(lane,"regular-"+mode,minimum_free=32*1024**2)
p=job.payload
for k in list(os.environ):
    if k.startswith(("EVEJS_", "LU_")) or k in ("GITHUB_TOKEN","GH_TOKEN","NODE_OPTIONS","NODE_PATH"):
        del os.environ[k]
for k in "APPDATA LOCALAPPDATA HOME USERPROFILE XDG_CONFIG_HOME XDG_DATA_HOME XDG_STATE_HOME XDG_CACHE_HOME XDG_RUNTIME_DIR TEMP TMP TMPDIR".split():
    (p/k).mkdir(mode=0o700)
    os.environ[k]=str(p/k)
os.environ.update(QT_QPA_PLATFORM='offscreen',PULSE_SERVER='127.0.0.1:1')
def guard(key,args):
    if key in ("socket.connect","socket.getaddrinfo") and not (key=="socket.connect" and isinstance(args[1],str)):
        raise OSError("Network disabled")
sys.addaudithook(guard)
def run():
    from PyQt6.QtCore import QSettings,QThread,QTimer
    from src import config
    from src.core.installation_profiles import ensure_profiles,select_profile
    from main import main
    from orbit_app import make_window
    assert config.CONFIG_DIR.resolve().is_relative_to(p.resolve())
    assert config.CONFIG_DIR.name==("EveJS-Launcher" if os.name=="nt" else "evejs-launcher")
    config.CONFIG_DIR.mkdir(exist_ok=True,parents=True)
    rows=[dict(id=k,name=k.title(),settings=dict(evejs_root=str(p/k),client_path=str(p/'tq'),runtime_backend=mode,hidden_characters=[k],stagger_delay_sec=7)) for k in ("default","second")]
    cfg=dict(language="en",update_auto_check=False,auto_start_server=False,auto_start_market=False,auto_login_enabled=False,active_installation_profile="second",installation_profiles=rows,close_behavior="exit")
    config.CONFIG_FILE.write_text(json.dumps(cfg),encoding="utf-8")
    old=config.load()
    assert old["active_installation_profile"]=="second" and old["installation_kind"]=="evejs"
    config.save(select_profile(select_profile(old,"default"),"second"))
    after=config.load()
    for before,now in zip(rows,after["installation_profiles"],strict=True):
        assert now["name"]==before["name"] and now["id"]==before["id"]
        assert all(now["settings"][k]==v for k,v in before["settings"].items()), now["settings"]
    from src.core.public_context import needs_public_install,check_destination
    from src.core.living_universe import CURRENT_MARKERS
    from src.core.lu_inputs import InstallationInputs
    from src.core.edition_clients import SuppliedLUClient
    from src.updater.github import GITHUB_REPO
    from src.core.public_lu_release import REPO
    assert GITHUB_REPO=="V0nCleef/evejs-launcher" and REPO=="Daghie/living-universe"
    for marker in CURRENT_MARKERS:
        file=p/"dev"/marker
        file.parent.mkdir(parents=True,exist_ok=True)
        file.write_text("test")
    assert needs_public_install(p/"dev")
    try:check_destination(p/"dev/new",InstallationInputs())
    except ValueError:pass
    else:raise AssertionError()
    check_destination(p/"dev-Public",InstallationInputs())
    print(mode,"2.0 profiles preserved, dev isolation OK",flush=True)
    tq=p/"tq"
    (tq/"bin64").mkdir(parents=True)
    (tq/"bin64/exefile.exe").write_bytes(b"fixture")
    (tq/"start.ini").write_text("[main]\nbuild=3724492\n")
    for r in rows:r["settings"].update(evejs_root="",client_path=str(tq))
    config.CONFIG_FILE.write_text(json.dumps(cfg),encoding="utf-8")
    prefs=QSettings(str(config.CONFIG_DIR/"orbit.ini"),QSettings.Format.IniFormat)
    for k,v in dict(skip=True,voiceAllowed=False,masterMuted=True,tourRevision='orbit-1',arrivalSeen=True,themeChoiceRevision='orbit-1',empire='Amarr').items():prefs.setValue(k,v)
    prefs.sync()
    def ready(w,app):
        app.setQuitOnLastWindowClosed(False)
        def fail(*exc):
            traceback.print_exception(*exc)
            app.exit(3)
        sys.excepthook=fail
        QTimer.singleShot(13000,lambda:app.exit(2))
        def begin():
            assert w.connected_selector and w._cfg['runtime_backend']==mode
            # Returning users may skip Lyra's intro entirely. Exercise the
            # delayed Saves callback and a switch to Characters on the real host.
            assert w.tour_active is False
            stack = w._stack
            original = stack.currentWidget()
            page = w._save_migration_page
            with patch.object(page.save_guide_button, "open_guide") as opened:
                stack.setCurrentWidget(page)
                page.save_guide_button.first_visit()
                opened.reset_mock()
                stack.setCurrentWidget(w._characters_page)
                assert not page.save_guide_button.reminder.isActive()
                page.save_guide_button.first_visit()
                assert not opened.called
                stack.setCurrentWidget(original)
            print(mode, "Saves to Characters before intro OK", flush=True)
            w._open_lu_installer()
            QTimer.singleShot(650,inspect)
        def inspect():
            d=w._lu_install_dialog
            page=d.destination_page
            assert d.isVisible() and d.currentPage() is page and page.path_edit.isEnabled() and not page.client_edit.text()
            assert page.source_combo.count()==2 and 'Daghie/living-universe' in page.source_combo.currentText()
            assert page.source_combo.findData("package") >= 0
            idx=page.backend_combo.findData("docker" if mode=="docker_compose" else ("native" if os.name=="nt" else "linux_native"))
            assert idx>=0
            page.backend_combo.setCurrentIndex(idx)
            assert page.link_existing.isVisible()
            from PyQt6.QtTest import QTest
            from PyQt6.QtCore import Qt
            from src.widgets import lu_install_wizard
            link=page.github_link
            assert link.isVisible() and link.y() >= page.source_combo.geometry().bottom()
            with patch.object(lu_install_wizard,'QDesktopServices') as browser:
                QTest.mouseClick(link,Qt.MouseButton.LeftButton,pos=link.rect().center())
                browser.openUrl.assert_called_once()
                assert browser.openUrl.call_args.args[0].toString()=='https://github.com/Daghie/living-universe'
            assert page.use_separate.isChecked() and page.reuse.isVisible() and page.reuse.isEnabled()
            from src.wizard import SetupWizard
            from src.core.client_copy import CopySource
            wizard=SetupWizard(lu_client_sources=(CopySource('LU',tq),))
            assert "Living Universe" in wizard._copy_from_lu.text()
            wizard.deleteLater()
            page.use_existing.click()
            assert not page.reuse.isVisible()
            page.client_edit.setText(str(p/"lu"))
            assert isinstance(page.current_inputs().reuse,SuppliedLUClient)
            page.use_separate.click()
            assert not page.client_edit.text() and page.current_inputs().reuse is None
            if os.name=="nt" and mode=="native":
                page._body_scroll.ensureWidgetVisible(page.source_combo, 6, 38)
                page.path_edit.setText(r"C:\Games\EveJS-LU")
                d.grab().save(str(root/".qa"/"installer.png"))
            from src.widgets.lu_setup_style import apply, PALETTES
            from PyQt6.QtWidgets import QStyleOptionButton, QStyle
            from PyQt6.QtGui import QColor
            for faction, (accent, *_) in PALETTES.items():
                apply(d, faction)
                for choice in (page.use_existing, page.use_separate):
                    choice.click()
                    assert choice.isChecked()
                    opt=QStyleOptionButton()
                    choice.initStyleOption(opt)
                    center=choice.style().subElementRect(QStyle.SubElement.SE_RadioButtonIndicator,opt,choice).center()
                    img=choice.grab().toImage()
                    pixel=img.pixelColor(center * img.devicePixelRatio())
                    assert max(abs(x-y) for x,y in zip(pixel.getRgb(),QColor(accent).getRgb())) < 64,(faction,pixel.name(),accent)
                    if os.name=="nt" and mode=="native":
                        img.copy(0,0,min(400,img.width()),img.height()).save(str(root/".qa"/(faction+str(choice is page.use_existing)+".png")))
            print(mode, "chooser and fresh LU installer, both choices in all four themes OK",flush=True)
            d.reject()
            # Docker initially ignores close while its monitor drains. Wait for
            # the accepted close before main() destroys the window and workers.
            def closed():
                if (w.isVisible() or w._lu_install_dialog is not None
                        or w._service_thread is not None
                        or any(thread.isRunning() for thread in w.findChildren(QThread))):
                    print(mode, "launcher closed with work outstanding", file=sys.stderr, flush=True)
                    app.exit(4)
                    return
                print(mode, "launcher closed, workers stopped", flush=True)
                app.exit(0)
            app.lastWindowClosed.connect(closed)
            w.close()
        QTimer.singleShot(1100,begin)
    return main(window_factory=make_window,first_run_setup=False,window_ready=ready,single_instance=False)
rc=1
try:rc=run()
finally:
    logging.shutdown()
    job.finish(rc)
    if p.exists():remove_owned(lane,p)
raise SystemExit(rc)
