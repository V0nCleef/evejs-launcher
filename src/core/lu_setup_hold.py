"""Temporary private setup hold. Existing profiles and updates have separate paths."""
from pathlib import Path
import tomllib

from .path_identity import entry_info

# The current first startup can discard the initial orders and price history.
# Neither a successful builder nor a source hash proves first-boot preservation.
HELD = False
_MESSAGES = {
    "en": ("New LU setup paused",
           "This build cannot yet verify a fresh Standard Market v4 installation. Keep incomplete folders for recovery. Use an existing prepared Living Universe setup to continue."),
    "de": ("Neue LU-Einrichtung pausiert",
           "Der erste Start kann Aufträge und Preisverläufe von Market V3 löschen. Andere Startdaten sind ungetestet. Neue und unterbrochene Einrichtungen sind pausiert. Unvollständige Ordner für die Wiederherstellung behalten. Eingerichtete Welten lassen sich weiter öffnen."),
    "nl": ("Nieuwe LU-installaties gepauzeerd",
           "De eerste start kan orders en prijsgeschiedenis van Market V3 wissen. Andere startgegevens zijn niet getest. Nieuwe en onderbroken installaties zijn gepauzeerd. Bewaar onvolledige mappen voor herstel. Je kunt een bestaande wereld nog steeds openen."),
    "fr": ("Nouvelle installation LU en pause",
           "Le premier démarrage peut effacer les ordres et l’historique des prix de Market V3. Les autres données initiales restent à tester. Les installations nouvelles ou interrompues sont en pause. Conservez les dossiers incomplets pour la récupération. Les mondes déjà configurés restent accessibles."),
    "ru": ("Новая установка LU приостановлена",
           "Первый запуск может удалить ордера и историю цен Market V3. Другие начальные данные не проверены. Новые и прерванные установки приостановлены. Сохраните неполные папки для восстановления. Настроенные миры можно открывать как прежде."),
    "zh_CN": ("已暂停新建 LU 世界",
           "首次启动可能会删除 Market V3 的订单和价格历史记录。其他初始数据尚未测试。新安装和中断的安装均已暂停。请保留不完整的文件夹以便恢复。已配置的世界仍可打开。"),
    "ja": ("LU の新規セットアップを一時停止中",
           "初回起動時に Market V3 の注文や価格履歴が削除されるおそれがあります。他の初期データは未検証です。新規および中断したセットアップを一時停止しています。復旧のため、未完成のフォルダーを残してください。設定済みのワールドは引き続き開けます。"),
    "ko": ("LU 신규 설치 일시 중지",
           "처음 실행하면 Market V3 주문과 가격 기록이 삭제될 수 있습니다. 다른 초기 데이터는 테스트하지 않았습니다. 신규 설치와 중단된 설치를 일시 중지했습니다. 복구를 위해 미완료 폴더를 보관하세요. 설정을 마친 월드는 계속 열 수 있습니다."),
}


def notice():
    from src.i18n import current_language
    return _MESSAGES.get(current_language(), _MESSAGES["en"])


def refuse_setup():
    raise ValueError(notice()[1])


