"""Installation selection and Docker verification shell phrases."""
LANGUAGE_CODES=("zh_CN","ja","ko","fr","de","nl","ru")
_PHRASES={
    'The Game database log exceeds the 2 GiB check limit. Keep the database and its log together. Contact support before restarting.': ('游戏数据库日志超过 2 GiB 检查上限。请将数据库和日志保存在一起。重启前请联系支持团队。', 'ゲームデータベースのログが検証上限の 2 GiB を超えています。データベースとログは一緒に保管し、再起動前にサポートへご連絡ください。', '게임 데이터베이스 로그가 검사 한도인 2 GiB를 초과했습니다. 데이터베이스와 로그를 함께 보관하고 재시작 전에 지원팀에 문의하세요.', 'Le journal de la base du jeu dépasse la limite de vérification de 2 Gio. Conservez la base et son journal ensemble. Contactez le support avant tout redémarrage.', 'Das Protokoll der Spieldatenbank überschreitet die Prüfgrenze von 2 GiB. Lass Datenbank und Protokoll zusammen. Wende dich vor dem Neustart an den Support.', 'Het logbestand van de speldatabase overschrijdt de controlelimiet van 2 GiB. Bewaar de database en het logbestand bij elkaar. Neem vóór een herstart contact op met de ondersteuning.', 'Журнал игровой базы превышает лимит проверки в 2 ГиБ. Храните базу и журнал вместе. Перед перезапуском обратитесь в службу поддержки.'),
    'Checking the Game database took too long. Keep both services stopped and retry when the system is less busy.': ('检查游戏数据库耗时过长。请保持两个服务处于停止状态，待系统空闲后重试。', 'ゲームデータベースの確認に時間がかかりすぎました。両方のサービスを停止したまま、システムの負荷が下がってから再試行してください。', '게임 데이터베이스 확인 시간이 초과되었습니다. 두 서비스를 모두 중지한 상태로 시스템 부하가 줄어들면 다시 시도하세요.', 'La vérification de la base de données du jeu a pris trop de temps. Laissez les deux services à l’arrêt et réessayez quand le système sera moins sollicité.', 'Die Überprüfung der Spieldatenbank hat zu lange gedauert. Lass beide Dienste gestoppt und versuche es bei geringerer Systemlast erneut.', 'De controle van de speldatabase duurde te lang. Laat beide diensten gestopt en probeer het opnieuw als het systeem minder belast is.', 'Проверка базы данных игры заняла слишком много времени. Оставьте обе службы остановленными и повторите попытку, когда нагрузка на систему снизится.'),
    'NPC Market Buyers is only available in EveJS Classic. Living Universe manages its own market.': ('NPC Market Buyers 仅适用于 EveJS Classic。Living Universe 自行管理市场。', 'NPC Market Buyers は EveJS Classic でのみ利用できます。Living Universe では独自にマーケットを管理しています。', 'NPC Market Buyers는 EveJS Classic에서만 사용할 수 있습니다. Living Universe에서는 자체적으로 시장을 관리합니다.', 'NPC Market Buyers est disponible uniquement dans EveJS Classic. Living Universe gère son propre marché.', 'NPC Market Buyers ist nur in EveJS Classic verfügbar. Living Universe verwaltet seinen eigenen Markt.', 'NPC Market Buyers is alleen beschikbaar in EveJS Classic. Living Universe beheert zijn eigen markt.', 'NPC Market Buyers доступен только в EveJS Classic. Living Universe управляет собственным рынком.'),
    'The selected installation is missing, incomplete or changed before startup. Check the selected folder and its edition, then retry.': ('所选安装目录不存在、内容不完整，或在启动前发生了变化。请检查所选文件夹和游戏版本，然后重试。', '選択したインストール先が見つからないか、不完全な状態か、起動前に変更されました。選択したフォルダーとエディションを確認してから、もう一度お試しください。', '선택한 설치 폴더가 없거나 설치가 불완전하거나 시작 전에 변경되었습니다. 선택한 폴더와 에디션을 확인한 후 다시 시도하세요.', 'L’installation sélectionnée est introuvable, incomplète ou a changé avant le démarrage. Vérifiez le dossier et l’édition choisis, puis réessayez.', 'Die gewählte Installation fehlt, ist unvollständig oder wurde vor dem Start geändert. Prüfe den gewählten Ordner und die Edition und versuche es erneut.', 'De gekozen installatie ontbreekt, is onvolledig of is vóór het starten gewijzigd. Controleer de gekozen map en editie en probeer het opnieuw.', 'Выбранная установка отсутствует, неполна или изменилась перед запуском. Проверьте выбранную папку и редакцию игры, затем повторите попытку.'),
    'The service startup worker could not be started.': ('无法启动服务启动工作线程。', 'サービス起動ワーカーを開始できませんでした。', '서비스 시작 작업자를 시작하지 못했습니다.', 'Le processus de démarrage des services n’a pas pu être lancé.', 'Der Dienststartprozess konnte nicht gestartet werden.', 'Het dienststartproces kon niet worden gestart.', 'Не удалось запустить процесс запуска служб.'),
    'EveJS Classic and Living Universe use different save formats in 261130.2. A fresh market won’t make these saves compatible.':('在 261130.2 中，EveJS Classic 和 Living Universe 使用不同的存档格式。重建市场也无法让存档兼容。', '261130.2 では EveJS Classic と Living Universe のセーブ形式が異なります。マーケットを新しくしても互換性はありません。', '261130.2에서는 EveJS Classic과 Living Universe의 저장 형식이 다릅니다. 새 시장을 사용해도 호환되지 않습니다.', 'Dans la version 261130.2, EveJS Classic et Living Universe utilisent des formats de sauvegarde différents. Un nouveau marché ne les rendra pas compatibles.', 'EveJS Classic und Living Universe nutzen in 261130.2 unterschiedliche Speicherformate. Auch ein neuer Markt macht die Spielstände nicht kompatibel.', 'EveJS Classic en Living Universe slaan in 261130.2 spelgegevens anders op. Ook met een nieuwe markt zijn de saves niet compatibel.', 'В версии 261130.2 форматы сохранений EveJS Classic и Living Universe различаются. Новый рынок не решит проблему совместимости.'),
    'Copy and Move are unavailable between Living Universe worlds on 261130.2. For update backups and rollback options, open the world and check Living Universe → Update or roll back world…':('261130.2 不支持在 Living Universe 世界之间复制或移动存档。要查看更新备份和回滚选项，请打开该世界并前往 Living Universe → 更新或回滚世界…', '261130.2 では Living Universe のワールド間でセーブをコピーまたは移動できません。更新時のバックアップと復元の設定は、対象のワールドを開き、Living Universe → ワールドを更新または元に戻す… で確認してください。', '261130.2에서는 Living Universe 월드 간에 저장 데이터를 복사하거나 이동할 수 없습니다. 업데이트 백업 및 롤백 옵션은 해당 월드를 열고 Living Universe → 월드 업데이트 또는 롤백…에서 확인하세요.', 'La copie et le déplacement entre mondes Living Universe sont indisponibles en 261130.2. Pour les sauvegardes de mise à jour et la restauration, ouvrez le monde et consultez Living Universe → Mettre à jour ou restaurer le monde…', 'In 261130.2 sind Kopieren und Verschieben zwischen Living Universe-Welten nicht verfügbar. Öffne die Welt und prüfe die Optionen für Update-Sicherungen und Wiederherstellung unter Living Universe → Welt aktualisieren oder zurücksetzen…', 'In 261130.2 kun je geen saves tussen Living Universe-werelden kopiëren of verplaatsen. Open de wereld en kijk voor updateback-ups en herstelopties bij Living Universe → Wereld bijwerken of terugzetten…', 'В версии 261130.2 нельзя копировать или перемещать сохранения между мирами Living Universe. Чтобы проверить параметры резервного копирования при обновлении и отката, откройте мир и выберите Living Universe → Обновить или откатить мир…'),
    'I already have a separate EVE copy for LU. This box won’t copy any files.':('我已为 LU 准备好单独的 EVE 副本。勾选此框不会复制文件。', 'LU 専用の EVE コピーを用意しました。チェックしてもファイルはコピーされません。', 'LU 전용 EVE 복사본이 이미 있습니다. 체크해도 파일은 복사되지 않습니다.', 'J’ai déjà une copie d’EVE pour LU. Cocher cette case ne copie aucun fichier.', 'Ich habe eine eigene EVE-Kopie für LU. Dieses Häkchen kopiert keine Dateien.', 'Ik heb al een aparte EVE-kopie voor LU. Dit vinkje kopieert geen bestanden.', 'У меня есть отдельная копия EVE для LU. Галочка не копирует файлы.'),
    'I’ll read the setup console prompts before approving changes.':('我会先阅读安装控制台中的提示，再批准更改。', '変更を承認する前にセットアップ用コンソールの確認事項を読みます。', '변경을 승인하기 전에 설치 콘솔의 안내를 읽겠습니다.', 'Je lirai les demandes de la console d’installation avant de valider les changements.', 'Ich lese die Rückfragen in der Setup-Konsole, bevor ich Änderungen bestätige.', 'Ik lees de vragen in het installatievenster voordat ik wijzigingen goedkeur.', 'Я прочту запросы в консоли установки, прежде чем одобрить изменения.'),
    'Copy the dedicated client’s local CA certificate and private key into this new LU world.':('将专用客户端的本地 CA 证书和私钥复制到这个新的 LU 世界。', '専用クライアントのローカル CA 証明書と秘密鍵を新しい LU ワールドにコピーします。', '전용 클라이언트의 로컬 CA 인증서와 개인 키를 새 LU 월드에 복사합니다.', 'Copier le certificat CA local et la clé privée du client dédié dans ce nouveau monde LU.', 'Lokales CA-Zertifikat und privaten Schlüssel des separaten Clients in die neue LU-Welt kopieren.', 'Kopieer het lokale CA-certificaat en de privésleutel van de aparte client naar deze nieuwe LU-wereld.', 'Скопировать локальный сертификат ЦС и закрытый ключ отдельного клиента в новый мир LU.'),
    "This tool manages your local EveJS services and EVE clients.\n\nChoose a prepared Linux installation or an existing Docker Compose project. Linux Setup can prepare a new installation from the next page.":("此工具用于管理本地 EveJS 服务和 EVE 客户端。\n\n请选择已准备好的 Linux 安装或现有的 Docker Compose 项目。你可以在下一页打开 Linux Setup 来准备新安装。","このツールはローカルの EveJS サービスと EVE クライアントを管理します。\n\n準備済みの Linux 環境または既存の Docker Compose プロジェクトを選択してください。次のページから Linux Setup を開いて新規環境を準備できます。","이 도구는 로컬 EveJS 서비스와 EVE 클라이언트를 관리합니다.\n\n준비된 Linux 설치나 기존 Docker Compose 프로젝트를 선택하세요. 다음 페이지의 Linux Setup에서 새 설치를 준비할 수 있습니다.","Cet outil gère vos services EveJS locaux et vos clients EVE.\n\nChoisissez une installation Linux déjà préparée ou un projet Docker Compose existant. Depuis la page suivante, Linux Setup peut préparer une nouvelle installation.","Dieses Werkzeug verwaltet deine lokalen EveJS-Dienste und EVE-Clients.\n\nWähle eine vorbereitete Linux-Installation oder ein bestehendes Docker-Compose-Projekt. Auf der nächsten Seite kannst du mit Linux Setup eine neue Installation vorbereiten.","Deze tool beheert je lokale EveJS-services en EVE-clients.\n\nKies een voorbereide Linux-installatie of een bestaand Docker Compose-project. Op de volgende pagina kun je met Linux Setup een nieuwe installatie voorbereiden.","Этот инструмент управляет локальными службами EveJS и клиентами EVE.\n\nВыберите подготовленную установку Linux или существующий проект Docker Compose. На следующей странице можно подготовить новую установку через Linux Setup."),
    "Runtime: Native — directly on Linux\nEveJS Root: {evejs_root}\nCLIENT Path: {client_path}\n\nClick Next to save these settings.":("运行环境：原生 — 直接在 Linux 上运行\nEveJS 根目录：{evejs_root}\nEVE 客户端路径：{client_path}\n\n单击“下一步”保存这些设置。","ランタイム：ネイティブ — Linux 上で直接実行\nEveJS ルート：{evejs_root}\nEVE クライアントのパス：{client_path}\n\n「次へ」をクリックして設定を保存してください。","실행 환경: 네이티브 — Linux에서 직접 실행\nEveJS 루트: {evejs_root}\nEVE 클라이언트 경로: {client_path}\n\n이 설정을 저장하려면 다음을 클릭하세요.","Environnement : natif — directement sous Linux\nRacine EveJS : {evejs_root}\nChemin du client : {client_path}\n\nCliquez sur Suivant pour enregistrer ces paramètres.","Laufzeitumgebung: Native — direkt unter Linux\nEveJS-Stammordner: {evejs_root}\nClient-Pfad: {client_path}\n\nKlicken Sie auf Weiter, um diese Einstellungen zu speichern.","Uitvoeromgeving: Native — rechtstreeks op Linux\nEveJS-hoofdmap: {evejs_root}\nClientpad: {client_path}\n\nKlik op Volgende om deze instellingen op te slaan.","Среда выполнения: нативная — напрямую в Linux\nКорневая папка EveJS: {evejs_root}\nПуть к клиенту: {client_path}\n\nНажмите «Далее», чтобы сохранить эти настройки."),
    "Back up and update Living Universe":("备份并更新 Living Universe","Living Universe をバックアップして更新","Living Universe 백업 후 업데이트","Sauvegarder et mettre à jour Living Universe","Living Universe sichern und aktualisieren","Back-up maken en Living Universe bijwerken","Создать резервную копию и обновить Living Universe"),
    "Roll back Living Universe":("回滚 Living Universe","Living Universe をロールバック","Living Universe 롤백","Restaurer Living Universe","Living Universe zurücksetzen","Living Universe terugzetten","Откатить Living Universe"),
    "Update {current} to {candidate}?":("将 {current} 更新到 {candidate}？","{current} を {candidate} に更新しますか？","{current}에서 {candidate}(으)로 업데이트할까요?","Mettre à jour {current} vers {candidate} ?","{current} auf {candidate} aktualisieren?","{current} bijwerken naar {candidate}?","Обновить {current} до {candidate}?"),
    "The LU tool backs up this world and its market before it changes any files.":("LU 工具会先备份此世界及其市场，再更改文件。","LU ツールはファイルを変更する前に、このワールドとマーケットをバックアップします。","LU 도구가 파일을 변경하기 전에 이 월드와 마켓을 백업합니다.","L’outil LU sauvegarde ce monde et son marché avant de modifier les fichiers.","Das LU-Tool sichert diese Welt und ihren Markt, bevor es Dateien ändert.","De LU-tool maakt een back-up van deze wereld en de markt voordat bestanden worden gewijzigd.","Перед изменением файлов инструмент LU сохранит резервную копию мира и рынка."),
    "The launcher keeps your current world and market for rollback and tests the update on a copy.":("启动器会保留当前世界和市场供回滚，并在副本上测试更新。","ランチャーは現在のワールドとマーケットをロールバック用に保持し、コピーで更新をテストします。","런처는 롤백을 위해 현재 월드와 마켓을 보관하고 복사본에서 업데이트를 테스트합니다.","Le lanceur conserve le monde actuel et son marché, puis teste la mise à jour sur une copie.","Der Launcher behält die aktuelle Welt und den Markt zum Zurücksetzen und prüft das Update an einer Kopie.","De launcher bewaart je huidige wereld en markt en test de update op een kopie.","Лаунчер сохранит текущий мир и рынок для отката и проверит обновление на копии."),
    "Return this world and market to the point before the last update? The LU tool backs up progress made since then before replacing it.":("将此世界和市场还原到上次更新之前？LU 工具会备份更新后的进度，再执行还原。","このワールドとマーケットを前回の更新前に戻しますか？LU ツールは置き換える前に、その後の進行状況をバックアップします。","이 월드와 마켓을 지난 업데이트 전으로 되돌릴까요? LU 도구가 교체 전에 이후 진행 상황을 백업합니다.","Restaurer ce monde et son marché à leur état d’avant la dernière mise à jour ? L’outil LU sauvegarde la progression récente avant le remplacement.","Diese Welt und ihren Markt auf den Stand vor dem letzten Update zurücksetzen? Das LU-Tool sichert den seitherigen Fortschritt vor dem Ersetzen.","Deze wereld en markt terugzetten naar vóór de laatste update? De LU-tool maakt eerst een back-up van de voortgang sindsdien.","Вернуть мир и рынок к состоянию до последнего обновления? Инструмент LU сохранит резервную копию нового прогресса перед заменой."),
    "Switch to the world and market saved before the update? Progress in the newer world is kept separately.":("切换到更新前保存的世界和市场？新世界的进度会单独保留。","更新前に保存したワールドとマーケットに切り替えますか？新しいワールドでの進行状況は別途保持されます。","업데이트 전에 저장한 월드와 마켓으로 전환할까요? 새 월드의 진행 상황은 별도로 보관됩니다.","Revenir au monde et au marché sauvegardés avant la mise à jour ? La progression dans le monde récent est conservée séparément.","Zur Welt und zum Markt vor dem Update wechseln? Der Fortschritt in der neueren Welt bleibt separat erhalten.","Overschakelen naar de wereld en markt van vóór de update? Voortgang in de nieuwere wereld blijft apart bewaard.","Переключиться на мир и рынок, сохранённые до обновления? Прогресс в новом мире сохранится отдельно."),
    "Mark the update as verified? The pre-update backup becomes eligible for normal backup cleanup.":("将此更新标记为已验证？更新前的备份随后可按常规备份清理规则移除。","更新を検証済みとして記録しますか？更新前のバックアップが通常の整理対象になります。","업데이트를 검증 완료로 표시할까요? 업데이트 전 백업은 일반 백업 정리 대상이 됩니다.","Marquer la mise à jour comme vérifiée ? La sauvegarde d’avant la mise à jour pourra être supprimée lors du nettoyage habituel.","Das Update als geprüft markieren? Die Sicherung vor dem Update kann dann bei der normalen Sicherungsbereinigung entfernt werden.","De update als gecontroleerd markeren? De back-up van vóór de update kan daarna bij de normale opschoning worden verwijderd.","Отметить обновление как проверенное? Резервную копию до обновления можно будет удалить при обычной очистке."),
    "Preparing the LU update archive…":("正在准备 LU 更新压缩包…","LU 更新アーカイブを準備中…","LU 업데이트 압축 파일 준비 중…","Préparation de l’archive de mise à jour LU…","LU-Update-Archiv wird vorbereitet…","LU-updatearchief voorbereiden…","Подготовка архива обновления LU…"),
    "Backing up and updating Living Universe…":("正在备份并更新 Living Universe…","Living Universe をバックアップして更新中…","Living Universe 백업 및 업데이트 중…","Sauvegarde et mise à jour de Living Universe…","Living Universe wird gesichert und aktualisiert…","Back-up maken en Living Universe bijwerken…","Резервное копирование и обновление Living Universe…"),
    "Backing up and rolling back…":("正在备份并回滚…","バックアップとロールバック中…","백업 및 롤백 중…","Sauvegarde et restauration…","Sicherung und Zurücksetzen laufen…","Back-up maken en terugzetten…","Резервное копирование и откат…"),
    "Confirming the updated world…":("正在确认更新后的世界…","更新したワールドを確認中…","업데이트된 월드 확인 중…","Confirmation du monde mis à jour…","Aktualisierte Welt wird bestätigt…","Bijgewerkte wereld bevestigen…","Подтверждение обновлённого мира…"),
    "Preparing the updated Docker world…":("正在准备更新后的 Docker 世界…","更新した Docker ワールドを準備中…","업데이트된 Docker 월드 준비 중…","Préparation du monde Docker mis à jour…","Aktualisierte Docker-Welt wird vorbereitet…","Bijgewerkte Docker-wereld voorbereiden…","Подготовка обновлённого мира Docker…"),
    "Verifying the previous Docker world…":("正在验证先前的 Docker 世界…","以前の Docker ワールドを検証中…","이전 Docker 월드 검증 중…","Vérification du monde Docker précédent…","Vorherige Docker-Welt wird geprüft…","Vorige Docker-wereld controleren…","Проверка предыдущего мира Docker…"),
    "Removing temporary update files…":("正在移除临时更新文件…","更新の一時ファイルを削除中…","임시 업데이트 파일 삭제 중…","Suppression des fichiers temporaires de mise à jour…","Temporäre Update-Dateien werden entfernt…","Tijdelijke updatebestanden verwijderen…","Удаление временных файлов обновления…"),
    "Temporary update files could not be cleaned up. Close to keep them for review.":("无法清理临时更新文件。关闭后保留文件以供检查。","更新の一時ファイルを削除できませんでした。閉じると確認用に保持されます。","임시 업데이트 파일을 정리하지 못했습니다. 닫으면 검토를 위해 보관됩니다.","Les fichiers temporaires de mise à jour n’ont pas pu être supprimés. Fermez cette fenêtre pour les conserver.","Temporäre Update-Dateien konnten nicht entfernt werden. Schließe das Fenster, um sie zur Prüfung zu behalten.","Tijdelijke updatebestanden konden niet worden opgeruimd. Sluit dit venster om ze te bewaren.","Временные файлы обновления не удалось удалить. Закройте окно, чтобы сохранить их для проверки."),
    "Game and Market will be backed up before the update. You can review the full plan below.":("更新前会备份游戏数据和市场。可在下方查看完整计划。","更新前にゲームデータとマーケットをバックアップします。以下で計画の詳細を確認できます。","업데이트 전에 게임과 마켓을 백업합니다. 아래에서 전체 계획을 검토할 수 있습니다.","Le jeu et le marché seront sauvegardés avant la mise à jour. Vous pouvez consulter le plan complet ci-dessous.","Spiel und Markt werden vor dem Update gesichert. Unten kannst du den vollständigen Plan prüfen.","Game en Markt worden vóór de update opgeslagen. Bekijk hieronder het hele plan.","Перед обновлением будут сохранены резервные копии игры и рынка. Полный план доступен ниже."),
    "Game and Market will be tested on a copy. Your current world and market stay available for rollback.":("将在副本上测试游戏服务和市场。当前世界和市场仍可用于回滚。","ゲームサーバーとマーケットはコピーでテストします。現在のワールドとマーケットはロールバック用に保持されます。","복사본에서 게임과 마켓을 테스트합니다. 현재 월드와 마켓은 롤백할 수 있도록 유지됩니다.","Le jeu et le marché seront testés sur une copie. Le monde actuel et son marché resteront disponibles pour une restauration.","Spielserver und Markt werden an einer Kopie getestet. Deine aktuelle Welt und ihr Markt bleiben zum Zurücksetzen verfügbar.","Game en Markt worden getest op een kopie. Je huidige wereld en markt blijven beschikbaar om terug te zetten.","Игра и рынок будут проверены на копии. Текущий мир и рынок останутся доступными для отката."),
    "Update complete. Start Game and Market from Home to verify the new version.":("更新完成。请从主页启动游戏服务和市场以验证新版本。","更新が完了しました。ホームからゲームサーバーとマーケットを起動して新しいバージョンを確認してください。","업데이트가 완료되었습니다. 홈에서 게임과 마켓을 시작해 새 버전을 확인하세요.","Mise à jour terminée. Démarrez le jeu et le marché depuis l’accueil pour vérifier la nouvelle version.","Update abgeschlossen. Starte Spielserver und Markt auf der Startseite, um die neue Version zu prüfen.","Update voltooid. Start Game en Markt vanuit Home om de nieuwe versie te controleren.","Обновление завершено. Запустите игру и рынок с главной страницы, чтобы проверить новую версию."),
    "Update complete. In Linux Setup, run Prepare/Verify Runtime Compatibility before starting Game and Market.":("更新完成。启动游戏服务和市场之前，请在 Linux Setup 中运行 Prepare/Verify Runtime Compatibility。","更新が完了しました。ゲームサーバーとマーケットを起動する前に、Linux Setup で Prepare/Verify Runtime Compatibility を実行してください。","업데이트가 완료되었습니다. 게임과 마켓을 시작하기 전에 Linux Setup에서 Prepare/Verify Runtime Compatibility를 실행하세요.","Mise à jour terminée. Dans Linux Setup, lancez Prepare/Verify Runtime Compatibility avant de démarrer le jeu et le marché.","Update abgeschlossen. Führe in Linux Setup Prepare/Verify Runtime Compatibility aus, bevor du Spielserver und Markt startest.","Update voltooid. Voer in Linux Setup Prepare/Verify Runtime Compatibility uit voordat je Game en Markt start.","Обновление завершено. Перед запуском игры и рынка выполните Prepare/Verify Runtime Compatibility в Linux Setup."),
    "Rollback complete. Start Game and Market from Home to verify the restored world.":("回滚完成。请从主页启动游戏服务和市场以验证还原后的世界。","ロールバックが完了しました。ホームからゲームサーバーとマーケットを起動し、復元したワールドを確認してください。","롤백이 완료되었습니다. 홈에서 게임과 마켓을 시작해 복원된 월드를 확인하세요.","Restauration terminée. Démarrez le jeu et le marché depuis l’accueil pour vérifier le monde restauré.","Zurücksetzen abgeschlossen. Starte Spielserver und Markt auf der Startseite, um die wiederhergestellte Welt zu prüfen.","Terugzetten voltooid. Start Game en Markt vanuit Home om de teruggezette wereld te controleren.","Откат завершён. Запустите игру и рынок с главной страницы, чтобы проверить восстановленный мир."),
    "First start confirmed.":("已确认首次启动。","初回起動を確認しました。","첫 실행이 확인되었습니다.","Premier démarrage confirmé.","Erster Start bestätigt.","Eerste start bevestigd.","Первый запуск подтверждён."),
    "Choose a numbered LU update archive":("选择带版本号的 LU 更新压缩包","番号付き LU 更新アーカイブを選択","번호가 지정된 LU 업데이트 압축 파일 선택","Choisir une archive de mise à jour LU numérotée","Nummeriertes LU-Update-Archiv auswählen","Kies een genummerd LU-updatearchief","Выберите архив обновления LU с номером версии"),
    "Update Living Universe":("更新 Living Universe","Living Universe を更新","Living Universe 업데이트","Mettre à jour Living Universe","Living Universe aktualisieren","Living Universe bijwerken","Обновить Living Universe"),
    "Living Universe update":("Living Universe 更新","Living Universe の更新","Living Universe 업데이트","Mise à jour de Living Universe","Living-Universe-Update","Living Universe-update","Обновление Living Universe"),
    "NATIVE INSTALLATION":("原生安装","ネイティブ環境","네이티브 설치","INSTALLATION NATIVE","NATIVE INSTALLATION","NATIVE INSTALLATIE","НАТИВНАЯ УСТАНОВКА"),
    "DOCKER INSTALLATION":("Docker 安装","Docker 環境","Docker 설치","INSTALLATION DOCKER","DOCKER-INSTALLATION","DOCKER-INSTALLATIE","УСТАНОВКА DOCKER"),
    "INSTALLED":("已安装版本","インストール済み","설치된 버전","VERSION INSTALLÉE","INSTALLIERT","GEÏNSTALLEERD","УСТАНОВЛЕННАЯ ВЕРСИЯ"),
    "SELECTED UPDATE":("所选更新","選択した更新","선택한 업데이트","MISE À JOUR SÉLECTIONNÉE","GEWÄHLTES UPDATE","GEKOZEN UPDATE","ВЫБРАННОЕ ОБНОВЛЕНИЕ"),
    "Download the latest numbered LU archive or choose a local ZIP or TAR.GZ.":("下载最新的带版本号 LU 压缩包，或选择本地 ZIP 或 TAR.GZ。","番号付きの最新 LU アーカイブをダウンロードするか、ローカルの ZIP または TAR.GZ を選んでください。","최신 번호가 지정된 LU 압축 파일을 다운로드하거나 로컬 ZIP 또는 TAR.GZ를 선택하세요.","Téléchargez la dernière archive LU numérotée ou choisissez un fichier ZIP ou TAR.GZ local.","Lade das neueste nummerierte LU-Archiv herunter oder wähle eine lokale ZIP- oder TAR.GZ-Datei.","Download het nieuwste genummerde LU-archief of kies een lokaal ZIP- of TAR.GZ-bestand.","Загрузите последний архив LU с номером версии или выберите локальный файл ZIP или TAR.GZ."),
    "Browse local archives…":("浏览本地压缩包…","ローカルアーカイブを参照…","로컬 압축 파일 찾아보기…","Parcourir les archives locales…","Lokale Archive durchsuchen…","Door lokale archieven bladeren…","Выбрать локальный архив…"),
    "Show details":("显示详情","詳細を表示","자세히 표시","Afficher les détails","Details anzeigen","Details tonen","Показать подробности"),
    "Hide details":("隐藏详情","詳細を隠す","자세히 숨기기","Masquer les détails","Details ausblenden","Details verbergen","Скрыть подробности"),
    "Roll back…":("回滚…","ロールバック…","롤백…","Restaurer…","Zurücksetzen…","Terugzetten…","Откатить…"),
    "Recover interrupted update…":("恢复中断的更新…","中断された更新を復旧…","중단된 업데이트 복구…","Récupérer la mise à jour interrompue…","Unterbrochenes Update wiederherstellen…","Onderbroken update herstellen…","Восстановить прерванное обновление…"),
    "Confirm first start":("确认首次启动","初回起動を確認","첫 실행 확인","Confirmer le premier démarrage","Ersten Start bestätigen","Eerste start bevestigen","Подтвердить первый запуск"),
    "Back up and update":("备份并更新","バックアップして更新","백업 후 업데이트","Sauvegarder et mettre à jour","Sichern und aktualisieren","Back-up maken en bijwerken","Создать резервную копию и обновить"),
    "Activate verified update…":("启用已验证的更新…","検証済みの更新を有効にする…","검증된 업데이트 활성화…","Activer la mise à jour vérifiée…","Verifiziertes Update aktivieren…","Gecontroleerde update activeren…","Активировать проверенное обновление…"),
    "Local archive":("本地压缩包","ローカルアーカイブ","로컬 압축 파일","Archive locale","Lokales Archiv","Lokaal archief","Локальный архив"),
    "Checksum verified":("校验和已验证","チェックサム検証済み","체크섬 확인 완료","Somme de contrôle vérifiée","Prüfsumme verifiziert","Controlesom gecontroleerd","Контрольная сумма проверена"),
    "No checksum supplied":("未提供校验和","チェックサムの指定なし","체크섬이 제공되지 않음","Aucune somme de contrôle fournie","Keine Prüfsumme angegeben","Geen controlesom opgegeven","Контрольная сумма не указана"),
    "Choose a package to compare versions":("选择要比较版本的安装包","バージョンを比較するパッケージを選択","버전을 비교할 패키지를 선택하세요","Choisir un paquet pour comparer les versions","Paket zum Versionsvergleich wählen","Kies een pakket om versies te vergelijken","Выберите пакет для сравнения версий"),
    "Update applied":("更新已应用","更新を適用しました","업데이트 적용됨","Mise à jour appliquée","Update angewendet","Update toegepast","Обновление применено"),
    "Checking package":("正在检查安装包","パッケージを確認中","패키지 확인 중","Vérification du paquet","Paket wird geprüft","Pakket controleren","Проверка пакета"),
    "Updating world":("正在更新世界","ワールドを更新中","월드 업데이트 중","Mise à jour du monde","Welt wird aktualisiert","Wereld bijwerken","Обновление мира"),
    "Restoring previous world":("正在还原先前的世界","以前のワールドを復元中","이전 월드 복원 중","Restauration du monde précédent","Vorherige Welt wird wiederhergestellt","Vorige wereld terugzetten","Восстановление предыдущего мира"),
    "Recovering world":("正在恢复世界","ワールドを復旧中","월드 복구 중","Récupération du monde","Welt wird wiederhergestellt","Wereld herstellen","Восстановление мира"),
    "Activating verified world":("正在启用已验证的世界","検証済みのワールドを有効化中","검증된 월드 활성화 중","Activation du monde vérifié","Geprüfte Welt wird aktiviert","Gecontroleerde wereld activeren","Активация проверенного мира"),
    "Confirming first start":("正在确认首次启动","初回起動を確認中","첫 실행 확인 중","Confirmation du premier démarrage","Erster Start wird bestätigt","Eerste start bevestigen","Подтверждение первого запуска"),
    "Cleaning up":("正在清理","クリーンアップ中","정리 중","Nettoyage","Wird aufgeräumt","Opruimen","Очистка"),
    "Choose an update package":("选择更新包","更新パッケージを選択","업데이트 패키지 선택","Choisir un paquet de mise à jour","Update-Paket wählen","Kies een updatepakket","Выберите пакет обновления"),
    "Ready to update":("可以更新","更新の準備完了","업데이트 준비 완료","Prêt pour la mise à jour","Bereit zum Aktualisieren","Klaar om bij te werken","Готово к обновлению"),
    "Complete":("已完成","完了","완료","Terminé","Abgeschlossen","Voltooid","Завершено"),
    "Needs attention":("需要处理","確認が必要","확인 필요","Intervention requise","Handlung erforderlich","Aandacht nodig","Требуется внимание"),
    "Needs recovery":("需要恢复","復旧が必要","복구 필요","Récupération requise","Wiederherstellung erforderlich","Herstel nodig","Требуется восстановление"),
    "Activate the verified Docker copy or recover to keep the current world.":("启用已验证的 Docker 副本，或选择恢复以保留当前世界。","検証済みの Docker のコピーを有効にするか、「復旧」を選んで現在のワールドを保持してください。","검증된 Docker 복사본을 활성화하거나 복구를 선택해 현재 월드를 유지하세요.","Activez la copie Docker vérifiée ou lancez la récupération pour conserver le monde actuel.","Aktiviere die geprüfte Docker-Kopie oder stelle das Update wieder her, um die aktuelle Welt zu behalten.","Activeer de gecontroleerde Docker-kopie of kies herstellen om de huidige wereld te behouden.","Активируйте проверенную копию Docker или выберите восстановление, чтобы оставить текущий мир."),
    "The LU operation stopped. See the details below.":("LU 操作已停止。请查看下方详情。","LU の操作が停止しました。以下の詳細を確認してください。","LU 작업이 중단되었습니다. 아래 세부 정보를 확인하세요.","L’opération LU s’est arrêtée. Consultez les détails ci-dessous.","Der LU-Vorgang wurde gestoppt. Die Details stehen unten.","De LU-bewerking is gestopt. Bekijk de details hieronder.","Операция LU остановлена. Подробности указаны ниже."),
    "The verified Docker world is selected.":("已选择已验证的 Docker 世界。","検証済みの Docker ワールドを選択しました。","검증된 Docker 월드가 선택되었습니다.","Le monde Docker vérifié est sélectionné.","Die geprüfte Docker-Welt ist ausgewählt.","De gecontroleerde Docker-wereld is geselecteerd.","Выбран проверенный мир Docker."),
    "Recovery complete. Check the resulting version before starting Game and Market.":("恢复完成。请在启动游戏服务和市场之前检查版本。","復旧しました。ゲームサーバーとマーケットを起動する前にバージョンを確認してください。","복구가 완료되었습니다. 게임 서버와 마켓을 시작하기 전에 버전을 확인하세요.","Récupération terminée. Vérifiez la version obtenue avant de démarrer le jeu et le marché.","Wiederherstellung abgeschlossen. Prüfe die Version, bevor du Spielserver und Markt startest.","Herstel voltooid. Controleer de versie voordat je Game en Markt start.","Восстановление завершено. Проверьте версию перед запуском игры и рынка."),
    "Activate verified update":("启用已验证的更新","検証済みの更新を有効にする","검증된 업데이트 활성화","Activer la mise à jour vérifiée","Verifiziertes Update aktivieren","Gecontroleerde update activeren","Активировать проверенное обновление"),
    "Check the updated world again and select it? The current world stays available for rollback.":("再次检查并选择更新后的世界？当前世界仍可用于回滚。","更新済みのワールドを再確認して選択しますか？現在のワールドはロールバック用に保持されます。","업데이트된 월드를 다시 확인하고 선택할까요? 현재 월드는 롤백에 사용할 수 있도록 유지됩니다.","Vérifier à nouveau le monde mis à jour et le sélectionner ? Le monde actuel restera disponible pour un retour en arrière.","Die aktualisierte Welt erneut prüfen und auswählen? Die aktuelle Welt bleibt zum Zurücksetzen verfügbar.","De bijgewerkte wereld opnieuw controleren en selecteren? De huidige wereld blijft beschikbaar om terug te zetten.","Ещё раз проверить обновлённый мир и выбрать его? Текущий мир останется доступен для отката."),
    "Recover Living Universe":("恢复 Living Universe","Living Universe を復旧","Living Universe 복구","Récupérer Living Universe","Living Universe wiederherstellen","Living Universe herstellen","Восстановить Living Universe"),
    "Stop any services left by the interrupted update and keep the current installation selected?":("停止中断更新遗留的服务，并保持当前安装处于选中状态？","中断された更新で残ったサービスを停止し、現在のインストールを選択したままにしますか？","중단된 업데이트에서 남은 서비스를 중지하고 현재 설치 선택을 유지할까요?","Arrêter les services laissés par la mise à jour interrompue et conserver l’installation actuelle ?","Die durch das unterbrochene Update gestarteten Dienste stoppen und die aktuelle Installation ausgewählt lassen?","De services van de onderbroken update stoppen en de huidige installatie geselecteerd houden?","Остановить службы, оставшиеся после прерванного обновления, и сохранить выбор текущей установки?"),
    "Let the LU tool recover the interrupted operation using its backup?":("让 LU 工具使用其备份恢复中断的操作？","LU ツールのバックアップを使って中断された操作を復旧しますか？","LU 도구에서 백업을 사용해 중단된 작업을 복구할까요?","Laisser l’outil LU récupérer l’opération interrompue à l’aide de sa sauvegarde ?","Das LU-Tool den unterbrochenen Vorgang mit seiner Sicherung wiederherstellen lassen?","De LU-tool de onderbroken bewerking laten herstellen met de back-up?","Разрешить инструменту LU восстановить прерванную операцию из резервной копии?"),
    "Recovering the interrupted LU operation…":("正在恢复中断的 LU 操作…","中断された LU 操作を復旧中…","중단된 LU 작업 복구 중…","Récupération de l’opération LU interrompue…","Unterbrochener LU-Vorgang wird wiederhergestellt…","Onderbroken LU-bewerking herstellen…","Восстановление прерванной операции LU…"),
    "Recovering the Docker world…":("正在恢复 Docker 世界…","Docker ワールドを復旧中…","Docker 월드 복구 중…","Récupération du monde Docker…","Docker-Welt wird wiederhergestellt…","Docker-wereld herstellen…","Восстановление мира Docker…"),
    "Checking the verified Docker copy…":("正在检查已验证的 Docker 副本…","検証済みの Docker のコピーを確認中…","검증된 Docker 복사본 확인 중…","Vérification de la copie Docker…","Geprüfte Docker-Kopie wird kontrolliert…","Gecontroleerde Docker-kopie nakijken…","Проверка подтверждённой копии Docker…"),
    "1. Choose your setup":("1. 选择安装方式","1. セットアップを選択","1. 설치 방식 선택","1. Choisir le mode d’installation","1. Einrichtung wählen","1. Kies je installatie","1. Выберите способ установки"),
    "2. Download Living Universe":("2. 下载 Living Universe","2. Living Universe をダウンロード","2. Living Universe 다운로드","2. Télécharger Living Universe","2. Living Universe herunterladen","2. Download Living Universe","2. Загрузите Living Universe"),
    "2. Prepare the local archive":("2. 准备本地压缩包","2. ローカルアーカイブを準備","2. 로컬 압축 파일 준비","2. Préparer l’archive locale","2. Lokales Archiv vorbereiten","2. Bereid het lokale archief voor","2. Подготовьте локальный архив"),
    "3. Set up server, market and copied client":("3. 设置服务器、市场和客户端副本","3. サーバー、マーケット、クライアントのコピーを設定","3. 서버, 마켓 및 복사한 클라이언트 설정","3. Configurer le serveur, le marché et la copie du client","3. Server, Markt und Client-Kopie einrichten","3. Stel server, markt en clientkopie in","3. Настройте сервер, рынок и копию клиента"),
    "Living Universe includes the EveJS server and market.":("Living Universe 包含 EveJS 服务器和市场。","Living Universe には EveJS サーバーとマーケットが含まれます。","Living Universe에는 EveJS 서버와 마켓이 포함됩니다.","Living Universe inclut le serveur et le marché EveJS.","Living Universe enthält den EveJS-Server und den Markt.","Living Universe bevat de EveJS-server en -markt.","Living Universe включает сервер и рынок EveJS."),
    "How should the server run?":("如何运行服务器？","サーバーをどのように実行しますか？","서버를 어떻게 실행할까요?","Comment exécuter le serveur ?","Wie soll der Server ausgeführt werden?","Hoe moet de server draaien?","Как запустить сервер?"),
    "Directly on Windows (Native)":("直接在 Windows 上运行（原生）","Windows 上で直接実行（ネイティブ）","Windows에서 직접 실행(네이티브)","Directement sous Windows (natif)","Direkt unter Windows (nativ)","Rechtstreeks op Windows (Native)","Напрямую в Windows (нативно)"),
    "Living Universe folder":("Living Universe 文件夹","Living Universe のフォルダー","Living Universe 폴더","Dossier Living Universe","Living-Universe-Ordner","Map voor Living Universe","Папка Living Universe"),
    "Folder used by Linux Setup":("Linux Setup 使用的文件夹","Linux Setup で使ったフォルダー","Linux Setup에서 사용한 폴더","Dossier utilisé par Linux Setup","Von Linux Setup verwendeter Ordner","Map gebruikt door Linux Setup","Папка, указанная в Linux Setup"),
    "Your separate copy of the EVE game":("单独的 EVE 游戏副本","別途用意した EVE のコピー","별도의 EVE 게임 복사본","Votre copie distincte du jeu EVE","Separate Kopie des EVE-Spiels","Je aparte kopie van EVE","Отдельная копия игры EVE"),
    "Click Check files, then tick both boxes to continue.":("点击“检查文件”，然后勾选两个复选框继续。","「ファイルを確認」を押し、両方のチェックボックスを選択して続行してください。","‘파일 확인’을 클릭한 뒤 두 확인란을 모두 선택하세요.","Cliquez sur Vérifier les fichiers, puis cochez les deux cases.","Klicke auf Dateien prüfen und aktiviere beide Kontrollkästchen.","Klik op Bestanden controleren en vink beide vakjes aan.","Нажмите «Проверить файлы» и отметьте оба пункта."),
    "Set up LU Docker":("设置 LU Docker","LU Docker を設定","LU Docker 설정","Configurer LU avec Docker","LU mit Docker einrichten","LU Docker instellen","Настроить LU в Docker"),
    "Run LU Native setup":("运行 LU 原生安装","LU のネイティブセットアップを実行","LU 네이티브 설정 실행","Lancer l’installation native de LU","Native LU-Einrichtung starten","Native LU-installatie starten","Запустить нативную установку LU"),
    "Build and start the isolated Docker world.":("构建并启动独立的 Docker 世界。","分離された Docker ワールドをビルドし、起動します。","격리된 Docker 월드를 빌드해 시작합니다.","Construire et démarrer le monde Docker isolé.","Die separate Docker-Welt erstellen und starten.","Bouw en start de aparte Docker-wereld.","Соберите и запустите изолированный мир Docker."),
    "Follow the prompts in the setup console.":("请按照安装控制台中的提示操作。","セットアップコンソールの案内に従ってください。","설정 콘솔의 안내를 따르세요.","Suivez les instructions dans la console d’installation.","Folge den Anweisungen in der Einrichtungskonsole.","Volg de aanwijzingen in het installatievenster.","Следуйте подсказкам в консоли установки."),
    "Toggle Game console":("切换游戏服务控制台","ゲームサーバーのコンソールを切り替え","게임 서버 콘솔 열기 또는 닫기","Afficher ou masquer la console du jeu","Spielserver-Konsole ein- oder ausblenden","Gameconsole openen of sluiten","Открыть или закрыть консоль игры"),
    "Toggle Market console":("切换市场控制台","マーケットのコンソールを切り替え","마켓 콘솔 열기 또는 닫기","Afficher ou masquer la console du marché","Markt-Konsole ein- oder ausblenden","Marktconsole openen of sluiten","Открыть или закрыть консоль рынка"),
    "Launcher version":("启动器版本","ランチャーのバージョン","런처 버전","Version du lanceur","Launcher-Version","Launcherversie","Версия лаунчера"),
    "Bundled EveJS":("随附的 EveJS","同梱の EveJS","번들 EveJS","EveJS inclus","Enthaltenes EveJS","Meegeleverde EveJS","Версия EveJS в комплекте"),
    "World version":("世界版本","ワールドのバージョン","월드 버전","Version du monde","Weltversion","Wereldversie","Версия мира"),
    "Update or roll back world…":("更新或回滚世界…","ワールドを更新または元に戻す…","월드 업데이트 또는 롤백…","Mettre à jour ou restaurer le monde…","Welt aktualisieren oder zurücksetzen…","Wereld bijwerken of terugzetten…","Обновить или откатить мир…"),
    "Recover world update…":("恢复世界更新…","ワールドの更新を復旧…","월드 업데이트 복구…","Récupérer la mise à jour du monde…","Weltupdate wiederherstellen…","Wereldupdate herstellen…","Восстановить обновление мира…"),
    "Select an LU installation to review a world update.":("请选择一个 LU 安装以查看世界更新。","ワールドの更新を確認するには LU のインストールを選択してください。","월드 업데이트를 검토하려면 LU 설치를 선택하세요.","Sélectionnez une installation LU pour examiner une mise à jour du monde.","Wähle eine LU-Installation aus, um ein Weltupdate zu prüfen.","Selecteer een LU-installatie om een wereldupdate te bekijken.","Выберите установку LU, чтобы просмотреть обновление мира."),
    "Recover the interrupted update before starting Game and Market.":("启动游戏服务和市场前，请先恢复中断的更新。","ゲームサーバーとマーケットを起動する前に、中断された更新を復旧してください。","게임 서버와 마켓을 시작하기 전에 중단된 업데이트를 복구하세요.","Récupérez la mise à jour interrompue avant de démarrer le jeu et le marché.","Stelle das unterbrochene Update wieder her, bevor du Spielserver und Markt startest.","Herstel de onderbroken update voordat je Game en Markt start.","Восстановите прерванное обновление перед запуском игры и рынка."),
    "Docker updates require an installation created by this launcher.":("Docker 更新需要由此启动器创建的安装。","Docker の更新には、このランチャーで作成したインストールが必要です。","Docker 업데이트에는 이 런처에서 만든 설치가 필요합니다.","Les mises à jour Docker nécessitent une installation créée par ce lanceur.","Für Docker-Updates muss die Installation mit diesem Launcher erstellt worden sein.","Docker-updates vereisen een installatie die met deze launcher is gemaakt.","Для обновлений Docker нужна установка, созданная этим лаунчером."),
    "Create a new Docker world here. For a prepared Native world, choose Use existing LU setup on Home.":("在这里创建新的 Docker 世界。如已准备好原生世界，请在主页选择“使用现有 LU 安装”。","ここで新しい Docker ワールドを作成します。準備済みのネイティブ環境には、ホームの「既存の LU 環境を使う」を選んでください。","여기에서 새 Docker 월드를 만듭니다. 준비된 네이티브 월드는 홈에서 ‘기존 LU 설정 사용’을 선택하세요.","Créez un nouveau monde Docker ici. Pour un monde natif déjà préparé, choisissez Utiliser une installation LU existante dans l’accueil.","Erstelle hier eine neue Docker-Welt. Für eine vorbereitete native Welt wähle auf der Startseite Vorhandene LU-Installation verwenden.","Maak hier een nieuwe Docker-wereld. Kies voor een voorbereide Native-wereld op Home Bestaande LU-installatie gebruiken.","Создайте здесь новый мир Docker. Для подготовленного нативного мира выберите «Использовать существующую установку LU» на главной странице."),
    "Where should Living Universe come from?":("从哪里获取 Living Universe？","Living Universe をどこから入手しますか？","어디에서 Living Universe를 가져올까요?","D’où souhaitez-vous installer Living Universe ?","Woher soll Living Universe bezogen werden?","Waar wil je Living Universe vandaan halen?","Откуда установить Living Universe?"),
    "Download from GitHub":("从 GitHub 下载","GitHub からダウンロード","GitHub에서 다운로드","Télécharger depuis GitHub","Von GitHub herunterladen","Downloaden van GitHub","Скачать с GitHub"),
    "Use a local archive":("使用本地压缩包","ローカルアーカイブを使う","로컬 압축 파일 사용","Utiliser une archive locale","Lokales Archiv verwenden","Lokaal archief gebruiken","Использовать локальный архив"),
    "Use existing LU setup":("使用现有 LU 安装","既存の LU 環境を使う","기존 LU 설정 사용","Utiliser une installation LU existante","Vorhandene LU-Installation verwenden","Bestaande LU-installatie gebruiken","Использовать существующую установку LU"),
    "Choose the .zip or .tar.gz from the LU team. You can open it without a GitHub sign-in.":("请选择 LU 团队提供的 .zip 或 .tar.gz。打开文件无需登录 GitHub。","LU チームから受け取った .zip または .tar.gz を選択してください。GitHub へのサインインは不要です。","LU 팀에서 받은 .zip 또는 .tar.gz를 선택하세요. GitHub 로그인 없이 열 수 있습니다.","Choisissez le fichier .zip ou .tar.gz fourni par l’équipe LU. La connexion à GitHub est facultative.","Wähle die .zip- oder .tar.gz-Datei des LU-Teams aus. Zum Öffnen ist keine GitHub-Anmeldung erforderlich.","Kies het .zip- of .tar.gz-bestand van het LU-team. Je kunt het openen zonder GitHub-aanmelding.","Выберите .zip или .tar.gz от команды LU. Вход в GitHub для открытия архива не требуется."),
    "Start Docker with Compose. Select the Linux Setup folder for your prepared Proton client.":("请启动 Docker 和 Compose，并选择已准备的 Proton 客户端的 Linux Setup 文件夹。","Docker と Compose を起動し、準備済みの Proton クライアントの Linux Setup フォルダーを選択してください。","Compose를 사용할 수 있는 Docker를 시작하세요. 준비된 Proton 클라이언트의 Linux Setup 폴더를 선택하세요.","Démarrez Docker avec Compose. Sélectionnez le dossier Linux Setup de votre client Proton déjà préparé.","Starte Docker mit Compose. Wähle den Linux-Setup-Ordner deines vorbereiteten Proton-Clients aus.","Start Docker met Compose. Kies de Linux Setup-map van je voorbereide Proton-client.","Запустите Docker с Compose. Выберите папку Linux Setup подготовленного клиента Proton."),
    "Start Docker in Linux container mode with Compose. Choose a separate EVE copy prepared for local play.":("请以 Linux 容器模式启动 Docker 和 Compose，然后选择已为本地游戏准备的独立 EVE 副本。","Docker を Linux コンテナーモードで起動し、Compose を使えるようにしてください。ローカルプレイ用に準備した EVE のコピーを選択してください。","Docker를 Linux 컨테이너 모드에서 Compose와 함께 시작하세요. 로컬 플레이용으로 준비된 별도의 EVE 복사본을 선택하세요.","Démarrez Docker en mode conteneurs Linux avec Compose. Choisissez une copie d’EVE préparée séparément pour le jeu local.","Starte Docker im Linux-Container-Modus mit Compose. Wähle eine separate EVE-Kopie, die für lokales Spielen vorbereitet ist.","Start Docker in de Linux-containermodus met Compose. Kies een aparte EVE-kopie die voor lokaal spelen is voorbereid.","Запустите Docker в режиме контейнеров Linux с Compose. Выберите отдельную копию EVE, подготовленную для локальной игры."),
    "Native setup requires Node.js 24 or newer and a separate EVE copy.":("原生安装需要 Node.js 24 或更高版本，以及单独的 EVE 副本。","ネイティブのセットアップには Node.js 24 以降と別途用意した EVE のコピーが必要です。","네이티브 설정에는 Node.js 24 이상과 별도의 EVE 복사본이 필요합니다.","L’installation native nécessite Node.js 24 ou une version ultérieure et une copie distincte d’EVE.","Die native Einrichtung benötigt Node.js 24 oder neuer und eine separate EVE-Kopie.","Native installatie vereist Node.js 24 of nieuwer en een aparte EVE-kopie.","Для нативной установки нужны Node.js 24 или новее и отдельная копия EVE."),
    "Check files":("检查文件","ファイルを確認","파일 확인","Vérifier les fichiers","Dateien prüfen","Bestanden controleren","Проверить файлы"),
    "Files checked. Tick both boxes to continue.":("文件已检查。请勾选两个复选框继续。","ファイルを確認しました。続行するには両方のチェックボックスを選択してください。","파일을 확인했습니다. 계속하려면 두 확인란을 모두 선택하세요.","Fichiers vérifiés. Cochez les deux cases pour continuer.","Dateien geprüft. Aktiviere zum Fortfahren beide Kontrollkästchen.","Bestanden gecontroleerd. Vink beide vakjes aan om verder te gaan.","Файлы проверены. Чтобы продолжить, отметьте оба пункта."),
    "Your selection changed. Click Check files again.":("所选内容已更改。请再次点击“检查文件”。","選択が変更されました。もう一度「ファイルを確認」を押してください。","선택이 변경되었습니다. ‘파일 확인’을 다시 클릭하세요.","La sélection a changé. Cliquez à nouveau sur Vérifier les fichiers.","Deine Auswahl hat sich geändert. Klicke erneut auf Dateien prüfen.","Je selectie is gewijzigd. Klik opnieuw op Bestanden controleren.","Выбор изменился. Снова нажмите «Проверить файлы»."),
    "Checking Docker and your EVE copy…":("正在检查 Docker 和 EVE 副本…","Docker と EVE のコピーを確認しています…","Docker와 EVE 복사본을 확인하는 중…","Vérification de Docker et de votre copie d’EVE…","Docker und EVE-Kopie werden geprüft…","Docker en je EVE-kopie controleren…","Проверка Docker и копии EVE…"),
    "Checking your EVE copy and Node.js…":("正在检查 EVE 副本和 Node.js…","EVE のコピーと Node.js を確認しています…","EVE 복사본과 Node.js를 확인하는 중…","Vérification de votre copie d’EVE et de Node.js…","EVE-Kopie und Node.js werden geprüft…","Je EVE-kopie en Node.js controleren…","Проверка копии EVE и Node.js…"),
    "I’ll review the setup prompts for this test build.":("我会查看此测试版本的安装提示。","このテスト版のセットアップ時に表示される案内を確認します。","이 테스트 빌드의 설정 안내를 확인하겠습니다.","Je lirai les instructions d’installation de cette version de test.","Ich lese die Einrichtungshinweise für diese Testversion.","Ik lees de installatievragen voor deze testversie.","Я ознакомлюсь с подсказками по установке тестовой версии."),
    "I understand this is a test build.":("我明白这是一个测试版本。","テスト版であることを確認しました。","테스트 빌드임을 확인했습니다.","Je comprends qu’il s’agit d’une version de test.","Ich weiß, dass dies eine Testversion ist.","Ik begrijp dat dit een testversie is.","Я понимаю, что это тестовая версия."),
    "I’m using a separate copy of EVE for Living Universe.":("我使用单独的 EVE 副本运行 Living Universe。","Living Universe 用に別の EVE のコピーを使います。","Living Universe용으로 별도의 EVE 복사본을 사용합니다.","J’utilise une copie distincte d’EVE pour Living Universe.","Ich nutze eine separate EVE-Kopie für Living Universe.","Ik gebruik een aparte EVE-kopie voor Living Universe.","Я использую отдельную копию EVE для Living Universe."),
    "Stop other local EveJS services. Docker builds LU, prepares Market and checks both services.":("请停止其他本地 EveJS 服务。Docker 会构建 LU、准备市场并检查两个服务。","他のローカル EveJS サービスを停止してください。Docker が LU をビルドし、マーケットを準備して両方のサービスを確認します。","다른 로컬 EveJS 서비스를 중지하세요. Docker가 LU를 빌드하고 마켓을 준비한 뒤 두 서비스를 확인합니다.","Arrêtez les autres services EveJS locaux. Docker construit LU, prépare le marché et vérifie les deux services.","Stoppe andere lokale EveJS-Dienste. Docker erstellt LU, bereitet den Markt vor und prüft beide Dienste.","Stop andere lokale EveJS-diensten. Docker bouwt LU, bereidt de markt voor en controleert beide diensten.","Остановите другие локальные службы EveJS. Docker соберёт LU, подготовит рынок и проверит обе службы."),
    "Stop other local EveJS services. Select the copied client and review any certificate or firewall prompts.":("请停止其他本地 EveJS 服务。选择复制后的客户端，并查看证书或防火墙提示。","他のローカル EveJS サービスを停止してください。コピーしたクライアントを選択し、証明書やファイアウォールの案内を確認してください。","다른 로컬 EveJS 서비스를 중지하세요. 복사한 클라이언트를 선택하고 인증서나 방화벽 안내를 확인하세요.","Arrêtez les autres services EveJS locaux. Sélectionnez le client copié et lisez les demandes relatives au certificat ou au pare-feu.","Stoppe andere lokale EveJS-Dienste. Wähle den kopierten Client aus und prüfe alle Abfragen zu Zertifikaten oder zur Firewall.","Stop andere lokale EveJS-diensten. Kies de gekopieerde client en lees eventuele vragen over certificaten of de firewall.","Остановите другие локальные службы EveJS. Выберите скопированный клиент и проверьте запросы сертификата или брандмауэра."),
    "Back to installations":("返回安装列表","インストール一覧に戻る","설치 목록으로 돌아가기","Retour aux installations","Zurück zu den Installationen","Terug naar installaties","Назад к установкам"),
    "Manage LU":("管理 LU","LU を管理","LU 관리","Gérer LU","LU verwalten","LU beheren","Управление LU"),
    "Installation":("安装配置","インストール","설치","Installation","Installation","Installatie","Установка"),
    "Rename":("重命名","名前を変更","이름 변경","Renommer","Umbenennen","Hernoemen","Переименовать"),
    "Retry verification":("重新验证","検証を再試行","검증 재시도","Relancer la vérification","Prüfung wiederholen","Verificatie opnieuw proberen","Повторить проверку"),
    "Open launcher logs":("打开启动器日志","ランチャーログを開く","런처 로그 열기","Ouvrir les journaux du lanceur","Launcher-Protokolle öffnen","Launcherlogs openen","Открыть журналы лаунчера"),
    "Invalid installation registry":("安装配置记录无效","インストール登録が無効です","설치 목록이 잘못되었습니다","Registre des installations invalide","Ungültige Installationsregistrierung","Ongeldig installatieregister","Недопустимый реестр установок"),
    "Choose EveJS installation":("选择 EveJS 安装目录","EveJS のインストール先を選択","EveJS 설치 선택","Choisir une installation EveJS","EveJS-Installation auswählen","EveJS-installatie kiezen","Выберите установку EveJS"),
    "Remove installation profile":("移除安装配置","インストール設定を削除","설치 프로필 제거","Retirer le profil d’installation","Installationsprofil entfernen","Installatieprofiel verwijderen","Удалить профиль установки"),
    "Remove registration only; files and saves are preserved.":("仅移除登记；保留文件和存档。","登録のみ削除します。ファイルとセーブデータは保持されます。","등록만 제거합니다. 파일과 저장 데이터는 유지됩니다.","Retire uniquement l’inscription ; les fichiers et sauvegardes sont conservés.","Nur die Registrierung entfernen; Dateien und Spielstände bleiben erhalten.","Alleen de registratie verwijderen; bestanden en opgeslagen gegevens blijven behouden.","Удаляется только регистрация; файлы и сохранения остаются."),
    "Select another installation before removing this profile.":("请先选择另一个安装配置，再移除此配置。","この設定を削除する前に別のインストールを選択してください。","이 프로필을 제거하기 전에 다른 설치를 선택하세요.","Sélectionnez une autre installation avant de retirer ce profil.","Vor dem Entfernen dieses Profils eine andere Installation auswählen.","Selecteer een andere installatie voordat je dit profiel verwijdert.","Перед удалением этого профиля выберите другую установку."),
    "Close the tracked clients before switching installations.":("切换安装配置前请关闭受管理的客户端。","インストールを切り替える前に管理中のクライアントを閉じてください。","설치를 전환하기 전에 추적 중인 클라이언트를 닫으세요.","Fermez les clients suivis avant de changer d’installation.","Vor dem Installationswechsel die erfassten Clients schließen.","Sluit de bijgehouden clients voordat je van installatie wisselt.","Перед сменой установки закройте отслеживаемые клиенты."),
    "Wait for the current server operation before changing installations.":("更改安装配置前请等待当前服务器操作完成。","サーバー操作が完了してからインストールを切り替えてください。","현재 서버 작업이 완료된 후 설치를 변경하세요.","Attendez la fin de l’opération serveur avant de changer d’installation.","Vor dem Installationswechsel den aktuellen Servervorgang abwarten.","Wacht tot de huidige serverbewerking klaar is voordat je van installatie wisselt.","Дождитесь завершения операции сервера перед сменой установки."),
    "Wait for the current launcher operation before changing installations.":("更改安装配置前请等待当前启动器操作完成。","ランチャー操作が完了してからインストールを切り替えてください。","현재 런처 작업이 완료된 후 설치를 변경하세요.","Attendez la fin de l’opération du lanceur avant de changer d’installation.","Vor dem Installationswechsel den aktuellen Launchervorgang abwarten.","Wacht tot de huidige launcherbewerking klaar is voordat je van installatie wisselt.","Дождитесь завершения операции лаунчера перед сменой установки."),
    "Save or discard the Settings draft before switching installations.":("切换安装配置前请保存或放弃设置草稿。","設定の変更を保存または破棄してからインストールを切り替えてください。","설치를 전환하기 전에 설정 초안을 저장하거나 취소하세요.","Enregistrez ou annulez les paramètres en cours avant de changer d’installation.","Vor dem Installationswechsel den Einstellungsentwurf speichern oder verwerfen.","Sla de gewijzigde instellingen op of verwerp ze voordat je van installatie wisselt.","Перед сменой установки сохраните или отмените изменения настроек."),
    "Readiness budget (seconds):":("就绪等待时间（秒）：","起動確認の待機時間（秒）：","준비 확인 시간(초):","Délai de préparation (secondes) :","Bereitschaftsfrist (Sekunden):","Wachttijd voor gereedmelding (seconden):","Ожидание готовности (секунды):"),
    "Health-check startup periods can extend this budget. Expiration leaves running containers unverified.":("健康检查的启动期可能延长此时间。超时后运行中的容器将保持运行并标记为未验证。","ヘルスチェックの起動期間に応じて待機時間が延長されます。期限後も実行中のコンテナーは未検証のまま動作を続けます。","상태 확인의 시작 기간에 따라 시간이 늘어날 수 있습니다. 시간이 지나도 실행 중인 컨테이너는 미검증 상태로 유지됩니다.","Les périodes de démarrage des contrôles de santé peuvent prolonger ce délai. À son expiration, les conteneurs en cours restent non vérifiés.","Startfristen der Zustandsprüfung können diese Frist verlängern. Nach Ablauf bleiben laufende Container ungeprüft aktiv.","De opstartperiode van gezondheidscontroles kan deze wachttijd verlengen. Na afloop blijven actieve containers draaien met een onbevestigde status.","Периоды запуска проверок состояния могут увеличить срок. По его истечении работающие контейнеры остаются непроверенными."),
    "Jump to section":("跳转到分组","セクションに移動","섹션으로 이동","Aller à une section","Zum Abschnitt springen","Naar sectie gaan","Перейти к разделу"),
    "The mod's layout hints could not be loaded. Using automatic layout.":("无法加载模组的布局提示。已使用自动布局。","MOD のレイアウト指定を読み込めなかったため、自動レイアウトを使用します。","모드의 레이아웃 힌트를 불러올 수 없어 자동 레이아웃을 사용합니다.","Les indications de mise en page du mod n’ont pas pu être chargées. La disposition automatique est utilisée.","Die Layouthinweise des Mods konnten nicht geladen werden. Das automatische Layout wird verwendet.","De indelingsinstructies van de mod konden niet worden geladen. Automatische indeling wordt gebruikt.","Не удалось загрузить параметры оформления мода. Используется автоматическая раскладка."),
    "Rename Character…":("重命名角色…","キャラクター名を変更…","캐릭터 이름 변경…","Renommer le personnage…","Charakter umbenennen…","Personage hernoemen…","Переименовать персонажа…"),
    "New name for {character} on account {account}":("输入账号 {account} 上角色 {character} 的新名字","アカウント {account} の {character} の新しい名前","{account} 계정의 {character} 캐릭터에 사용할 새 이름","Nouveau nom de {character} sur le compte {account}","Neuer Name für {character} im Konto {account}","Nieuwe naam voor {character} op account {account}","Новое имя для персонажа {character} на учётной записи {account}"),
    "Stop Game and Market and close all EVE clients before renaming.":("重命名前请停止游戏和市场服务，并关闭所有 EVE 客户端。","名前を変更する前にゲームとマーケットを停止し、すべての EVE クライアントを閉じてください。","이름을 변경하기 전에 게임과 마켓을 중지하고 모든 EVE 클라이언트를 닫으세요.","Arrêtez les services de jeu et de marché et fermez tous les clients EVE avant de renommer le personnage.","Vor dem Umbenennen Spiel- und Marktserver anhalten und alle EVE-Clients schließen.","Stop de game- en marktserver en sluit alle EVE-clients voordat je het personage hernoemt.","Перед переименованием остановите игру и рынок и закройте все клиенты EVE."),
    "Could not save character visibility rules.":("无法保存角色可见性规则。","キャラクターの表示設定を保存できませんでした。","캐릭터 표시 설정을 저장할 수 없습니다.","Impossible d’enregistrer les règles de visibilité des personnages.","Die Sichtbarkeitseinstellungen der Charaktere konnten nicht gespeichert werden.","De zichtbaarheidsregels voor personages konden niet worden opgeslagen.","Не удалось сохранить правила видимости персонажей."),
    "Character renamed to {name}.":("角色已重命名为 {name}。","キャラクター名を {name} に変更しました。","캐릭터 이름을 {name}(으)로 변경했습니다.","Le personnage a été renommé en {name}.","Der Charakter wurde in {name} umbenannt.","Het personage heet nu {name}.","Персонаж переименован в {name}."),
    "Backup: {path}":("备份：{path}","バックアップ：{path}","백업: {path}","Sauvegarde : {path}","Sicherung: {path}","Back-up: {path}","Резервная копия: {path}"),
    "Unable to verify the character rename. See launcher logs.":("无法验证角色重命名。请查看启动器日志。","名前の変更を確認できませんでした。ランチャーのログを参照してください。","캐릭터 이름 변경을 확인할 수 없습니다. 런처 로그를 확인하세요.","Impossible de vérifier le changement de nom. Consultez les journaux du lanceur.","Die Umbenennung konnte nicht überprüft werden. Siehe Launcher-Protokolle.","Het hernoemen van het personage kon niet worden geverifieerd. Bekijk de launcherlogs.","Не удалось подтвердить переименование персонажа. Проверьте журналы лаунчера."),
    "Character ID {id}":("角色 ID {id}","キャラクター ID {id}","캐릭터 ID {id}","ID du personnage {id}","Charakter-ID {id}","Personage-ID {id}","ID персонажа {id}"),
    "{name} (previous name)":("{name}（旧名称）","{name}（以前の名前）","{name} (이전 이름)","{name} (ancien nom)","{name} (früherer Name)","{name} (vorige naam)","{name} (прежнее имя)"),
    "The proposed name does not meet EveJS character-name rules.":("输入的名字不符合 EveJS 角色命名规则。","入力した名前は EveJS のキャラクター命名規則に適合しません。","입력한 이름이 EveJS 캐릭터 이름 규칙에 맞지 않습니다.","Le nom proposé ne respecte pas les règles de nommage des personnages d’EveJS.","Der angegebene Name entspricht nicht den EveJS-Regeln für Charakternamen.","De opgegeven naam voldoet niet aan de naamregels van EveJS.","Предложенное имя не соответствует правилам имён персонажей EveJS."),
    "EveJS reserves that character name.":("该角色名由 EveJS 保留。","そのキャラクター名は EveJS により予約されています。","해당 캐릭터 이름은 EveJS에서 예약되어 있습니다.","Ce nom de personnage est réservé par EveJS.","Dieser Charaktername ist in EveJS reserviert.","Die personagenaam is door EveJS gereserveerd.","Это имя персонажа зарезервировано в EveJS."),
    "That character name is already in use.":("该角色名已被使用。","そのキャラクター名はすでに使われています。","이미 사용 중인 캐릭터 이름입니다.","Ce nom de personnage est déjà utilisé.","Dieser Charaktername wird bereits verwendet.","Die personagenaam is al in gebruik.","Это имя персонажа уже используется."),
    "Character rename requires the reviewed EveJS 261115.2 runtime.":("角色重命名需要经过审核的 EveJS 261115.2。","キャラクター名を変更するには、検証済みの EveJS 261115.2 が必要です。","캐릭터 이름 변경에는 검토된 EveJS 261115.2가 필요합니다.","Le changement de nom nécessite la version vérifiée EveJS 261115.2.","Die Umbenennung erfordert die geprüfte EveJS-Version 261115.2.","Voor hernoemen is de gecontroleerde EveJS-versie 261115.2 nodig.","Для переименования требуется проверенная версия EveJS 261115.2."),
}

