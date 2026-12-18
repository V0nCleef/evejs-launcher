"""Explicit choice at creation, then a separate review after setup."""
from copy import deepcopy
from pathlib import Path
import sys

from PyQt6.QtWidgets import QCheckBox, QComboBox, QDialogButtonBox, QPushButton

from .. import config
from ..core import market_fork, market_rebuild, market_transaction, new_playthrough
from ..widgets.localized_dialogs import LocalizedMessageBox as Message


def choices(panel, combo, donor, cfg):
    from .world_dialog import label
    note=label("")
    panel.box.addWidget(combo)
    panel.box.addWidget(note)
    def refresh():
        copying=combo.currentData()=="copy"
        entry=next(e for e in cfg["installation_profiles"] if e["id"]==donor.currentData())
        settings=entry["settings"]
        linux_native=sys.platform=="linux" and settings["runtime_backend"]=="native"
        try:
            version=new_playthrough.source_version(settings)
            catalog=new_playthrough.RELEASES[version][0]
            size=sum(v[0] for v in catalog.values())
            text=f"Server files need about {(size+1048575)//1048576} MiB. Allow extra space for setup, client and Market."
        except (ValueError,OSError,KeyError,TypeError):
            text="Choose a supported stock installation (261126.2 or 261130.2)."
        if copying:
            text+="\nCopy only stock, prices and history. Unsettled trades block copying. Stop both worlds."
            if linux_native:
                text+=" Linux Setup cannot skip Market automatically. Prepare the backend separately before restoring."
        elif linux_native:
            text+="\nChoose a fresh Market in the Linux Setup wizard."
        else:
            text+="\nUse the official v1 starter Market (Jita + New Caldari)."
        note.setText(text)
    combo.currentIndexChanged.connect(refresh)
    donor.currentIndexChanged.connect(refresh)
    refresh()


def add_rebuild(layout,entry,select):
    action=QPushButton("Rebuild Market…")
    action.setToolTip("Check eligibility and review the official seed options before rebuilding.")
    action.clicked.connect(lambda _:select(("rebuild",entry["id"])))
    layout.addWidget(action)