_LINK_TEXT = {
    "dockerLink": {
        "en": "Docker · Link an existing Compose project (Connect-only)",
        "nl": "Docker · Bestaand Compose-project koppelen (alleen verbinden)"
    },
    "dockerHelp": {
        "en": "Select the original LU server folder and its prepared client. Keep both containers. Start and stop them in Docker. Linking leaves the save and Market in place.",
        "nl": "Kies de originele LU-servermap en de bijbehorende client. Behoud beide containers en start en stop ze in Docker. De opgeslagen wereld en Market blijven staan."
    },
    "dockerLinuxHelp": {
        "en": "Select the original LU server folder and the prepared Linux setup folder containing .evejs-linux.conf. Keep both containers and start and stop them in Docker.",
        "nl": "Kies de originele LU-servermap en de Linux-installatiemap met .evejs-linux.conf. Behoud beide containers en start en stop ze in Docker."
    },
    "dockerSetup": {"en": "Prepared Linux client setup folder", "nl": "Linux-clientinstallatiemap"},
    "dockerLinux": {"en": "Select the prepared Linux client setup folder containing .evejs-linux.conf."},
    "dockerChecking": {"en": "Checking the local Docker project and Game and Market mounts…"},
    "dockerEngine": {"en": "Check that the local Docker engine is running in Linux container mode and select the original LU Compose folder."},
    "dockerMissing": {"en": "Both original Game and Market containers are required. Check the original project and volume in Docker. Use Stop instead of Down to keep the containers."},
    "dockerBusy": {"en": "Wait for Game and Market to be healthy or stop both in Docker without removing them. Finish any maintenance first."},
    "dockerConflict": {"en": "This Docker project or world volume is already linked. Check your existing playthroughs."},
    "dockerCdn": {"en": "The Docker HTTPS port differs from the prepared client. Select the matching setup."},
    "dockerMismatch": {"en": "Could not verify this LU Docker folder and its shared Game and Market volume. Check the original project in Docker. Keep both stores and containers."},
    "luCrossClient": {
        "en": "Classic and Living Universe need separate tq folders. Only the matching ResFiles cache may be shared between editions.",
        "nl": "Classic en Living Universe hebben elk hun eigen tq-map nodig. Alleen de passende ResFiles-cache mag tussen edities worden gedeeld."
    },
    "luClientMismatch": {
        "en": "This world needs EVE build {expected}. The selected tq is build {actual}. Choose a separate matching client and ResFiles cache.",
        "nl": "Deze wereld vereist EVE-build {expected}. De gekozen tq is build {actual}. Kies een aparte client met de juiste ResFiles-cache."
    },
    "luCacheMismatch": {
        "en": "The ResFiles cache is missing, incomplete or does not match EVE build {expected}. Check the folder link beside tq.",
        "nl": "De ResFiles-cache ontbreekt, is onvolledig of past niet bij EVE-build {expected}. Controleer de mapkoppeling naast tq."
    },
    "luClientUnreadable": {
        "en": "Could not read the EVE build. Choose the dedicated tq folder for build {expected}.",
        "nl": "Kan de EVE-build niet lezen. Kies de aparte tq-map voor build {expected}."
    },
    "luBuildUnknown": {
        "en": "Could not verify which EVE build this LU installation requires. Check the installation files.",
        "nl": "Kan de vereiste EVE-build niet bepalen. Controleer de LU-installatiebestanden."
    },
    "setup": {
        "en": "Living Universe setup",
        "de": "Living Universe einrichten",
        "nl": "Living Universe instellen",
        "fr": "Installation de Living Universe",
        "ru": "Установка Living Universe",
        "zh_CN": "安装 Living Universe",
        "ja": "Living Universe のセットアップ",
        "ko": "Living Universe 설치"
    },
    "title": {
        "en": "Link a Living Universe world",
        "de": "Living-Universe-Welt verknüpfen",
        "nl": "Living Universe-wereld koppelen",
        "fr": "Associer un monde Living Universe",
        "ru": "Подключить мир Living Universe",
        "zh_CN": "关联 Living Universe 世界",
        "ja": "Living Universe のワールドを登録",
        "ko": "Living Universe 월드 연결"
    },
    "info": {
        "en": "Select your prepared LU world and its own tq folder. Only ResFiles can be shared between clients of the same build. Linking leaves your files in place.",
        "de": "Wähle eine eingerichtete Native-Welt und ihren EVE-Client. Die Welt bleibt an ihrem Speicherort. Die Einrichtung wird nicht erneut ausgeführt.",
        "nl": "Kies de voorbereide LU-wereld en de eigen tq-map. Alleen ResFiles kan worden gedeeld tussen clients van dezelfde build. Je bestanden blijven staan.",
        "fr": "Choisissez un monde Native déjà configuré et son client EVE. Le monde reste en place et l’installation ne se relance pas.",
        "ru": "Выберите настроенный мир Native и его клиент EVE. Мир останется на месте, повторной установки не будет.",
        "zh_CN": "请选择已配置的 Native 世界及其 EVE 客户端。关联不会移动世界，也不会重新安装。",
        "ja": "設定済みの Native ワールドと対応する EVE クライアントを選んでください。ワールドの移動や再セットアップは行いません。",
        "ko": "설정을 마친 Native 월드와 해당 EVE 클라이언트를 선택하세요. 월드를 옮기거나 설치를 다시 실행하지 않습니다."
    },
    "linux": {
        "en": "Choose the LU folder with .evejs-linux.conf. Leave the client blank to use its recorded Proton client. Only matching ResFiles can be shared.",
        "de": "Wähle den eingerichteten Native-LU-Ordner mit .evejs-linux.conf. Lass das Clientfeld leer, um den dort eingetragenen Client zu verwenden.",
        "nl": "Kies de voorbereide Native-map voor LU met .evejs-linux.conf. Laat het clientveld leeg om de daarin vermelde client te gebruiken.",
        "fr": "Choisissez le dossier LU Native configuré contenant .evejs-linux.conf. Laissez le champ du client vide pour utiliser le client indiqué dans ce fichier.",
        "ru": "Выберите настроенную папку LU Native с файлом .evejs-linux.conf. Оставьте поле клиента пустым, чтобы использовать указанный там клиент.",
        "zh_CN": "请选择包含 .evejs-linux.conf 的已配置 LU Native 文件夹。将客户端字段留空即可使用文件中记录的客户端。",
        "ja": ".evejs-linux.conf がある設定済みの LU Native フォルダーを選んでください。クライアント欄を空にすると、そのファイルに記録されたクライアントを使用します。",
        "ko": ".evejs-linux.conf 파일이 있는 설정된 LU Native 폴더를 선택하세요. 클라이언트 입력란을 비워 두면 해당 파일에 기록된 클라이언트를 사용합니다."
    },
    "root": {
        "en": "Living Universe folder",
        "de": "Living-Universe-Ordner",
        "nl": "Map voor Living Universe",
        "fr": "Dossier Living Universe",
        "ru": "Папка Living Universe",
        "zh_CN": "Living Universe 文件夹",
        "ja": "Living Universe のフォルダー",
        "ko": "Living Universe 폴더"
    },
    "client": {
        "en": "Dedicated EVE client folder (tq)",
        "de": "EVE-Clientordner (tq)",
        "nl": "EVE-clientmap (tq)",
        "fr": "Dossier du client EVE (tq)",
        "ru": "Папка клиента EVE (tq)",
        "zh_CN": "EVE 客户端文件夹 (tq)",
        "ja": "EVE クライアントのフォルダー (tq)",
        "ko": "EVE 클라이언트 폴더 (tq)"
    },
    "browse": {
        "en": "Browse…",
        "de": "Durchsuchen…",
        "nl": "Bladeren…",
        "fr": "Parcourir…",
        "ru": "Обзор…",
        "zh_CN": "浏览…",
        "ja": "参照…",
        "ko": "찾아보기…"
    },
    "submit": {
        "en": "Link this world",
        "de": "Diese Welt verknüpfen",
        "nl": "Deze wereld koppelen",
        "fr": "Associer ce monde",
        "ru": "Подключить этот мир",
        "zh_CN": "关联此世界",
        "ja": "このワールドを登録",
        "ko": "이 월드 연결"
    },
    "cancel": {
        "en": "Cancel",
        "de": "Abbrechen",
        "nl": "Annuleren",
        "fr": "Annuler",
        "ru": "Отмена",
        "zh_CN": "取消",
        "ja": "キャンセル",
        "ko": "취소"
    },
    "initial": {
        "en": "The launcher adds this world to your playthroughs and selects it.",
        "de": "Der Launcher fügt diese Welt deinen Spielständen hinzu und wählt sie aus.",
        "nl": "De launcher voegt deze wereld toe aan je spelwerelden en selecteert haar.",
        "fr": "Le lanceur ajoute ce monde à vos parties et le sélectionne.",
        "ru": "Лаунчер добавит этот мир в список игр и выберет его.",
        "zh_CN": "启动器会将此世界添加到存档列表并选中它。",
        "ja": "このワールドがランチャーのプレイ一覧に追加され、選択されます。",
        "ko": "런처가 이 월드를 플레이 목록에 추가하고 선택합니다."
    },
    "checking": {
        "en": "Checking the world and client folders…",
        "de": "Welt- und Clientordner werden geprüft…",
        "nl": "De wereld- en clientmappen worden gecontroleerd…",
        "fr": "Vérification des dossiers du monde et du client…",
        "ru": "Проверяем папки мира и клиента…",
        "zh_CN": "正在检查世界和客户端文件夹…",
        "ja": "ワールドとクライアントのフォルダーを確認しています…",
        "ko": "월드 및 클라이언트 폴더 확인 중…"
    },
    "wait": {
        "en": "Wait for the folder check to finish before closing this window.",
        "de": "Warte mit dem Schließen des Fensters, bis die Ordner geprüft sind.",
        "nl": "Wacht tot de mappen zijn gecontroleerd voordat je dit venster sluit.",
        "fr": "Attendez la fin de la vérification des dossiers avant de fermer cette fenêtre.",
        "ru": "Дождитесь окончания проверки папок, прежде чем закрыть окно.",
        "zh_CN": "请等待文件夹检查结束后再关闭此窗口。",
        "ja": "フォルダーの確認が終わってから、このウィンドウを閉じてください。",
        "ko": "폴더 확인이 끝난 후 창을 닫으세요."
    },
    "edited": {
        "en": "The selected folders changed. Check both fields and try again.",
        "de": "Die Ordnerauswahl hat sich geändert. Prüfe beide Felder und versuche es erneut.",
        "nl": "De geselecteerde mappen zijn gewijzigd. Controleer beide velden en probeer het opnieuw.",
        "fr": "Les dossiers sélectionnés ont changé. Vérifiez les deux champs et réessayez.",
        "ru": "Выбор папок изменился. Проверьте оба поля и повторите попытку.",
        "zh_CN": "所选文件夹已更改。请检查两个字段后重试。",
        "ja": "選択したフォルダーが変わりました。両方の欄を確認してやり直してください。",
        "ko": "선택한 폴더가 변경되었습니다. 두 입력란을 확인하고 다시 시도하세요."
    },
    "absolute": {
        "en": "Choose the full path to a prepared Living Universe folder.",
        "de": "Wähle den vollständigen Pfad zum eingerichteten Living-Universe-Ordner.",
        "nl": "Kies het volledige pad naar een voorbereide Living Universe-map.",
        "fr": "Sélectionnez le chemin complet du dossier Living Universe déjà configuré.",
        "ru": "Укажите полный путь к настроенной папке Living Universe.",
        "zh_CN": "请选择已配置的 Living Universe 文件夹的完整路径。",
        "ja": "設定済みの Living Universe フォルダーをフルパスで指定してください。",
        "ko": "설정된 Living Universe 폴더의 전체 경로를 선택하세요."
    },
    "clientNeeded": {
        "en": "Choose the EVE client for this world. Select the tq folder containing start.ini and bin64/exefile.exe.",
        "de": "Wähle den EVE-Client dieser Welt. Öffne den Ordner tq mit start.ini und bin64/exefile.exe.",
        "nl": "Kies de EVE-client van deze wereld. Selecteer de map tq met start.ini en bin64/exefile.exe.",
        "fr": "Choisissez le client EVE de ce monde. Sélectionnez le dossier tq contenant start.ini et bin64/exefile.exe.",
        "ru": "Выберите клиент EVE этого мира. Укажите папку tq с файлами start.ini и bin64/exefile.exe.",
        "zh_CN": "请选择此世界的 EVE 客户端。请选中包含 start.ini 和 bin64/exefile.exe 的 tq 文件夹。",
        "ja": "このワールドの EVE クライアントを指定してください。start.ini と bin64/exefile.exe を含む tq フォルダーを選びます。",
        "ko": "이 월드의 EVE 클라이언트를 선택하세요. start.ini 및 bin64/exefile.exe가 있는 tq 폴더를 지정하세요."
    },
    "linuxClient": {
        "en": "Use the client recorded in .evejs-linux.conf or leave the client field blank.",
        "de": "Verwende den in .evejs-linux.conf eingetragenen Client oder lass das Clientfeld leer.",
        "nl": "Gebruik de client uit .evejs-linux.conf of laat het clientveld leeg.",
        "fr": "Utilisez le client indiqué dans .evejs-linux.conf ou laissez le champ du client vide.",
        "ru": "Укажите клиент из .evejs-linux.conf или оставьте поле клиента пустым.",
        "zh_CN": "请使用 .evejs-linux.conf 中记录的客户端，或将客户端字段留空。",
        "ja": ".evejs-linux.conf に記録されたクライアントを指定するか、クライアント欄を空にしてください。",
        "ko": ".evejs-linux.conf에 기록된 클라이언트를 사용하거나 클라이언트 입력란을 비워 두세요."
    },
    "linuxCheck": {
        "en": "Check the prepared Linux installation and its .evejs-linux.conf file, then choose the folder again.",
        "de": "Prüfe die eingerichtete Linux-Installation und ihre Datei .evejs-linux.conf. Wähle den Ordner dann erneut.",
        "nl": "Controleer de voorbereide Linux-installatie en het bestand .evejs-linux.conf. Kies daarna de map opnieuw.",
        "fr": "Vérifiez l’installation Linux et son fichier .evejs-linux.conf, puis sélectionnez à nouveau le dossier.",
        "ru": "Проверьте установленную версию для Linux и файл .evejs-linux.conf, затем снова выберите папку.",
        "zh_CN": "请检查已配置的 Linux 安装及其 .evejs-linux.conf 文件，然后重新选择文件夹。",
        "ja": "設定済みの Linux 環境と .evejs-linux.conf を確認し、フォルダーを選び直してください。",
        "ko": "설정된 Linux 설치 폴더와 .evejs-linux.conf 파일을 확인한 후 폴더를 다시 선택하세요."
    },
    "luRecord": {
        "en": "This folder has no matching setup record from the launcher, the LU installer or LU's update tool. Choose a completed installation or install a new world. Your files were left alone.",
        "de": "Dieser Living Universe-Ordner hat keinen passenden Nachweis des Launchers, des LU-Installers oder des LU-Update-Werkzeugs. Der Launcher kann ihn daher nicht prüfen und verknüpft ihn nicht. Deine Dateien wurden nicht geändert. Richte mit „Living Universe installieren“ eine Welt ein, die der Launcher prüfen kann.",
        "nl": "Deze Living Universe-map heeft geen passend bewijs van de launcher, de LU-installer of de LU-updatetool. De launcher kan de map daarom niet controleren en koppelt haar niet. Je bestanden zijn niet gewijzigd. Gebruik Living Universe installeren om een wereld te maken die de launcher kan controleren.",
        "fr": "Ce dossier Living Universe n’a aucun enregistrement correspondant du launcher, de l’installateur LU ou de l’outil de mise à jour LU. Le launcher ne peut donc pas le vérifier et ne le liera pas. Vos fichiers n’ont pas été modifiés. Utilisez Installer Living Universe pour créer un monde que le launcher peut vérifier.",
        "ru": "В этой папке Living Universe нет подходящей записи от лаунчера, установщика LU или средства обновления LU, поэтому лаунчер не может её проверить и не подключит её. Ваши файлы не изменены. Используйте «Установить Living Universe», чтобы создать мир, который лаунчер сможет проверить.",
        "zh_CN": "此 Living Universe 文件夹没有来自启动器、LU 安装程序或 LU 更新工具的匹配记录，因此启动器无法验证，也不会链接它。你的文件未被更改。请使用“安装 Living Universe”创建一个启动器可以验证的世界。",
        "ja": "この Living Universe フォルダーには、ランチャー、LU インストーラー、または LU 更新ツールによる一致する記録がありません。そのためランチャーは検証できず、リンクしません。ファイルは変更されていません。「Living Universe をインストール」で、ランチャーが検証できるワールドを作成してください。",
        "ko": "이 Living Universe 폴더에는 런처, LU 설치 프로그램 또는 LU 업데이트 도구가 남긴 일치하는 기록이 없어 런처가 확인할 수 없으며 연결하지 않습니다. 파일은 변경되지 않았습니다. Living Universe 설치를 사용해 런처가 확인할 수 있는 월드를 만드세요."
    },
    "luFiles": {
        "en": "LU’s update record doesn’t match {path}. Check the selected server folder and its backup. Your files were left alone.",
        "de": "Dieser Living Universe-Ordner wurde vom LU-Update-Werkzeug erfasst, aber eine Datei passt nicht mehr dazu: {path}. Der Launcher verknüpft ihn nicht. Deine Dateien wurden nicht geändert. Repariere den Ordner mit dem LU-Update-Werkzeug und versuche es erneut.",
        "nl": "Deze Living Universe-map is vastgelegd door de LU-updatetool, maar een bestand komt daar niet meer mee overeen: {path}. De launcher koppelt de map niet. Je bestanden zijn niet gewijzigd. Herstel de map met de LU-updatetool en probeer het opnieuw.",
        "fr": "Ce dossier Living Universe a été enregistré par l’outil de mise à jour LU, mais un fichier ne correspond plus : {path}. Le launcher ne le liera pas. Vos fichiers n’ont pas été modifiés. Réparez le dossier avec l’outil de mise à jour LU, puis réessayez.",
        "ru": "Эта папка Living Universe записана средством обновления LU, но файл больше не совпадает с записью: {path}. Лаунчер не подключит её. Ваши файлы не изменены. Восстановите папку средством обновления LU и повторите попытку.",
        "zh_CN": "此 Living Universe 文件夹由 LU 更新工具记录，但有一个文件已与记录不符：{path}。启动器不会链接它。你的文件未被更改。请用 LU 更新工具修复该文件夹后重试。",
        "ja": "この Living Universe フォルダーは LU 更新ツールで記録されていますが、記録と一致しないファイルがあります: {path}。ランチャーはリンクしません。ファイルは変更されていません。LU 更新ツールでフォルダーを修復してから再試行してください。",
        "ko": "이 Living Universe 폴더는 LU 업데이트 도구로 기록되었지만 기록과 일치하지 않는 파일이 있습니다: {path}. 런처는 연결하지 않습니다. 파일은 변경되지 않았습니다. LU 업데이트 도구로 폴더를 복구한 후 다시 시도하세요."
    },
    "pair": {
        "en": "Game and Market could not be verified together. Keep both stores and all companion files. Choose a complete Native world. For a Compose installation, tick Docker above.",
        "de": "Game und Market konnten nicht gemeinsam geprüft werden. Bewahre beide Datenbanken mit allen Begleitdateien auf und wähle eine vollständige Native-Welt.",
        "nl": "Game en Market konden niet samen worden gecontroleerd. Bewaar beide databases en alle bijbehorende bestanden. Kies een volledige Native-wereld.",
        "fr": "Impossible de vérifier Game et Market ensemble. Conservez les deux bases et tous les fichiers associés. Choisissez un monde Native complet.",
        "ru": "Не удалось проверить Game и Market вместе. Сохраните обе базы со всеми сопутствующими файлами. Выберите полный мир Native.",
        "zh_CN": "无法同时验证 Game 和 Market。请保留两个数据库及所有关联文件，并选择完整的 Native 世界。",
        "ja": "Game と Market の組み合わせを確認できませんでした。両方のデータベースと関連ファイルをすべて保管し、完全な Native ワールドを選んでください。",
        "ko": "Game과 Market을 함께 확인할 수 없습니다. 두 데이터베이스와 관련 파일을 모두 보관하고 온전한 Native 월드를 선택하세요."
    },
    "changed": {
        "en": "The world, Market or EVE client changed during the check. Review the folders and try again.",
        "de": "Welt, Market oder EVE-Client haben sich während der Prüfung geändert. Prüfe die Ordner und versuche es erneut.",
        "nl": "De wereld, Market of de EVE-client is tijdens de controle gewijzigd. Controleer de mappen en probeer het opnieuw.",
        "fr": "Le monde, Market ou le client EVE a changé pendant la vérification. Vérifiez les dossiers et réessayez.",
        "ru": "Во время проверки изменился мир, Market или клиент EVE. Проверьте папки и повторите попытку.",
        "zh_CN": "检查期间世界、Market 或 EVE 客户端发生变化。请检查文件夹后重试。",
        "ja": "確認中にワールド、Market または EVE クライアントが変更されました。フォルダーを確認してやり直してください。",
        "ko": "확인 중 월드, Market 또는 EVE 클라이언트가 변경되었습니다. 폴더를 확인하고 다시 시도하세요."
    },
    "stale": {
        "en": "The saved playthrough list changed or could not be verified. Reopen the launcher and check the list before linking.",
        "de": "Die gespeicherte Spielstandsliste hat sich geändert oder konnte nicht geprüft werden. Öffne den Launcher erneut und prüfe die Liste vor dem Verknüpfen.",
        "nl": "De lijst met spelwerelden is gewijzigd of kon niet worden gecontroleerd. Open de launcher opnieuw en controleer de lijst voordat je koppelt.",
        "fr": "La liste des parties a changé ou n’a pas pu être vérifiée. Rouvrez le lanceur et vérifiez la liste avant de continuer.",
        "ru": "Список игр изменился или его не удалось проверить. Перезапустите лаунчер и проверьте список перед подключением.",
        "zh_CN": "存档列表已更改或无法验证。请重新打开启动器并检查列表，然后再关联。",
        "ja": "保存済みのプレイ一覧が変わったか、確認できませんでした。ランチャーを開き直し、一覧を確認してから登録してください。",
        "ko": "저장된 플레이 목록이 변경되었거나 확인할 수 없습니다. 런처를 다시 열고 목록을 확인한 후 연결하세요."
    },
    "duplicate": {
        "en": "This folder is already linked. Choose “{name}” on Home.",
        "de": "Dieser Ordner ist bereits verknüpft. Wähle auf der Startseite „{name}“.",
        "nl": "Deze map is al gekoppeld. Kies ‘{name}’ op het startscherm.",
        "fr": "Ce dossier est déjà associé. Choisissez « {name} » dans l’accueil.",
        "ru": "Папка уже подключена. На главной странице выберите «{name}».",
        "zh_CN": "此文件夹已关联。请在主页选择“{name}”。",
        "ja": "このフォルダーは登録済みです。ホームで「{name}」を選んでください。",
        "ko": "이 폴더는 이미 연결되어 있습니다. 홈에서 ‘{name}’을 선택하세요."
    },
    "conflict": {
        "en": "This folder belongs to “{name}” ({kind}, {backend}). Keep that playthrough and choose a different folder for Native LU.",
        "de": "Dieser Ordner gehört zu „{name}“ ({kind}, {backend}). Behalte diesen Spielstand und wähle für LU Native einen anderen Ordner.",
        "nl": "Deze map hoort bij ‘{name}’ ({kind}, {backend}). Behoud die spelwereld en kies een andere map voor LU Native.",
        "fr": "Ce dossier appartient à « {name} » ({kind}, {backend}). Conservez cette partie et choisissez un autre dossier pour LU Native.",
        "ru": "Папка принадлежит игре «{name}» ({kind}, {backend}). Сохраните эту игру и выберите другую папку для LU Native.",
        "zh_CN": "此文件夹属于“{name}”（{kind}，{backend}）。请保留该存档，并为 LU Native 选择其他文件夹。",
        "ja": "このフォルダーは「{name}」（{kind}、{backend}）で使用中です。そのプレイデータを残し、LU Native には別のフォルダーを選んでください。",
        "ko": "이 폴더는 ‘{name}’({kind}, {backend})에서 사용 중입니다. 해당 플레이를 유지하고 LU Native에는 다른 폴더를 선택하세요."
    },
    "compose": {
        "en": "This is an LU Docker project. Tick Docker above to link it with its existing volume.",
        "de": "Dies ist ein LU-Docker-Projekt. Bewahre das Projekt und sein Volume zusammen auf. Wähle einen eingerichteten Native-Ordner.",
        "nl": "Dit is een LU Docker-project. Houd het project en het volume bij elkaar. Kies een voorbereide Native-map.",
        "fr": "C’est un projet LU Docker. Conservez le projet avec son volume. Choisissez un dossier Native déjà configuré.",
        "ru": "Это проект LU Docker. Сохраните проект вместе с его томом. Выберите настроенную папку Native.",
        "zh_CN": "这是 LU Docker 项目。请将项目及其卷一起保留，并选择已配置的 Native 文件夹。",
        "ja": "これは LU Docker プロジェクトです。プロジェクトとボリュームは一緒に保管し、設定済みの Native フォルダーを選んでください。",
        "ko": "LU Docker 프로젝트입니다. 프로젝트와 볼륨을 함께 보관하고 설정된 Native 폴더를 선택하세요."
    },
    "busy": {
        "en": "Finish the current operation and save any changes in Settings. Stop running services and close clients before linking.",
        "de": "Beende den aktuellen Vorgang und speichere Änderungen in den Einstellungen. Stoppe vor dem Verknüpfen laufende Dienste und schließe die Clients.",
        "nl": "Rond de huidige taak af en sla wijzigingen in Instellingen op. Stop actieve services en sluit clients voordat je koppelt.",
        "fr": "Terminez l’opération et enregistrez les modifications dans les paramètres. Arrêtez les services et fermez les clients avant de continuer.",
        "ru": "Завершите текущую операцию и сохраните настройки. Перед подключением остановите службы и закройте клиенты.",
        "zh_CN": "请完成当前操作并保存设置更改。关联前请停止正在运行的服务并关闭客户端。",
        "ja": "現在の処理を完了し、設定の変更を保存してください。登録前に実行中のサービスを停止し、クライアントを閉じてください。",
        "ko": "현재 작업을 완료하고 설정 변경 사항을 저장하세요. 연결하기 전에 실행 중인 서비스를 중지하고 클라이언트를 닫으세요."
    },
    "closing": {
        "en": "The launcher is closing. Reopen it before linking this world.",
        "de": "Der Launcher wird geschlossen. Öffne ihn erneut, um diese Welt zu verknüpfen.",
        "nl": "De launcher wordt gesloten. Open hem opnieuw om deze wereld te koppelen.",
        "fr": "Le lanceur se ferme. Rouvrez-le pour associer ce monde.",
        "ru": "Лаунчер закрывается. Откройте его снова для подключения мира.",
        "zh_CN": "启动器正在关闭。请重新打开启动器后再关联此世界。",
        "ja": "ランチャーを終了しています。もう一度開いてから、このワールドを登録してください。",
        "ko": "런처가 종료 중입니다. 다시 연 후 이 월드를 연결하세요."
    },
    "save": {
        "en": "The playthrough could not be saved. Check free space and write access to the launcher settings, then try again.",
        "de": "Der Spielstand konnte nicht eingetragen werden. Prüfe den freien Speicherplatz und den Schreibzugriff auf die Launcher-Einstellungen. Versuche es dann erneut.",
        "nl": "De spelwereld kon niet worden opgeslagen. Controleer de vrije ruimte en schrijfrechten voor de launcherinstellingen en probeer het opnieuw.",
        "fr": "Impossible d’enregistrer la partie. Vérifiez l’espace libre et les droits d’écriture dans les paramètres du lanceur, puis réessayez.",
        "ru": "Не удалось сохранить запись об игре. Проверьте свободное место и права на запись настроек лаунчера и повторите попытку.",
        "zh_CN": "无法保存存档条目。请检查可用空间和启动器设置的写入权限，然后重试。",
        "ja": "プレイ情報を保存できませんでした。空き容量とランチャー設定の書き込み権限を確認し、やり直してください。",
        "ko": "플레이 정보를 저장할 수 없습니다. 여유 공간과 런처 설정의 쓰기 권한을 확인한 후 다시 시도하세요."
    },
    "limit": {
        "en": "All 64 playthrough slots are in use. Choose an existing playthrough on Home.",
        "de": "Alle 64 Spielstandsplätze sind belegt. Wähle auf der Startseite einen vorhandenen Spielstand.",
        "nl": "Alle 64 plaatsen voor spelwerelden zijn bezet. Kies een bestaande spelwereld op het startscherm.",
        "fr": "Les 64 emplacements sont occupés. Choisissez une partie existante dans l’accueil.",
        "ru": "Все 64 места заняты. На главной странице выберите существующую игру.",
        "zh_CN": "64 个存档位置均已占用。请在主页选择现有存档。",
        "ja": "64 件のプレイ枠はすべて使用中です。ホームで登録済みのプレイデータを選んでください。",
        "ko": "플레이 슬롯 64개가 모두 사용 중입니다. 홈에서 기존 플레이를 선택하세요."
    },
    "refresh": {
        "en": "The playthrough was saved. Reopen the launcher to refresh the list.",
        "de": "Der Spielstand wurde eingetragen. Öffne den Launcher erneut, um die Liste zu aktualisieren.",
        "nl": "De spelwereld is opgeslagen. Open de launcher opnieuw om de lijst te vernieuwen.",
        "fr": "La partie a été enregistrée. Rouvrez le lanceur pour actualiser la liste.",
        "ru": "Игра добавлена. Откройте лаунчер снова, чтобы обновить список.",
        "zh_CN": "存档已添加。请重新打开启动器以刷新列表。",
        "ja": "プレイ情報を保存しました。ランチャーを開き直すと一覧が更新されます。",
        "ko": "플레이가 저장되었습니다. 런처를 다시 열어 목록을 새로 고치세요."
    },
    "invalid": {
        "en": "Check that you chose a complete Native LU installation and its matching EVE client. Then try again.",
        "de": "Prüfe, ob du eine vollständige LU-Native-Installation und den passenden EVE-Client gewählt hast. Versuche es dann erneut.",
        "nl": "Controleer of je een volledige LU Native-installatie en de bijbehorende EVE-client hebt gekozen. Probeer het daarna opnieuw.",
        "fr": "Vérifiez que vous avez choisi une installation LU Native complète et le client EVE correspondant, puis réessayez.",
        "ru": "Убедитесь, что выбраны полная установка LU Native и подходящий клиент EVE, затем повторите попытку.",
        "zh_CN": "请确认已选择完整的 LU Native 安装及其对应的 EVE 客户端，然后重试。",
        "ja": "完全な LU Native 環境と対応する EVE クライアントを選んだことを確認し、やり直してください。",
        "ko": "온전한 LU Native 설치 폴더와 해당 EVE 클라이언트를 선택했는지 확인한 후 다시 시도하세요."
    }
}