_RECOVERY_MESSAGES = ('The installed LU receipt is incomplete. Keep the installation and its backup.',
 'The installed LU files do not match the setup receipt. Review the installation.',
 'Choose the original archive and review the update again.',
 'The update review changed. Refresh the status and try again.',
 'The interrupted LU update could not be matched to the original review. Keep the installation and its backup. '
 "Use the original release's recovery instructions.",
 'This is not the archive approved for the interrupted update. Choose the original archive, including the same '
 'file format. Your backup has been kept.',
 'This operation needs the installed LU recovery tool. Refresh the status and try again.',
 'Choose the original archive and review it again before recovery.',
 'This installation uses an older restore layout. Keep its temporary files and backup. Use the recovery '
 'instructions for the original LU tool.',
 'The pending operation changed. Check its status and choose Recover again.',
 'The installed LU recovery tool is missing. Keep the installation and its backup. Follow the recovery '
 'instructions for the original release.',
 'The launcher could not save the update review. Check the launcher data folder and retry. The update has not '
 'started.',
 'The reviewed Living Universe files changed or could not be verified. Choose the original archive and review it '
 'again before continuing.',
 'The Docker update review changed. Both worlds were kept.',
 'The Docker configuration, certificates or installation files changed during the update. Both worlds were kept. '
 'Restore the reviewed files before activating this copy.',
 'This older Docker update has no record of the reviewed configuration and certificates. Both worlds were kept. '
 'Keep the original installation and review the update again.',
 'The installation selection changed during the update. The current profile was kept.',
 'The saved Docker update no longer matches the verified candidate. Both worlds were kept.',
 'Game and Market passed their startup checks. The previous world is available for rollback.',
 'The previous world and its market are selected.',
 'Select the LU recovery archive',
 'Choose the same LU archive that was used for the interrupted update.',
 'An interrupted operation may still need the previous files.',
 'Select Recover again and choose the original LU archive.',
 'The launcher kept these temporary folders. Check them before removing any files.',
 'The temporary folder no longer matches this review.',
 'The temporary update folder changed. Check the files before removing anything.',
 'The LU tool refused this operation.',
 'The LU tool reported a failure.',
 'Recovery is still pending. Check the LU update log before starting the server.',
 'Checking installed update',
 'Refresh first-start status',
 'Reading the installed LU tool’s status…',
 'First-start status is unavailable.',
 'Recover the interrupted LU operation first.',
 'First start is confirmed. Retry confirmation to finish backup cleanup.',
 'First start is verified. You can now confirm the update.',
 'Waiting for a verified first start.',
 'No update is waiting for first-start confirmation.',
 'Pending backup',
 'The LU tool reports that Market needs a build. Run Prepare/Verify Runtime Compatibility in Linux Setup.',
 'Return to original world…',
 'Return to original world',
 'Select the original world and its market again? Both copies will be kept. The interrupted copy will not be used '
 'for rollback.',
 'Checking the original Docker world…',
 'The original world and market are selected. Both copies were kept.',
 'The switch is incomplete. You can return to the original world. Both copies will be kept.',
 'Original world',
 'Interrupted copy',
 'This older update cannot verify the original files against their earlier contents. Review the installation '
 'before returning.',
 'The original installation has changed. Check its files before returning. Both worlds were kept.',
 'The saved installation no longer matches this update. Both worlds were kept.')