def rebuild(bar,entry):
    """Choose, review detached evidence, then require separate affirmative consent."""
    from .world_dialog import Panel,label,path_label,version,active,run
    w=bar._launcher
    entry=deepcopy(entry)
    def unchanged():
        return active(w)[1]==entry and not bar.rejection() and not getattr(w,"_close_in_progress",False)
    settings=entry["settings"]
    root=settings.get("evejs_root","")
    mode="Managed Docker" if settings["runtime_backend"]=="docker_compose" else "Native"
    dialog=Panel(bar._launcher,"Rebuild Market",entry["name"]+"   /   EveJS "+(version(root) or "unknown"))
    dialog.box.addWidget(path_label(root))
    dialog.box.addWidget(label("Rebuilding replaces buy orders, sell orders and Market history. Stop all services first. "
                               "Player orders, escrow, outstanding items and previous order events block replacement."))
    try:
        if market_fork.pending(settings,config.CONFIG_DIR):
            raise ValueError("Restore the pending Market before reviewing another seed.")
        support=market_rebuild.capabilities(settings)
    except (OSError,ValueError,RuntimeError,KeyError,TypeError) as exc:
        dialog.box.addWidget(label("Unavailable. "+str(exc)))
    else:
        dialog.box.addWidget(label(mode+"    /    Official "+support["tool"]))
        options=QComboBox()
        options.setAccessibleName("Market preset")
        for key,title in support["presets"].items():
            options.addItem(title,key)
        dialog.box.addWidget(options)
        dialog.box.addWidget(label("Check Market reads copies of both databases. No orders are cancelled. "
                                   "Review the results and confirm separately before any replacement."))
        dialog.finish("Check Market")
        accepted=dialog.exec()
        preset,title=options.currentData(),options.currentText()
        dialog.deleteLater()
        if not accepted or not unchanged():
            return
        def preflight(progress):
            progress("Checking the stopped Game, Market and trading obligations…")
            return market_transaction.review(entry,preset)
        def checked(job):
            if job.error:
                return Message.warning(w,"Market rebuild unavailable",job.error)
            if not unchanged():
                return Message.warning(w,"Market","Playthroughs changed or became busy. Review again.")
            report=job.result
            confirm=Panel(w,"Replace Market?",entry["name"]+"   /   EveJS "+report.version)
            confirm.box.addWidget(path_label(root))
            confirm.box.addWidget(label(mode+"    /    Official v1    /    "+title))
            confirm.box.addWidget(label(f"These will be lost\n{report.buys:,} buy orders   ·   {report.sells:,} sell orders"
                                        f"   ·   {report.history:,} Market history rows"))
            confirm.box.addWidget(label("Keep services stopped. The launcher will verify a paired backup, build a fresh "
                                        "Market separately and replace only the Market. Your pilots, wallets and items stay in Game."))
            confirm.box.addWidget(path_label(str(market_transaction.area())))
            consent=QCheckBox("I agree to replace the Market for "+entry["name"].replace("&","&&"))
            confirm.box.addWidget(consent)
            submit=confirm.finish("Rebuild Market")
            submit.setEnabled(False)
            consent.toggled.connect(submit.setEnabled)
            accepted=confirm.exec() and consent.isChecked()
            confirm.deleteLater()
            if not accepted:
                return
            if not unchanged():
                return Message.warning(w,"Market","Playthroughs changed or became busy. Review again.")
            def work(progress):
                return market_transaction.apply(entry,report,confirmed=True,progress=progress)
            def finished(result):
                if result.error:
                    return Message.warning(w,"Market rebuild stopped",result.error)
                path=Path(result.result["backup"])
                page=w._save_migration_page
                page._last_backup=path
                page.backup_button.show()
                board=getattr(page,"pilot_hangar",None)
                if board and hasattr(board,"sync"):
                    board.sync()
                Message.information(w,"Market rebuilt",f"{title} was installed for {entry['name']}. Game was verified unchanged.\nPaired backup\n{path}")
            run(w,work,finished)
        return run(w,preflight,checked)
    buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    dialog.box.addWidget(buttons)
    dialog.exec()
    dialog.deleteLater()


def startup(w,cfg):
    from ..core.installation_profiles import sync_active_profile
    if not market_transaction.pending():
        return True
    yes=Message.StandardButton.Yes
    if Message.question(w,"Interrupted Market rebuild",
                        "Keep all services stopped. Check the original Game and Market backup and roll back "
                        "the interrupted rebuild now? The launcher will stop if either database has changed.",
                        yes|Message.StandardButton.No,Message.StandardButton.No)!=yes:
        return False
    try:
        path=market_transaction.recover(sync_active_profile(cfg)["installation_profiles"],confirmed=True)
    except Exception as exc:
        Message.warning(w,"Market recovery stopped",f"{exc}\nBackups\n{market_transaction.area()}")
        return False
    Message.information(w,"Market recovered",f"Both original files were verified.\nPaired backup\n{path}")
    return True


def create(options,destination,name,copying,progress):
    result=new_playthrough.provision(options,destination,name)
    if copying:
        progress("Verifying Market stock and trade obligations…")
        try:
            market_fork.capture(options,result,config.CONFIG_DIR)
        except Exception as exc:
            raise ValueError(f"{exc}\nThe clean folder was prepared but has not been registered. "
                             f"No Market was installed.\n{destination}") from exc
    return result


def detail(info):
    return (f"{info['sell_rows']:,} sell rows   ·   {info['buy_rows']:,} buy rows   ·   {info['history_rows']:,} price history rows\n"
            f"Left behind   ·   {info['excluded_orders']:,} orders   ·   {info['excluded_events']:,} events   ·   "
            f"{info['excluded_receipts']:,} fill receipts")