class LinkLine(str):
    """Retain the message and substitution values across a Qt language change."""
    def __new__(cls, key, **values):
        from src.i18n import current_language
        text = _LINK_TEXT[key]
        rendered = text.get(current_language(), text["en"]).format(**values)
        line = super().__new__(cls, rendered)
        line.key = key
        line.values = values
        return line

    def current(self):
        return LinkLine(self.key, **self.values)


def link_feedback(error, fallback="invalid"):
    """Translate only known launcher diagnostics. Never display arbitrary exception data."""
    from .lu_direct_record import RecordError
    for cause in (error, getattr(error, "__cause__", None)):
        if isinstance(cause, RecordError):
            if cause.changed_path:
                return LinkLine("luFiles", path=cause.changed_path[:200])
            return LinkLine("luRecord")
    if isinstance(error, ValueError) and len(error.args) == 1:
        item = error.args[0]
        if isinstance(item, LinkLine):
            return item.current()
        if type(item) is str:
            if item.removeprefix("This LU installation is not ready: ").startswith(
                    "This release needs a verified Living Universe Linux setup."):
                return LinkLine("luRecord")
            if item == 'Choose the EVE client already configured for this LU installation.':
                return LinkLine("clientNeeded")
            if item == 'Select the client recorded in this Linux installation’s .evejs-linux.conf.':
                return LinkLine("linuxClient")
            if item == 'At most 64 installation profiles are supported.':
                return LinkLine("limit")
    return LinkLine(fallback)