_STOP_MESSAGES = ('Market rejected the shutdown request.',
 'Market ownership or image changed.',
 'Market supervisor or image changed.',
 'Market is still running because Game did not stop.',
 'Could not verify Market shutdown: {detail}',
 'Market exited with code {code} during an unverified stop.',
 'Market has not confirmed shutdown. Check Market Console before restarting.',
 'Market returned an invalid exit status. Check Market Console before restarting.',
 'Market exited unexpectedly with code {code}. Check Market Console before restarting.',
 'Market exited with code {code} during a failed shutdown request. Check Market Console before restarting.',
 'Market exited with code {code}. Its database may still be leased. Check Market Console before restarting.',
 'Could not verify or signal the private Market console. Check Market Console before restarting.',
 'Market is still shutting down. Wait for it to finish before restarting.')
_PHRASES.update({'The installed LU receipt is incomplete. Keep the installation and its backup.': ('LU 安装记录不完整。请保留安装目录及其备份。',
                                                                                   'LU '
                                                                                   'のインストール記録が不完全です。インストール先とバックアップを残してください。',
                                                                                   'LU 설치 기록이 불완전합니다. 설치 폴더와 백업을 '
                                                                                   '보관하세요.',
                                                                                   'Le justificatif d’installation de '
                                                                                   'LU est incomplet. Conservez '
                                                                                   'l’installation et sa sauvegarde.',
                                                                                   'Der LU-Installationsnachweis ist '
                                                                                   'unvollständig. Behalte die '
                                                                                   'Installation und ihre Sicherung.',
                                                                                   'Het LU-installatiebewijs is '
                                                                                   'onvolledig. Bewaar de installatie '
                                                                                   'en de back-up.',
                                                                                   'Запись об установке LU неполная. '
                                                                                   'Сохраните установку и её резервную '
                                                                                   'копию.'),
 'The installed LU files do not match the setup receipt. Review the installation.': ('已安装的 LU 文件与安装记录不符。请检查安装目录。',
                                                                                     'LU '
                                                                                     'のファイルがインストール記録と一致しません。インストール内容を確認してください。',
                                                                                     '설치된 LU 파일이 설치 기록과 일치하지 않습니다. 설치 '
                                                                                     '상태를 확인하세요.',
                                                                                     'Les fichiers LU installés ne '
                                                                                     'correspondent pas au '
                                                                                     'justificatif d’installation. '
                                                                                     'Vérifiez l’installation.',
                                                                                     'Die LU-Dateien stimmen nicht mit '
                                                                                     'dem Installationsnachweis '
                                                                                     'überein. Prüfe die Installation.',
                                                                                     'De LU-bestanden komen niet '
                                                                                     'overeen met het '
                                                                                     'installatiebewijs. Controleer de '
                                                                                     'installatie.',
                                                                                     'Файлы LU не соответствуют записи '
                                                                                     'об установке. Проверьте '
                                                                                     'установку.'),
 'Choose the original archive and review the update again.': ('请选择原始压缩包并重新检查更新。',
                                                              '元のアーカイブを選び、更新内容を再確認してください。',
                                                              '원본 압축 파일을 선택하고 업데이트를 다시 검토하세요.',
                                                              'Choisissez l’archive d’origine et réexaminez la mise à '
                                                              'jour.',
                                                              'Wähle das ursprüngliche Archiv und prüfe das Update '
                                                              'erneut.',
                                                              'Kies het oorspronkelijke archief en controleer de '
                                                              'update opnieuw.',
                                                              'Выберите исходный архив и снова проверьте обновление.'),
 'The update review changed. Refresh the status and try again.': ('更新检查结果已更改。请刷新状态后重试。',
                                                                  '更新の確認内容が変わりました。状態を更新して再試行してください。',
                                                                  '업데이트 검토 내용이 변경되었습니다. 상태를 새로 고친 후 다시 시도하세요.',
                                                                  'Les données de vérification ont changé. Actualisez '
                                                                  'l’état et réessayez.',
                                                                  'Die Update-Prüfung hat sich geändert. Aktualisiere '
                                                                  'den Status und versuche es erneut.',
                                                                  'De updatecontrole is gewijzigd. Vernieuw de status '
                                                                  'en probeer het opnieuw.',
                                                                  'Данные проверки обновления изменились. Обновите '
                                                                  'статус и повторите попытку.'),
 "The interrupted LU update could not be matched to the original review. Keep the installation and its backup. Use the original release's recovery instructions.": ('无法将中断的 '
                                                                                                                                                                    'LU '
                                                                                                                                                                    '更新与原始检查记录匹配。请保留安装目录及备份，按原版本的恢复说明操作。',
                                                                                                                                                                    '中断した '
                                                                                                                                                                    'LU '
                                                                                                                                                                    '更新と元の確認記録の一致を確認できません。インストール先とバックアップを残し、元のリリースの復旧手順に従ってください。',
                                                                                                                                                                    '중단된 '
                                                                                                                                                                    'LU '
                                                                                                                                                                    '업데이트와 '
                                                                                                                                                                    '원래 '
                                                                                                                                                                    '검토 '
                                                                                                                                                                    '기록의 '
                                                                                                                                                                    '일치 '
                                                                                                                                                                    '여부를 '
                                                                                                                                                                    '확인할 '
                                                                                                                                                                    '수 '
                                                                                                                                                                    '없습니다. '
                                                                                                                                                                    '설치 '
                                                                                                                                                                    '폴더와 '
                                                                                                                                                                    '백업을 '
                                                                                                                                                                    '보관하고 '
                                                                                                                                                                    '원래 '
                                                                                                                                                                    '릴리스의 '
                                                                                                                                                                    '복구 '
                                                                                                                                                                    '지침을 '
                                                                                                                                                                    '따르세요.',
                                                                                                                                                                    'Impossible '
                                                                                                                                                                    'de '
                                                                                                                                                                    'relier '
                                                                                                                                                                    'la '
                                                                                                                                                                    'mise '
                                                                                                                                                                    'à '
                                                                                                                                                                    'jour '
                                                                                                                                                                    'LU '
                                                                                                                                                                    'interrompue '
                                                                                                                                                                    'à '
                                                                                                                                                                    'la '
                                                                                                                                                                    'vérification '
                                                                                                                                                                    'initiale. '
                                                                                                                                                                    'Conservez '
                                                                                                                                                                    'l’installation '
                                                                                                                                                                    'et '
                                                                                                                                                                    'sa '
                                                                                                                                                                    'sauvegarde. '
                                                                                                                                                                    'Suivez '
                                                                                                                                                                    'les '
                                                                                                                                                                    'instructions '
                                                                                                                                                                    'de '
                                                                                                                                                                    'récupération '
                                                                                                                                                                    'de '
                                                                                                                                                                    'la '
                                                                                                                                                                    'version '
                                                                                                                                                                    'd’origine.',
                                                                                                                                                                    'Das '
                                                                                                                                                                    'unterbrochene '
                                                                                                                                                                    'LU-Update '
                                                                                                                                                                    'ließ '
                                                                                                                                                                    'sich '
                                                                                                                                                                    'der '
                                                                                                                                                                    'ursprünglichen '
                                                                                                                                                                    'Prüfung '
                                                                                                                                                                    'nicht '
                                                                                                                                                                    'zuordnen. '
                                                                                                                                                                    'Behalte '
                                                                                                                                                                    'Installation '
                                                                                                                                                                    'und '
                                                                                                                                                                    'Sicherung. '
                                                                                                                                                                    'Folge '
                                                                                                                                                                    'der '
                                                                                                                                                                    'Wiederherstellungsanleitung '
                                                                                                                                                                    'der '
                                                                                                                                                                    'ursprünglichen '
                                                                                                                                                                    'Version.',
                                                                                                                                                                    'De '
                                                                                                                                                                    'onderbroken '
                                                                                                                                                                    'LU-update '
                                                                                                                                                                    'kon '
                                                                                                                                                                    'niet '
                                                                                                                                                                    'aan '
                                                                                                                                                                    'de '
                                                                                                                                                                    'oorspronkelijke '
                                                                                                                                                                    'controle '
                                                                                                                                                                    'worden '
                                                                                                                                                                    'gekoppeld. '
                                                                                                                                                                    'Bewaar '
                                                                                                                                                                    'de '
                                                                                                                                                                    'installatie '
                                                                                                                                                                    'en '
                                                                                                                                                                    'de '
                                                                                                                                                                    'back-up. '
                                                                                                                                                                    'Volg '
                                                                                                                                                                    'de '
                                                                                                                                                                    'herstelinstructies '
                                                                                                                                                                    'van '
                                                                                                                                                                    'de '
                                                                                                                                                                    'oorspronkelijke '
                                                                                                                                                                    'versie.',
                                                                                                                                                                    'Не '
                                                                                                                                                                    'удалось '
                                                                                                                                                                    'связать '
                                                                                                                                                                    'прерванное '
                                                                                                                                                                    'обновление '
                                                                                                                                                                    'LU '
                                                                                                                                                                    'с '
                                                                                                                                                                    'исходной '
                                                                                                                                                                    'проверкой. '
                                                                                                                                                                    'Сохраните '
                                                                                                                                                                    'установку '
                                                                                                                                                                    'и '
                                                                                                                                                                    'резервную '
                                                                                                                                                                    'копию. '
                                                                                                                                                                    'Следуйте '
                                                                                                                                                                    'инструкции '
                                                                                                                                                                    'по '
                                                                                                                                                                    'восстановлению '
                                                                                                                                                                    'исходной '
                                                                                                                                                                    'версии.'),
 'This is not the archive approved for the interrupted update. Choose the original archive, including the same file format. Your backup has been kept.': ('此压缩包与中断更新时批准的压缩包不符。请选择相同格式的原始压缩包。备份已保留。',
                                                                                                                                                          '中断した更新で承認したアーカイブと異なります。同じ形式の元のアーカイブを選択してください。バックアップは保持されています。',
                                                                                                                                                          '중단된 '
                                                                                                                                                          '업데이트에서 '
                                                                                                                                                          '승인한 '
                                                                                                                                                          '파일이 '
                                                                                                                                                          '아닙니다. '
                                                                                                                                                          '형식이 '
                                                                                                                                                          '동일한 '
                                                                                                                                                          '원본 '
                                                                                                                                                          '압축 '
                                                                                                                                                          '파일을 '
                                                                                                                                                          '선택하세요. '
                                                                                                                                                          '백업은 '
                                                                                                                                                          '보관되어 '
                                                                                                                                                          '있습니다.',
                                                                                                                                                          'Cette '
                                                                                                                                                          'archive '
                                                                                                                                                          'diffère '
                                                                                                                                                          'de '
                                                                                                                                                          'celle '
                                                                                                                                                          'approuvée '
                                                                                                                                                          'pour '
                                                                                                                                                          'la '
                                                                                                                                                          'mise '
                                                                                                                                                          'à '
                                                                                                                                                          'jour '
                                                                                                                                                          'interrompue. '
                                                                                                                                                          'Choisissez '
                                                                                                                                                          'l’archive '
                                                                                                                                                          'd’origine '
                                                                                                                                                          'au '
                                                                                                                                                          'même '
                                                                                                                                                          'format. '
                                                                                                                                                          'Votre '
                                                                                                                                                          'sauvegarde '
                                                                                                                                                          'a '
                                                                                                                                                          'été '
                                                                                                                                                          'conservée.',
                                                                                                                                                          'Dieses '
                                                                                                                                                          'Archiv '
                                                                                                                                                          'entspricht '
                                                                                                                                                          'nicht '
                                                                                                                                                          'der '
                                                                                                                                                          'Freigabe '
                                                                                                                                                          'für '
                                                                                                                                                          'das '
                                                                                                                                                          'unterbrochene '
                                                                                                                                                          'Update. '
                                                                                                                                                          'Wähle '
                                                                                                                                                          'das '
                                                                                                                                                          'ursprüngliche '
                                                                                                                                                          'Archiv '
                                                                                                                                                          'im '
                                                                                                                                                          'selben '
                                                                                                                                                          'Dateiformat. '
                                                                                                                                                          'Die '
                                                                                                                                                          'Sicherung '
                                                                                                                                                          'bleibt '
                                                                                                                                                          'erhalten.',
                                                                                                                                                          'Dit '
                                                                                                                                                          'archief '
                                                                                                                                                          'wijkt '
                                                                                                                                                          'af '
                                                                                                                                                          'van '
                                                                                                                                                          'het '
                                                                                                                                                          'goedgekeurde '
                                                                                                                                                          'archief '
                                                                                                                                                          'voor '
                                                                                                                                                          'de '
                                                                                                                                                          'onderbroken '
                                                                                                                                                          'update. '
                                                                                                                                                          'Kies '
                                                                                                                                                          'het '
                                                                                                                                                          'oorspronkelijke '
                                                                                                                                                          'archief '
                                                                                                                                                          'in '
                                                                                                                                                          'hetzelfde '
                                                                                                                                                          'bestandsformaat. '
                                                                                                                                                          'Je '
                                                                                                                                                          'back-up '
                                                                                                                                                          'is '
                                                                                                                                                          'bewaard.',
                                                                                                                                                          'Архив '
                                                                                                                                                          'отличается '
                                                                                                                                                          'от '
                                                                                                                                                          'одобренного '
                                                                                                                                                          'для '
                                                                                                                                                          'прерванного '
                                                                                                                                                          'обновления. '
                                                                                                                                                          'Выберите '
                                                                                                                                                          'исходный '
                                                                                                                                                          'архив '
                                                                                                                                                          'в '
                                                                                                                                                          'том '
                                                                                                                                                          'же '
                                                                                                                                                          'формате. '
                                                                                                                                                          'Резервная '
                                                                                                                                                          'копия '
                                                                                                                                                          'сохранена.'),
 'This operation needs the installed LU recovery tool. Refresh the status and try again.': ('此操作需要已安装的 LU '
                                                                                            '恢复工具。请刷新状态后重试。',
                                                                                            'この操作にはインストール済みの LU '
                                                                                            '復旧ツールが必要です。状態を更新して再試行してください。',
                                                                                            '설치된 LU 복구 도구가 필요합니다. 상태를 '
                                                                                            '새로 고친 후 다시 시도하세요.',
                                                                                            'Cette opération exige '
                                                                                            'l’outil de récupération '
                                                                                            'LU installé. Actualisez '
                                                                                            'l’état et réessayez.',
                                                                                            'Hierfür brauchst du das '
                                                                                            'installierte '
                                                                                            'LU-Wiederherstellungstool. '
                                                                                            'Aktualisiere den Status '
                                                                                            'und versuche es erneut.',
                                                                                            'Deze actie vereist de '
                                                                                            'geïnstalleerde '
                                                                                            'LU-hersteltool. Vernieuw '
                                                                                            'de status en probeer het '
                                                                                            'opnieuw.',
                                                                                            'Нужна установленная '
                                                                                            'утилита восстановления '
                                                                                            'LU. Обновите статус и '
                                                                                            'повторите попытку.'),
 'Choose the original archive and review it again before recovery.': ('恢复前请选择原始压缩包并重新检查。',
                                                                      '復旧前に元のアーカイブを選び、もう一度確認してください。',
                                                                      '복구 전에 원본 압축 파일을 선택하고 다시 검토하세요.',
                                                                      'Choisissez l’archive d’origine et vérifiez-la à '
                                                                      'nouveau avant la récupération.',
                                                                      'Wähle das ursprüngliche Archiv und prüfe es vor '
                                                                      'der Wiederherstellung erneut.',
                                                                      'Kies het oorspronkelijke archief en controleer '
                                                                      'het opnieuw vóór het herstel.',
                                                                      'Перед восстановлением выберите и повторно '
                                                                      'проверьте исходный архив.'),
 'This installation uses an older restore layout. Keep its temporary files and backup. Use the recovery instructions for the original LU tool.': ('此安装使用旧版还原结构。请保留临时文件和备份，按原版 '
                                                                                                                                                  'LU '
                                                                                                                                                  '工具的恢复说明操作。',
                                                                                                                                                  'このインストールでは以前の復元形式を使っています。一時ファイルとバックアップを残し、元の '
                                                                                                                                                  'LU '
                                                                                                                                                  'ツールの復旧手順に従ってください。',
                                                                                                                                                  '이 '
                                                                                                                                                  '설치는 '
                                                                                                                                                  '이전 '
                                                                                                                                                  '복원 '
                                                                                                                                                  '구조를 '
                                                                                                                                                  '사용합니다. '
                                                                                                                                                  '임시 '
                                                                                                                                                  '파일과 '
                                                                                                                                                  '백업을 '
                                                                                                                                                  '보관하고 '
                                                                                                                                                  '원래 '
                                                                                                                                                  'LU '
                                                                                                                                                  '도구의 '
                                                                                                                                                  '복구 '
                                                                                                                                                  '지침을 '
                                                                                                                                                  '따르세요.',
                                                                                                                                                  'Cette '
                                                                                                                                                  'installation '
                                                                                                                                                  'utilise '
                                                                                                                                                  'un '
                                                                                                                                                  'ancien '
                                                                                                                                                  'format '
                                                                                                                                                  'de '
                                                                                                                                                  'restauration. '
                                                                                                                                                  'Conservez '
                                                                                                                                                  'les '
                                                                                                                                                  'fichiers '
                                                                                                                                                  'temporaires '
                                                                                                                                                  'et '
                                                                                                                                                  'la '
                                                                                                                                                  'sauvegarde. '
                                                                                                                                                  'Suivez '
                                                                                                                                                  'les '
                                                                                                                                                  'instructions '
                                                                                                                                                  'de '
                                                                                                                                                  'récupération '
                                                                                                                                                  'de '
                                                                                                                                                  'l’outil '
                                                                                                                                                  'LU '
                                                                                                                                                  'd’origine.',
                                                                                                                                                  'Diese '
                                                                                                                                                  'Installation '
                                                                                                                                                  'nutzt '
                                                                                                                                                  'ein '
                                                                                                                                                  'älteres '
                                                                                                                                                  'Wiederherstellungsformat. '
                                                                                                                                                  'Behalte '
                                                                                                                                                  'die '
                                                                                                                                                  'temporären '
                                                                                                                                                  'Dateien '
                                                                                                                                                  'und '
                                                                                                                                                  'die '
                                                                                                                                                  'Sicherung. '
                                                                                                                                                  'Folge '
                                                                                                                                                  'der '
                                                                                                                                                  'Anleitung '
                                                                                                                                                  'des '
                                                                                                                                                  'ursprünglichen '
                                                                                                                                                  'LU-Tools.',
                                                                                                                                                  'Deze '
                                                                                                                                                  'installatie '
                                                                                                                                                  'gebruikt '
                                                                                                                                                  'een '
                                                                                                                                                  'oudere '
                                                                                                                                                  'herstelindeling. '
                                                                                                                                                  'Bewaar '
                                                                                                                                                  'de '
                                                                                                                                                  'tijdelijke '
                                                                                                                                                  'bestanden '
                                                                                                                                                  'en '
                                                                                                                                                  'de '
                                                                                                                                                  'back-up. '
                                                                                                                                                  'Volg '
                                                                                                                                                  'de '
                                                                                                                                                  'herstelinstructies '
                                                                                                                                                  'van '
                                                                                                                                                  'de '
                                                                                                                                                  'oorspronkelijke '
                                                                                                                                                  'LU-tool.',
                                                                                                                                                  'Используется '
                                                                                                                                                  'старая '
                                                                                                                                                  'схема '
                                                                                                                                                  'восстановления. '
                                                                                                                                                  'Сохраните '
                                                                                                                                                  'временные '
                                                                                                                                                  'файлы '
                                                                                                                                                  'и '
                                                                                                                                                  'резервную '
                                                                                                                                                  'копию. '
                                                                                                                                                  'Следуйте '
                                                                                                                                                  'инструкции '
                                                                                                                                                  'по '
                                                                                                                                                  'восстановлению '
                                                                                                                                                  'для '
                                                                                                                                                  'исходной '
                                                                                                                                                  'утилиты '
                                                                                                                                                  'LU.'),
 'The pending operation changed. Check its status and choose Recover again.': ('待处理的操作已更改。请检查状态并再次选择“恢复”。',
                                                                               '保留中の操作が変わりました。状態を確認し、もう一度「復旧」を選択してください。',
                                                                               '대기 중인 작업이 변경되었습니다. 상태를 확인한 후 복구를 다시 '
                                                                               '선택하세요.',
                                                                               'L’opération en attente a changé. '
                                                                               'Vérifiez son état et relancez la '
                                                                               'récupération.',
                                                                               'Der ausstehende Vorgang hat sich '
                                                                               'geändert. Prüfe den Status und wähle '
                                                                               'erneut „Wiederherstellen“.',
                                                                               'De openstaande actie is gewijzigd. '
                                                                               'Controleer de status en kies opnieuw '
                                                                               'Herstellen.',
                                                                               'Ожидающая операция изменилась. '
                                                                               'Проверьте статус и снова выберите '
                                                                               'восстановление.'),
 'The installed LU recovery tool is missing. Keep the installation and its backup. Follow the recovery instructions for the original release.': ('找不到已安装的 '
                                                                                                                                                 'LU '
                                                                                                                                                 '恢复工具。请保留安装目录和备份，按原版本的恢复说明操作。',
                                                                                                                                                 'インストール済みの '
                                                                                                                                                 'LU '
                                                                                                                                                 '復旧ツールが見つかりません。インストール先とバックアップを残し、元のリリースの復旧手順に従ってください。',
                                                                                                                                                 '설치된 '
                                                                                                                                                 'LU '
                                                                                                                                                 '복구 '
                                                                                                                                                 '도구가 '
                                                                                                                                                 '없습니다. '
                                                                                                                                                 '설치 '
                                                                                                                                                 '폴더와 '
                                                                                                                                                 '백업을 '
                                                                                                                                                 '보관하고 '
                                                                                                                                                 '원래 '
                                                                                                                                                 '릴리스의 '
                                                                                                                                                 '복구 '
                                                                                                                                                 '지침을 '
                                                                                                                                                 '따르세요.',
                                                                                                                                                 'L’outil '
                                                                                                                                                 'de '
                                                                                                                                                 'récupération '
                                                                                                                                                 'LU '
                                                                                                                                                 'installé '
                                                                                                                                                 'est '
                                                                                                                                                 'introuvable. '
                                                                                                                                                 'Conservez '
                                                                                                                                                 'l’installation '
                                                                                                                                                 'et '
                                                                                                                                                 'sa '
                                                                                                                                                 'sauvegarde. '
                                                                                                                                                 'Suivez '
                                                                                                                                                 'les '
                                                                                                                                                 'instructions '
                                                                                                                                                 'de '
                                                                                                                                                 'récupération '
                                                                                                                                                 'de '
                                                                                                                                                 'la '
                                                                                                                                                 'version '
                                                                                                                                                 'd’origine.',
                                                                                                                                                 'Das '
                                                                                                                                                 'installierte '
                                                                                                                                                 'LU-Wiederherstellungstool '
                                                                                                                                                 'fehlt. '
                                                                                                                                                 'Behalte '
                                                                                                                                                 'Installation '
                                                                                                                                                 'und '
                                                                                                                                                 'Sicherung. '
                                                                                                                                                 'Folge '
                                                                                                                                                 'der '
                                                                                                                                                 'Wiederherstellungsanleitung '
                                                                                                                                                 'der '
                                                                                                                                                 'ursprünglichen '
                                                                                                                                                 'Version.',
                                                                                                                                                 'De '
                                                                                                                                                 'geïnstalleerde '
                                                                                                                                                 'LU-hersteltool '
                                                                                                                                                 'ontbreekt. '
                                                                                                                                                 'Bewaar '
                                                                                                                                                 'de '
                                                                                                                                                 'installatie '
                                                                                                                                                 'en '
                                                                                                                                                 'de '
                                                                                                                                                 'back-up. '
                                                                                                                                                 'Volg '
                                                                                                                                                 'de '
                                                                                                                                                 'herstelinstructies '
                                                                                                                                                 'van '
                                                                                                                                                 'de '
                                                                                                                                                 'oorspronkelijke '
                                                                                                                                                 'versie.',
                                                                                                                                                 'Установленная '
                                                                                                                                                 'утилита '
                                                                                                                                                 'восстановления '
                                                                                                                                                 'LU '
                                                                                                                                                 'отсутствует. '
                                                                                                                                                 'Сохраните '
                                                                                                                                                 'установку '
                                                                                                                                                 'и '
                                                                                                                                                 'резервную '
                                                                                                                                                 'копию. '
                                                                                                                                                 'Следуйте '
                                                                                                                                                 'инструкции '
                                                                                                                                                 'по '
                                                                                                                                                 'восстановлению '
                                                                                                                                                 'исходной '
                                                                                                                                                 'версии.'),
 'The launcher could not save the update review. Check the launcher data folder and retry. The update has not started.': ('启动器无法保存更新检查记录。请检查启动器数据文件夹后重试。更新尚未开始。',
                                                                                                                          'ランチャーは更新の確認記録を保存できませんでした。データフォルダーを確認して再試行してください。更新は開始されていません。',
                                                                                                                          '런처가 '
                                                                                                                          '업데이트 '
                                                                                                                          '검토 '
                                                                                                                          '기록을 '
                                                                                                                          '저장하지 '
                                                                                                                          '못했습니다. '
                                                                                                                          '런처 '
                                                                                                                          '데이터 '
                                                                                                                          '폴더를 '
                                                                                                                          '확인하고 '
                                                                                                                          '다시 '
                                                                                                                          '시도하세요. '
                                                                                                                          '업데이트는 '
                                                                                                                          '시작되지 '
                                                                                                                          '않았습니다.',
                                                                                                                          'Le '
                                                                                                                          'lanceur '
                                                                                                                          'n’a '
                                                                                                                          'pas '
                                                                                                                          'pu '
                                                                                                                          'enregistrer '
                                                                                                                          'la '
                                                                                                                          'vérification. '
                                                                                                                          'Vérifiez '
                                                                                                                          'son '
                                                                                                                          'dossier '
                                                                                                                          'de '
                                                                                                                          'données '
                                                                                                                          'et '
                                                                                                                          'réessayez. '
                                                                                                                          'La '
                                                                                                                          'mise '
                                                                                                                          'à '
                                                                                                                          'jour '
                                                                                                                          'n’a '
                                                                                                                          'pas '
                                                                                                                          'démarré.',
                                                                                                                          'Der '
                                                                                                                          'Launcher '
                                                                                                                          'konnte '
                                                                                                                          'die '
                                                                                                                          'Prüfung '
                                                                                                                          'nicht '
                                                                                                                          'speichern. '
                                                                                                                          'Prüfe '
                                                                                                                          'seinen '
                                                                                                                          'Datenordner '
                                                                                                                          'und '
                                                                                                                          'versuche '
                                                                                                                          'es '
                                                                                                                          'erneut. '
                                                                                                                          'Das '
                                                                                                                          'Update '
                                                                                                                          'wurde '
                                                                                                                          'noch '
                                                                                                                          'nicht '
                                                                                                                          'gestartet.',
                                                                                                                          'De '
                                                                                                                          'launcher '
                                                                                                                          'kon '
                                                                                                                          'de '
                                                                                                                          'updatecontrole '
                                                                                                                          'niet '
                                                                                                                          'opslaan. '
                                                                                                                          'Controleer '
                                                                                                                          'de '
                                                                                                                          'gegevensmap '
                                                                                                                          'en '
                                                                                                                          'probeer '
                                                                                                                          'het '
                                                                                                                          'opnieuw. '
                                                                                                                          'De '
                                                                                                                          'update '
                                                                                                                          'is '
                                                                                                                          'nog '
                                                                                                                          'niet '
                                                                                                                          'gestart.',
                                                                                                                          'Лаунчер '
                                                                                                                          'не '
                                                                                                                          'смог '
                                                                                                                          'сохранить '
                                                                                                                          'результаты '
                                                                                                                          'проверки. '
                                                                                                                          'Проверьте '
                                                                                                                          'папку '
                                                                                                                          'данных '
                                                                                                                          'лаунчера '
                                                                                                                          'и '
                                                                                                                          'повторите '
                                                                                                                          'попытку. '
                                                                                                                          'Обновление '
                                                                                                                          'не '
                                                                                                                          'началось.'),
 'The reviewed Living Universe files changed or could not be verified. Choose the original archive and review it again before continuing.': ('已检查的 '
                                                                                                                                             'Living '
                                                                                                                                             'Universe '
                                                                                                                                             '文件已更改或无法验证。请重新选择并检查原始压缩包后再继续。',
                                                                                                                                             '確認済みの '
                                                                                                                                             'Living '
                                                                                                                                             'Universe '
                                                                                                                                             'ファイルが変更されたか、検証できません。元のアーカイブを選び、再確認してから続けてください。',
                                                                                                                                             '검토한 '
                                                                                                                                             'Living '
                                                                                                                                             'Universe '
                                                                                                                                             '파일이 '
                                                                                                                                             '변경되었거나 '
                                                                                                                                             '확인할 '
                                                                                                                                             '수 '
                                                                                                                                             '없습니다. '
                                                                                                                                             '원본 '
                                                                                                                                             '압축 '
                                                                                                                                             '파일을 '
                                                                                                                                             '다시 '
                                                                                                                                             '선택하고 '
                                                                                                                                             '검토한 '
                                                                                                                                             '후 '
                                                                                                                                             '계속하세요.',
                                                                                                                                             'Les '
                                                                                                                                             'fichiers '
                                                                                                                                             'Living '
                                                                                                                                             'Universe '
                                                                                                                                             'ont '
                                                                                                                                             'changé '
                                                                                                                                             'ou '
                                                                                                                                             'n’ont '
                                                                                                                                             'pas '
                                                                                                                                             'pu '
                                                                                                                                             'être '
                                                                                                                                             'vérifiés. '
                                                                                                                                             'Sélectionnez '
                                                                                                                                             'et '
                                                                                                                                             'vérifiez '
                                                                                                                                             'de '
                                                                                                                                             'nouveau '
                                                                                                                                             'l’archive '
                                                                                                                                             'd’origine '
                                                                                                                                             'avant '
                                                                                                                                             'de '
                                                                                                                                             'continuer.',
                                                                                                                                             'Die '
                                                                                                                                             'geprüften '
                                                                                                                                             'Living '
                                                                                                                                             'Universe-Dateien '
                                                                                                                                             'wurden '
                                                                                                                                             'geändert '
                                                                                                                                             'oder '
                                                                                                                                             'lassen '
                                                                                                                                             'sich '
                                                                                                                                             'nicht '
                                                                                                                                             'verifizieren. '
                                                                                                                                             'Wähle '
                                                                                                                                             'vor '
                                                                                                                                             'dem '
                                                                                                                                             'Fortfahren '
                                                                                                                                             'das '
                                                                                                                                             'Originalarchiv '
                                                                                                                                             'und '
                                                                                                                                             'prüfe '
                                                                                                                                             'es '
                                                                                                                                             'erneut.',
                                                                                                                                             'De '
                                                                                                                                             'gecontroleerde '
                                                                                                                                             'Living '
                                                                                                                                             'Universe-bestanden '
                                                                                                                                             'zijn '
                                                                                                                                             'gewijzigd '
                                                                                                                                             'of '
                                                                                                                                             'konden '
                                                                                                                                             'niet '
                                                                                                                                             'worden '
                                                                                                                                             'geverifieerd. '
                                                                                                                                             'Kies '
                                                                                                                                             'en '
                                                                                                                                             'controleer '
                                                                                                                                             'het '
                                                                                                                                             'oorspronkelijke '
                                                                                                                                             'archief '
                                                                                                                                             'opnieuw '
                                                                                                                                             'voordat '
                                                                                                                                             'je '
                                                                                                                                             'verdergaat.',
                                                                                                                                             'Проверенные '
                                                                                                                                             'файлы '
                                                                                                                                             'Living '
                                                                                                                                             'Universe '
                                                                                                                                             'изменились '
                                                                                                                                             'или '
                                                                                                                                             'не '
                                                                                                                                             'прошли '
                                                                                                                                             'проверку. '
                                                                                                                                             'Перед '
                                                                                                                                             'продолжением '
                                                                                                                                             'выберите '
                                                                                                                                             'и '
                                                                                                                                             'снова '
                                                                                                                                             'проверьте '
                                                                                                                                             'исходный '
                                                                                                                                             'архив.'),
 'The Docker update review changed. Both worlds were kept.': ('Docker 更新检查记录已更改。两个世界均已保留。',
                                                              'Docker 更新の確認記録が変わりました。両方のワールドを保持しています。',
                                                              'Docker 업데이트 검토 기록이 변경되었습니다. 두 월드 모두 보관했습니다.',
                                                              'Les données de vérification de la mise à jour Docker '
                                                              'ont changé. Les deux mondes ont été conservés.',
                                                              'Die Docker-Updateprüfung hat sich geändert. Beide '
                                                              'Welten bleiben erhalten.',
                                                              'De controle van de Docker-update is gewijzigd. Beide '
                                                              'werelden zijn bewaard.',
                                                              'Данные проверки обновления Docker изменились. Оба мира '
                                                              'сохранены.'),
 'The Docker configuration, certificates or installation files changed during the update. Both worlds were kept. Restore the reviewed files before activating this copy.': ('Docker '
                                                                                                                                                                            '配置、证书或安装文件在更新期间发生变化。两个世界均已保留。激活此副本前，请还原已检查的文件。',
                                                                                                                                                                            '更新中に '
                                                                                                                                                                            'Docker '
                                                                                                                                                                            'の設定、証明書またはインストールファイルが変わりました。両方のワールドを保持しています。コピーを有効にする前に確認済みのファイルを復元してください。',
                                                                                                                                                                            '업데이트 '
                                                                                                                                                                            '중 '
                                                                                                                                                                            'Docker '
                                                                                                                                                                            '설정, '
                                                                                                                                                                            '인증서 '
                                                                                                                                                                            '또는 '
                                                                                                                                                                            '설치 '
                                                                                                                                                                            '파일이 '
                                                                                                                                                                            '변경되었습니다. '
                                                                                                                                                                            '두 '
                                                                                                                                                                            '월드 '
                                                                                                                                                                            '모두 '
                                                                                                                                                                            '보관했습니다. '
                                                                                                                                                                            '이 '
                                                                                                                                                                            '복사본을 '
                                                                                                                                                                            '활성화하기 '
                                                                                                                                                                            '전에 '
                                                                                                                                                                            '검토한 '
                                                                                                                                                                            '파일을 '
                                                                                                                                                                            '복원하세요.',
                                                                                                                                                                            'La '
                                                                                                                                                                            'configuration '
                                                                                                                                                                            'Docker, '
                                                                                                                                                                            'les '
                                                                                                                                                                            'certificats '
                                                                                                                                                                            'ou '
                                                                                                                                                                            'les '
                                                                                                                                                                            'fichiers '
                                                                                                                                                                            'd’installation '
                                                                                                                                                                            'ont '
                                                                                                                                                                            'changé '
                                                                                                                                                                            'pendant '
                                                                                                                                                                            'la '
                                                                                                                                                                            'mise '
                                                                                                                                                                            'à '
                                                                                                                                                                            'jour. '
                                                                                                                                                                            'Les '
                                                                                                                                                                            'deux '
                                                                                                                                                                            'mondes '
                                                                                                                                                                            'sont '
                                                                                                                                                                            'conservés. '
                                                                                                                                                                            'Restaurez '
                                                                                                                                                                            'les '
                                                                                                                                                                            'fichiers '
                                                                                                                                                                            'vérifiés '
                                                                                                                                                                            'avant '
                                                                                                                                                                            'd’activer '
                                                                                                                                                                            'cette '
                                                                                                                                                                            'copie.',
                                                                                                                                                                            'Docker-Konfiguration, '
                                                                                                                                                                            'Zertifikate '
                                                                                                                                                                            'oder '
                                                                                                                                                                            'Installationsdateien '
                                                                                                                                                                            'haben '
                                                                                                                                                                            'sich '
                                                                                                                                                                            'während '
                                                                                                                                                                            'des '
                                                                                                                                                                            'Updates '
                                                                                                                                                                            'geändert. '
                                                                                                                                                                            'Beide '
                                                                                                                                                                            'Welten '
                                                                                                                                                                            'bleiben '
                                                                                                                                                                            'erhalten. '
                                                                                                                                                                            'Stelle '
                                                                                                                                                                            'vor '
                                                                                                                                                                            'der '
                                                                                                                                                                            'Aktivierung '
                                                                                                                                                                            'die '
                                                                                                                                                                            'geprüften '
                                                                                                                                                                            'Dateien '
                                                                                                                                                                            'wieder '
                                                                                                                                                                            'her.',
                                                                                                                                                                            'De '
                                                                                                                                                                            'Docker-configuratie, '
                                                                                                                                                                            'certificaten '
                                                                                                                                                                            'of '
                                                                                                                                                                            'installatiebestanden '
                                                                                                                                                                            'zijn '
                                                                                                                                                                            'tijdens '
                                                                                                                                                                            'de '
                                                                                                                                                                            'update '
                                                                                                                                                                            'gewijzigd. '
                                                                                                                                                                            'Beide '
                                                                                                                                                                            'werelden '
                                                                                                                                                                            'zijn '
                                                                                                                                                                            'bewaard. '
                                                                                                                                                                            'Herstel '
                                                                                                                                                                            'de '
                                                                                                                                                                            'gecontroleerde '
                                                                                                                                                                            'bestanden '
                                                                                                                                                                            'voordat '
                                                                                                                                                                            'je '
                                                                                                                                                                            'deze '
                                                                                                                                                                            'kopie '
                                                                                                                                                                            'activeert.',
                                                                                                                                                                            'Во '
                                                                                                                                                                            'время '
                                                                                                                                                                            'обновления '
                                                                                                                                                                            'изменились '
                                                                                                                                                                            'настройки '
                                                                                                                                                                            'Docker, '
                                                                                                                                                                            'сертификаты '
                                                                                                                                                                            'или '
                                                                                                                                                                            'файлы '
                                                                                                                                                                            'установки. '
                                                                                                                                                                            'Оба '
                                                                                                                                                                            'мира '
                                                                                                                                                                            'сохранены. '
                                                                                                                                                                            'Перед '
                                                                                                                                                                            'активацией '
                                                                                                                                                                            'копии '
                                                                                                                                                                            'восстановите '
                                                                                                                                                                            'проверенные '
                                                                                                                                                                            'файлы.'),
 'This older Docker update has no record of the reviewed configuration and certificates. Both worlds were kept. Keep the original installation and review the update again.': ('此旧版 '
                                                                                                                                                                               'Docker '
                                                                                                                                                                               '更新缺少已检查的配置和证书记录。两个世界均已保留。请保留原始安装并重新检查更新。',
                                                                                                                                                                               'この旧 '
                                                                                                                                                                               'Docker '
                                                                                                                                                                               '更新には確認済みの設定と証明書の記録がありません。両方のワールドを保持しています。元のインストールを残し、更新内容を再確認してください。',
                                                                                                                                                                               '이전 '
                                                                                                                                                                               'Docker '
                                                                                                                                                                               '업데이트에 '
                                                                                                                                                                               '검토한 '
                                                                                                                                                                               '설정과 '
                                                                                                                                                                               '인증서 '
                                                                                                                                                                               '기록이 '
                                                                                                                                                                               '없습니다. '
                                                                                                                                                                               '두 '
                                                                                                                                                                               '월드 '
                                                                                                                                                                               '모두 '
                                                                                                                                                                               '보관했습니다. '
                                                                                                                                                                               '원래 '
                                                                                                                                                                               '설치 '
                                                                                                                                                                               '폴더를 '
                                                                                                                                                                               '보관하고 '
                                                                                                                                                                               '업데이트를 '
                                                                                                                                                                               '다시 '
                                                                                                                                                                               '검토하세요.',
                                                                                                                                                                               'Cette '
                                                                                                                                                                               'ancienne '
                                                                                                                                                                               'mise '
                                                                                                                                                                               'à '
                                                                                                                                                                               'jour '
                                                                                                                                                                               'Docker '
                                                                                                                                                                               'ne '
                                                                                                                                                                               'contient '
                                                                                                                                                                               'aucune '
                                                                                                                                                                               'trace '
                                                                                                                                                                               'de '
                                                                                                                                                                               'la '
                                                                                                                                                                               'configuration '
                                                                                                                                                                               'et '
                                                                                                                                                                               'des '
                                                                                                                                                                               'certificats '
                                                                                                                                                                               'vérifiés. '
                                                                                                                                                                               'Les '
                                                                                                                                                                               'deux '
                                                                                                                                                                               'mondes '
                                                                                                                                                                               'sont '
                                                                                                                                                                               'conservés. '
                                                                                                                                                                               'Gardez '
                                                                                                                                                                               'l’installation '
                                                                                                                                                                               'd’origine '
                                                                                                                                                                               'et '
                                                                                                                                                                               'réexaminez '
                                                                                                                                                                               'la '
                                                                                                                                                                               'mise '
                                                                                                                                                                               'à '
                                                                                                                                                                               'jour.',
                                                                                                                                                                               'Für '
                                                                                                                                                                               'dieses '
                                                                                                                                                                               'ältere '
                                                                                                                                                                               'Docker-Update '
                                                                                                                                                                               'fehlen '
                                                                                                                                                                               'die '
                                                                                                                                                                               'Prüfdaten '
                                                                                                                                                                               'für '
                                                                                                                                                                               'Konfiguration '
                                                                                                                                                                               'und '
                                                                                                                                                                               'Zertifikate. '
                                                                                                                                                                               'Beide '
                                                                                                                                                                               'Welten '
                                                                                                                                                                               'bleiben '
                                                                                                                                                                               'erhalten. '
                                                                                                                                                                               'Behalte '
                                                                                                                                                                               'die '
                                                                                                                                                                               'ursprüngliche '
                                                                                                                                                                               'Installation '
                                                                                                                                                                               'und '
                                                                                                                                                                               'prüfe '
                                                                                                                                                                               'das '
                                                                                                                                                                               'Update '
                                                                                                                                                                               'erneut.',
                                                                                                                                                                               'Bij '
                                                                                                                                                                               'deze '
                                                                                                                                                                               'oudere '
                                                                                                                                                                               'Docker-update '
                                                                                                                                                                               'ontbreekt '
                                                                                                                                                                               'de '
                                                                                                                                                                               'registratie '
                                                                                                                                                                               'van '
                                                                                                                                                                               'de '
                                                                                                                                                                               'gecontroleerde '
                                                                                                                                                                               'configuratie '
                                                                                                                                                                               'en '
                                                                                                                                                                               'certificaten. '
                                                                                                                                                                               'Beide '
                                                                                                                                                                               'werelden '
                                                                                                                                                                               'zijn '
                                                                                                                                                                               'bewaard. '
                                                                                                                                                                               'Bewaar '
                                                                                                                                                                               'de '
                                                                                                                                                                               'oorspronkelijke '
                                                                                                                                                                               'installatie '
                                                                                                                                                                               'en '
                                                                                                                                                                               'controleer '
                                                                                                                                                                               'de '
                                                                                                                                                                               'update '
                                                                                                                                                                               'opnieuw.',
                                                                                                                                                                               'У '
                                                                                                                                                                               'этого '
                                                                                                                                                                               'старого '
                                                                                                                                                                               'обновления '
                                                                                                                                                                               'Docker '
                                                                                                                                                                               'нет '
                                                                                                                                                                               'записи '
                                                                                                                                                                               'о '
                                                                                                                                                                               'проверенной '
                                                                                                                                                                               'конфигурации '
                                                                                                                                                                               'и '
                                                                                                                                                                               'сертификатах. '
                                                                                                                                                                               'Оба '
                                                                                                                                                                               'мира '
                                                                                                                                                                               'сохранены. '
                                                                                                                                                                               'Сохраните '
                                                                                                                                                                               'исходную '
                                                                                                                                                                               'установку '
                                                                                                                                                                               'и '
                                                                                                                                                                               'снова '
                                                                                                                                                                               'проверьте '
                                                                                                                                                                               'обновление.'),
 'The installation selection changed during the update. The current profile was kept.': ('更新期间选择的安装已更改。已保留当前配置。',
                                                                                         '更新中にインストール先の選択が変わりました。現在のプロファイルを保持しています。',
                                                                                         '업데이트 중 선택한 설치가 변경되었습니다. 현재 '
                                                                                         '프로필은 유지했습니다.',
                                                                                         'La sélection de '
                                                                                         'l’installation a changé '
                                                                                         'pendant la mise à jour. Le '
                                                                                         'profil actuel a été '
                                                                                         'conservé.',
                                                                                         'Die Installationsauswahl hat '
                                                                                         'sich während des Updates '
                                                                                         'geändert. Das aktuelle '
                                                                                         'Profil bleibt erhalten.',
                                                                                         'De geselecteerde installatie '
                                                                                         'is tijdens de update '
                                                                                         'gewijzigd. Het huidige '
                                                                                         'profiel is behouden.',
                                                                                         'Во время обновления '
                                                                                         'выбранная установка '
                                                                                         'изменилась. Текущий профиль '
                                                                                         'сохранён.'),
 'The saved Docker update no longer matches the verified candidate. Both worlds were kept.': ('已保存的 Docker '
                                                                                              '更新与已验证的副本不再匹配。两个世界均已保留。',
                                                                                              '保存された Docker '
                                                                                              '更新が検証済みの候補と一致しません。両方のワールドを保持しています。',
                                                                                              '저장된 Docker 업데이트가 검증한 '
                                                                                              '버전과 일치하지 않습니다. 두 월드 모두 '
                                                                                              '보관했습니다.',
                                                                                              'La mise à jour Docker '
                                                                                              'enregistrée diffère de '
                                                                                              'la version vérifiée. '
                                                                                              'Les deux mondes ont été '
                                                                                              'conservés.',
                                                                                              'Das gespeicherte '
                                                                                              'Docker-Update stimmt '
                                                                                              'nicht mehr mit der '
                                                                                              'geprüften Version '
                                                                                              'überein. Beide Welten '
                                                                                              'bleiben erhalten.',
                                                                                              'De opgeslagen '
                                                                                              'Docker-update komt niet '
                                                                                              'meer overeen met de '
                                                                                              'gecontroleerde versie. '
                                                                                              'Beide werelden zijn '
                                                                                              'bewaard.',
                                                                                              'Сохранённое обновление '
                                                                                              'Docker не соответствует '
                                                                                              'проверенной версии. Оба '
                                                                                              'мира сохранены.'),
 'Game and Market passed their startup checks. The previous world is available for rollback.': ('游戏和市场服务已通过启动检查。可回滚到原来的世界。',
                                                                                                'ゲームとマーケットの起動確認に成功しました。以前のワールドに戻せます。',
                                                                                                '게임과 마켓이 시작 검사를 '
                                                                                                '통과했습니다. 이전 월드로 되돌릴 수 '
                                                                                                '있습니다.',
                                                                                                'Le jeu et le marché '
                                                                                                'ont réussi les tests '
                                                                                                'de démarrage. Vous '
                                                                                                'pouvez revenir au '
                                                                                                'monde précédent.',
                                                                                                'Spielserver und Markt '
                                                                                                'haben die '
                                                                                                'Startprüfung '
                                                                                                'bestanden. Du kannst '
                                                                                                'zur vorherigen Welt '
                                                                                                'zurückkehren.',
                                                                                                'Game en Markt zijn '
                                                                                                'door de '
                                                                                                'opstartcontrole '
                                                                                                'gekomen. Je kunt '
                                                                                                'terug naar de vorige '
                                                                                                'wereld.',
                                                                                                'Игра и рынок прошли '
                                                                                                'проверку запуска. '
                                                                                                'Можно вернуться к '
                                                                                                'предыдущему миру.'),
 'The previous world and its market are selected.': ('已选择以前的世界及其市场。',
                                                     '以前のワールドとマーケットが選択されました。',
                                                     '이전 월드와 해당 마켓을 선택했습니다.',
                                                     'Le monde précédent et son marché sont sélectionnés.',
                                                     'Die vorherige Welt und ihr Markt sind ausgewählt.',
                                                     'De vorige wereld en de bijbehorende markt zijn geselecteerd.',
                                                     'Выбраны предыдущий мир и его рынок.'),
 'Select the LU recovery archive': ('选择 LU 恢复压缩包',
                                    'LU 復旧用のアーカイブを選択',
                                    'LU 복구용 압축 파일 선택',
                                    'Sélectionner l’archive de récupération LU',
                                    'LU-Wiederherstellungsarchiv auswählen',
                                    'LU-herstelarchief kiezen',
                                    'Выберите архив восстановления LU'),
 'Choose the same LU archive that was used for the interrupted update.': ('请选择中断更新时使用的同一个 LU 压缩包。',
                                                                          '中断した更新に使用したものと同じ LU アーカイブを選択してください。',
                                                                          '중단된 업데이트에 사용한 것과 동일한 LU 압축 파일을 선택하세요.',
                                                                          'Choisissez l’archive LU utilisée pour la '
                                                                          'mise à jour interrompue.',
                                                                          'Wähle dasselbe LU-Archiv wie beim '
                                                                          'unterbrochenen Update.',
                                                                          'Kies hetzelfde LU-archief als bij de '
                                                                          'onderbroken update.',
                                                                          'Выберите тот же архив LU, который '
                                                                          'использовался при прерванном обновлении.'),
 'An interrupted operation may still need the previous files.': ('中断的操作可能仍需要原来的文件。',
                                                                 '中断した操作に以前のファイルが必要な場合があります。',
                                                                 '중단된 작업에 이전 파일이 여전히 필요할 수 있습니다.',
                                                                 'L’opération interrompue peut encore nécessiter les '
                                                                 'fichiers précédents.',
                                                                 'Der unterbrochene Vorgang benötigt möglicherweise '
                                                                 'noch die bisherigen Dateien.',
                                                                 'De onderbroken actie heeft de vorige bestanden '
                                                                 'mogelijk nog nodig.',
                                                                 'Для прерванной операции ещё могут понадобиться '
                                                                 'предыдущие файлы.'),
 'Select Recover again and choose the original LU archive.': ('请再次选择“恢复”，然后选择原始 LU 压缩包。',
                                                              'もう一度「復旧」を選び、元の LU アーカイブを選択してください。',
                                                              '복구를 다시 선택한 다음 원본 LU 압축 파일을 선택하세요.',
                                                              'Relancez la récupération et choisissez l’archive LU '
                                                              'd’origine.',
                                                              'Wähle erneut „Wiederherstellen“ und dann das '
                                                              'ursprüngliche LU-Archiv.',
                                                              'Kies opnieuw Herstellen en selecteer het '
                                                              'oorspronkelijke LU-archief.',
                                                              'Снова выберите восстановление и укажите исходный архив '
                                                              'LU.'),
 'The launcher kept these temporary folders. Check them before removing any files.': ('启动器保留了以下临时文件夹。请先检查内容再删除文件。',
                                                                                      'ランチャーは以下の一時フォルダーを保持しました。ファイルを削除する前に内容を確認してください。',
                                                                                      '런처가 다음 임시 폴더를 보관했습니다. 파일을 삭제하기 '
                                                                                      '전에 내용을 확인하세요.',
                                                                                      'Le lanceur a conservé ces '
                                                                                      'dossiers temporaires. '
                                                                                      'Vérifiez-les avant de supprimer '
                                                                                      'des fichiers.',
                                                                                      'Der Launcher hat diese '
                                                                                      'temporären Ordner behalten. '
                                                                                      'Prüfe sie, bevor du Dateien '
                                                                                      'löschst.',
                                                                                      'De launcher heeft deze '
                                                                                      'tijdelijke mappen bewaard. '
                                                                                      'Controleer ze voordat je '
                                                                                      'bestanden verwijdert.',
                                                                                      'Лаунчер сохранил эти временные '
                                                                                      'папки. Проверьте их перед '
                                                                                      'удалением файлов.'),
 'The temporary folder no longer matches this review.': ('临时文件夹与此次检查记录不再匹配。',
                                                         '一時フォルダーが確認記録と一致しません。',
                                                         '임시 폴더가 검토 기록과 일치하지 않습니다.',
                                                         'Le dossier temporaire ne correspond plus à cette '
                                                         'vérification.',
                                                         'Der temporäre Ordner stimmt nicht mehr mit der Prüfung '
                                                         'überein.',
                                                         'De tijdelijke map komt niet meer overeen met deze controle.',
                                                         'Временная папка больше не соответствует данным проверки.'),
 'The temporary update folder changed. Check the files before removing anything.': ('临时更新文件夹已更改。删除前请先检查文件。',
                                                                                    '更新用の一時フォルダーが変更されました。削除する前にファイルを確認してください。',
                                                                                    '임시 업데이트 폴더가 변경되었습니다. 삭제하기 전에 파일을 '
                                                                                    '확인하세요.',
                                                                                    'Le dossier temporaire de mise à '
                                                                                    'jour a changé. Vérifiez les '
                                                                                    'fichiers avant toute suppression.',
                                                                                    'Der temporäre Update-Ordner hat '
                                                                                    'sich geändert. Prüfe die Dateien, '
                                                                                    'bevor du etwas löschst.',
                                                                                    'De tijdelijke updatemap is '
                                                                                    'gewijzigd. Controleer de '
                                                                                    'bestanden voordat je iets '
                                                                                    'verwijdert.',
                                                                                    'Временная папка обновления '
                                                                                    'изменилась. Проверьте файлы, '
                                                                                    'прежде чем что-либо удалять.'),
 'The LU tool refused this operation.': ('LU 工具拒绝了此操作。',
                                         'LU ツールが操作を拒否しました。',
                                         'LU 도구가 작업을 거부했습니다.',
                                         'L’outil LU a refusé cette opération.',
                                         'Das LU-Tool hat diesen Vorgang abgelehnt.',
                                         'De LU-tool heeft deze actie geweigerd.',
                                         'Утилита LU отклонила операцию.'),
 'The LU tool reported a failure.': ('LU 工具报告了错误。',
                                     'LU ツールがエラーを報告しました。',
                                     'LU 도구가 실패를 보고했습니다.',
                                     'L’outil LU a signalé un échec.',
                                     'Das LU-Tool hat einen Fehler gemeldet.',
                                     'De LU-tool meldde een fout.',
                                     'Утилита LU сообщила об ошибке.'),
 'Recovery is still pending. Check the LU update log before starting the server.': ('恢复尚未完成。启动服务器前请查看 LU 更新日志。',
                                                                                    '復旧が完了していません。サーバーを起動する前に LU '
                                                                                    '更新ログを確認してください。',
                                                                                    '복구가 완료되지 않았습니다. 서버 시작 전에 LU 업데이트 '
                                                                                    '로그를 확인하세요.',
                                                                                    'La récupération est en attente. '
                                                                                    'Consultez le journal de mise à '
                                                                                    'jour LU avant de démarrer le '
                                                                                    'serveur.',
                                                                                    'Die Wiederherstellung steht noch '
                                                                                    'aus. Prüfe vor dem Serverstart '
                                                                                    'das LU-Updateprotokoll.',
                                                                                    'Het herstel is nog niet afgerond. '
                                                                                    'Controleer het LU-updatelogboek '
                                                                                    'voordat je de server start.',
                                                                                    'Восстановление не завершено. '
                                                                                    'Перед запуском сервера проверьте '
                                                                                    'журнал обновления LU.'),
 'Checking installed update': ('正在检查已安装的更新',
                               '適用済みの更新を確認中',
                               '설치된 업데이트 확인 중',
                               'Vérification de la mise à jour installée',
                               'Installiertes Update wird geprüft',
                               'Geïnstalleerde update controleren',
                               'Проверка установленного обновления'),
 'Refresh first-start status': ('刷新首次启动状态',
                                '初回起動の状態を更新',
                                '최초 시작 상태 새로 고침',
                                'Actualiser le premier démarrage',
                                'Erststartstatus aktualisieren',
                                'Status eerste start vernieuwen',
                                'Обновить статус первого запуска'),
 'Reading the installed LU tool’s status…': ('正在读取已安装的 LU 工具状态…',
                                             'インストール済み LU ツールの状態を確認中…',
                                             '설치된 LU 도구 상태 확인 중…',
                                             'Lecture de l’état de l’outil LU installé…',
                                             'Status des installierten LU-Tools wird gelesen…',
                                             'Status van geïnstalleerde LU-tool ophalen…',
                                             'Чтение статуса установленной утилиты LU…'),
 'First-start status is unavailable.': ('无法获取首次启动状态。',
                                        '初回起動の状態を取得できません。',
                                        '최초 시작 상태를 확인할 수 없습니다.',
                                        'État du premier démarrage indisponible.',
                                        'Der Erststartstatus ist nicht verfügbar.',
                                        'De status van de eerste start is niet beschikbaar.',
                                        'Статус первого запуска недоступен.'),
 'Recover the interrupted LU operation first.': ('请先恢复中断的 LU 操作。',
                                                 '先に中断した LU 操作を復旧してください。',
                                                 '먼저 중단된 LU 작업을 복구하세요.',
                                                 'Récupérez d’abord l’opération LU interrompue.',
                                                 'Stelle zuerst den unterbrochenen LU-Vorgang wieder her.',
                                                 'Herstel eerst de onderbroken LU-actie.',
                                                 'Сначала восстановите прерванную операцию LU.'),
 'First start is confirmed. Retry confirmation to finish backup cleanup.': ('首次启动已确认。请再次确认以完成备份清理。',
                                                                            '初回起動は確認済みです。バックアップの整理を完了するため、もう一度確認してください。',
                                                                            '최초 시작을 확인했습니다. 백업 정리를 마치려면 다시 확인하세요.',
                                                                            'Premier démarrage confirmé. Confirmez à '
                                                                            'nouveau pour terminer le nettoyage des '
                                                                            'sauvegardes.',
                                                                            'Erster Start bestätigt. Bestätige erneut, '
                                                                            'um die Bereinigung der Sicherungen '
                                                                            'abzuschließen.',
                                                                            'Eerste start bevestigd. Bevestig opnieuw '
                                                                            'om het opruimen van de back-ups af te '
                                                                            'ronden.',
                                                                            'Первый запуск подтверждён. Повторите '
                                                                            'подтверждение, чтобы завершить очистку '
                                                                            'резервных копий.'),
 'First start is verified. You can now confirm the update.': ('首次启动已通过验证。现在可以确认更新。',
                                                              '初回起動の検証が完了しました。更新を確定できます。',
                                                              '최초 시작 검증이 끝났습니다. 이제 업데이트를 확정할 수 있습니다.',
                                                              'Premier démarrage vérifié. Vous pouvez confirmer la '
                                                              'mise à jour.',
                                                              'Erster Start geprüft. Du kannst das Update jetzt '
                                                              'bestätigen.',
                                                              'Eerste start geverifieerd. Je kunt de update nu '
                                                              'bevestigen.',
                                                              'Первый запуск проверен. Теперь можно подтвердить '
                                                              'обновление.'),
 'Waiting for a verified first start.': ('正在等待首次启动验证。',
                                         '初回起動の検証待ちです。',
                                         '최초 시작 검증을 기다리는 중입니다.',
                                         'En attente de la vérification du premier démarrage.',
                                         'Warten auf die Prüfung des ersten Starts.',
                                         'Wachten op verificatie van de eerste start.',
                                         'Ожидание проверки первого запуска.'),
 'No update is waiting for first-start confirmation.': ('没有等待首次启动确认的更新。',
                                                        '初回起動の確認待ちの更新はありません。',
                                                        '최초 시작 확인을 기다리는 업데이트가 없습니다.',
                                                        'Aucune mise à jour n’attend la confirmation du premier '
                                                        'démarrage.',
                                                        'Kein Update wartet auf die Bestätigung des ersten Starts.',
                                                        'Geen enkele update wacht op bevestiging van de eerste start.',
                                                        'Нет обновлений, ожидающих подтверждения первого запуска.'),
 'Pending backup': ('待处理的备份',
                    '保留中のバックアップ',
                    '대기 중인 백업',
                    'Sauvegarde en attente',
                    'Ausstehende Sicherung',
                    'Openstaande back-up',
                    'Ожидающая резервная копия'),
 'The LU tool reports that Market needs a build. Run Prepare/Verify Runtime Compatibility in Linux Setup.': ('LU '
                                                                                                             '工具提示需要构建市场服务。请在 '
                                                                                                             'Linux '
                                                                                                             'Setup '
                                                                                                             '中运行 '
                                                                                                             'Prepare/Verify '
                                                                                                             'Runtime '
                                                                                                             'Compatibility。',
                                                                                                             'LU '
                                                                                                             'ツールによるとマーケットのビルドが必要です。Linux '
                                                                                                             'Setup で '
                                                                                                             'Prepare/Verify '
                                                                                                             'Runtime '
                                                                                                             'Compatibility '
                                                                                                             'を実行してください。',
                                                                                                             'LU 도구에 '
                                                                                                             '따르면 마켓 '
                                                                                                             '빌드가 '
                                                                                                             '필요합니다. '
                                                                                                             'Linux '
                                                                                                             'Setup에서 '
                                                                                                             'Prepare/Verify '
                                                                                                             'Runtime '
                                                                                                             'Compatibility를 '
                                                                                                             '실행하세요.',
                                                                                                             'L’outil '
                                                                                                             'LU '
                                                                                                             'demande '
                                                                                                             'de '
                                                                                                             'compiler '
                                                                                                             'le '
                                                                                                             'marché. '
                                                                                                             'Lancez '
                                                                                                             'Prepare/Verify '
                                                                                                             'Runtime '
                                                                                                             'Compatibility '
                                                                                                             'dans '
                                                                                                             'Linux '
                                                                                                             'Setup.',
                                                                                                             'Laut '
                                                                                                             'LU-Tool '
                                                                                                             'muss der '
                                                                                                             'Markt '
                                                                                                             'kompiliert '
                                                                                                             'werden. '
                                                                                                             'Führe in '
                                                                                                             'Linux '
                                                                                                             'Setup '
                                                                                                             '„Prepare/Verify '
                                                                                                             'Runtime '
                                                                                                             'Compatibility“ '
                                                                                                             'aus.',
                                                                                                             'Volgens '
                                                                                                             'de '
                                                                                                             'LU-tool '
                                                                                                             'moet '
                                                                                                             'Markt '
                                                                                                             'worden '
                                                                                                             'gecompileerd. '
                                                                                                             'Voer '
                                                                                                             'Prepare/Verify '
                                                                                                             'Runtime '
                                                                                                             'Compatibility '
                                                                                                             'uit in '
                                                                                                             'Linux '
                                                                                                             'Setup.',
                                                                                                             'По '
                                                                                                             'данным '
                                                                                                             'утилиты '
                                                                                                             'LU '
                                                                                                             'требуется '
                                                                                                             'сборка '
                                                                                                             'рынка. '
                                                                                                             'Выполните '
                                                                                                             'Prepare/Verify '
                                                                                                             'Runtime '
                                                                                                             'Compatibility '
                                                                                                             'в Linux '
                                                                                                             'Setup.'),
 'Return to original world…': ('返回原始世界…',
                               '元のワールドに戻る…',
                               '원래 월드로 돌아가기…',
                               'Revenir au monde d’origine…',
                               'Zur ursprünglichen Welt zurückkehren…',
                               'Terug naar de oorspronkelijke wereld…',
                               'Вернуться к исходному миру…'),
 'Return to original world': ('返回原始世界',
                              '元のワールドに戻る',
                              '원래 월드로 돌아가기',
                              'Revenir au monde d’origine',
                              'Zur ursprünglichen Welt zurückkehren',
                              'Terug naar de oorspronkelijke wereld',
                              'Вернуться к исходному миру'),
 'Select the original world and its market again? Both copies will be kept. The interrupted copy will not be used for rollback.': ('要重新选择原始世界及其市场吗？两个副本都会保留。更新中断的副本不会用于回滚。',
                                                                                                                                   '元のワールドとマーケットを再選択しますか？両方のコピーを保持します。更新が中断したコピーはロールバックに使用しません。',
                                                                                                                                   '원래 '
                                                                                                                                   '월드와 '
                                                                                                                                   '해당 '
                                                                                                                                   '마켓을 '
                                                                                                                                   '다시 '
                                                                                                                                   '선택하시겠습니까? '
                                                                                                                                   '두 '
                                                                                                                                   '복사본 '
                                                                                                                                   '모두 '
                                                                                                                                   '보관합니다. '
                                                                                                                                   '업데이트가 '
                                                                                                                                   '중단된 '
                                                                                                                                   '복사본은 '
                                                                                                                                   '롤백에 '
                                                                                                                                   '사용하지 '
                                                                                                                                   '않습니다.',
                                                                                                                                   'Resélectionner '
                                                                                                                                   'le '
                                                                                                                                   'monde '
                                                                                                                                   'd’origine '
                                                                                                                                   'et '
                                                                                                                                   'son '
                                                                                                                                   'marché '
                                                                                                                                   '? '
                                                                                                                                   'Les '
                                                                                                                                   'deux '
                                                                                                                                   'copies '
                                                                                                                                   'seront '
                                                                                                                                   'conservées. '
                                                                                                                                   'La '
                                                                                                                                   'copie '
                                                                                                                                   'interrompue '
                                                                                                                                   'ne '
                                                                                                                                   'servira '
                                                                                                                                   'pas '
                                                                                                                                   'au '
                                                                                                                                   'retour '
                                                                                                                                   'en '
                                                                                                                                   'arrière.',
                                                                                                                                   'Die '
                                                                                                                                   'ursprüngliche '
                                                                                                                                   'Welt '
                                                                                                                                   'und '
                                                                                                                                   'ihren '
                                                                                                                                   'Markt '
                                                                                                                                   'wieder '
                                                                                                                                   'auswählen? '
                                                                                                                                   'Beide '
                                                                                                                                   'Kopien '
                                                                                                                                   'bleiben '
                                                                                                                                   'erhalten. '
                                                                                                                                   'Die '
                                                                                                                                   'unterbrochene '
                                                                                                                                   'Kopie '
                                                                                                                                   'wird '
                                                                                                                                   'nicht '
                                                                                                                                   'zum '
                                                                                                                                   'Zurücksetzen '
                                                                                                                                   'verwendet.',
                                                                                                                                   'De '
                                                                                                                                   'oorspronkelijke '
                                                                                                                                   'wereld '
                                                                                                                                   'en '
                                                                                                                                   'de '
                                                                                                                                   'bijbehorende '
                                                                                                                                   'markt '
                                                                                                                                   'opnieuw '
                                                                                                                                   'selecteren? '
                                                                                                                                   'Beide '
                                                                                                                                   'kopieën '
                                                                                                                                   'blijven '
                                                                                                                                   'bewaard. '
                                                                                                                                   'De '
                                                                                                                                   'onderbroken '
                                                                                                                                   'kopie '
                                                                                                                                   'wordt '
                                                                                                                                   'niet '
                                                                                                                                   'gebruikt '
                                                                                                                                   'om '
                                                                                                                                   'terug '
                                                                                                                                   'te '
                                                                                                                                   'draaien.',
                                                                                                                                   'Снова '
                                                                                                                                   'выбрать '
                                                                                                                                   'исходный '
                                                                                                                                   'мир '
                                                                                                                                   'и '
                                                                                                                                   'его '
                                                                                                                                   'рынок? '
                                                                                                                                   'Обе '
                                                                                                                                   'копии '
                                                                                                                                   'сохранятся. '
                                                                                                                                   'Копия '
                                                                                                                                   'с '
                                                                                                                                   'прерванным '
                                                                                                                                   'обновлением '
                                                                                                                                   'не '
                                                                                                                                   'будет '
                                                                                                                                   'использоваться '
                                                                                                                                   'для '
                                                                                                                                   'отката.'),
 'Checking the original Docker world…': ('正在检查原始 Docker 世界…',
                                         '元の Docker ワールドを確認中…',
                                         '원래 Docker 월드 확인 중…',
                                         'Vérification du monde Docker d’origine…',
                                         'Ursprüngliche Docker-Welt wird geprüft…',
                                         'Oorspronkelijke Docker-wereld controleren…',
                                         'Проверка исходного мира Docker…'),
 'The original world and market are selected. Both copies were kept.': ('已选择原始世界和市场。两个副本均已保留。',
                                                                        '元のワールドとマーケットを選択しました。両方のコピーを保持しています。',
                                                                        '원래 월드와 마켓을 선택했습니다. 두 복사본 모두 보관했습니다.',
                                                                        'Le monde et le marché d’origine sont '
                                                                        'sélectionnés. Les deux copies ont été '
                                                                        'conservées.',
                                                                        'Die ursprüngliche Welt und ihr Markt sind '
                                                                        'ausgewählt. Beide Kopien bleiben erhalten.',
                                                                        'De oorspronkelijke wereld en markt zijn '
                                                                        'geselecteerd. Beide kopieën zijn bewaard.',
                                                                        'Выбраны исходный мир и его рынок. Обе копии '
                                                                        'сохранены.'),
 'The switch is incomplete. You can return to the original world. Both copies will be kept.': ('切换尚未完成。可以返回原始世界。两个副本都会保留。',
                                                                                               '切り替えが完了していません。元のワールドに戻れます。両方のコピーを保持します。',
                                                                                               '전환이 완료되지 않았습니다. 원래 월드로 '
                                                                                               '돌아갈 수 있습니다. 두 복사본 모두 '
                                                                                               '보관합니다.',
                                                                                               'Le changement est '
                                                                                               'incomplet. Vous pouvez '
                                                                                               'revenir au monde '
                                                                                               'd’origine. Les deux '
                                                                                               'copies seront '
                                                                                               'conservées.',
                                                                                               'Der Wechsel ist '
                                                                                               'unvollständig. Du '
                                                                                               'kannst zur '
                                                                                               'ursprünglichen Welt '
                                                                                               'zurückkehren. Beide '
                                                                                               'Kopien bleiben '
                                                                                               'erhalten.',
                                                                                               'De wissel is niet '
                                                                                               'voltooid. Je kunt '
                                                                                               'terug naar de '
                                                                                               'oorspronkelijke '
                                                                                               'wereld. Beide kopieën '
                                                                                               'blijven bewaard.',
                                                                                               'Переключение не '
                                                                                               'завершено. Можно '
                                                                                               'вернуться к исходному '
                                                                                               'миру. Обе копии '
                                                                                               'сохранятся.'),
 'Original world': ('原始世界',
                    '元のワールド',
                    '원래 월드',
                    'Monde d’origine',
                    'Ursprüngliche Welt',
                    'Oorspronkelijke wereld',
                    'Исходный мир'),
 'Interrupted copy': ('更新中断的副本',
                      '更新が中断したコピー',
                      '업데이트가 중단된 복사본',
                      'Copie interrompue',
                      'Unterbrochene Kopie',
                      'Onderbroken kopie',
                      'Копия с прерванным обновлением'),
 'This older update cannot verify the original files against their earlier contents. Review the installation before returning.': ('此旧版更新无法将原始文件与先前的内容进行核对。返回前请检查安装目录。',
                                                                                                                                  'この旧更新では元のファイルを以前の内容と照合できません。戻る前にインストール内容を確認してください。',
                                                                                                                                  '이전 '
                                                                                                                                  '업데이트에서는 '
                                                                                                                                  '원본 '
                                                                                                                                  '파일과 '
                                                                                                                                  '이전 '
                                                                                                                                  '내용을 '
                                                                                                                                  '대조할 '
                                                                                                                                  '수 '
                                                                                                                                  '없습니다. '
                                                                                                                                  '돌아가기 '
                                                                                                                                  '전에 '
                                                                                                                                  '설치 '
                                                                                                                                  '상태를 '
                                                                                                                                  '확인하세요.',
                                                                                                                                  'Cette '
                                                                                                                                  'ancienne '
                                                                                                                                  'mise '
                                                                                                                                  'à '
                                                                                                                                  'jour '
                                                                                                                                  'ne '
                                                                                                                                  'permet '
                                                                                                                                  'pas '
                                                                                                                                  'de '
                                                                                                                                  'comparer '
                                                                                                                                  'les '
                                                                                                                                  'fichiers '
                                                                                                                                  'd’origine '
                                                                                                                                  'à '
                                                                                                                                  'leur '
                                                                                                                                  'contenu '
                                                                                                                                  'précédent. '
                                                                                                                                  'Vérifiez '
                                                                                                                                  'l’installation '
                                                                                                                                  'avant '
                                                                                                                                  'de '
                                                                                                                                  'revenir.',
                                                                                                                                  'Bei '
                                                                                                                                  'diesem '
                                                                                                                                  'älteren '
                                                                                                                                  'Update '
                                                                                                                                  'lassen '
                                                                                                                                  'sich '
                                                                                                                                  'die '
                                                                                                                                  'Originaldateien '
                                                                                                                                  'nicht '
                                                                                                                                  'mit '
                                                                                                                                  'ihrem '
                                                                                                                                  'früheren '
                                                                                                                                  'Inhalt '
                                                                                                                                  'vergleichen. '
                                                                                                                                  'Prüfe '
                                                                                                                                  'vor '
                                                                                                                                  'der '
                                                                                                                                  'Rückkehr '
                                                                                                                                  'die '
                                                                                                                                  'Installation.',
                                                                                                                                  'Bij '
                                                                                                                                  'deze '
                                                                                                                                  'oudere '
                                                                                                                                  'update '
                                                                                                                                  'kunnen '
                                                                                                                                  'de '
                                                                                                                                  'oorspronkelijke '
                                                                                                                                  'bestanden '
                                                                                                                                  'niet '
                                                                                                                                  'met '
                                                                                                                                  'hun '
                                                                                                                                  'eerdere '
                                                                                                                                  'inhoud '
                                                                                                                                  'worden '
                                                                                                                                  'vergeleken. '
                                                                                                                                  'Controleer '
                                                                                                                                  'de '
                                                                                                                                  'installatie '
                                                                                                                                  'voordat '
                                                                                                                                  'je '
                                                                                                                                  'teruggaat.',
                                                                                                                                  'В '
                                                                                                                                  'этом '
                                                                                                                                  'старом '
                                                                                                                                  'обновлении '
                                                                                                                                  'нельзя '
                                                                                                                                  'сравнить '
                                                                                                                                  'исходные '
                                                                                                                                  'файлы '
                                                                                                                                  'с '
                                                                                                                                  'их '
                                                                                                                                  'прежним '
                                                                                                                                  'содержимым. '
                                                                                                                                  'Перед '
                                                                                                                                  'возвратом '
                                                                                                                                  'проверьте '
                                                                                                                                  'установку.'),
 'The original installation has changed. Check its files before returning. Both worlds were kept.': ('原始安装已更改。返回前请检查文件。两个世界均已保留。',
                                                                                                     '元のインストール内容が変わりました。戻る前にファイルを確認してください。両方のワールドを保持しています。',
                                                                                                     '원래 설치 내용이 '
                                                                                                     '변경되었습니다. 돌아가기 전에 '
                                                                                                     '파일을 확인하세요. 두 월드 '
                                                                                                     '모두 보관했습니다.',
                                                                                                     'L’installation '
                                                                                                     'd’origine a '
                                                                                                     'changé. Vérifiez '
                                                                                                     'ses fichiers '
                                                                                                     'avant de '
                                                                                                     'revenir. Les '
                                                                                                     'deux mondes ont '
                                                                                                     'été conservés.',
                                                                                                     'Die '
                                                                                                     'ursprüngliche '
                                                                                                     'Installation hat '
                                                                                                     'sich geändert. '
                                                                                                     'Prüfe vor der '
                                                                                                     'Rückkehr ihre '
                                                                                                     'Dateien. Beide '
                                                                                                     'Welten bleiben '
                                                                                                     'erhalten.',
                                                                                                     'De '
                                                                                                     'oorspronkelijke '
                                                                                                     'installatie is '
                                                                                                     'gewijzigd. '
                                                                                                     'Controleer de '
                                                                                                     'bestanden '
                                                                                                     'voordat je '
                                                                                                     'teruggaat. Beide '
                                                                                                     'werelden zijn '
                                                                                                     'bewaard.',
                                                                                                     'Исходная '
                                                                                                     'установка '
                                                                                                     'изменилась. '
                                                                                                     'Перед возвратом '
                                                                                                     'проверьте её '
                                                                                                     'файлы. Оба мира '
                                                                                                     'сохранены.'),
 'The saved installation no longer matches this update. Both worlds were kept.': ('已保存的安装与此次更新不再匹配。两个世界均已保留。',
                                                                                  '保存されたインストール先がこの更新と一致しません。両方のワールドを保持しています。',
                                                                                  '저장된 설치가 이 업데이트와 더 이상 일치하지 않습니다. 두 '
                                                                                  '월드 모두 보관했습니다.',
                                                                                  'L’installation enregistrée ne '
                                                                                  'correspond plus à cette mise à '
                                                                                  'jour. Les deux mondes ont été '
                                                                                  'conservés.',
                                                                                  'Die gespeicherte Installation passt '
                                                                                  'nicht mehr zu diesem Update. Beide '
                                                                                  'Welten bleiben erhalten.',
                                                                                  'De opgeslagen installatie komt niet '
                                                                                  'meer overeen met deze update. Beide '
                                                                                  'werelden zijn bewaard.',
                                                                                  'Сохранённая установка больше не '
                                                                                  'соответствует этому обновлению. Оба '
                                                                                  'мира сохранены.'),
 'Market rejected the shutdown request.': ('市场服务拒绝了关闭请求。',
                                           'マーケットが停止要求を拒否しました。',
                                           '마켓이 종료 요청을 거부했습니다.',
                                           'Le marché a refusé la demande d’arrêt.',
                                           'Der Markt hat die Stoppanforderung abgelehnt.',
                                           'Markt heeft het stopverzoek geweigerd.',
                                           'Рынок отклонил запрос на остановку.'),
 'Market ownership or image changed.': ('市场服务的所有权或可执行文件已更改。',
                                        'マーケットの所有者または実行ファイルが変わりました。',
                                        '마켓 소유권 또는 실행 파일이 변경되었습니다.',
                                        'Le propriétaire ou l’exécutable du marché a changé.',
                                        'Eigentümer oder Programmdatei des Markts haben sich geändert.',
                                        'De eigenaar of het uitvoerbare bestand van Markt is gewijzigd.',
                                        'Владелец или исполняемый файл рынка изменился.'),
 'Market supervisor or image changed.': ('市场服务的监管进程或可执行文件已更改。',
                                         'マーケットの監視プロセスまたは実行ファイルが変わりました。',
                                         '마켓 관리 프로세스 또는 실행 파일이 변경되었습니다.',
                                         'Le superviseur ou l’exécutable du marché a changé.',
                                         'Überwachungsprozess oder Programmdatei des Markts haben sich geändert.',
                                         'Het beheerproces of het uitvoerbare bestand van Markt is gewijzigd.',
                                         'Управляющий процесс или исполняемый файл рынка изменился.'),
 'Market is still running because Game did not stop.': ('游戏服务未停止，因此市场服务仍在运行。',
                                                        'ゲームサーバーが停止しなかったため、マーケットは稼働中です。',
                                                        '게임이 중지되지 않아 마켓이 계속 실행 중입니다.',
                                                        'Le marché reste actif, car le jeu ne s’est pas arrêté.',
                                                        'Der Markt läuft weiter, weil der Spielserver nicht gestoppt '
                                                        'wurde.',
                                                        'Markt draait nog omdat Game niet is gestopt.',
                                                        'Рынок продолжает работать, поскольку игровой сервер не '
                                                        'остановился.'),
 'Could not verify Market shutdown: {detail}': ('无法确认市场服务已关闭。{detail}',
                                                'マーケットの停止を確認できませんでした。{detail}',
                                                '마켓 종료를 확인할 수 없습니다. {detail}',
                                                'Impossible de confirmer l’arrêt du marché. {detail}',
                                                'Der Marktstopp ließ sich nicht bestätigen. {detail}',
                                                'Kan niet bevestigen dat Markt is gestopt. {detail}',
                                                'Не удалось подтвердить остановку рынка. {detail}'),
 'Market exited with code {code} during an unverified stop.': ('市场服务已退出，退出代码为 {code}。无法确认停止过程。',
                                                               'マーケットはコード {code} で終了しました。停止処理は未確認です。',
                                                               '마켓이 코드 {code}로 종료되었습니다. 중지 과정은 확인되지 않았습니다.',
                                                               'Le marché s’est arrêté avec le code {code}. L’arrêt '
                                                               'n’a pas été vérifié.',
                                                               'Der Markt wurde mit Code {code} beendet. Der Stopp ist '
                                                               'nicht bestätigt.',
                                                               'Markt is afgesloten met code {code}. Het stoppen is '
                                                               'niet geverifieerd.',
                                                               'Рынок завершил работу с кодом {code}. Остановка не '
                                                               'подтверждена.'),
 'Market has not confirmed shutdown. Check Market Console before restarting.': ('市场服务尚未确认关闭。重启前请检查市场控制台。',
                                                                                'マーケットの停止を確認できていません。再起動前にマーケットコンソールを確認してください。',
                                                                                '마켓 종료가 아직 확인되지 않았습니다. 다시 시작하기 전에 마켓 '
                                                                                '콘솔을 확인하세요.',
                                                                                'L’arrêt du marché n’est pas confirmé. '
                                                                                'Consultez la console du marché avant '
                                                                                'de redémarrer.',
                                                                                'Der Markt hat den Stopp nicht '
                                                                                'bestätigt. Prüfe vor dem Neustart die '
                                                                                'Marktkonsole.',
                                                                                'Markt heeft het stoppen nog niet '
                                                                                'bevestigd. Controleer de marktconsole '
                                                                                'voordat je opnieuw start.',
                                                                                'Рынок не подтвердил остановку. Перед '
                                                                                'перезапуском проверьте консоль '
                                                                                'рынка.'),
 'Market returned an invalid exit status. Check Market Console before restarting.': ('市场服务返回了无效的退出状态。重启前请检查市场控制台。',
                                                                                     'マーケットの終了ステータスが無効です。再起動前にマーケットコンソールを確認してください。',
                                                                                     '마켓이 잘못된 종료 상태를 반환했습니다. 다시 시작하기 '
                                                                                     '전에 마켓 콘솔을 확인하세요.',
                                                                                     'Le marché a renvoyé un état de '
                                                                                     'sortie invalide. Consultez la '
                                                                                     'console du marché avant de '
                                                                                     'redémarrer.',
                                                                                     'Der Markt hat einen ungültigen '
                                                                                     'Beendigungsstatus gemeldet. '
                                                                                     'Prüfe vor dem Neustart die '
                                                                                     'Marktkonsole.',
                                                                                     'Markt heeft een ongeldige '
                                                                                     'afsluitstatus gemeld. Controleer '
                                                                                     'de marktconsole voordat je '
                                                                                     'opnieuw start.',
                                                                                     'Рынок вернул неверный статус '
                                                                                     'завершения. Перед перезапуском '
                                                                                     'проверьте консоль рынка.'),
 'Market exited unexpectedly with code {code}. Check Market Console before restarting.': ('市场服务意外退出，退出代码为 '
                                                                                          '{code}。重启前请检查市场控制台。',
                                                                                          'マーケットがコード {code} '
                                                                                          'で予期せず終了しました。再起動前にマーケットコンソールを確認してください。',
                                                                                          '마켓이 코드 {code}로 예기치 않게 '
                                                                                          '종료되었습니다. 다시 시작하기 전에 마켓 콘솔을 '
                                                                                          '확인하세요.',
                                                                                          'Le marché s’est arrêté de '
                                                                                          'manière inattendue avec le '
                                                                                          'code {code}. Consultez la '
                                                                                          'console du marché avant de '
                                                                                          'redémarrer.',
                                                                                          'Der Markt wurde unerwartet '
                                                                                          'mit Code {code} beendet. '
                                                                                          'Prüfe vor dem Neustart die '
                                                                                          'Marktkonsole.',
                                                                                          'Markt is onverwacht '
                                                                                          'afgesloten met code {code}. '
                                                                                          'Controleer de marktconsole '
                                                                                          'voordat je opnieuw start.',
                                                                                          'Рынок неожиданно завершил '
                                                                                          'работу с кодом {code}. '
                                                                                          'Перед перезапуском '
                                                                                          'проверьте консоль рынка.'),
 'Market exited with code {code} during a failed shutdown request. Check Market Console before restarting.': ('关闭请求失败时，市场服务已退出，退出代码为 '
                                                                                                              '{code}。重启前请检查市场控制台。',
                                                                                                              '停止要求が失敗し、マーケットはコード '
                                                                                                              '{code} '
                                                                                                              'で終了しました。再起動前にマーケットコンソールを確認してください。',
                                                                                                              '종료 요청이 '
                                                                                                              '실패하는 동안 '
                                                                                                              '마켓이 코드 '
                                                                                                              '{code}로 '
                                                                                                              '종료되었습니다. '
                                                                                                              '다시 시작하기 '
                                                                                                              '전에 마켓 '
                                                                                                              '콘솔을 '
                                                                                                              '확인하세요.',
                                                                                                              'La '
                                                                                                              'demande '
                                                                                                              'd’arrêt '
                                                                                                              'a '
                                                                                                              'échoué '
                                                                                                              'et le '
                                                                                                              'marché '
                                                                                                              's’est '
                                                                                                              'arrêté '
                                                                                                              'avec le '
                                                                                                              'code '
                                                                                                              '{code}. '
                                                                                                              'Consultez '
                                                                                                              'la '
                                                                                                              'console '
                                                                                                              'du '
                                                                                                              'marché '
                                                                                                              'avant '
                                                                                                              'de '
                                                                                                              'redémarrer.',
                                                                                                              'Die '
                                                                                                              'Stoppanforderung '
                                                                                                              'ist '
                                                                                                              'fehlgeschlagen. '
                                                                                                              'Der '
                                                                                                              'Markt '
                                                                                                              'wurde '
                                                                                                              'mit '
                                                                                                              'Code '
                                                                                                              '{code} '
                                                                                                              'beendet. '
                                                                                                              'Prüfe '
                                                                                                              'vor dem '
                                                                                                              'Neustart '
                                                                                                              'die '
                                                                                                              'Marktkonsole.',
                                                                                                              'Het '
                                                                                                              'stopverzoek '
                                                                                                              'is '
                                                                                                              'mislukt. '
                                                                                                              'Markt '
                                                                                                              'is '
                                                                                                              'afgesloten '
                                                                                                              'met '
                                                                                                              'code '
                                                                                                              '{code}. '
                                                                                                              'Controleer '
                                                                                                              'de '
                                                                                                              'marktconsole '
                                                                                                              'voordat '
                                                                                                              'je '
                                                                                                              'opnieuw '
                                                                                                              'start.',
                                                                                                              'Запрос '
                                                                                                              'на '
                                                                                                              'остановку '
                                                                                                              'не '
                                                                                                              'удался. '
                                                                                                              'Рынок '
                                                                                                              'завершил '
                                                                                                              'работу '
                                                                                                              'с кодом '
                                                                                                              '{code}. '
                                                                                                              'Перед '
                                                                                                              'перезапуском '
                                                                                                              'проверьте '
                                                                                                              'консоль '
                                                                                                              'рынка.'),
 'Market exited with code {code}. Its database may still be leased. Check Market Console before restarting.': ('市场服务已退出，退出代码为 '
                                                                                                               '{code}。数据库租约可能仍然有效。重启前请检查市场控制台。',
                                                                                                               'マーケットはコード '
                                                                                                               '{code} '
                                                                                                               'で終了しました。データベースのリースが残っている可能性があります。再起動前にマーケットコンソールを確認してください。',
                                                                                                               '마켓이 코드 '
                                                                                                               '{code}로 '
                                                                                                               '종료되었습니다. '
                                                                                                               '데이터베이스 '
                                                                                                               '임대가 아직 '
                                                                                                               '유효할 수 '
                                                                                                               '있습니다. '
                                                                                                               '다시 '
                                                                                                               '시작하기 '
                                                                                                               '전에 마켓 '
                                                                                                               '콘솔을 '
                                                                                                               '확인하세요.',
                                                                                                               'Le '
                                                                                                               'marché '
                                                                                                               's’est '
                                                                                                               'arrêté '
                                                                                                               'avec '
                                                                                                               'le '
                                                                                                               'code '
                                                                                                               '{code}. '
                                                                                                               'Sa '
                                                                                                               'base '
                                                                                                               'de '
                                                                                                               'données '
                                                                                                               'peut '
                                                                                                               'encore '
                                                                                                               'être '
                                                                                                               'réservée. '
                                                                                                               'Consultez '
                                                                                                               'la '
                                                                                                               'console '
                                                                                                               'du '
                                                                                                               'marché '
                                                                                                               'avant '
                                                                                                               'de '
                                                                                                               'redémarrer.',
                                                                                                               'Der '
                                                                                                               'Markt '
                                                                                                               'wurde '
                                                                                                               'mit '
                                                                                                               'Code '
                                                                                                               '{code} '
                                                                                                               'beendet. '
                                                                                                               'Die '
                                                                                                               'Datenbank '
                                                                                                               'ist '
                                                                                                               'eventuell '
                                                                                                               'noch '
                                                                                                               'gesperrt. '
                                                                                                               'Prüfe '
                                                                                                               'vor '
                                                                                                               'dem '
                                                                                                               'Neustart '
                                                                                                               'die '
                                                                                                               'Marktkonsole.',
                                                                                                               'Markt '
                                                                                                               'is '
                                                                                                               'afgesloten '
                                                                                                               'met '
                                                                                                               'code '
                                                                                                               '{code}. '
                                                                                                               'De '
                                                                                                               'database '
                                                                                                               'kan '
                                                                                                               'nog in '
                                                                                                               'gebruik '
                                                                                                               'zijn. '
                                                                                                               'Controleer '
                                                                                                               'de '
                                                                                                               'marktconsole '
                                                                                                               'voordat '
                                                                                                               'je '
                                                                                                               'opnieuw '
                                                                                                               'start.',
                                                                                                               'Рынок '
                                                                                                               'завершил '
                                                                                                               'работу '
                                                                                                               'с '
                                                                                                               'кодом '
                                                                                                               '{code}. '
                                                                                                               'База '
                                                                                                               'данных '
                                                                                                               'может '
                                                                                                               'оставаться '
                                                                                                               'занятой. '
                                                                                                               'Перед '
                                                                                                               'перезапуском '
                                                                                                               'проверьте '
                                                                                                               'консоль '
                                                                                                               'рынка.'),
 'Could not verify or signal the private Market console. Check Market Console before restarting.': ('无法验证专用市场控制台或向其发送信号。重启前请检查市场控制台。',
                                                                                                    'マーケット専用コンソールを確認できないか、信号を送信できませんでした。再起動前にマーケットコンソールを確認してください。',
                                                                                                    '마켓 전용 콘솔을 확인하거나 '
                                                                                                    '신호를 보낼 수 없습니다. 다시 '
                                                                                                    '시작하기 전에 마켓 콘솔을 '
                                                                                                    '확인하세요.',
                                                                                                    'Impossible de '
                                                                                                    'vérifier la '
                                                                                                    'console privée du '
                                                                                                    'marché ou de lui '
                                                                                                    'envoyer un '
                                                                                                    'signal. Consultez '
                                                                                                    'la console du '
                                                                                                    'marché avant de '
                                                                                                    'redémarrer.',
                                                                                                    'Die private '
                                                                                                    'Marktkonsole '
                                                                                                    'konnte nicht '
                                                                                                    'geprüft oder '
                                                                                                    'angesprochen '
                                                                                                    'werden. Prüfe vor '
                                                                                                    'dem Neustart die '
                                                                                                    'Marktkonsole.',
                                                                                                    'Kan de '
                                                                                                    'privéconsole van '
                                                                                                    'Markt niet '
                                                                                                    'verifiëren of '
                                                                                                    'bereiken. '
                                                                                                    'Controleer de '
                                                                                                    'marktconsole '
                                                                                                    'voordat je '
                                                                                                    'opnieuw start.',
                                                                                                    'Не удалось '
                                                                                                    'проверить '
                                                                                                    'отдельную консоль '
                                                                                                    'рынка или '
                                                                                                    'отправить ей '
                                                                                                    'сигнал. Перед '
                                                                                                    'перезапуском '
                                                                                                    'проверьте консоль '
                                                                                                    'рынка.'),
 'Market is still shutting down. Wait for it to finish before restarting.': ('市场服务正在关闭。请等待关闭完成后再重启。',
                                                                             'マーケットは停止処理中です。完了してから再起動してください。',
                                                                             '마켓 종료 중입니다. 종료가 끝날 때까지 기다린 후 다시 시작하세요.',
                                                                             'L’arrêt du marché est en cours. Attendez '
                                                                             'la fin avant de redémarrer.',
                                                                             'Der Markt wird noch beendet. Warte vor '
                                                                             'dem Neustart, bis er gestoppt ist.',
                                                                             'Markt wordt nog afgesloten. Wacht tot '
                                                                             'dit klaar is voordat je opnieuw start.',
                                                                             'Рынок ещё останавливается. Дождитесь '
                                                                             'завершения перед перезапуском.')})

