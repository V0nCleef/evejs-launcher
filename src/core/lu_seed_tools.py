"""Private LU seed hold. Read-only diagnostics and explicit restores stay separate."""
from dataclasses import replace
from pathlib import Path
import os

from .lu_authors import is_lu_installation

_WINDOWS = {"market-seed-builder", "market-seed-builder-gui", "tq-market-snapshot-seeder-v2"}
_REBUILD = {"rebuild-v1-jita", "rebuild-v1-full-universe", "rebuild-v2"}
_MESSAGES = {
    "en": ("Market seeding is paused for Living Universe. It can replace orders and history. Other seeds remain unverified.",
           "The selected market changed. Open Tools and review the operation again."),
    "zh_CN": ("Living Universe 已暂停市场初始化。此操作可能覆盖订单和历史记录。其他初始数据尚未验证。",
              "所选市场已更改。请打开工具并再次检查此操作。"),
    "ja": ("Living Universe のマーケット初期化は一時停止中です。注文と履歴が置き換わる可能性があります。他の初期データは未検証です。",
           "選択したマーケットが変わりました。ツールを開き、操作を再確認してください。"),
    "ko": ("Living Universe 마켓 초기화가 일시 중지되었습니다. 주문과 기록이 대체될 수 있습니다. 다른 초기 데이터는 검증되지 않았습니다.",
           "선택한 마켓이 변경되었습니다. 도구를 열고 작업을 다시 확인하세요."),
    "fr": ("Initialisation du marché suspendue pour Living Universe. Les ordres et l’historique risquent d’être remplacés. Les autres données initiales restent à vérifier.",
           "Le marché sélectionné a changé. Ouvrez les outils et vérifiez à nouveau l’opération."),
    "de": ("Die Markteinrichtung für Living Universe ist pausiert. Aufträge und Verlauf können ersetzt werden. Andere Startdaten sind ungeprüft.",
           "Der ausgewählte Markt hat sich geändert. Öffne die Werkzeuge und prüfe den Vorgang erneut."),
    "nl": ("De marktinitialisatie voor Living Universe is gepauzeerd. Orders en geschiedenis kunnen worden vervangen. Andere startgegevens zijn nog niet gecontroleerd.",
           "De geselecteerde markt is gewijzigd. Open Hulpmiddelen en controleer de bewerking opnieuw."),
    "ru": ("Начальное заполнение рынка Living Universe приостановлено. Ордера и история могут быть заменены. Другие начальные данные ещё не проверены.",
           "Выбранный рынок изменился. Откройте инструменты и проверьте операцию ещё раз."),
}

def message(changed=False):
    from src.i18n import current_language
    return _MESSAGES.get(current_language(), _MESSAGES["en"])[int(changed)]

def held(settings, root):
    if not root:
        return settings.get("installation_kind") == "living_universe"
    path = Path(root)
    return (is_lu_installation(settings, path)
            or os.path.lexists(path / "_local/lu-launcher-setup/linux-native.json"))

def seeds(tool, action):
    return tool.definition.id in _WINDOWS and (action.id == "launch" or action.id in _REBUILD)

def cards(tools, settings, root):
    if not held(settings, root):
        return tools
    from .tool_catalog import ToolDispatchKind
    def guard(tool):
        if not any(a.available and seeds(tool, a) for a in tool.actions):
            return tool
        actions = tuple(replace(a, available=False, unavailable_reason=message(),
                                 dispatch_kind=ToolDispatchKind.UNAVAILABLE)
                        if seeds(tool, a) else a for a in tool.actions)
        available = any(a.available for a in actions)
        return replace(tool, definition=replace(tool.definition, description=message()),
                       actions=actions, available=available, unavailable_reason="" if available else message())
    return tuple(map(guard, tools))

def _identity(path, *, folder=False):
    path = Path(path).expanduser().resolve(strict=True)
    info = path.stat()
    if not info.st_ino or not (path.is_dir() if folder else path.is_file()):
        raise ValueError("Missing selected target")
    return path, info.st_dev, info.st_ino, None if folder else (info.st_mtime_ns, info.st_size)

def selection(window, root):
    """Freeze the selected root, profile and observed Compose target across a modal."""
    try:
        cfg = getattr(window, "_cfg", {})
        target = _identity(root, folder=True)
        if _identity(cfg.get("evejs_root", root), folder=True) != target:
            return None
        docker = cfg.get("runtime_backend") == "docker_compose"
        compose = _identity(cfg.get("docker_compose_file") or target[0] / "compose.yaml") if docker else None
        observed = window._current_observed_docker_target_identity() if docker else None
        return (target, cfg.get("active_installation_profile"), cfg.get("installation_kind"),
                cfg.get("runtime_backend"), cfg.get("docker_control_policy"), cfg.get("docker_project_name"),
                getattr(window, "_monitor_generation", 0), compose, observed, held(cfg, root))
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