def require_managed_pair(root: Path):
    """Early read-only rejection for obviously incomplete managed Windows worlds.

    Preserve normal dependency, topology and application checks on success.
    Neither open SQLite nor attempt to recover sidecars or infer activity.
    """
    from .living_universe import inspect_path
    from .evejs_compatibility import SHARED_STORE_EVEJS_VERSIONS
    from .mod_evejs_compatibility import installed_evejs_version
    reason = LinkLine("pair")
    try:
        folder = Path("externalservices/market-server")
        cfg = inspect_path(root, (folder/"config/market-server.local.toml").as_posix())
        with cfg.open("rb") as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise ValueError()
        storage = tomllib.loads(raw.decode("utf-8-sig")).get("storage", {})
        name = storage.get("database_path", "data/generated/market.sqlite")
        if not isinstance(name, str) or not name:
            raise ValueError()
        selected = root / folder / name
        book = selected.relative_to(root)
        from hashlib import sha256
        selection = [sha256(raw).digest()]
        paths = [book]
        if installed_evejs_version(root) in SHARED_STORE_EVEJS_VERSIONS:
            paths.append(Path("_local/gameStore/gamestore.sqlite"))
        for part in paths:
            path = inspect_path(root, part.as_posix())
            status = entry_info(path)
            if status.st_nlink != 1 or status.st_size < 512:
                raise ValueError()
            with path.open("rb") as stream:
                if stream.read(16) != b"SQLite format 3\x00":
                    raise ValueError()
            selection.append((status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns))
        if book == Path("_local/gameStore/gamestore.sqlite"):
            raise ValueError()
        return tuple(selection)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise ValueError(reason) from exc