def recovery_detail(text):
    """Translate only launcher-authored message text, never arbitrary log lines."""
    from .i18n import translate_ui_phrase
    head, sep, body = text.partition("\n")
    if sep and head not in {
        "The LU tool refused this operation.", "The LU tool reported a failure.",
        "The temporary update folder changed. Check the files before removing anything.",
        "An interrupted operation may still need the previous files.",
        "The temporary folder no longer matches this review.",
    }:
        return text
    if head not in _RECOVERY_MESSAGES:
        return text
    return translate_ui_phrase(head) + sep + body


def market_stop_detail(text):
    """Only numeric exit codes may fill the shutdown templates."""
    import re
    from .i18n import translate_ui_phrase, format_ui_phrase
    if not text:
        return text
    prefix = "Could not verify Market shutdown: "
    if text.startswith(prefix):
        detail = text[len(prefix):]
        if detail in {"Market rejected the shutdown request.", "Market ownership or image changed.",
                      "Market supervisor or image changed."}:
            detail = translate_ui_phrase(detail)
        return format_ui_phrase(prefix + "{detail}", detail=detail)
    for template in _STOP_MESSAGES:
        if "{code}" in template:
            start, end = template.split("{code}")
            if text.startswith(start) and text.endswith(end):
                code = text[len(start):-len(end)]
                if re.fullmatch(r"-?[0-9]{1,12}", code):
                    return format_ui_phrase(template, code=code)
        elif text == template:
            return translate_ui_phrase(text)
    return text

