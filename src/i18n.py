"""Small, dependency-free localization catalog for the launcher shell."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import re

from .translations_eu import UI_PHRASES_BY_LANGUAGE as EU_UI_PHRASES
from .translations_character_details import TRANSLATIONS as _CHARACTER_TRANSLATIONS
from .translations_character_order import SOURCE_PHRASES as CHARACTER_ORDER_SOURCE_PHRASES, UI_PHRASES_BY_LANGUAGE as CHARACTER_ORDER_UI_PHRASES
from .translations_save_migration import SOURCE_PHRASES as SAVE_MIGRATION_SOURCE_PHRASES, UI_PHRASES_BY_LANGUAGE as SAVE_MIGRATION_UI_PHRASES
from .translations_client_copy_scan import UI_PHRASES_BY_LANGUAGE as CLIENT_COPY_SCAN_UI_PHRASES
from .translations_feedback import SOURCE_PHRASES as FEEDBACK_SOURCE_PHRASES, UI_PHRASES_BY_LANGUAGE as FEEDBACK_UI_PHRASES
from .translations_mod_approvals import SOURCE_PHRASES as MOD_APPROVAL_SOURCE_PHRASES, UI_PHRASES_BY_LANGUAGE as MOD_APPROVAL_UI_PHRASES
from .translations_ja_ko import UI_PHRASES_BY_LANGUAGE as JA_KO_UI_PHRASES
from .translations_auto_login import UI_PHRASES_BY_LANGUAGE as AUTO_LOGIN_UI_PHRASES
from .translations_installations import SOURCE_PHRASES as INSTALLATION_SOURCE_PHRASES, UI_PHRASES_BY_LANGUAGE as INSTALLATION_UI_PHRASES
from .core.reset_preview import SOURCE_PHRASES as RESET_SOURCE_PHRASES, UI_PHRASES_BY_LANGUAGE as RESET_UI_PHRASES
from .translations_mod_sorting import SOURCE_PHRASES as MOD_SORTING_SOURCE_PHRASES, UI_PHRASES_BY_LANGUAGE as MOD_SORTING_UI_PHRASES
from .translations_mod_ownership import SOURCE_PHRASES as MOD_OWNERSHIP_SOURCE_PHRASES, UI_PHRASES_BY_LANGUAGE as MOD_OWNERSHIP_UI_PHRASES
from .translations_runtime_update import SOURCE_PHRASES as RUNTIME_UPDATE_SOURCE_PHRASES, UI_PHRASES_BY_LANGUAGE as RUNTIME_UPDATE_UI_PHRASES
from .translations_tray import SOURCE_PHRASES as TRAY_SOURCE_PHRASES, UI_PHRASES_BY_LANGUAGE as TRAY_UI_PHRASES
from .translations_character_setup import (
    SOURCE_PHRASES as CHARACTER_SETUP_SOURCE_PHRASES,
    UI_PHRASES_BY_LANGUAGE as CHARACTER_SETUP_UI_PHRASES,
)
from .translations_startup_scripts import (
    SOURCE_PHRASES as STARTUP_SCRIPT_SOURCE_PHRASES,
    UI_PHRASES_BY_LANGUAGE as STARTUP_SCRIPT_UI_PHRASES,
)
from .translations_ru import UI_PHRASES as RU_UI_PHRASES
from .translations_shared_settings import (
    SOURCE_PHRASES as SHARED_SETTINGS_SOURCE_PHRASES,
    UI_PHRASES_BY_LANGUAGE as SHARED_SETTINGS_UI_PHRASES,
)
from .translations_drone_recovery import (
    SOURCE_PHRASES as DRONE_RECOVERY_SOURCE_PHRASES,
    UI_PHRASES_BY_LANGUAGE as DRONE_RECOVERY_UI_PHRASES,
)
from .translations_source import (
    AUTO_LOGIN_SOURCE_PHRASES,
    SOURCE_PHRASES as _CANONICAL_SOURCE_PHRASES,
)
from .translations_zh_cn import UI_PHRASES as ZH_CN_UI_PHRASES


UI_PHRASES_BY_LANGUAGE: dict[str, dict[str, str]] = {
    "zh_CN": ZH_CN_UI_PHRASES,
    **JA_KO_UI_PHRASES,
    **EU_UI_PHRASES,
    "ru": RU_UI_PHRASES,
}
for _language, _catalog in AUTO_LOGIN_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}
for _language, _catalog in STARTUP_SCRIPT_UI_PHRASES.items():
    # Feature phrases must not mutate the legacy catalogs' exact-key contract.
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}
for _language, _catalog in SHARED_SETTINGS_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}
for _language, _catalog in DRONE_RECOVERY_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}
for _language, _catalog in CHARACTER_ORDER_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}
for _language, _catalog in SAVE_MIGRATION_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}
for _language, _catalog in CLIENT_COPY_SCAN_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}
for _language, _catalog in CHARACTER_SETUP_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}
for _language, _catalog in MOD_APPROVAL_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}

for _language, _catalog in INSTALLATION_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}
for _language, _catalog in RESET_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}
for _language, _catalog in MOD_SORTING_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}
for _language, _catalog in MOD_OWNERSHIP_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}
for _language, _catalog in RUNTIME_UPDATE_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}
for _language, _catalog in TRAY_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}

# A few feature catalogs register phrases after the exact-key legacy catalogs
# load, so those older catalogs can keep enforcing their own source parity.
SOURCE_PHRASES = tuple(
    sorted(set(_CANONICAL_SOURCE_PHRASES) | set(AUTO_LOGIN_SOURCE_PHRASES) | set(STARTUP_SCRIPT_SOURCE_PHRASES) | set(SHARED_SETTINGS_SOURCE_PHRASES) | set(CHARACTER_SETUP_SOURCE_PHRASES) | set(MOD_APPROVAL_SOURCE_PHRASES) | set(INSTALLATION_SOURCE_PHRASES) | set(RESET_SOURCE_PHRASES) | set(MOD_SORTING_SOURCE_PHRASES) | set(MOD_OWNERSHIP_SOURCE_PHRASES) | set(RUNTIME_UPDATE_SOURCE_PHRASES))
)
SOURCE_PHRASES = tuple(sorted(set(SOURCE_PHRASES) | set(TRAY_SOURCE_PHRASES)))
SOURCE_PHRASES = tuple(sorted(set(SOURCE_PHRASES) | set(DRONE_RECOVERY_SOURCE_PHRASES)))
SOURCE_PHRASES = tuple(sorted(set(SOURCE_PHRASES) | set(CHARACTER_ORDER_SOURCE_PHRASES) | set(SAVE_MIGRATION_SOURCE_PHRASES)))
for _language, _catalog in FEEDBACK_UI_PHRASES.items():
    UI_PHRASES_BY_LANGUAGE[_language] = {**UI_PHRASES_BY_LANGUAGE[_language], **_catalog}
SOURCE_PHRASES = tuple(sorted(set(SOURCE_PHRASES) | set(FEEDBACK_SOURCE_PHRASES)))
SOURCE_PHRASES = (*SOURCE_PHRASES, *('02   Locate the project. Playing requires a copy of the EVE client.', 'Copied EVE client tq folder (required to play)', 'For server-only setup, you can leave the client folder blank.'), "Register mods here")
for _code, _words in {'de': {'02   Locate the project. Playing requires a copy of the EVE client.': '02   Projekt auswählen. Zum Spielen ist eine Kopie des EVE-Clients nötig.', 'Copied EVE client tq folder (required to play)': 'tq-Ordner der EVE-Client-Kopie (zum Spielen erforderlich)', 'For server-only setup, you can leave the client folder blank.': 'Für den reinen Serverbetrieb kann der Client-Ordner leer bleiben.', 'Register mods here': 'Mods hier registrieren'}, 'nl': {'02   Locate the project. Playing requires a copy of the EVE client.': '02   Kies het project. Om te spelen heb je een kopie van de EVE-client nodig.', 'Copied EVE client tq folder (required to play)': 'tq-map van de gekopieerde EVE-client (nodig om te spelen)', 'For server-only setup, you can leave the client folder blank.': 'Stel je alleen de server in? Laat dan het veld voor de clientmap leeg.', 'Register mods here': 'Mods hier registreren'}, 'fr': {'02   Locate the project. Playing requires a copy of the EVE client.': '02   Sélectionnez le projet. Une copie du client EVE est nécessaire pour jouer.', 'Copied EVE client tq folder (required to play)': 'Dossier tq de la copie du client EVE (requis pour jouer)', 'For server-only setup, you can leave the client folder blank.': 'Si vous configurez uniquement le serveur, vous pouvez laisser ce champ vide.', 'Register mods here': 'Enregistrer les mods ici'}, 'ru': {'02   Locate the project. Playing requires a copy of the EVE client.': '02   Выберите проект. Для игры нужна копия клиента EVE.', 'Copied EVE client tq folder (required to play)': 'Папка tq копии клиента EVE (нужна для игры)', 'For server-only setup, you can leave the client folder blank.': 'Если вы настраиваете только сервер, поле папки клиента можно оставить пустым.', 'Register mods here': 'Зарегистрировать моды здесь'}, 'zh_CN': {'02   Locate the project. Playing requires a copy of the EVE client.': '02   选择项目。游玩需要一份 EVE 客户端副本。', 'Copied EVE client tq folder (required to play)': 'EVE 客户端副本的 tq 文件夹（游玩必需）', 'For server-only setup, you can leave the client folder blank.': '如果只配置服务器，可以将客户端文件夹留空。', 'Register mods here': '在此注册模组'}, 'ja': {'02   Locate the project. Playing requires a copy of the EVE client.': '02   プロジェクトを選択します。プレイには EVE クライアントのコピーが必要です。', 'Copied EVE client tq folder (required to play)': 'コピーした EVE クライアントの tq フォルダー（プレイに必須）', 'For server-only setup, you can leave the client folder blank.': 'サーバーのみを設定する場合、クライアントフォルダーの欄は空白にできます。', 'Register mods here': 'ここで MOD を登録'}, 'ko': {'02   Locate the project. Playing requires a copy of the EVE client.': '02   프로젝트를 선택하세요. 플레이하려면 EVE 클라이언트 사본이 필요합니다.', 'Copied EVE client tq folder (required to play)': '복사한 EVE 클라이언트의 tq 폴더(플레이 필수)', 'For server-only setup, you can leave the client folder blank.': '서버만 설정하려면 클라이언트 폴더를 비워 두어도 됩니다.', 'Register mods here': '여기에 모드 등록'}}.items():
    UI_PHRASES_BY_LANGUAGE[_code] = {**UI_PHRASES_BY_LANGUAGE[_code], **_words}
_EXIT_MESSAGES = {
    "en": [
        "Restart Server Error",
        "Service Startup Failed",
        "The Game process changed during restart checks. Review Home and retry.",
        "Game service exited before readiness (code {exit_code}).",
        "Game service exited with code {exit_code} before graceful shutdown.",
        "Game service exited with code {exit_code} during graceful shutdown."
    ],
    "nl": [
        "Herstarten van server mislukt",
        "Service starten mislukt",
        "Het spelproces is gewijzigd tijdens de controles. Controleer het beginscherm en probeer opnieuw.",
        "De spelserver is gestopt voordat deze klaar was (code {exit_code}).",
        "De spelserver is vóór het afsluiten gestopt met code {exit_code}.",
        "De spelserver is tijdens het afsluiten gestopt met code {exit_code}."
    ],
    "de": [
        "Serverneustart fehlgeschlagen",
        "Dienststart fehlgeschlagen",
        "Der Spielprozess hat sich während der Prüfung geändert. Prüfe die Startseite und versuche es erneut.",
        "Der Spielserver wurde vor der Betriebsbereitschaft beendet (Code {exit_code}).",
        "Der Spielserver wurde vor dem Herunterfahren mit Code {exit_code} beendet.",
        "Der Spielserver wurde beim Herunterfahren mit Code {exit_code} beendet."
    ],
    "fr": [
        "Échec du redémarrage du serveur",
        "Échec du démarrage du service",
        "Le processus de jeu a changé pendant les vérifications. Consultez l’accueil et réessayez.",
        "Le serveur de jeu s’est arrêté avant d’être prêt (code {exit_code}).",
        "Le serveur de jeu s’est arrêté avant la demande d’arrêt (code {exit_code}).",
        "Le serveur de jeu a quitté la procédure d’arrêt avec le code {exit_code}."
    ],
    "ru": [
        "Ошибка перезапуска сервера",
        "Ошибка запуска службы",
        "Процесс игры изменился во время проверки. Проверьте состояние на главной странице и повторите попытку.",
        "Сервер игры завершил работу до готовности (код {exit_code}).",
        "Сервер игры завершил работу до начала штатной остановки (код {exit_code}).",
        "Сервер игры завершил работу во время штатной остановки (код {exit_code})."
    ],
    "zh_CN": [
        "服务器重启失败",
        "服务启动失败",
        "重启检查期间游戏进程已发生变化。请查看主页后重试。",
        "游戏服务器在就绪前已退出（代码 {exit_code}）。",
        "游戏服务器在正常关闭流程开始前已退出（代码 {exit_code}）。",
        "游戏服务器在正常关闭过程中退出（代码 {exit_code}）。"
    ],
    "ja": [
        "サーバーの再起動に失敗",
        "サービスの起動に失敗",
        "再起動の確認中にゲームのプロセスが変わりました。ホームで状態を確認し、もう一度お試しください。",
        "ゲームサーバーが起動完了前に終了しました（コード {exit_code}）。",
        "ゲームサーバーが通常の停止処理を開始する前に終了しました（コード {exit_code}）。",
        "ゲームサーバーが通常の停止処理中に終了しました（コード {exit_code}）。"
    ],
    "ko": [
        "서버 재시작 실패",
        "서비스 시작 실패",
        "재시작 확인 중 게임 프로세스가 변경되었습니다. 홈에서 상태를 확인한 후 다시 시도하세요.",
        "게임 서버가 준비되기 전에 종료되었습니다(코드 {exit_code}).",
        "게임 서버가 정상 종료 절차 전에 종료되었습니다(코드 {exit_code}).",
        "게임 서버가 정상 종료 절차 중에 종료되었습니다(코드 {exit_code})."
    ]
}
_EXIT_TEMPLATES = frozenset(_EXIT_MESSAGES["en"][3:])
SOURCE_PHRASES = tuple(sorted(set(SOURCE_PHRASES).union(_EXIT_MESSAGES["en"])))
for _code, _lines in _EXIT_MESSAGES.items():
    if _code != "en":
        UI_PHRASES_BY_LANGUAGE[_code].update(zip(_EXIT_MESSAGES["en"], _lines, strict=True))
_MOD_SELECTION_CHANGED = {
    "en": "The selected installation, service or mod changed. Refresh Mods and try again.",
    "nl": "De gekozen installatie, service of mod is gewijzigd. Vernieuw Mods en probeer het opnieuw.",
    "de": "Die gewählte Installation, der Dienst oder die Mod hat sich geändert. Aktualisiere die Mods und versuche es erneut.",
    "fr": "L’installation, le service ou le mod a changé. Actualisez les mods et réessayez.",
    "ru": "Установка, служба или мод изменились. Обновите список модов и повторите попытку.",
    "zh_CN": "所选的安装、服务或模组已更改。请刷新模组列表后重试。",
    "ja": "インストール先、サービス、またはModが変更されました。Mod一覧を更新してやり直してください。",
    "ko": "선택한 설치 경로, 서비스 또는 모드가 변경되었습니다. 모드 목록을 새로 고친 후 다시 시도하세요."
}
SOURCE_PHRASES = (*SOURCE_PHRASES, _MOD_SELECTION_CHANGED["en"])
for _code, _line in _MOD_SELECTION_CHANGED.items():
    if _code != "en":
        UI_PHRASES_BY_LANGUAGE[_code][_MOD_SELECTION_CHANGED["en"]] = _line
_CHARACTER_RECOVERY = {'en': ('The launcher could not verify the save. Keep Game and Market stopped and review the backup before '
        'restarting.',
        'The original save was preserved.'),
 'nl': ('De launcher kon de spelgegevens niet controleren. Houd Game en Market gestopt en controleer de '
        'back-up voordat je opnieuw start.',
        'De oorspronkelijke spelgegevens zijn behouden.'),
 'de': ('Der Spielstand konnte nicht überprüft werden. Lass Game und Market gestoppt und prüfe vor dem '
        'Neustart die Sicherung.',
        'Der ursprüngliche Spielstand blieb erhalten.'),
 'fr': ('Impossible de vérifier la sauvegarde. Laissez Game et Market à l’arrêt et vérifiez la copie de '
        'secours avant de redémarrer.',
        'La sauvegarde d’origine a été conservée.'),
 'ru': ('Не удалось проверить сохранение. Не запускайте Game и Market, пока не проверите резервную копию.',
        'Исходное сохранение осталось без изменений.'),
 'ja': ('セーブデータを確認できませんでした。Game と Market を停止したままにし、再起動前にバックアップを確認してください。', '元のセーブデータは保持されています。'),
 'zh_CN': ('无法验证存档。请保持 Game 和 Market 停止运行，并在重新启动前检查备份。', '已保留原始存档。'),
 'ko': ('저장 데이터를 확인할 수 없습니다. Game과 Market을 중지한 상태로 두고 다시 시작하기 전에 백업을 확인하세요.', '기존 저장 데이터가 유지되었습니다.')}
SOURCE_PHRASES = (*SOURCE_PHRASES, *_CHARACTER_RECOVERY["en"])
for _code, _lines in _CHARACTER_RECOVERY.items():
    if _code != "en":
        UI_PHRASES_BY_LANGUAGE[_code].update(zip(_CHARACTER_RECOVERY["en"], _lines, strict=True))
_PILOT_INTENT = {'en': ('The playthrough changed. Close this window and start again.',
        'Offline character changes are unavailable for this server build.',
        'The playthrough changed during the operation. Check the original playthrough before trying again.',
        'UNAVAILABLE',
        'This server build requires in-game creation.'),
 'nl': ('De spelwereld is gewijzigd. Sluit dit venster en probeer het opnieuw.',
        'Offline personagebeheer is niet beschikbaar voor deze serverversie.',
        'De spelwereld is tijdens de bewerking gewijzigd. Controleer de oorspronkelijke spelwereld voordat je '
        'het opnieuw probeert.',
        'NIET BESCHIKBAAR',
        'Maak je personage in het spel.'),
 'de': ('Der Spielstand hat sich geändert. Schließe dieses Fenster und versuche es erneut.',
        'Diese Serverversion unterstützt keine Offline-Änderungen an Charakteren.',
        'Der Spielstand hat sich während des Vorgangs geändert. Prüfe vor einem erneuten Versuch den '
        'ursprünglichen Spielstand.',
        'NICHT VERFÜGBAR',
        'Erstelle deinen Charakter im Spiel.'),
 'fr': ('La partie a changé. Fermez cette fenêtre et réessayez.',
        'Cette version du serveur ne permet pas de modifier les personnages hors ligne.',
        'La partie a changé pendant l’opération. Vérifiez la partie d’origine avant de réessayer.',
        'INDISPONIBLE',
        'Créez le personnage en jeu.'),
 'ru': ('Мир изменился. Закройте это окно и попробуйте снова.',
        'Эта версия сервера не поддерживает изменение персонажей вне игры.',
        'Мир изменился во время операции. Перед повторной попыткой проверьте исходный мир.',
        'НЕДОСТУПНО',
        'Создайте персонажа в игре.'),
 'ja': ('プレイ環境が変わりました。この画面を閉じて、やり直してください。',
        'このサーバーバージョンでは、キャラクターをオフラインで変更できません。',
        '操作中にプレイ環境が変わりました。再試行の前に元の環境を確認してください。',
        '利用不可',
        'ゲーム内で作成してください。'),
 'zh_CN': ('存档已切换。请关闭此窗口后重试。', '此服务器版本不支持离线更改角色。', '操作期间存档已切换。请先检查原存档，再重试。', '暂不可用', '请在游戏中创建角色。'),
 'ko': ('플레이 환경이 변경되었습니다. 이 창을 닫고 다시 시도하세요.',
        '이 서버 버전에서는 오프라인으로 캐릭터를 변경할 수 없습니다.',
        '작업 중 플레이 환경이 변경되었습니다. 다시 시도하기 전에 기존 플레이 환경을 확인하세요.',
        '사용 불가',
        '게임에서 캐릭터를 만드세요.')}
SOURCE_PHRASES = (*SOURCE_PHRASES, *_PILOT_INTENT["en"])
for _code, _lines in _PILOT_INTENT.items():
    if _code != "en":
        UI_PHRASES_BY_LANGUAGE[_code].update(zip(_PILOT_INTENT["en"], _lines, strict=True))
_SAVE_RECOVERY = {'en': ('A save restore was interrupted. Keep Game and Market stopped. Open Saves and select Restore from File to '
        'recover the previous save.',
        'Recover previous save…',
        'Recover interrupted restore?',
        'Restore the Game, Market, portraits and skins from the automatic backup taken before the interruption?',
        'Keep Game and Market stopped. Cancel leaves this playthrough locked.',
        'Previous save recovered.',
        'Checking the original backup and the selected playthrough…',
        'Recovering the previous playthrough…',
        'Recovery could not be verified. Keep both services stopped and preserve the backup.',
        'This playthrough changed. Check your selection and try again.'),
 'nl': ('Het herstellen is onderbroken. Laat Game en Market uitgeschakeld. Kies onder Opgeslagen spellen de optie '
        'Herstellen uit bestand om de vorige versie terug te zetten.',
        'Vorig spel herstellen…',
        'Onderbroken herstel hervatten?',
        'Game, Market, portretten en skins terugzetten uit de automatische back-up van vóór de onderbreking?',
        'Laat Game en Market uitgeschakeld. Bij annuleren blijft dit spel vergrendeld.',
        'Vorig spel hersteld.',
        'De oorspronkelijke back-up en het gekozen spel worden gecontroleerd…',
        'Het vorige spel wordt hersteld…',
        'Herstel kon niet worden bevestigd. Laat beide diensten uitgeschakeld en bewaar de back-up.',
        'Dit spel is gewijzigd. Controleer je keuze en probeer het opnieuw.'),
 'de': ('Die Wiederherstellung wurde unterbrochen. Lass Game und Market gestoppt. Wähle unter Spielstände die '
        'Wiederherstellung aus einer Datei.',
        'Vorigen Spielstand wiederherstellen…',
        'Unterbrochene Wiederherstellung fortsetzen?',
        'Game, Market, Porträts und Skins aus der automatischen Sicherung vor der Unterbrechung wiederherstellen?',
        'Lass Game und Market gestoppt. Bei Abbruch bleibt dieser Spielstand gesperrt.',
        'Voriger Spielstand wiederhergestellt.',
        'Sicherung und gewählten Spielstand prüfen…',
        'Vorigen Spielstand wiederherstellen…',
        'Die Wiederherstellung konnte nicht bestätigt werden. Lass beide Dienste gestoppt und bewahre die '
        'Sicherung auf.',
        'Dieser Spielstand hat sich geändert. Prüfe deine Auswahl und versuche es erneut.'),
 'fr': ('Restauration interrompue. Laissez Game et Market à l’arrêt. Dans Sauvegardes, choisissez la restauration '
        'depuis un fichier.',
        'Récupérer la sauvegarde précédente…',
        'Récupérer la partie après l’interruption ?',
        'Restaurer Game, Market, les portraits et les apparences à partir de la sauvegarde automatique effectuée '
        'avant l’interruption ?',
        'Laissez Game et Market à l’arrêt. Si vous annulez, cette partie restera verrouillée.',
        'Partie précédente récupérée.',
        'Vérification de la sauvegarde et de la partie sélectionnée…',
        'Récupération de la partie précédente…',
        'La récupération n’a pas pu être vérifiée. Laissez les deux services à l’arrêt et conservez la '
        'sauvegarde.',
        'Cette partie a changé. Vérifiez votre sélection et réessayez.'),
 'ru': ('Восстановление прервано. Не запускайте Game и Market. В разделе сохранений выберите восстановление из '
        'файла.',
        'Вернуть предыдущее сохранение…',
        'Восстановить игру после прерывания?',
        'Восстановить Game, Market, портреты и облики из автоматической резервной копии, созданной до прерывания?',
        'Не запускайте Game и Market. При отмене эта игра останется заблокированной.',
        'Предыдущее сохранение восстановлено.',
        'Проверка резервной копии и выбранной игры…',
        'Восстановление предыдущей игры…',
        'Не удалось проверить восстановление. Не запускайте обе службы и сохраните резервную копию.',
        'Эта игра изменилась. Проверьте выбор и повторите попытку.'),
 'ja': ('復元が中断されました。Game と Market を停止したまま、セーブ画面でファイルからの復元を選択してください。',
        '以前のセーブを復元…',
        '中断前の状態に復元しますか？',
        '中断前の自動バックアップから Game、Market、ポートレート、スキンを復元しますか？',
        'Game と Market は停止したままにしてください。キャンセルすると、このプレイデータはロックされたままになります。',
        '以前のセーブを復元しました。',
        '元のバックアップと選択したプレイデータを確認しています…',
        '以前のプレイデータを復元しています…',
        '復元を確認できませんでした。両方のサービスを停止したまま、バックアップを保管してください。',
        'プレイデータが変更されました。選択を確認して再試行してください。'),
 'zh_CN': ('恢复已中断。请保持 Game 和 Market 停止运行，并在存档页面选择从文件恢复。',
           '恢复之前的存档…',
           '恢复中断前的存档？',
           '要从中断前创建的自动备份中恢复 Game、Market、头像和涂装吗？',
           '请保持 Game 和 Market 停止运行。取消后，此存档将保持锁定。',
           '已恢复之前的存档。',
           '正在检查原始备份和所选存档…',
           '正在恢复之前的存档…',
           '无法验证恢复结果。请保持两个服务停止运行并保留备份。',
           '此存档已更改。请检查选择并重试。'),
 'ko': ('복원이 중단되었습니다. Game과 Market을 중지한 상태로 유지하고 저장 화면에서 파일 복원을 선택하세요.',
        '이전 저장 데이터 복구…',
        '중단 전 상태로 복구할까요?',
        '중단 전에 만든 자동 백업에서 Game, Market, 초상화 및 스킨을 복구할까요?',
        'Game과 Market을 중지한 상태로 유지하세요. 취소하면 이 플레이 기록은 잠긴 상태로 유지됩니다.',
        '이전 저장 데이터를 복구했습니다.',
        '원본 백업과 선택한 플레이 기록 확인 중…',
        '이전 플레이 기록 복구 중…',
        '복구 결과를 확인하지 못했습니다. 두 서비스를 중지한 상태로 유지하고 백업을 보관하세요.',
        '플레이 기록이 변경되었습니다. 선택한 항목을 확인하고 다시 시도하세요.')}
SOURCE_PHRASES = (*SOURCE_PHRASES, *_SAVE_RECOVERY["en"])
for _code, _lines in _SAVE_RECOVERY.items():
    if _code != "en":
        UI_PHRASES_BY_LANGUAGE[_code].update(zip(_SAVE_RECOVERY["en"], _lines, strict=True))
_ARCHIVE_HINT = {'en': 'These files are for EveJS Classic. For Living Universe, open the Living Universe tab to update or roll back the world and its Market.', 'nl': 'Deze bestanden zijn voor EveJS Classic. Open het tabblad Living Universe om de spelwereld en de markt bij te werken of terug te zetten.', 'de': 'Diese Dateien sind für EveJS Classic. Im Tab Living Universe kannst du die Spielwelt und den Markt aktualisieren oder zurücksetzen.', 'fr': 'Ces fichiers sont destinés à EveJS Classic. Dans l’onglet Living Universe, vous pouvez mettre à jour le monde et son marché ou revenir à la version précédente.', 'ru': 'Эти файлы предназначены для EveJS Classic. На вкладке Living Universe можно обновить мир и рынок или откатить их до предыдущей версии.', 'ja': 'これらのファイルは EveJS Classic 用です。Living Universe のワールドとマーケットを更新したり以前のバージョンに戻したりするには、Living Universe タブを開いてください。', 'zh_CN': '这些文件仅适用于 EveJS Classic。要更新或回滚 Living Universe 的世界及市场，请打开 Living Universe 选项卡。', 'ko': '이 파일은 EveJS Classic용입니다. Living Universe의 월드와 시장을 업데이트하거나 이전 버전으로 되돌리려면 Living Universe 탭을 여세요.'}
SOURCE_PHRASES = (*SOURCE_PHRASES, _ARCHIVE_HINT["en"])
for _code, _line in _ARCHIVE_HINT.items():
    if _code != "en":
        UI_PHRASES_BY_LANGUAGE[_code][_ARCHIVE_HINT["en"]] = _line
_OLD_RESTORE = [('Review older restore', 'Ältere Wiederherstellung prüfen', 'Eerdere herstelpoging controleren', 'Vérifier l’ancienne restauration', 'Проверить предыдущее восстановление', '检查早期恢复操作', '以前の復元を確認', '이전 복원 검토'), ('Select the original save backup', 'Ursprüngliche Sicherung auswählen', 'Oorspronkelijke back-up kiezen', 'Choisir la sauvegarde d’origine', 'Выберите исходную резервную копию', '选择原始存档备份', '元のセーブデータのバックアップを選択', '원래 저장 백업 선택'), ('The files differ. Select the original backup ZIP to verify what changed. This check leaves your save untouched.', 'Die Dateien unterscheiden sich. Wähle die ursprüngliche ZIP-Sicherung zum Vergleich. Der Spielstand bleibt unverändert.', 'De bestanden verschillen. Selecteer de oorspronkelijke back-up als ZIP om de verschillen te controleren. Je spel blijft ongewijzigd.', 'Les fichiers diffèrent. Choisissez le ZIP d’origine pour vérifier les différences sans modifier votre partie.', 'Файлы отличаются. Выберите исходный ZIP-архив для проверки. Сохранение не изменится.', '文件不同。请选择原始 ZIP 备份来检查差异。检查不会更改存档。', 'ファイルが異なります。元の ZIP バックアップを選択して差分を確認してください。セーブデータは変更されません。', '파일이 다릅니다. 원본 ZIP 백업을 선택해 차이를 확인하세요. 확인 중에 저장 데이터는 변경되지 않습니다.'), ('The files already match the previous save. Clear the warning without replacing any save files?', 'Die Dateien stimmen mit dem früheren Spielstand überein. Warnung aufheben, ohne Dateien zu ersetzen?', 'De bestanden komen overeen met het eerdere spel. Waarschuwing wissen zonder bestanden te vervangen?', 'Les fichiers correspondent déjà à la sauvegarde précédente. Effacer l’avertissement sans remplacer les fichiers ?', 'Файлы совпадают с предыдущим сохранением. Убрать предупреждение без замены файлов?', '文件与之前的存档一致。要清除警告并保留现有文件吗？', 'ファイルは以前のセーブデータと一致しています。ファイルを置き換えずに警告を解除しますか？', '파일이 이전 저장 데이터와 일치합니다. 파일을 교체하지 않고 경고를 해제할까요?'), ('Restore the previous Game, Market, portraits and skins? A copy of the interrupted save will be kept.', 'Vorheriges Spiel, Markt, Porträts und Skins wiederherstellen? Eine Kopie des unterbrochenen Spielstands bleibt erhalten.', 'Het vorige spel, de markt, portretten en skins herstellen? We bewaren een kopie van het onderbroken spel.', 'Restaurer le jeu, le marché, les portraits et les apparences précédents ? Une copie de la partie interrompue sera conservée.', 'Восстановить прежнюю игру, рынок, портреты и облики? Копия прерванного сохранения останется на диске.', '要恢复之前的游戏、市场、肖像和涂装吗？将保留一份中断时的存档副本。', '以前のゲーム、マーケット、ポートレート、スキンを復元しますか？中断時のセーブデータのコピーは保持されます。', '이전 게임, 시장, 초상화 및 스킨을 복원할까요? 중단된 저장 데이터의 사본이 유지됩니다.'), ('This older restore needs review. Keep Game and Market stopped. Preserve the save folder and backups.', 'Diese frühere Wiederherstellung muss geprüft werden. Spiel und Markt nicht starten. Spielstandordner und Sicherungen aufbewahren.', 'Deze eerdere herstelpoging moet worden gecontroleerd. Laat Game en Market uitgeschakeld. Bewaar de map met spelgegevens en de back-ups.', 'Cette ancienne restauration doit être vérifiée. Laissez le jeu et le marché à l’arrêt. Conservez le dossier de sauvegarde et les copies.', 'Проверьте предыдущее восстановление. Не запускайте игру и рынок. Сохраните папку с игрой и резервные копии.', '需要检查早期恢复操作。请勿启动游戏和市场。请保留存档文件夹及备份。', '以前の復元を確認する必要があります。ゲームとマーケットを停止したまま、セーブフォルダーとバックアップを保管してください。', '이전 복원을 확인해야 합니다. 게임과 시장은 계속 중지하고 저장 폴더와 백업을 보관하세요.')]
SOURCE_PHRASES = (*SOURCE_PHRASES, *(_row[0] for _row in _OLD_RESTORE))
for _row in _OLD_RESTORE:
    for _locale, _label in zip(("de", "nl", "fr", "ru", "zh_CN", "ja", "ko"), _row[1:]):
        UI_PHRASES_BY_LANGUAGE[_locale][_row[0]] = _label
_LINUX_FIRST_RUN = ("This tool manages your local EveJS services and EVE clients.\n\n"
                    "Choose a prepared Linux installation or an existing Docker Compose project. "
                    "Set up Classic directly in this launcher on the next page.")
SOURCE_PHRASES = (*SOURCE_PHRASES, _LINUX_FIRST_RUN)
for _locale, _intro in {
    "de": "Hier verwaltest du lokale EveJS-Dienste und EVE-Clients.\n\nWähle eine eingerichtete Linux-Installation oder ein vorhandenes Docker-Compose-Projekt. Auf der nächsten Seite kannst du Classic direkt im Launcher einrichten.",
    "nl": "Hier beheer je je lokale EveJS-services en EVE-clients.\n\nKies een bestaande Linux-installatie of een Docker Compose-project. Op de volgende pagina kun je Classic rechtstreeks in deze launcher instellen.",
    "fr": "Gérez vos services EveJS locaux et vos clients EVE.\n\nChoisissez une installation Linux configurée ou un projet Docker Compose existant. Vous pouvez installer Classic directement dans le lanceur à la page suivante.",
    "ru": "Здесь можно управлять локальными службами EveJS и клиентами EVE.\n\nВыберите готовую установку Linux или существующий проект Docker Compose. На следующей странице можно настроить Classic прямо в лаунчере.",
    "zh_CN": "在这里管理本地 EveJS 服务和 EVE 客户端。\n\n请选择已配置的 Linux 安装或现有的 Docker Compose 项目。你也可以在下一页直接通过启动器设置 Classic。",
    "ja": "ローカルの EveJS サービスと EVE クライアントを管理します。\n\n設定済みの Linux 環境または既存の Docker Compose プロジェクトを選択してください。次のページでランチャーから Classic を直接セットアップすることもできます。",
    "ko": "로컬 EveJS 서비스와 EVE 클라이언트를 관리합니다.\n\n설정된 Linux 설치 폴더 또는 기존 Docker Compose 프로젝트를 선택하세요. 다음 페이지에서 런처로 Classic을 직접 설치할 수도 있습니다.",
}.items():
    UI_PHRASES_BY_LANGUAGE[_locale][_LINUX_FIRST_RUN] = _intro
SOURCE_PHRASE_SET = frozenset(SOURCE_PHRASES)


DEFAULT_LANGUAGE = "en"


@dataclass(frozen=True)
class LanguageOption:
    code: str
    flag: str
    native_name: str

    @property
    def display_name(self) -> str:
        """Return the stable native label shown in every language selector."""
        return self.native_name

    @property
    def english_name(self) -> str:
        """Compatibility alias retained for older selector callers."""
        return self.native_name

    @property
    def label(self) -> str:
        return f"{self.flag}  {self.display_name}"


LANGUAGES: tuple[LanguageOption, ...] = (
    LanguageOption("en", "🇬🇧", "English"),
    LanguageOption("zh_CN", "🇨🇳", "简体中文"),
    LanguageOption("ja", "🇯🇵", "日本語"),
    LanguageOption("ko", "🇰🇷", "한국어"),
    LanguageOption("fr", "🇫🇷", "Français"),
    LanguageOption("de", "🇩🇪", "Deutsch"),
    LanguageOption("nl", "🇳🇱", "Nederlands"),
    LanguageOption("ru", "🇷🇺", "Русский"),
)

_LANGUAGE_CODES = {option.code for option in LANGUAGES}
_current_language = DEFAULT_LANGUAGE


_ENGLISH = {
    "nav.accessible_name": "Primary launcher navigation",
    "nav.command_deck": "COMMAND DECK",
    "nav.home": "Home",
    "nav.characters": "Characters",
    "nav.mods": "Mods",
    "nav.tools": "Tools",
    "nav.settings": "Settings",
    "nav.system_control": "SYSTEM CONTROL",
    "nav.server": "Server",
    "nav.market": "Market",
    "nav.kill_all": "Kill All Clients",
    "nav.language_tooltip": "Launcher language",
    "tooltip.kill_all_active": "Terminate every running EVE client",
    "tooltip.kill_all_inactive": "No EVE clients are running",
    "service.start": "▶ Start {service}",
    "service.starting": "⏳ Starting {service}…",
    "service.stop": "■ Stop {service}",
    "service.stopping": "⏳ Stopping {service}…",
    "service.retry": "↻ Retry {service}",
    "service.state_starting": "{service}: Starting...",
    "service.state_stopping": "{service}: Stopping...",
    "service.unknown": "{service}: Unknown",
    "service.docker_unavailable": "{service}: Docker unavailable",
    "service.offline": "{service}: Offline",
    "service.online": "{service}: Online",
    "service.failed": "{service}: Failed",
    "service.external": "{service}: External",
    "tooltip.docker_connect_only": "Connect-only Docker mode cannot change containers.",
    "tooltip.docker_unavailable": "Docker state is unavailable",
    "tooltip.service_changing": "{service} is changing state",
    "tooltip.service_external": (
        "{service} was started outside this launcher and must be stopped "
        "from its original console"
    ),
    "tooltip.service_starting": "{service} is starting",
    "tooltip.service_stopping": "{service} is stopping",
    "tooltip.stop_server_first": "Stop Server first",
}

_TRANSLATIONS: dict[str, dict[str, str]] = {
    "en": _ENGLISH,
    "zh_CN": {
        "nav.accessible_name": "启动器主导航",
        "nav.command_deck": "指挥台",
        "nav.home": "首页",
        "nav.characters": "角色",
        "nav.mods": "模组",
        "nav.tools": "工具",
        "nav.settings": "设置",
        "nav.system_control": "系统控制",
        "nav.server": "游戏服务",
        "nav.market": "市场服务",
        "nav.kill_all": "关闭所有客户端",
        "nav.language_tooltip": "启动器语言",
        "tooltip.kill_all_active": "关闭所有正在运行的 EVE 客户端",
        "tooltip.kill_all_inactive": "当前没有运行中的 EVE 客户端",
        "service.start": "▶ 启动{service}",
        "service.starting": "⏳ 正在启动{service}…",
        "service.stop": "■ 停止{service}",
        "service.stopping": "⏳ 正在停止{service}…",
        "service.retry": "↻ 重试{service}",
        "service.state_starting": "{service}：正在启动…",
        "service.state_stopping": "{service}：正在停止…",
        "service.unknown": "{service}：未知",
        "service.docker_unavailable": "{service}：Docker 不可用",
        "service.offline": "{service}：离线",
        "service.online": "{service}：在线",
        "service.failed": "{service}：失败",
        "service.external": "{service}：外部运行",
        "tooltip.docker_connect_only": "仅连接 Docker 模式无法更改容器。",
        "tooltip.docker_unavailable": "Docker 状态不可用",
        "tooltip.service_changing": "{service}正在更改状态",
        "tooltip.service_external": "{service}由启动器外部启动，必须在原控制台中停止",
        "tooltip.service_starting": "{service}正在启动",
        "tooltip.service_stopping": "{service}正在停止",
        "tooltip.stop_server_first": "请先停止游戏服务",
    },
    "ja": {
        "nav.accessible_name": "ランチャーのメインナビゲーション",
        "nav.command_deck": "コマンドデッキ",
        "nav.home": "ホーム",
        "nav.characters": "キャラクター",
        "nav.mods": "モッド",
        "nav.tools": "ツール",
        "nav.settings": "設定",
        "nav.system_control": "システム制御",
        "nav.server": "ゲームサーバー",
        "nav.market": "マーケットサーバー",
        "nav.kill_all": "全クライアントを終了",
        "nav.language_tooltip": "ランチャーの言語",
        "tooltip.kill_all_active": "実行中の EVE クライアントをすべて終了",
        "tooltip.kill_all_inactive": "実行中の EVE クライアントはありません",
        "service.start": "▶ {service}を起動",
        "service.starting": "⏳ {service}を起動中…",
        "service.stop": "■ {service}を停止",
        "service.stopping": "⏳ {service}を停止中…",
        "service.retry": "↻ {service}を再試行",
        "service.state_starting": "{service}：起動中…",
        "service.state_stopping": "{service}：停止中…",
        "service.unknown": "{service}：不明",
        "service.docker_unavailable": "{service}：Docker 利用不可",
        "service.offline": "{service}：オフライン",
        "service.online": "{service}：オンライン",
        "service.failed": "{service}：失敗",
        "service.external": "{service}：外部実行",
        "tooltip.docker_connect_only": "接続専用 Docker モードではコンテナを変更できません。",
        "tooltip.docker_unavailable": "Docker の状態を取得できません",
        "tooltip.service_changing": "{service}の状態を変更中です",
        "tooltip.service_external": "{service}はランチャー外で起動されたため、元のコンソールから停止してください",
        "tooltip.service_starting": "{service}を起動中です",
        "tooltip.service_stopping": "{service}を停止中です",
        "tooltip.stop_server_first": "先にサーバーを停止してください",
    },
    "ko": {
        "nav.accessible_name": "런처 기본 탐색",
        "nav.command_deck": "명령 콘솔",
        "nav.home": "홈",
        "nav.characters": "캐릭터",
        "nav.mods": "모드",
        "nav.tools": "도구",
        "nav.settings": "설정",
        "nav.system_control": "시스템 제어",
        "nav.server": "서버",
        "nav.market": "마켓",
        "nav.kill_all": "모든 클라이언트 종료",
        "nav.language_tooltip": "런처 언어",
        "tooltip.kill_all_active": "실행 중인 모든 EVE 클라이언트 종료",
        "tooltip.kill_all_inactive": "실행 중인 EVE 클라이언트가 없습니다",
        "service.start": "▶ {service} 시작",
        "service.starting": "⏳ {service} 시작 중…",
        "service.stop": "■ {service} 중지",
        "service.stopping": "⏳ {service} 중지 중…",
        "service.retry": "↻ {service} 다시 시도",
        "service.state_starting": "{service}: 시작 중…",
        "service.state_stopping": "{service}: 중지 중…",
        "service.unknown": "{service}: 알 수 없음",
        "service.docker_unavailable": "{service}: Docker 사용 불가",
        "service.offline": "{service}: 오프라인",
        "service.online": "{service}: 온라인",
        "service.failed": "{service}: 실패",
        "service.external": "{service}: 외부 실행",
        "tooltip.docker_connect_only": "연결 전용 Docker 모드에서는 컨테이너를 변경할 수 없습니다.",
        "tooltip.docker_unavailable": "Docker 상태를 확인할 수 없습니다",
        "tooltip.service_changing": "{service} 상태 변경 중",
        "tooltip.service_external": "{service}가 런처 외부에서 시작되어 원래 콘솔에서 중지해야 합니다",
        "tooltip.service_starting": "{service} 시작 중",
        "tooltip.service_stopping": "{service} 중지 중",
        "tooltip.stop_server_first": "먼저 서버를 중지하세요",
    },
    "fr": {
        "nav.accessible_name": "Navigation principale du lanceur",
        "nav.command_deck": "PONT DE COMMANDE",
        "nav.home": "Accueil",
        "nav.characters": "Personnages",
        "nav.mods": "Modifications",
        "nav.tools": "Outils",
        "nav.settings": "Paramètres",
        "nav.system_control": "CONTRÔLE SYSTÈME",
        "nav.server": "Serveur",
        "nav.market": "Marché",
        "nav.kill_all": "Fermer tous les clients",
        "nav.language_tooltip": "Langue du lanceur",
        "tooltip.kill_all_active": "Fermer tous les clients EVE en cours",
        "tooltip.kill_all_inactive": "Aucun client EVE n’est en cours",
        "service.start": "▶ Démarrer {service}",
        "service.starting": "⏳ Démarrage de {service}…",
        "service.stop": "■ Arrêter {service}",
        "service.stopping": "⏳ Arrêt de {service}…",
        "service.retry": "↻ Réessayer {service}",
        "service.state_starting": "{service} : démarrage…",
        "service.state_stopping": "{service} : arrêt…",
        "service.unknown": "{service} : état inconnu",
        "service.docker_unavailable": "{service} : Docker indisponible",
        "service.offline": "{service} : hors ligne",
        "service.online": "{service} : en ligne",
        "service.failed": "{service} : échec",
        "service.external": "{service} : externe",
        "tooltip.docker_connect_only": "Le mode Docker en connexion seule ne peut pas modifier les conteneurs.",
        "tooltip.docker_unavailable": "État Docker indisponible",
        "tooltip.service_changing": "Changement d’état de {service}",
        "tooltip.service_external": "{service} a été démarré hors du lanceur et doit être arrêté depuis sa console d’origine",
        "tooltip.service_starting": "Démarrage de {service}",
        "tooltip.service_stopping": "Arrêt de {service}",
        "tooltip.stop_server_first": "Arrêtez d’abord le serveur",
    },
    "de": {
        "nav.accessible_name": "Hauptnavigation des Launchers",
        "nav.command_deck": "KOMMANDODECK",
        "nav.home": "Start",
        "nav.characters": "Charaktere",
        "nav.mods": "Modifikationen",
        "nav.tools": "Werkzeuge",
        "nav.settings": "Einstellungen",
        "nav.system_control": "SYSTEMSTEUERUNG",
        "nav.server": "Server",
        "nav.market": "Markt",
        "nav.kill_all": "Alle Clients beenden",
        "nav.language_tooltip": "Launcher-Sprache",
        "tooltip.kill_all_active": "Alle laufenden EVE-Clients beenden",
        "tooltip.kill_all_inactive": "Keine EVE-Clients laufen",
        "service.start": "▶ {service} starten",
        "service.starting": "⏳ {service} wird gestartet…",
        "service.stop": "■ {service} stoppen",
        "service.stopping": "⏳ {service} wird gestoppt…",
        "service.retry": "↻ {service} erneut versuchen",
        "service.state_starting": "{service}: wird gestartet…",
        "service.state_stopping": "{service}: wird gestoppt…",
        "service.unknown": "{service}: unbekannt",
        "service.docker_unavailable": "{service}: Docker nicht verfügbar",
        "service.offline": "{service}: offline",
        "service.online": "{service}: online",
        "service.failed": "{service}: fehlgeschlagen",
        "service.external": "{service}: extern",
        "tooltip.docker_connect_only": "Im reinen Docker-Verbindungsmodus können Container nicht geändert werden.",
        "tooltip.docker_unavailable": "Docker-Status ist nicht verfügbar",
        "tooltip.service_changing": "{service} ändert gerade den Status",
        "tooltip.service_external": "{service} wurde außerhalb des Launchers gestartet und muss in der ursprünglichen Konsole gestoppt werden",
        "tooltip.service_starting": "{service} wird gestartet",
        "tooltip.service_stopping": "{service} wird gestoppt",
        "tooltip.stop_server_first": "Zuerst den Server stoppen",
    },
    "nl": {
        "nav.accessible_name": "Hoofdnavigatie van de launcher",
        "nav.command_deck": "COMMANDODEK",
        "nav.home": "Start",
        "nav.characters": "Personages",
        "nav.mods": "Aanpassingen",
        "nav.tools": "Hulpmiddelen",
        "nav.settings": "Instellingen",
        "nav.system_control": "SYSTEEMBEDIENING",
        "nav.server": "Server",
        "nav.market": "Markt",
        "nav.kill_all": "Alle clients afsluiten",
        "nav.language_tooltip": "Taal van de launcher",
        "tooltip.kill_all_active": "Alle actieve EVE-clients afsluiten",
        "tooltip.kill_all_inactive": "Er zijn geen actieve EVE-clients",
        "service.start": "▶ {service} starten",
        "service.starting": "⏳ {service} wordt gestart…",
        "service.stop": "■ {service} stoppen",
        "service.stopping": "⏳ {service} wordt gestopt…",
        "service.retry": "↻ {service} opnieuw proberen",
        "service.state_starting": "{service}: wordt gestart…",
        "service.state_stopping": "{service}: wordt gestopt…",
        "service.unknown": "{service}: onbekend",
        "service.docker_unavailable": "{service}: Docker niet beschikbaar",
        "service.offline": "{service}: offline",
        "service.online": "{service}: online",
        "service.failed": "{service}: mislukt",
        "service.external": "{service}: extern",
        "tooltip.docker_connect_only": "Docker in alleen-verbindenmodus kan containers niet wijzigen.",
        "tooltip.docker_unavailable": "Docker-status is niet beschikbaar",
        "tooltip.service_changing": "De status van {service} wordt gewijzigd",
        "tooltip.service_external": "{service} is buiten de launcher gestart en moet via de oorspronkelijke console worden gestopt",
        "tooltip.service_starting": "{service} wordt gestart",
        "tooltip.service_stopping": "{service} wordt gestopt",
        "tooltip.stop_server_first": "Stop eerst de server",
    },
    "ru": {
        "nav.accessible_name": "Основная навигация лаунчера",
        "nav.command_deck": "ПАНЕЛЬ УПРАВЛЕНИЯ",
        "nav.home": "Главная",
        "nav.characters": "Персонажи",
        "nav.mods": "Моды",
        "nav.tools": "Инструменты",
        "nav.settings": "Настройки",
        "nav.system_control": "УПРАВЛЕНИЕ СИСТЕМОЙ",
        "nav.server": "Сервер",
        "nav.market": "Рынок",
        "nav.kill_all": "Закрыть все клиенты",
        "nav.language_tooltip": "Язык лаунчера",
        "tooltip.kill_all_active": "Завершить работу всех запущенных клиентов EVE",
        "tooltip.kill_all_inactive": "Нет запущенных клиентов EVE",
        "service.start": "▶ Запустить {service}",
        "service.starting": "⏳ Запуск: {service}…",
        "service.stop": "■ Остановить {service}",
        "service.stopping": "⏳ Остановка: {service}…",
        "service.retry": "↻ Повторить запуск: {service}",
        "service.state_starting": "{service}: запуск…",
        "service.state_stopping": "{service}: остановка…",
        "service.unknown": "{service}: состояние неизвестно",
        "service.docker_unavailable": "{service}: Docker недоступен",
        "service.offline": "{service}: не в сети",
        "service.online": "{service}: в сети",
        "service.failed": "{service}: ошибка",
        "service.external": "{service}: запущен вне лаунчера",
        "tooltip.docker_connect_only": "Режим Docker «только подключение» не позволяет изменять контейнеры.",
        "tooltip.docker_unavailable": "Состояние Docker недоступно",
        "tooltip.service_changing": "Состояние службы «{service}» изменяется",
        "tooltip.service_external": "Служба «{service}» запущена вне лаунчера; остановите её в исходной консоли",
        "tooltip.service_starting": "Запуск службы «{service}»",
        "tooltip.service_stopping": "Остановка службы «{service}»",
        "tooltip.stop_server_first": "Сначала остановите сервер",
    },
}


# Character/account deletion confirmations contain both launcher-owned grammar
# and user values.  Keep the complete sentence structure in the keyed catalog
# instead of passing English fragments through the generic template matcher,
# which deliberately preserves every inserted value verbatim.
_CHARACTER_DELETION_TRANSLATIONS: dict[str, dict[str, str]] = {
    "en": {
        "deletion.confirm_account": (
            "Delete account '{username}' and {count} character(s)?\n\n"
            "Characters: {names}\n\n"
            "EveJS will run its native character cleanup. The launcher will keep "
            "a recoverable backup of every affected table and portrait. Account "
            "profile/settings folders are preserved.{service_note}"
        ),
        "deletion.confirm_character": (
            "Delete character '{character_name}'?\n\n"
            "Account '{username}' will be retained.\n\n"
            "EveJS will run its native character cleanup. The launcher will keep "
            "a recoverable backup of every affected table and portrait. Account "
            "profile/settings folders are preserved.{service_note}"
        ),
        "deletion.service_note": (
            "\n\nLauncher-owned EveJS services will be stopped and restored."
        ),
    },
    "zh_CN": {
        "deletion.confirm_account": (
            "删除账户“{username}”及其 {count} 个角色？\n\n"
            "角色：{names}\n\n"
            "EveJS 将执行原生角色清理。启动器会为所有受影响的数据表和肖像保留"
            "可恢复备份。账户配置档/设置文件夹将被保留。{service_note}"
        ),
        "deletion.confirm_character": (
            "删除角色“{character_name}”？\n\n"
            "账户“{username}”将被保留。\n\n"
            "EveJS 将执行原生角色清理。启动器会为所有受影响的数据表和肖像保留"
            "可恢复备份。账户配置档/设置文件夹将被保留。{service_note}"
        ),
        "deletion.service_note": (
            "\n\n启动器管理的 EveJS 服务将停止并恢复。"
        ),
    },
    "ja": {
        "deletion.confirm_account": (
            "アカウント「{username}」とそのキャラクター {count} 人を削除しますか？\n\n"
            "キャラクター：{names}\n\n"
            "EveJS の標準キャラクター削除処理を実行します。ランチャーは影響を受ける"
            "すべてのテーブルとポートレートについて、復元可能なバックアップを保持します。"
            "アカウントのプロファイル/設定フォルダーは保持されます。{service_note}"
        ),
        "deletion.confirm_character": (
            "キャラクター「{character_name}」を削除しますか？\n\n"
            "アカウント「{username}」は保持されます。\n\n"
            "EveJS の標準キャラクター削除処理を実行します。ランチャーは影響を受ける"
            "すべてのテーブルとポートレートについて、復元可能なバックアップを保持します。"
            "アカウントのプロファイル/設定フォルダーは保持されます。{service_note}"
        ),
        "deletion.service_note": (
            "\n\nランチャーが管理する EveJS サービスは停止後に復元されます。"
        ),
    },
    "ko": {
        "deletion.confirm_account": (
            "계정 '{username}' 및 캐릭터 {count}명을 삭제할까요?\n\n"
            "캐릭터: {names}\n\n"
            "EveJS에서 기본 캐릭터 정리를 실행합니다. 런처는 영향을 받는 모든 테이블과 "
            "초상화의 복구 가능한 백업을 보관합니다. 계정 프로필/설정 폴더는 "
            "유지됩니다.{service_note}"
        ),
        "deletion.confirm_character": (
            "캐릭터 '{character_name}'을(를) 삭제할까요?\n\n"
            "계정 '{username}'은(는) 유지됩니다.\n\n"
            "EveJS에서 기본 캐릭터 정리를 실행합니다. 런처는 영향을 받는 모든 테이블과 "
            "초상화의 복구 가능한 백업을 보관합니다. 계정 프로필/설정 폴더는 "
            "유지됩니다.{service_note}"
        ),
        "deletion.service_note": (
            "\n\n런처에서 관리하는 EveJS 서비스를 중지한 뒤 복원합니다."
        ),
    },
    "fr": {
        "deletion.confirm_account": (
            "Supprimer le compte « {username} » et ses {count} personnage(s) ?\n\n"
            "Personnages : {names}\n\n"
            "EveJS exécutera son nettoyage natif des personnages. Le lanceur conservera "
            "une sauvegarde récupérable de chaque table et portrait affecté. Les dossiers "
            "de profil et de paramètres du compte seront conservés.{service_note}"
        ),
        "deletion.confirm_character": (
            "Supprimer le personnage « {character_name} » ?\n\n"
            "Le compte « {username} » sera conservé.\n\n"
            "EveJS exécutera son nettoyage natif des personnages. Le lanceur conservera "
            "une sauvegarde récupérable de chaque table et portrait affecté. Les dossiers "
            "de profil et de paramètres du compte seront conservés.{service_note}"
        ),
        "deletion.service_note": (
            "\n\nLes services EveJS gérés par le lanceur seront arrêtés puis restaurés."
        ),
    },
    "de": {
        "deletion.confirm_account": (
            "Konto „{username}“ und {count} Charakter(e) löschen?\n\n"
            "Charaktere: {names}\n\n"
            "Die native EveJS-Charakterbereinigung wird ausgeführt. Der Launcher behält "
            "eine wiederherstellbare Sicherung jeder betroffenen Tabelle und jedes Porträts. "
            "Die Profil- und Einstellungsordner des Kontos bleiben erhalten.{service_note}"
        ),
        "deletion.confirm_character": (
            "Charakter „{character_name}“ löschen?\n\n"
            "Konto „{username}“ bleibt erhalten.\n\n"
            "Die native EveJS-Charakterbereinigung wird ausgeführt. Der Launcher behält "
            "eine wiederherstellbare Sicherung jeder betroffenen Tabelle und jedes Porträts. "
            "Die Profil- und Einstellungsordner des Kontos bleiben erhalten.{service_note}"
        ),
        "deletion.service_note": (
            "\n\nVom Launcher verwaltete EveJS-Dienste werden gestoppt und wiederhergestellt."
        ),
    },
    "nl": {
        "deletion.confirm_account": (
            "Account ‘{username}’ en {count} personage(s) verwijderen?\n\n"
            "Personages: {names}\n\n"
            "EveJS voert de eigen personageopschoning uit. De launcher bewaart een "
            "herstelbare back-up van elke betrokken tabel en elk portret. De profiel- en "
            "instellingenmappen van het account blijven behouden.{service_note}"
        ),
        "deletion.confirm_character": (
            "Personage ‘{character_name}’ verwijderen?\n\n"
            "Account ‘{username}’ blijft behouden.\n\n"
            "EveJS voert de eigen personageopschoning uit. De launcher bewaart een "
            "herstelbare back-up van elke betrokken tabel en elk portret. De profiel- en "
            "instellingenmappen van het account blijven behouden.{service_note}"
        ),
        "deletion.service_note": (
            "\n\nDoor de launcher beheerde EveJS-services worden gestopt en hersteld."
        ),
    },
    "ru": {
        "deletion.confirm_account": (
            "Удалить учётную запись «{username}» и {count} персонаж(ей)?\n\n"
            "Персонажи: {names}\n\n"
            "EveJS выполнит штатную очистку персонажей. Лаунчер сохранит восстанавливаемую "
            "резервную копию каждой затронутой таблицы и портрета. Папки профиля и настроек "
            "учётной записи будут сохранены.{service_note}"
        ),
        "deletion.confirm_character": (
            "Удалить персонажа «{character_name}»?\n\n"
            "Учётная запись «{username}» будет сохранена.\n\n"
            "EveJS выполнит штатную очистку персонажей. Лаунчер сохранит восстанавливаемую "
            "резервную копию каждой затронутой таблицы и портрета. Папки профиля и настроек "
            "учётной записи будут сохранены.{service_note}"
        ),
        "deletion.service_note": (
            "\n\nСлужбы EveJS под управлением лаунчера будут остановлены и восстановлены."
        ),
    },
}

for _language, _catalog in _TRANSLATIONS.items():
    _catalog.update(_CHARACTER_DELETION_TRANSLATIONS[_language])


for _code, _phrases in _CHARACTER_TRANSLATIONS.items():
    _TRANSLATIONS[_code].update(_phrases)


def normalize_language(value: object) -> str:
    if not isinstance(value, str):
        return DEFAULT_LANGUAGE
    normalized = value.strip().replace("-", "_")
    aliases = {
        "zh": "zh_CN",
        "zh_Hans": "zh_CN",
        "zh_cn": "zh_CN",
        "ru_RU": "ru",
        "ru_ru": "ru",
    }
    normalized = aliases.get(normalized, normalized)
    return normalized if normalized in _LANGUAGE_CODES else DEFAULT_LANGUAGE


def language_for_system_locale(value: object) -> str:
    """Map a Windows/Qt locale to a supported UI language or English."""
    if not isinstance(value, str) or not value.strip():
        return DEFAULT_LANGUAGE
    normalized = value.strip().replace("-", "_")
    language = normalized.split("_", 1)[0].casefold()
    if language == "zh":
        return "zh_CN"
    supported = {
        "en": "en",
        "ja": "ja",
        "ko": "ko",
        "fr": "fr",
        "de": "de",
        "nl": "nl",
        "ru": "ru",
    }
    return supported.get(language, DEFAULT_LANGUAGE)


def language_for_startup(
    *,
    has_saved_config: bool,
    saved_language: object,
    system_locale: object,
) -> str:
    """Choose a first-run locale without overriding an existing preference."""
    if has_saved_config:
        return normalize_language(saved_language)
    return language_for_system_locale(system_locale)


def set_language(code: object) -> str:
    global _current_language
    _current_language = normalize_language(code)
    return _current_language


def current_language() -> str:
    return _current_language


def _translate_for_language(
    language: str,
    key: str,
    **values: object,
) -> str:
    template = _TRANSLATIONS.get(language, {}).get(
        key,
        _ENGLISH.get(key, key),
    )
    return template.format(**values) if values else template


def translate(key: str, **values: object) -> str:
    return _translate_for_language(_current_language, key, **values)


def format_character_deletion_confirmation(
    scope: str,
    *,
    username: str,
    character_name: str,
    character_names: str,
    character_count: int,
    services_owned: bool,
) -> str:
    """Localize deletion grammar while preserving the supplied user values."""

    if scope not in {"account", "character"}:
        raise ValueError(f"Unsupported character deletion scope: {scope!r}")
    service_note = translate("deletion.service_note") if services_owned else ""
    if scope == "account":
        return translate(
            "deletion.confirm_account",
            username=username,
            count=character_count,
            names=character_names,
            service_note=service_note,
        )
    return translate(
        "deletion.confirm_character",
        character_name=character_name,
        username=username,
        service_note=service_note,
    )


_DISCOVERY_DIAGNOSTIC_TRANSLATIONS: dict[str, dict[str, str]] = {
    "en": {
        "not_found": "Path does not exist: {value}",
        "not_folder": "Path is not a folder: {value}",
        "not_file": "Path is not a file: {value}",
        "absolute": "An absolute path is required.",
        "missing": "Required EveJS component is missing: {value}",
    },
    "zh_CN": {
        "not_found": "路径不存在：{value}",
        "not_folder": "路径不是文件夹：{value}",
        "not_file": "路径不是文件：{value}",
        "absolute": "必须使用绝对路径。",
        "missing": "缺少必需的 EveJS 组件：{value}",
    },
    "ja": {
        "not_found": "パスが存在しません：{value}",
        "not_folder": "パスはフォルダーではありません：{value}",
        "not_file": "パスはファイルではありません：{value}",
        "absolute": "絶対パスが必要です。",
        "missing": "必要な EveJS コンポーネントがありません：{value}",
    },
    "ko": {
        "not_found": "경로가 존재하지 않습니다: {value}",
        "not_folder": "경로가 폴더가 아닙니다: {value}",
        "not_file": "경로가 파일이 아닙니다: {value}",
        "absolute": "절대 경로가 필요합니다.",
        "missing": "필수 EveJS 구성 요소가 없습니다: {value}",
    },
    "fr": {
        "not_found": "Le chemin n’existe pas : {value}",
        "not_folder": "Le chemin n’est pas un dossier : {value}",
        "not_file": "Le chemin n’est pas un fichier : {value}",
        "absolute": "Un chemin absolu est requis.",
        "missing": "Un composant EveJS requis est manquant : {value}",
    },
    "de": {
        "not_found": "Der Pfad existiert nicht: {value}",
        "not_folder": "Der Pfad ist kein Ordner: {value}",
        "not_file": "Der Pfad ist keine Datei: {value}",
        "absolute": "Ein absoluter Pfad ist erforderlich.",
        "missing": "Eine erforderliche EveJS-Komponente fehlt: {value}",
    },
    "nl": {
        "not_found": "Het pad bestaat niet: {value}",
        "not_folder": "Het pad is geen map: {value}",
        "not_file": "Het pad is geen bestand: {value}",
        "absolute": "Een absoluut pad is vereist.",
        "missing": "Een vereist EveJS-onderdeel ontbreekt: {value}",
    },
    "ru": {
        "not_found": "Путь не существует: {value}",
        "not_folder": "Путь не является папкой: {value}",
        "not_file": "Путь не является файлом: {value}",
        "absolute": "Требуется абсолютный путь.",
        "missing": "Отсутствует обязательный компонент EveJS: {value}",
    },
}


def translate_discovery_diagnostic(
    diagnostic: str,
    language: object | None = None,
) -> str:
    """Translate stable path validation while preserving paths and unknown errors."""

    code = current_language() if language is None else normalize_language(language)
    key: str | None = None
    value = ""
    prefixes = (
        ("Path does not exist: ", "not_found"),
        ("Path is not a directory: ", "not_folder"),
        ("Docker project root does not exist: ", "not_found"),
        ("Docker project root is not a directory: ", "not_folder"),
        ("Docker Compose file does not exist: ", "not_found"),
        ("Docker Compose path is not a file: ", "not_file"),
        ("Missing SSL cert (server may not be configured): ", "missing"),
        ("Missing Client config script: ", "missing"),
    )
    for prefix, candidate in prefixes:
        if diagnostic.startswith(prefix):
            key = candidate
            value = diagnostic[len(prefix) :]
            break
    if diagnostic in {
        "Docker project root must be an absolute path.",
        "Docker Compose file must be an absolute path.",
    }:
        key = "absolute"
    elif diagnostic == "Missing server start script (StartServer*.bat) or server/index.js":
        key = "missing"
        value = "StartServer*.bat / server/index.js"
    elif diagnostic.startswith("Missing game store: expected "):
        key = "missing"
        value = (
            "_local/gameStore/gamestore.sqlite / "
            "_local/gameStore/manifest.json / _local/gameStore/data"
        )
    if key is None:
        return diagnostic
    template = _DISCOVERY_DIAGNOSTIC_TRANSLATIONS[code][key]
    return template.format(value=value)


_SHELL_SOURCE_KEYS = {
    "Home": "nav.home",
    "Characters": "nav.characters",
    "Mods": "nav.mods",
    "Tools": "nav.tools",
    "Settings": "nav.settings",
    "Server": "nav.server",
    "Market": "nav.market",
    "Kill All Clients": "nav.kill_all",
    "COMMAND DECK": "nav.command_deck",
    "SYSTEM CONTROL": "nav.system_control",
}


def translate_ui_phrase(
    text: str,
    language: object | None = None,
    *,
    allow_templates: bool = False,
    template_min_literal: int = 0,
) -> str:
    """Translate a reviewed static UI phrase while preserving unknown text."""
    if not text:
        return text
    code = _current_language if language is None else normalize_language(language)
    if "\n" in text:
        lines = text.split("\n")
        if all(
            not line
            or is_reviewed_ui_phrase(line, allow_templates=allow_templates)
            for line in lines
        ):
            return "\n".join(
                translate_ui_phrase(
                    line,
                    code,
                    allow_templates=allow_templates,
                    template_min_literal=template_min_literal,
                )
                if line
                else ""
                for line in lines
            )
    if code != DEFAULT_LANGUAGE:
        translated = UI_PHRASES_BY_LANGUAGE.get(code, {}).get(text)
        if translated is not None:
            return translated
        if allow_templates:
            translated = _translate_reviewed_template(
                text,
                code,
                min_literal_weight=template_min_literal,
            )
            if translated is not None:
                return translated
        dynamic = _translate_dynamic_ui_phrase(text, code)
        if dynamic is not None:
            return dynamic

    key = _SHELL_SOURCE_KEYS.get(text)
    return _translate_for_language(code, key) if key is not None else text


_FORMAT_FIELD = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_FORMAT_SOURCE_PHRASES = tuple(
    phrase for phrase in SOURCE_PHRASES if _FORMAT_FIELD.search(phrase)
)


@lru_cache(maxsize=None)
def _compiled_source_template(source_template: str) -> re.Pattern[str] | None:
    """Compile one reviewed format template once for all widget translations."""
    cursor = 0
    fields: set[str] = set()
    pattern: list[str] = []
    for match in _FORMAT_FIELD.finditer(source_template):
        pattern.append(re.escape(source_template[cursor : match.start()]))
        name = match.group(1)
        if name in fields:
            pattern.append(f"(?P={name})")
        else:
            # Empty optional framing (for example an absent service note) is
            # valid. Reverse matching is only enabled for explicitly
            # registered launcher-owned widgets, never arbitrary diagnostics.
            pattern.append(f"(?P<{name}>.*?)")
            fields.add(name)
        cursor = match.end()
    if not fields:
        return None
    pattern.append(re.escape(source_template[cursor:]))
    return re.compile("".join(pattern), flags=re.DOTALL)


def _template_match(source_template: str, text: str) -> dict[str, str] | None:
    """Match a rendered string against one reviewed ``str.format`` template."""
    pattern = _compiled_source_template(source_template)
    if pattern is None:
        return None
    rendered = pattern.fullmatch(text)
    if (rendered is not None and source_template in _EXIT_TEMPLATES
            and not re.fullmatch(r"-?[0-9]{1,10}", rendered.group("exit_code"))):
        return None
    return rendered.groupdict() if rendered is not None else None


def _translate_reviewed_template(
    text: str,
    language: str,
    *,
    min_literal_weight: int = 0,
) -> str | None:
    """Translate reviewed formatted UI while leaving inserted values untouched."""
    catalog = UI_PHRASES_BY_LANGUAGE.get(language, {})
    candidates: list[tuple[int, str, dict[str, str]]] = []
    for source_template in _FORMAT_SOURCE_PHRASES:
        values = _template_match(source_template, text)
        if values is None:
            continue
        translated_template = catalog.get(source_template)
        if translated_template is None:
            continue
        literal_weight = len(_FORMAT_FIELD.sub("", source_template))
        if literal_weight < min_literal_weight:
            continue
        candidates.append((literal_weight, translated_template, values))
    for _weight, translated_template, values in sorted(
        candidates,
        key=lambda candidate: candidate[0],
        reverse=True,
    ):
        try:
            return translated_template.format(**values)
        except (KeyError, ValueError):
            continue
    return None


def is_reviewed_ui_phrase(
    text: str,
    *,
    allow_templates: bool = False,
) -> bool:
    """Return whether *text* belongs to the launcher-owned translation corpus."""
    if not text:
        return False
    if "\n" in text:
        lines = text.split("\n")
        return all(
            not line
            or is_reviewed_ui_phrase(line, allow_templates=allow_templates)
            for line in lines
        )
    if text in SOURCE_PHRASE_SET or text in _SHELL_SOURCE_KEYS:
        return True
    if _translate_dynamic_ui_phrase(text, "zh_CN") is not None:
        return True
    return allow_templates and any(
        _template_match(source_template, text) is not None
        for source_template in _FORMAT_SOURCE_PHRASES
    )


def format_ui_phrase(
    source_template: str,
    /,
    language: object | None = None,
    **values: object,
) -> str:
    """Format one reviewed launcher phrase in the requested UI language."""
    code = _current_language if language is None else normalize_language(language)
    template = source_template
    if code != DEFAULT_LANGUAGE:
        template = UI_PHRASES_BY_LANGUAGE.get(code, {}).get(
            source_template,
            source_template,
        )
    try:
        return template.format(**values)
    except (KeyError, ValueError):
        return source_template.format(**values)


def _translate_dynamic_ui_phrase(text: str, language: str) -> str | None:
    """Translate the small reviewed set of numeric runtime labels."""
    runtime_summary = re.fullmatch(
        r"Game (.+?) · Market (.+?) · (\d+) clients?",
        text,
    )
    if runtime_summary is not None:
        template = UI_PHRASES_BY_LANGUAGE.get(language, {}).get(
            "Game {game_state} · Market {market_state} · {count} client(s)"
        )
        if template is not None:
            return template.format(
                game_state=translate_ui_phrase(
                    runtime_summary.group(1).capitalize(),
                    language,
                ),
                market_state=translate_ui_phrase(
                    runtime_summary.group(2).capitalize(),
                    language,
                ),
                count=runtime_summary.group(3),
            )

    eve_clients = re.fullmatch(r"(\d+) EVE clients? running", text)
    if eve_clients is not None:
        template = UI_PHRASES_BY_LANGUAGE.get(language, {}).get(
            "{count} EVE client(s) running"
        )
        if template is not None:
            return template.format(count=eve_clients.group(1))

    patterns = (
        (r"(\d+) available", "available"),
        (r"(\d+) tools?", "tools"),
        (r"(\d+) clients? running", "clients"),
        (r"(\d+) characters?", "characters"),
    )
    match = None
    kind = ""
    for pattern, candidate_kind in patterns:
        match = re.fullmatch(pattern, text)
        if match is not None:
            kind = candidate_kind
            break
    if match is None:
        return None

    count_text = match.group(1)
    count = int(count_text)
    if language == "ru":
        forms = {
            "available": ("доступен", "доступно", "доступно"),
            "tools": ("инструмент", "инструмента", "инструментов"),
            "clients": (
                "запущенный клиент",
                "запущенных клиента",
                "запущенных клиентов",
            ),
            "characters": ("персонаж", "персонажа", "персонажей"),
        }
        one, few, many = forms[kind]
        if count % 10 == 1 and count % 100 != 11:
            noun = one
        elif count % 10 in {2, 3, 4} and count % 100 not in {12, 13, 14}:
            noun = few
        else:
            noun = many
        return f"{count_text} {noun}"

    templates: dict[str, dict[str, tuple[str, str]]] = {
        "zh_CN": {
            "available": ("{count} 个可用", "{count} 个可用"),
            "tools": ("{count} 个工具", "{count} 个工具"),
            "clients": ("{count} 个客户端运行中", "{count} 个客户端运行中"),
            "characters": ("{count} 个角色", "{count} 个角色"),
        },
        "ja": {
            "available": ("{count} 件利用可能", "{count} 件利用可能"),
            "tools": ("ツール {count} 件", "ツール {count} 件"),
            "clients": ("クライアント {count} 件が実行中", "クライアント {count} 件が実行中"),
            "characters": ("キャラクター {count} 人", "キャラクター {count} 人"),
        },
        "ko": {
            "available": ("{count}개 사용 가능", "{count}개 사용 가능"),
            "tools": ("도구 {count}개", "도구 {count}개"),
            "clients": ("클라이언트 {count}개 실행 중", "클라이언트 {count}개 실행 중"),
            "characters": ("캐릭터 {count}명", "캐릭터 {count}명"),
        },
        "fr": {
            "available": ("{count} disponible", "{count} disponibles"),
            "tools": ("{count} outil", "{count} outils"),
            "clients": ("{count} client en cours", "{count} clients en cours"),
            "characters": ("{count} personnage", "{count} personnages"),
        },
        "de": {
            "available": ("{count} verfügbar", "{count} verfügbar"),
            "tools": ("{count} Werkzeug", "{count} Werkzeuge"),
            "clients": ("{count} Client läuft", "{count} Clients laufen"),
            "characters": ("{count} Charakter", "{count} Charaktere"),
        },
        "nl": {
            "available": ("{count} beschikbaar", "{count} beschikbaar"),
            "tools": ("{count} hulpmiddel", "{count} hulpmiddelen"),
            "clients": ("{count} client actief", "{count} clients actief"),
            "characters": ("{count} personage", "{count} personages"),
        },
    }
    language_templates = templates.get(language)
    if language_templates is None:
        return None
    singular, plural = language_templates[kind]
    return (singular if count == 1 else plural).format(count=count_text)


def missing_ui_phrase_translations() -> dict[str, set[str]]:
    """Return missing reviewed phrases per non-English language."""
    expected = SOURCE_PHRASE_SET
    return {
        option.code: expected - set(UI_PHRASES_BY_LANGUAGE.get(option.code, {}))
        for option in LANGUAGES
        if option.code != DEFAULT_LANGUAGE
    }


_SERVICE_SOURCE_KEYS = {
    "▶ Start {service}": "service.start",
    "⏳ Starting {service}…": "service.starting",
    "■ Stop {service}": "service.stop",
    "⏳ Stopping {service}…": "service.stopping",
    "↻ Retry {service}": "service.retry",
    "{service}: Starting…": "service.state_starting",
    "{service}: Stopping…": "service.state_stopping",
    "{service}: Starting...": "service.state_starting",
    "{service}: Stopping...": "service.state_stopping",
    "{service}: Unknown": "service.unknown",
    "{service}: Docker unavailable": "service.docker_unavailable",
    "{service}: Offline": "service.offline",
    "{service}: Online": "service.online",
    "{service}: Failed": "service.failed",
    "{service}: External": "service.external",
}


def translate_service_action(source: str) -> str:
    """Translate one structured English Server/Market action from app state."""
    # English is already the source language. Preserve its exact punctuation
    # (notably the UI's intentional mix of typographic ellipses and three-dot
    # status text) instead of normalizing it through the shell catalog.
    if _current_language == DEFAULT_LANGUAGE:
        return source
    for english_name, service_key in (
        ("Server", "nav.server"),
        ("Market", "nav.market"),
    ):
        if source == english_name:
            return translate(service_key)
        for template, translation_key in _SERVICE_SOURCE_KEYS.items():
            if source == template.format(service=english_name):
                return translate(
                    translation_key,
                    service=translate(service_key),
                )
    return source


_SERVICE_TOOLTIP_SOURCE_KEYS = {
    "{service} is changing state": "tooltip.service_changing",
    (
        "{service} was started outside this launcher and must be stopped "
        "from its original console"
    ): "tooltip.service_external",
    "{service} is starting": "tooltip.service_starting",
    "{service} is stopping": "tooltip.service_stopping",
}

_GENERAL_TOOLTIP_SOURCE_KEYS = {
    "Connect-only Docker mode cannot change containers.": (
        "tooltip.docker_connect_only"
    ),
    "Docker state is unavailable": "tooltip.docker_unavailable",
    "Stop Server first": "tooltip.stop_server_first",
}


def translate_service_tooltip(source: str) -> str:
    """Translate one structured service-control explanation."""
    general_key = _GENERAL_TOOLTIP_SOURCE_KEYS.get(source)
    if general_key is not None:
        return translate(general_key)
    for english_name, service_key in (
        ("Server", "nav.server"),
        ("Market", "nav.market"),
    ):
        for template, translation_key in _SERVICE_TOOLTIP_SOURCE_KEYS.items():
            if source == template.format(service=english_name):
                return translate(
                    translation_key,
                    service=translate(service_key),
                )
    return source