from dataclasses import dataclass


@dataclass(frozen=True)
class HeldMarket:
    route: str
    directory: str
    steps: tuple[tuple[str, ...], ...]

    def refuse(self):
        # No action token, retry exemption or receipt is issued by an install plan.
        raise SetupPaused(self)


class SetupPaused(ValueError):
    def __init__(self, plan):
        self.plan = plan
        super().__init__(notice()[1])


def player_v3(route):
    """Fixed vendor market phase, never a complete or authorized setup."""
    if route == "windows-native":
        return HeldMarket(route, ".", ((
            "tools/Setup/Setup-EvEJS.ps1", "-Mode", "native", "-Only", "market",
            "-SkipClient", "-NonInteractive", "-MarketSeed", "v3",
        ),))
    if route == "linux-native":
        prefix = ("cargo", "run", "--release", "--locked", "--bin", "market-seederv3",
                  "--", "--config", "config/market-seederv3.local.toml")
        return HeldMarket(route, "tools/market-seederv3", (
            (*prefix, "snapshot-info", "--download", "--reuse-download"),
            (*prefix, "build"), (*prefix, "audit"),
        ))
    if route in ("windows-docker", "linux-docker"):
        # Tail of Compose argv only. A real pinned project, image and exclusive
        # empty volume have to be verified separately before this can be used.
        return HeldMarket(route, ".", ((
            "run", "--rm", "--no-deps", "-T", "market-tools", "rebuild", "v3",
        ),))
    refuse_setup()