_EXTRA_RECOVERY = {
    'The rollback target changed or could not be verified. Refresh the selection and review it again.': ('回滚目标已更改或无法验证。请刷新选择并重新检查。', 'ロールバック先が変更されたか、確認できませんでした。選択を更新して再確認してください。', '롤백 대상이 변경되었거나 확인할 수 없습니다. 선택 사항을 새로 고친 후 다시 검토하세요.', 'La cible de restauration a changé ou n’a pas pu être vérifiée. Actualisez votre sélection et vérifiez-la à nouveau.', 'Das Ziel der Wiederherstellung hat sich geändert oder konnte nicht geprüft werden. Aktualisiere die Auswahl und prüfe sie erneut.', 'Het herstelpunt is gewijzigd of kon niet worden gecontroleerd. Vernieuw de selectie en controleer die opnieuw.', 'Точка отката изменилась или её не удалось проверить. Обновите выбор и проверьте его снова.'),
    'No completed update is available to roll back.': ('没有可回滚的已完成更新。', '元に戻せる完了済みの更新はありません。', '롤백할 수 있는 완료된 업데이트가 없습니다.', 'Aucune mise à jour terminée ne peut être annulée.', 'Keine abgeschlossene Aktualisierung zum Zurücksetzen verfügbar.', 'Er is geen voltooide update om terug te draaien.', 'Нет завершённых обновлений для отката.'),
    'The restored version could not be verified. Keep the installation and its backups. Check the update log.': ('无法验证已恢复的版本。请保留安装及其备份，并检查更新日志。', '復元されたバージョンを確認できませんでした。インストールとバックアップを保持し、更新ログを確認してください。', '복원된 버전을 확인할 수 없습니다. 설치 파일과 백업을 보관하고 업데이트 로그를 확인하세요.', 'Impossible de vérifier la version restaurée. Gardez l’installation et ses sauvegardes. Consultez le journal de mise à jour.', 'Die wiederhergestellte Version konnte nicht geprüft werden. Behalte die Installation und ihre Sicherungen. Prüfe das Update-Protokoll.', 'De herstelde versie kon niet worden gecontroleerd. Bewaar de installatie en de back-ups. Controleer het updatelogboek.', 'Не удалось проверить восстановленную версию. Сохраните установку и её резервные копии. Проверьте журнал обновления.'),
    'Checking rollback target': ('正在检查回滚目标', 'ロールバック先を確認中', '롤백 대상 확인 중', 'Vérification du point de restauration', 'Wiederherstellungsziel wird geprüft', 'Herstelpunt controleren', 'Проверка точки отката'),
    'The saved Docker selection could not be confirmed.': ('无法确认已保存的 Docker 选择。', '保存された Docker の選択内容を確認できませんでした。', '저장된 Docker 선택을 확인할 수 없습니다.', 'Impossible de confirmer la sélection Docker enregistrée.', 'Die gespeicherte Docker-Auswahl konnte nicht bestätigt werden.', 'De opgeslagen Docker-selectie kon niet worden bevestigd.', 'Не удалось подтвердить сохранённый выбор Docker.'),
    'Restart the launcher to reload the saved selection and check its recovery status.': ('请重启启动器以重新加载已保存的选择并检查恢复状态。', 'ランチャーを再起動して保存された選択を読み込み、復旧状況を確認してください。', '런처를 다시 시작하여 저장된 선택을 불러오고 복구 상태를 확인하세요.', 'Redémarrez le lanceur pour recharger la sélection enregistrée et vérifier l’état de la récupération.', 'Starte den Launcher neu, um die gespeicherte Auswahl zu laden und den Wiederherstellungsstatus zu prüfen.', 'Start de launcher opnieuw om de opgeslagen selectie te laden en de herstelstatus te controleren.', 'Перезапустите лаунчер, чтобы загрузить сохранённый выбор и проверить состояние восстановления.'),
    'Reopen Update Living Universe and select Recover to finish recording this switch.': ('请重新打开“更新 Living Universe”并选择“恢复”，以完成切换记录。', '「Living Universe を更新」を開き直し、「復旧」を選んで切り替えの記録を完了してください。', 'Living Universe 업데이트를 다시 열고 복구를 선택하여 전환 기록을 마무리하세요.', 'Rouvrez la mise à jour de Living Universe et choisissez Récupérer pour terminer l’enregistrement du changement.', 'Öffne „Living Universe aktualisieren“ erneut und wähle „Wiederherstellen“, um den Wechsel vollständig zu speichern.', 'Open ‘Living Universe bijwerken’ opnieuw en kies Herstellen om de wissel volledig vast te leggen.', 'Снова откройте обновление Living Universe и выберите восстановление, чтобы завершить запись переключения.'),
    'The previous Docker image is missing or has changed.': ('原来的 Docker 镜像缺失或已更改。', '以前の Docker イメージがないか、変更されています。', '이전 Docker 이미지가 없거나 변경되었습니다.', 'L’image Docker précédente est absente ou a changé.', 'Das vorherige Docker-Image fehlt oder wurde geändert.', 'De vorige Docker-image ontbreekt of is gewijzigd.', 'Предыдущий образ Docker отсутствует или изменился.'),
    'The interrupted Docker update record is invalid.': ('中断的 Docker 更新记录无效。', '中断した Docker 更新の記録が無効です。', '중단된 Docker 업데이트 기록이 올바르지 않습니다.', 'L’enregistrement de la mise à jour Docker interrompue est invalide.', 'Der Eintrag für das unterbrochene Docker-Update ist ungültig.', 'De registratie van de onderbroken Docker-update is ongeldig.', 'Запись о прерванном обновлении Docker недействительна.'),
    'The interrupted update folder no longer matches its record.': ('中断的更新文件夹与记录不再匹配。', '中断した更新のフォルダーが記録と一致しません。', '중단된 업데이트 폴더가 기록과 일치하지 않습니다.', 'Le dossier de la mise à jour interrompue ne correspond plus à son enregistrement.', 'Der Ordner des unterbrochenen Updates stimmt nicht mehr mit dem Eintrag überein.', 'De map van de onderbroken update komt niet meer overeen met de registratie.', 'Папка прерванного обновления больше не соответствует записи.'),
    'An interrupted Docker container could not be verified.': ('无法验证中断的 Docker 容器。', '中断した Docker コンテナを検証できませんでした。', '중단된 Docker 컨테이너를 검증할 수 없습니다.', 'Impossible de vérifier un conteneur Docker interrompu.', 'Ein unterbrochener Docker-Container ließ sich nicht verifizieren.', 'Een onderbroken Docker-container kon niet worden geverifieerd.', 'Не удалось проверить прерванный контейнер Docker.'),
    'A running Docker container does not belong to the interrupted update.': ('有一个正在运行的 Docker 容器不属于中断的更新。', '実行中の Docker コンテナの一つが中断した更新に属していません。', '실행 중인 Docker 컨테이너 중 하나가 중단된 업데이트에 속하지 않습니다.', 'Un conteneur Docker actif ne fait pas partie de la mise à jour interrompue.', 'Ein laufender Docker-Container gehört nicht zum unterbrochenen Update.', 'Een actieve Docker-container hoort niet bij de onderbroken update.', 'Один из запущенных контейнеров Docker не относится к прерванному обновлению.'),
    'Recover the interrupted Docker update first.': ('请先恢复中断的 Docker 更新。', '先に中断した Docker 更新を復旧してください。', '먼저 중단된 Docker 업데이트를 복구하세요.', 'Récupérez d’abord la mise à jour Docker interrompue.', 'Stelle zuerst das unterbrochene Docker-Update wieder her.', 'Herstel eerst de onderbroken Docker-update.', 'Сначала восстановите прерванное обновление Docker.'),
    'The installation selected for the Docker update has changed. Both worlds were kept.': ('为 Docker 更新选择的安装已更改。两个世界均已保留。', 'Docker 更新用に選んだインストール先が変わりました。両方のワールドを保持しています。', 'Docker 업데이트를 위해 선택한 설치가 변경되었습니다. 두 월드 모두 보관했습니다.', 'L’installation sélectionnée pour la mise à jour Docker a changé. Les deux mondes ont été conservés.', 'Die für das Docker-Update ausgewählte Installation hat sich geändert. Beide Welten bleiben erhalten.', 'De geselecteerde installatie voor de Docker-update is gewijzigd. Beide werelden zijn bewaard.', 'Выбранная для обновления Docker установка изменилась. Оба мира сохранены.'),
    'The Docker candidate no longer matches the reviewed update.': ('Docker 候选副本与已检查的更新不再匹配。', 'Docker の候補が確認済みの更新と一致しません。', 'Docker 후보가 검토한 업데이트와 일치하지 않습니다.', 'La copie Docker ne correspond plus à la mise à jour vérifiée.', 'Die Docker-Kopie stimmt nicht mehr mit dem geprüften Update überein.', 'De Docker-kopie komt niet meer overeen met de gecontroleerde update.', 'Копия Docker больше не соответствует проверенному обновлению.'),
    'An image for the interrupted Docker update has changed. Both worlds were kept.': ('中断的 Docker 更新使用的镜像已更改。两个世界均已保留。', '中断した Docker 更新のイメージが変わりました。両方のワールドを保持しています。', '중단된 Docker 업데이트의 이미지가 변경되었습니다. 두 월드 모두 보관했습니다.', 'Une image de la mise à jour Docker interrompue a changé. Les deux mondes ont été conservés.', 'Ein Image des unterbrochenen Docker-Updates wurde geändert. Beide Welten bleiben erhalten.', 'Een image van de onderbroken Docker-update is gewijzigd. Beide werelden zijn bewaard.', 'Образ прерванного обновления Docker изменился. Оба мира сохранены.'),
    'The Docker candidate uses different ports. Both worlds were kept.': ('Docker 候选副本使用不同的端口。两个世界均已保留。', 'Docker の候補が別のポートを使用しています。両方のワールドを保持しています。', 'Docker 후보가 다른 포트를 사용합니다. 두 월드 모두 보관했습니다.', 'La copie Docker utilise des ports différents. Les deux mondes ont été conservés.', 'Die Docker-Kopie verwendet andere Ports. Beide Welten bleiben erhalten.', 'De Docker-kopie gebruikt andere poorten. Beide werelden zijn bewaard.', 'Копия Docker использует другие порты. Оба мира сохранены.'),
    'There is no verified Docker update to resume.': ('没有已验证且可继续的 Docker 更新。', '再開できる検証済みの Docker 更新がありません。', '재개할 수 있는 검증된 Docker 업데이트가 없습니다.', 'Aucune mise à jour Docker vérifiée à reprendre.', 'Es gibt kein geprüftes Docker-Update zum Fortsetzen.', 'Er is geen geverifieerde Docker-update om te hervatten.', 'Нет проверенного обновления Docker для продолжения.'),
    'No previous Docker world is registered for this installation.': ('此安装未登记之前的 Docker 世界。', 'このインストールには以前の Docker ワールドが登録されていません。', '이 설치에 등록된 이전 Docker 월드가 없습니다.', 'Aucun monde Docker précédent n’est enregistré pour cette installation.', 'Für diese Installation ist keine vorherige Docker-Welt registriert.', 'Voor deze installatie is geen eerdere Docker-wereld geregistreerd.', 'Для этой установки не зарегистрирован предыдущий мир Docker.'),
    'The previous Docker world uses different ports.': ('之前的 Docker 世界使用不同的端口。', '以前の Docker ワールドが別のポートを使用しています。', '이전 Docker 월드가 다른 포트를 사용합니다.', 'Le monde Docker précédent utilise des ports différents.', 'Die vorherige Docker-Welt verwendet andere Ports.', 'De vorige Docker-wereld gebruikt andere poorten.', 'Предыдущий мир Docker использует другие порты.'),
    'Recover the interrupted LU operation before updating again.': ('再次更新前，请先恢复中断的 LU 操作。', '再度更新する前に、中断した LU 操作を復旧してください。', '다시 업데이트하기 전에 중단된 LU 작업을 복구하세요.', 'Récupérez l’opération LU interrompue avant de relancer la mise à jour.', 'Stelle vor einem erneuten Update den unterbrochenen LU-Vorgang wieder her.', 'Herstel de onderbroken LU-actie voordat je opnieuw bijwerkt.', 'Перед повторным обновлением восстановите прерванную операцию LU.'),
    'Recover the interrupted LU operation before rolling back.': ('回滚前，请先恢复中断的 LU 操作。', 'ロールバック前に中断した LU 操作を復旧してください。', '롤백하기 전에 중단된 LU 작업을 복구하세요.', 'Récupérez l’opération LU interrompue avant de revenir en arrière.', 'Stelle vor dem Zurücksetzen den unterbrochenen LU-Vorgang wieder her.', 'Herstel de onderbroken LU-actie voordat je terugdraait.', 'Перед откатом восстановите прерванную операцию LU.'),
    'Rollback still needs recovery before the server can start.': ('启动服务器前仍需恢复回滚操作。', 'サーバーを起動する前にロールバックの復旧が必要です。', '서버를 시작하기 전에 롤백 작업을 복구해야 합니다.', 'La récupération du retour en arrière reste nécessaire avant de démarrer le serveur.', 'Vor dem Serverstart muss das Zurücksetzen wiederhergestellt werden.', 'Herstel de terugdraaiing voordat je de server start.', 'Перед запуском сервера необходимо завершить восстановление отката.'),
    'This world has no interrupted LU update or restore.': ('此世界没有中断的 LU 更新或还原操作。', 'このワールドに中断した LU 更新や復元はありません。', '이 월드에는 중단된 LU 업데이트 또는 복원 작업이 없습니다.', 'Aucune mise à jour ou restauration LU n’a été interrompue dans ce monde.', 'In dieser Welt gibt es kein unterbrochenes LU-Update und keine unterbrochene Wiederherstellung.', 'Deze wereld heeft geen onderbroken LU-update of herstelactie.', 'В этом мире нет прерванного обновления или восстановления LU.'),
}
_EXTRA_RECOVERY['This LU release is older than the installed version. Choose a newer package.'] = ('此 LU 版本早于已安装的版本。请选择更新的安装包。', 'この LU リリースはインストール済みのバージョンより古いため、新しいパッケージを選択してください。', '이 LU 릴리스는 설치된 버전보다 이전 버전입니다. 더 새로운 패키지를 선택하세요.', 'Cette version de LU est antérieure à la version installée. Choisissez un paquet plus récent.', 'Diese LU-Version ist älter als die installierte Version. Wähle ein neueres Paket.', 'Deze LU-versie is ouder dan de geïnstalleerde versie. Kies een nieuwer pakket.', 'Этот выпуск LU старее установленной версии. Выберите более новый пакет.')
_RECOVERY_MESSAGES += tuple(_EXTRA_RECOVERY)
_PHRASES.update(_EXTRA_RECOVERY)
_PHRASES.update({
    'The new Docker copy is selected. Verify it and finish recording the switch?': ('已选中新的 Docker 副本。要验证该副本并完成切换记录吗？', '新しい Docker コピーが選択されています。コピーを検証し、切り替えの記録を完了しますか？', '새 Docker 복사본이 선택되어 있습니다. 복사본을 검증하고 전환 기록을 완료할까요?', 'La nouvelle copie Docker est sélectionnée. La vérifier et terminer l’enregistrement du changement ?', 'Die neue Docker-Kopie ist ausgewählt. Kopie prüfen und den Wechsel endgültig speichern?', 'De nieuwe Docker-kopie is geselecteerd. Deze controleren en de wissel definitief vastleggen?', 'Выбрана новая копия Docker. Проверить её и завершить запись о переключении?'),
    'Keep the original Docker world selected and stop any services left by the interrupted update?': ('要保持选中原来的 Docker 世界，并停止因更新中断而仍在运行的服务吗？', '元の Docker ワールドを選択したまま、中断された更新で残ったサービスを停止しますか？', '기존 Docker 월드를 선택한 상태로 유지하고 업데이트 중단 후에도 실행 중인 서비스를 중지할까요?', 'Garder le monde Docker d’origine sélectionné et arrêter les services laissés actifs par la mise à jour interrompue ?', 'Die ursprüngliche Docker-Welt ausgewählt lassen und noch laufende Dienste des unterbrochenen Updates stoppen?', 'De oorspronkelijke Docker-wereld geselecteerd houden en de nog actieve services van de onderbroken update stoppen?', 'Оставить исходный мир Docker выбранным и остановить службы, оставшиеся после прерванного обновления?'),
    'The verified Docker update was already selected. Recovery is complete.': ('之前已选中通过验证的 Docker 更新。恢复完成。', '検証済みの Docker 更新はすでに選択されていました。復旧が完了しました。', '검증된 Docker 업데이트가 이미 선택되어 있었습니다. 복구가 완료되었습니다.', 'La mise à jour Docker vérifiée était déjà sélectionnée. La récupération est terminée.', 'Das geprüfte Docker-Update war bereits ausgewählt. Die Wiederherstellung ist abgeschlossen.', 'De gecontroleerde Docker-update was al geselecteerd. Het herstel is voltooid.', 'Проверенное обновление Docker уже было выбрано. Восстановление завершено.'),
    'The previous Docker world is still selected. Any update files were kept in {path}': ('仍选中原来的 Docker 世界。所有现有更新文件均保留在 {path}', '元の Docker ワールドが引き続き選択されています。既存の更新ファイルの保存先は {path} です。', '기존 Docker 월드가 계속 선택되어 있습니다. 기존 업데이트 파일은 {path}에 보관되었습니다.', 'Le monde Docker précédent reste sélectionné. Les éventuels fichiers de mise à jour ont été conservés dans {path}', 'Die bisherige Docker-Welt bleibt ausgewählt. Vorhandene Update-Dateien liegen weiterhin in {path}', 'De vorige Docker-wereld blijft geselecteerd. Eventuele updatebestanden zijn bewaard in {path}', 'По-прежнему выбран прежний мир Docker. Все имеющиеся файлы обновления сохранены в {path}'),
    'The previous Docker world is still selected. The interrupted copy was kept in {path}': ('仍选中原来的 Docker 世界。中断更新时创建的副本已保留在 {path}', '元の Docker ワールドが引き続き選択されています。中断されたコピーの保存先は {path} です。', '기존 Docker 월드가 계속 선택되어 있습니다. 중단된 복사본은 {path}에 보관되었습니다.', 'Le monde Docker précédent reste sélectionné. La copie interrompue a été conservée dans {path}', 'Die bisherige Docker-Welt bleibt ausgewählt. Die unterbrochene Kopie wurde aufbewahrt in {path}', 'De vorige Docker-wereld blijft geselecteerd. De onderbroken kopie is bewaard in {path}', 'По-прежнему выбран прежний мир Docker. Копия прерванного обновления сохранена в {path}'),
})
SOURCE_PHRASES=tuple(_PHRASES)
UI_PHRASES_BY_LANGUAGE={language:{source:values[index] for source,values in _PHRASES.items()}
    for index,language in enumerate(LANGUAGE_CODES)}