def instructions(settings,copying):
    if not copying:
        return new_playthrough.setup_instructions(settings)
    info=market_fork.pending(settings,config.CONFIG_DIR)
    if not info:
        raise ValueError("The Market snapshot is unavailable.")
    if sys.platform=="win32":
        text="Run backend Setup below. It skips Market generation and client changes."
    elif settings["runtime_backend"]=="docker_compose":
        text=("From the new folder follow doc/SETUP.md to export matching client records. "
              "Run docker compose build init then docker compose run --rm init. Skip market-tools and service startup.")
    else:
        text=("Prepare the new Linux installation separately without a Market. "
              "The Linux wizard has no verified automatic skip option.")
    return detail(info)+"\n\n"+text+" After setup closes, use Restore Market in Playthrough Manager before playing."


def setup_help(copying):
    if copying:
        return ("This opens official backend Setup. It may download and build dependencies. "
                "Market generation, client changes and service startup are skipped.")
    return ("This opens official Setup. It may download files, build services, prepare a Market and configure Docker. "
            "Complete client setup separately.")


def add_restore(layout,entry,select):
    settings=entry["settings"]
    root=settings.get("evejs_root")
    if not root or not Path(root).is_absolute():
        return
    try:
        info=market_fork.pending(settings,config.CONFIG_DIR)
    except (OSError,ValueError,RuntimeError,KeyError,TypeError) as exc:
        # Only provide a warning if a pending record exists for this exact path.
        key=market_fork._key({"root":root})
        if not (config.CONFIG_DIR/"MarketForks"/key).exists():
            return
        text=str(exc)
        enabled=False
    else:
        if not info:
            return
        text=detail(info)
        enabled=True
    action=QPushButton("Restore Market…" if enabled else "Check Market files")
    action.setToolTip(text)
    action.setEnabled(enabled)
    action.clicked.connect(lambda _:select(("restore",entry["id"])))
    layout.addWidget(action)


def review(bar,cfg,key):
    from .world_dialog import Panel,active,label,run,path_label
    w=bar._launcher
    entry=next(e for e in cfg["installation_profiles"] if e["id"]==key)
    settings=deepcopy(entry["settings"])
    info=market_fork.pending(settings,config.CONFIG_DIR)
    if not info:
        return Message.warning(w,"Market","No Market is waiting for this playthrough.")
    dialog=Panel(w,"Restore Market",entry["name"]+"   /   EveJS "+info["version"])
    dialog.box.addWidget(path_label(settings["evejs_root"]))
    dialog.box.addWidget(label(detail(info)))
    dialog.box.addWidget(label("Close Setup and stop all services. Only a new world with no accounts or existing Market "
                               "can receive this snapshot. No player orders, escrow, receipts or claims are restored."))
    consent=QCheckBox("Restore these prices and stock in "+entry["name"].replace("&","&&"))
    dialog.box.addWidget(consent)
    submit=dialog.finish("Restore Market")
    submit.setEnabled(False)
    consent.toggled.connect(submit.setEnabled)
    accepted=dialog.exec() and consent.isChecked()
    dialog.deleteLater()
    if not accepted:
        return
    if active(w)[0]!=cfg or bar.rejection():
        return Message.warning(w,"Market","Playthroughs changed or became busy. Review again.")
    def work(progress):
        progress("Checking the empty world and pending Market…")
        if market_fork.pending(settings,config.CONFIG_DIR)!=info:
            raise ValueError("The Market snapshot changed. Review it again.")
        return market_fork.restore(settings,config.CONFIG_DIR,confirmed=True)
    def finish(job):
        if job.error:
            return Message.warning(w,"Market",job.error)
        Message.information(w,"Market restored","The independent Market was verified. Finish setup with a separate copied client before playing.")
    run(w,work,finish)