def link_stamp(root, client):
    """Catch replaced selections while a registration dialog is open.
    No SQLite connections or inferred gameplay evidence. Startup still
    requires the worker's independent stopped-market and first-start checks.
    """
    import os
    from .living_universe import inspect_path
    from .lu_installation import RECEIPT_FILE
    from .lu_authors import native_selection
    from .mod_evejs_compatibility import installed_evejs_version
    try:
        folder, copy = Path(root), Path(client)
        source = native_selection(root)
        version = installed_evejs_version(folder)
        if not version or not source[-1] or not copy.is_absolute() or ".." in copy.parts:
            raise ValueError()
        if os.path.lexists(folder / RECEIPT_FILE):
            from .lu_numbered_receipt import snapshot
            snapshot(folder)
        from .lu_client_guard import check_world
        from .host import IS_LINUX
        cache = None
        if IS_LINUX:
            from .linux_installation import LinuxInstallation
            cache = LinuxInstallation.load(folder).cache
        check_world(folder, copy, cache=cache)
        client_files = []
        for rel in ("start.ini", "bin64/exefile.exe"):
            stat = entry_info(inspect_path(copy, rel))
            if not stat.st_ino or not stat.st_size:
                raise ValueError()
            client_files.append((stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns))
        return (root, client, source, version, tuple(client_files), require_managed_pair(folder), platform_binding(root, client))
    except (OSError, ValueError, TypeError, RuntimeError) as error:
        raise ValueError(link_feedback(error, "changed")) from error


def recheck_link(root, client, *, source_mode, docker_settings, reviewed):
    from .lu_docker_link import DockerReview
    # Never accept arbitrary setup settings in place of a reviewed selection.
    if source_mode != "existing" or docker_settings is not None:
        refuse_setup()
    if isinstance(reviewed, DockerReview):
        reviewed.recheck(root, client)
        return
    if not reviewed or reviewed != link_stamp(root, client):
        raise ValueError(LinkLine("changed"))


from pathlib import Path
import hashlib
import json
import os

def _unique_pairs(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError(LinkLine("stale"))
    return result


def _registry_payload(settings):
    from .installation_profiles import WORLD_FIELDS
    fields = (*WORLD_FIELDS, "active_installation_profile", "installation_profiles", "startup_installation_profile")
    return json.dumps({k: settings.get(k) for k in fields}, sort_keys=True, allow_nan=False)


def registry_review(visible):
    from src import config
    from .installation_profiles import WORLD_FIELDS, ensure_profiles, fresh_launch_settings
    from .lu_installation import _check_plain
    try:
        if visible.get("installation_profile_error") or "lu_recovery_return" in visible:
            raise ValueError()
        path = config.CONFIG_FILE
        _check_plain(config.CONFIG_DIR)
        _check_plain(path)
        if os.path.lexists(path):
            stat = entry_info(path)
            if stat.st_nlink != 1 or not stat.st_ino or not path.is_file():
                raise ValueError()
            with path.open("rb") as f:
                raw = f.read(16 * 1024 * 1024 + 1)
            if len(raw) > 16 * 1024 * 1024:
                raise ValueError()
            identity = (stat.st_dev, stat.st_ino, stat.st_mtime_ns, hashlib.sha256(raw).digest())
            saved = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_pairs)
            if type(saved) is not dict or "lu_recovery_return" in saved or saved.get("installation_profile_error"):
                raise ValueError()
            current = ensure_profiles({**config._default_config(), **config._migrate(saved)})
            config._normalize_settings(current)
            for original, normalized in zip(saved.get("installation_profiles", ()), current["installation_profiles"]):
                # Permitted old records may omit fields. Never discard unknown or
                # malformed per-world state on behalf of the link dialog.
                for k, v in original["settings"].items():
                    if k not in WORLD_FIELDS or v != normalized["settings"][k] or type(v) is not type(normalized["settings"][k]):
                        raise ValueError()
            if "installation_profiles" in saved and any(
                k in saved and (type(saved[k]) is not type(current[k]) or saved[k] != current[k]) for k in WORLD_FIELDS
            ):
                raise ValueError()
        else:
            identity = None
            current = ensure_profiles({**config._default_config(), **fresh_launch_settings()})
        signature = _registry_payload(current)
        if signature != _registry_payload(visible):
            raise ValueError()
        return (identity, signature), current
    except (OSError, KeyError, TypeError, RecursionError, ValueError) as error:
        raise ValueError(LinkLine("stale")) from error


def link_available(visible, expected, root, *, docker=False):
    from .lu_installation import same_directory
    current, settings = registry_review(visible)
    if current != expected:
        raise ValueError(LinkLine("stale"))
    folder = Path(root)
    if not folder.is_absolute() or ".." in folder.parts:
        raise ValueError(LinkLine("absolute"))
    canonical = folder.resolve(strict=False)
    for entry in settings["installation_profiles"]:
        values = entry["settings"]
        recorded = values["evejs_root"]
        if not recorded:
            continue
        other = Path(recorded)
        if other.resolve(strict=False) != canonical and not (other.exists() and folder.exists() and same_directory(folder, other)):
            continue
        name = entry["name"]
        if docker:
            raise ValueError(LinkLine("dockerConflict"))
        if values["installation_kind"] == "living_universe" and values["runtime_backend"] == "native":
            raise ValueError(LinkLine("duplicate", name=name))
        kind = "Living Universe" if values["installation_kind"] == "living_universe" else "EveJS"
        backend = "Docker" if values["runtime_backend"] == "docker_compose" else "Native"
        raise ValueError(LinkLine("conflict", name=name, kind=kind, backend=backend))
    from .lu_docker import COMPOSE_NAME
    if not docker and os.path.lexists(folder / COMPOSE_NAME):
        raise ValueError(LinkLine("compose"))
    return settings


def platform_binding(root, client):
    from .host import IS_LINUX
    if not IS_LINUX:
        return ()
    from .linux_installation import imported_settings
    actual = imported_settings(root)
    if (actual["runtime_backend"] != "native" or Path(actual["evejs_root"]) != Path(root)
            or Path(actual["client_path"]) != Path(client)):
        raise ValueError(LinkLine("linuxClient"))
    path = Path(root) / ".evejs-linux.conf"
    with path.open("rb") as f:
        content = f.read(65537)
    if len(content)>65536:
        raise ValueError(LinkLine("linuxCheck"))
    return tuple(sorted(actual.items())), hashlib.sha256(content).digest()
