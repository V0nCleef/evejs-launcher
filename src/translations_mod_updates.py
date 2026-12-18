"""Launcher-owned mod update framing; release notes remain author text."""
from __future__ import annotations

LANGUAGE_CODES = ("zh_CN", "ja", "ko", "fr", "de", "nl", "ru")
_PHRASES: dict[str, tuple[str, ...]] = {
    "Check mod updates": (
        "检查模组更新", "MODの更新を確認", "모드 업데이트 확인",
        "Rechercher les mises à jour des mods", "Nach Mod-Updates suchen",
        "Op modupdates controleren", "Проверить обновления модов",
    ),
    "Update available": (
        "有可用更新", "更新があります", "업데이트 사용 가능",
        "Mise à jour disponible", "Update verfügbar", "Update beschikbaar", "Доступно обновление",
    ),
    "Mod update": (
        "模组更新", "MODの更新", "모드 업데이트",
        "Mise à jour du mod", "Mod-Update", "Modupdate", "Обновление мода",
    ),
    "Update mod": (
        "更新模组", "MODを更新", "모드 업데이트하기",
        "Mettre à jour le mod", "Mod aktualisieren", "Mod bijwerken", "Обновить мод",
    ),
    "Release notes": (
        "更新说明", "リリースノート", "릴리스 노트",
        "Notes de version", "Versionshinweise", "Versieopmerkingen", "Примечания к выпуску",
    ),
    "No release notes were provided.": (
        "未提供更新说明。", "リリースノートはありません。", "릴리스 노트가 제공되지 않았습니다.",
        "Aucune note de version fournie.", "Es wurden keine Versionshinweise angegeben.",
        "Er zijn geen versieopmerkingen opgegeven.", "Примечания к выпуску не предоставлены.",
    ),
    "View GitHub release": (
        "查看 GitHub 发布", "GitHubのリリースを表示", "GitHub 릴리스 보기",
        "Voir la version sur GitHub", "Release auf GitHub ansehen",
        "Release op GitHub bekijken", "Открыть выпуск на GitHub",
    ),
    "No mod updates are available.": (
        "没有可用的模组更新。", "MODの更新はありません。", "사용 가능한 모드 업데이트가 없습니다.",
        "Aucune mise à jour de mod disponible.", "Es sind keine Mod-Updates verfügbar.",
        "Er zijn geen modupdates beschikbaar.", "Обновления модов не найдены.",
    ),
    "Mod updates could not be checked.": (
        "无法检查模组更新。", "MODの更新を確認できませんでした。", "모드 업데이트를 확인하지 못했습니다.",
        "Impossible de vérifier les mises à jour des mods.", "Mod-Updates konnten nicht geprüft werden.",
        "Controleren op modupdates is mislukt.", "Не удалось проверить обновления модов.",
    ),
    "Update complete.": (
        "更新完成。", "更新が完了しました。", "업데이트가 완료되었습니다.",
        "Mise à jour terminée.", "Update abgeschlossen.", "Update voltooid.", "Обновление завершено.",
    ),
    "Recover mod update": (
        "恢复模组更新", "MODの更新を復旧", "모드 업데이트 복구",
        "Récupérer la mise à jour du mod", "Mod-Update wiederherstellen",
        "Modupdate herstellen", "Восстановить обновление мода",
    ),
    "Installed version": (
        "已安装版本", "インストール済みバージョン", "설치된 버전",
        "Version installée", "Installierte Version", "Geïnstalleerde versie", "Установленная версия",
    ),
    "Available version": (
        "可用版本", "利用可能なバージョン", "사용 가능한 버전",
        "Version disponible", "Verfügbare Version", "Beschikbare versie", "Доступная версия",
    ),
    "Available version {version}": (
        "可用版本 {version}", "利用可能なバージョン {version}", "사용 가능한 버전 {version}",
        "Version disponible {version}", "Verfügbare Version {version}",
        "Beschikbare versie {version}", "Доступная версия {version}",
    ),
    "This mod does not support in-launcher Docker updates.": (
        "此模组不支持在启动器中进行 Docker 更新。", "この MOD はランチャーでの Docker 更新に対応していません。",
        "이 모드는 런처에서 Docker 업데이트를 지원하지 않습니다.",
        "Ce mod ne prend pas en charge les mises à jour Docker depuis le lanceur.",
        "Dieser Mod unterstützt keine Docker-Updates über den Launcher.",
        "Deze mod ondersteunt geen Docker-updates via de launcher.",
        "Этот мод не поддерживает обновление Docker через лаунчер.",
    ),
    "Mod updates": (
        "模组更新", "MODの更新", "모드 업데이트",
        "Mises à jour des mods", "Mod-Updates", "Modupdates", "Обновления модов",
    ),
}

_PHRASES.update({'Checking update': ('检查更新', '更新を確認中', '업데이트 확인 중', 'Vérification de la mise à jour', 'Update wird geprüft', 'Update controleren', 'Проверка обновления'), 'Downloading mod update': ('下载更新', '更新をダウンロード中', '업데이트 다운로드 중', 'Téléchargement de la mise à jour', 'Update wird heruntergeladen', 'Update downloaden', 'Загрузка обновления'), 'Checking package': ('检查安装包', 'パッケージを確認中', '패키지 확인 중', 'Vérification du paquet', 'Paket wird geprüft', 'Pakket controleren', 'Проверка пакета'), 'Backing up mod': ('备份模组', 'MODをバックアップ中', '모드 백업 중', 'Sauvegarde du mod', 'Mod wird gesichert', 'Mod back-uppen', 'Резервное копирование мода'), 'Installing mod update': ('安装更新', '更新をインストール中', '업데이트 설치 중', 'Installation de la mise à jour', 'Update wird installiert', 'Update installeren', 'Установка обновления'), 'Verifying installation': ('验证安装', 'インストールを検証中', '설치 검증 중', 'Vérification de l’installation', 'Installation wird überprüft', 'Installatie verifiëren', 'Проверка установки'), 'Restoring previous version': ('恢复上一版本', '以前のバージョンを復元中', '이전 버전 복원 중', 'Restauration de la version précédente', 'Vorherige Version wird wiederhergestellt', 'Vorige versie herstellen', 'Восстановление предыдущей версии'), 'Update failed': ('更新失败', '更新に失敗しました', '업데이트 실패', 'Échec de la mise à jour', 'Update fehlgeschlagen', 'Update mislukt', 'Ошибка обновления')})

_PHRASES.update({
    "What does this mean?": (
        "这是什么意思？", "これはどういう意味ですか？", "무슨 뜻인가요?",
        "Qu’est-ce que cela signifie ?", "Was bedeutet das?", "Wat betekent dit?", "Что это значит?",
    ),
    "Open the explanation and migration steps in How to make a mod on GitHub.": (
        "在 GitHub 的 How to make a mod 指南中打开说明和迁移步骤。",
        "GitHub の How to make a mod ガイドで説明と移行手順を開きます。",
        "GitHub의 How to make a mod 가이드에서 설명과 이전 절차를 엽니다.",
        "Ouvrir l’explication et les étapes de migration dans How to make a mod sur GitHub.",
        "Erklärung und Migrationsschritte in How to make a mod auf GitHub öffnen.",
        "Open de uitleg en overstapstappen in How to make a mod op GitHub.",
        "Открыть объяснение и шаги перехода в руководстве How to make a mod на GitHub.",
    ),
    "Legacy client script patch — still supported": (
        "旧式客户端脚本补丁 — 仍受支持", "従来のクライアントスクリプト変更 — 引き続き対応", "기존 클라이언트 스크립트 패치 — 계속 지원됨",
        "Modification classique des scripts clients — toujours prise en charge", "Älterer Client-Skriptpatch — weiterhin unterstützt",
        "Oudere clientscriptpatch — blijft ondersteund", "Прямое изменение скриптов клиента — по-прежнему поддерживается",
    ),
    "This mod last reported directly modifying client scripts for this client and backend. It remains supported, but authors should migrate to login-handshake delivery where possible.": (
        "此模组最近报告为此客户端和后端直接修改客户端脚本。该方式仍受支持，但建议作者在可行时迁移到登录握手交付方式。",
        "この MOD は、このクライアントとバックエンドでスクリプトを直接変更すると最後に報告しました。引き続き対応していますが、作者には可能な場合ログイン時のハンドシェイクによる配信への移行を推奨します。",
        "이 모드는 해당 클라이언트와 백엔드에서 클라이언트 스크립트를 직접 수정한다고 마지막으로 보고했습니다. 계속 지원되지만 제작자는 가능한 경우 로그인 핸드셰이크 전달 방식으로 이전하는 것이 좋습니다.",
        "Ce mod a indiqué en dernier lieu modifier directement les scripts pour ce client et ce backend. Il reste pris en charge, mais les auteurs devraient passer à la livraison lors de la connexion lorsque cela est possible.",
        "Dieser Mod hat zuletzt direkte Skriptänderungen für diesen Client und dieses Backend gemeldet. Er wird weiterhin unterstützt; Autoren sollten nach Möglichkeit auf die Bereitstellung beim Login-Handshake umstellen.",
        "Deze mod meldde voor deze client en backend dat hij clientscripts direct wijzigt. Dat blijft ondersteund, maar makers wordt aangeraden waar mogelijk over te stappen op levering via de login-handshake.",
        "По последнему отчёту этот мод напрямую изменяет скрипты для выбранного клиента и backend. Способ по-прежнему поддерживается, но авторам рекомендуется по возможности перейти на доставку через процедуру входа.",
    ),
})

_PHRASES.update({
    'Third-party mod update': (
        '第三方模组更新', 'サードパーティ製MODの更新', '타사 모드 업데이트',
        'Mise à jour d’un mod tiers', 'Update eines Drittanbieter-Mods',
        'Modupdate van een derde partij', 'Обновление стороннего мода',
    ),
    'THIRD-PARTY SOFTWARE': (
        '第三方软件', 'サードパーティ製ソフトウェア', '타사 소프트웨어',
        'LOGICIEL TIERS', 'DRITTANBIETER-SOFTWARE', 'SOFTWARE VAN DERDEN', 'СТОРОННЕЕ ПО',
    ),
    'Review before updating': (
        '更新前请确认', '更新前にご確認ください', '업데이트 전에 확인하세요',
        'À vérifier avant la mise à jour', 'Vor dem Update prüfen',
        'Controleer voordat je bijwerkt', 'Проверьте перед обновлением',
    ),
    'GitHub source': (
        'GitHub 来源', 'GitHubの配布元', 'GitHub 출처',
        'Source GitHub', 'GitHub-Quelle', 'GitHub-bron', 'Источник на GitHub',
    ),
    'Third-party code can be harmful': (
        '第三方代码可能有害', 'サードパーティ製のコードには危険が伴います', '타사 코드는 해로울 수 있습니다',
        'Le code tiers peut être dangereux', 'Drittanbieter-Code kann schädlich sein',
        'Code van derden kan schadelijk zijn', 'Сторонний код может быть опасен',
    ),
    'This will download and install a third-party mod update from the author’s GitHub repository, not a launcher update.': (
        '此操作将从作者的 GitHub 仓库下载并安装第三方模组更新，而非启动器更新。',
        '作者のGitHubリポジトリからサードパーティ製MODの更新をダウンロードしてインストールします。ランチャーの更新ではありません。',
        '제작자의 GitHub 저장소에서 타사 모드 업데이트를 다운로드하고 설치합니다. 런처 업데이트가 아닙니다.',
        'Cette action téléchargera et installera une mise à jour de mod tiers depuis le dépôt GitHub de son auteur, et non une mise à jour du lanceur.',
        'Hiermit wird ein Mod-Update aus dem GitHub-Repository des Drittanbieters heruntergeladen und installiert, kein Launcher-Update.',
        'Hiermee download en installeer je een modupdate van een derde partij uit de GitHub-repository van de maker. Dit is geen launcherupdate.',
        'Будет загружено и установлено обновление стороннего мода из репозитория автора на GitHub, а не обновление лаунчера.',
    ),
    'This launcher does not check mods for malicious code. A new release can contain harmful code, even if an earlier version was safe.': (
        '此启动器不会检查模组中是否包含恶意代码。即使旧版本是安全的，新版本也可能包含有害代码。',
        'このランチャーはMODに悪意のあるコードが含まれていないかを検査しません。以前のバージョンが安全でも、新しいリリースに有害なコードが含まれる可能性があります。',
        '이 런처는 모드에 악성 코드가 있는지 검사하지 않습니다. 이전 버전이 안전했더라도 새 릴리스에는 유해한 코드가 포함될 수 있습니다.',
        'Ce lanceur ne recherche pas de code malveillant dans les mods. Une nouvelle version peut contenir du code malveillant, même si une version précédente était sûre.',
        'Dieser Launcher prüft Mods nicht auf Schadcode. Eine neue Version kann schädlichen Code enthalten, auch wenn eine frühere Version sicher war.',
        'Deze launcher controleert mods niet op schadelijke code. Een nieuwe versie kan schadelijke code bevatten, ook als een eerdere versie veilig was.',
        'Этот лаунчер не проверяет моды на наличие вредоносного кода. Новый выпуск может содержать вредоносный код, даже если предыдущая версия была безопасной.',
    ),
    'Only continue if you trust the author and this release. No update starts until you confirm.': (
        '仅在您信任作者及此版本时继续。确认之前不会开始更新。',
        '作者とこのリリースを信頼できる場合のみ続行してください。確認するまで更新は始まりません。',
        '제작자와 이 릴리스를 신뢰하는 경우에만 계속하세요. 확인하기 전에는 업데이트가 시작되지 않습니다.',
        'Ne continuez que si vous faites confiance à l’auteur et à cette version. La mise à jour ne démarrera qu’après votre confirmation.',
        'Fahre nur fort, wenn du dem Autor und dieser Version vertraust. Das Update startet erst nach deiner Bestätigung.',
        'Ga alleen verder als je de maker en deze release vertrouwt. De update begint pas nadat je bevestigt.',
        'Продолжайте, только если доверяете автору и этому выпуску. Обновление начнётся лишь после вашего подтверждения.',
    ),
    'I understand — update mod': (
        '我已了解 — 更新模组', '理解した上でMODを更新', '이해했습니다 — 모드 업데이트',
        'Je comprends — mettre à jour', 'Verstanden — Mod aktualisieren',
        'Ik begrijp het — mod bijwerken', 'Понятно — обновить мод',
    ),
})

_PHRASES.update({'Checking the selected managed Docker project.': ('正在检查所选的托管 Docker 项目。',
                                                   '選択した管理対象の Docker プロジェクトを確認しています。',
                                                   '선택한 관리형 Docker 프로젝트를 확인하고 있습니다.',
                                                   'Vérification du projet Docker géré sélectionné.',
                                                   'Das ausgewählte verwaltete Docker-Projekt wird geprüft.',
                                                   'Het geselecteerde beheerde Docker-project wordt '
                                                   'gecontroleerd.',
                                                   'Проверяется выбранный управляемый проект Docker.'),
 'Managed Docker project identity': ('托管 Docker 项目标识',
                                     '管理対象 Docker プロジェクトの識別子',
                                     '관리형 Docker 프로젝트 식별자',
                                     'Identifiant du projet Docker géré',
                                     'Kennung des verwalteten Docker-Projekts',
                                     'Identiteit van het beheerde Docker-project',
                                     'Идентификатор управляемого проекта Docker'),
 'EVE client directory': ('EVE 客户端目录',
                          'EVE クライアントのディレクトリ',
                          'EVE 클라이언트 디렉터리',
                          'Dossier du client EVE',
                          'Verzeichnis des EVE-Clients',
                          'Map van de EVE-client',
                          'Каталог клиента EVE'),
 'Host helper': ('主机辅助程序',
                 'ホスト側のヘルパー',
                 '호스트 도우미',
                 'Programme auxiliaire sur l’hôte',
                 'Hilfsprogramm auf dem Host',
                 'Hulpprogramma op de host',
                 'Вспомогательная программа на хосте'),
 'Release ZIP SHA-256': ('发布 ZIP 的 SHA-256',
                         'リリース ZIP の SHA-256',
                         '릴리스 ZIP의 SHA-256',
                         'SHA-256 du ZIP de la version',
                         'SHA-256 des Release-ZIP',
                         'SHA-256 van het release-ZIP-bestand',
                         'SHA-256 ZIP-архива выпуска'),
 'Installed package fingerprint': ('已安装软件包的指纹',
                                   'インストール済みパッケージの指紋',
                                   '설치된 패키지 지문',
                                   'Empreinte du paquet installé',
                                   'Fingerabdruck des installierten Pakets',
                                   'Vingerafdruk van het geïnstalleerde pakket',
                                   'Отпечаток установленного пакета'),
 "Allow this author's helper to run on this computer for this update and rollback.": ('允许此作者的辅助程序在本机上运行，以执行本次更新及回滚。',
                                                                                      'この更新とロールバックのために、この作者のヘルパーをこのコンピューターで実行することを許可します。',
                                                                                      '이번 업데이트와 롤백을 위해 이 작성자의 '
                                                                                      '도우미를 이 컴퓨터에서 실행하도록 '
                                                                                      '허용합니다.',
                                                                                      'Autoriser le programme '
                                                                                      'auxiliaire de cet '
                                                                                      'auteur à s’exécuter sur '
                                                                                      'cet ordinateur pour '
                                                                                      'cette mise à jour et '
                                                                                      'son annulation.',
                                                                                      'Das Hilfsprogramm '
                                                                                      'dieses Autors für '
                                                                                      'dieses Update und '
                                                                                      'dessen Rücknahme auf '
                                                                                      'diesem Computer '
                                                                                      'ausführen lassen.',
                                                                                      'Het hulpprogramma van '
                                                                                      'deze auteur mag op deze '
                                                                                      'computer draaien voor '
                                                                                      'deze update en het '
                                                                                      'terugdraaien ervan.',
                                                                                      'Разрешить запуск '
                                                                                      'вспомогательной '
                                                                                      'программы этого автора '
                                                                                      'на этом компьютере для '
                                                                                      'данного обновления и '
                                                                                      'его отката.')})

_PHRASES.update({'The helper or its inputs changed. Both versions may run on this computer during update or rollback.': ('辅助程序或其输入已更改。更新或回滚期间，两个版本都可能在本机运行。', 'ヘルパーまたは入力が変更されました。更新やロールバック中に両方のバージョンがこのパソコンで実行されることがあります。', '도우미 또는 입력이 변경되었습니다. 업데이트나 롤백 중 두 버전 모두 이 컴퓨터에서 실행될 수 있습니다.', 'Le programme auxiliaire ou ses entrées ont changé. Les deux versions peuvent s’exécuter ici pendant la mise à jour ou le retour en arrière.', 'Das Hilfsprogramm oder seine Eingaben haben sich geändert. Beim Update oder Zurücksetzen können beide Versionen auf diesem Computer ausgeführt werden.', 'Het hulpprogramma of de invoer is gewijzigd. Beide versies kunnen op deze computer draaien bij het bijwerken of terugzetten.', 'Изменена вспомогательная программа или её входные файлы. При обновлении или откате обе версии могут запускаться на этом компьютере.'), 'Helper SHA-256 before and after': ('辅助程序更新前后的 SHA-256', '更新前と更新後のヘルパー SHA-256', '업데이트 전후 도우미 SHA-256', 'SHA-256 de l’outil avant et après', 'SHA-256 des Hilfsprogramms vorher und nachher', 'SHA-256 van het hulpprogramma voor en na', 'SHA-256 программы до и после'), 'Added, changed or removed inputs': ('新增、更改或移除的输入文件', '追加、変更、削除された入力', '추가, 변경 또는 삭제된 입력', 'Entrées ajoutées, modifiées ou supprimées', 'Neue, geänderte oder entfernte Eingaben', 'Toegevoegde, gewijzigde of verwijderde invoer', 'Добавленные, изменённые или удалённые файлы')})

_PHRASES.update({'Market server helper': ('市场服务器辅助程序', 'マーケットサーバー用ヘルパー', '마켓 서버 도우미', 'Assistant du serveur de marché', 'Hilfsprogramm für den Marktserver', 'Hulpprogramma voor de marktserver', 'Помощник сервера рынка'), 'Allow the container helper to update and restore this Market image binding.': ('允许容器辅助程序更新和还原此市场镜像的关联。', 'コンテナヘルパーによるこのマーケットイメージの関連付けの更新と復元を許可します。', '컨테이너 도우미가 이 마켓 이미지의 연결을 업데이트하고 복원하도록 허용합니다.', 'Autoriser l’assistant du conteneur à mettre à jour et à restaurer le lien avec cette image du marché.', 'Das Hilfsprogramm im Container darf die Zuordnung dieses Markt-Images aktualisieren und wiederherstellen.', 'Het hulpprogramma in de container mag de koppeling met deze marktimage bijwerken en herstellen.', 'Разрешить помощнику в контейнере обновить и восстановить привязку этого образа сервера рынка.'), 'Replace the disabled Market package and keep it disabled.': ('替换已禁用的市场程序包并保持禁用状态。', '無効なマーケットパッケージを置き換え、無効のままにします。', '비활성화된 마켓 패키지를 교체하고 비활성 상태로 유지합니다.', 'Remplacer le paquet du marché désactivé et le laisser désactivé.', 'Das deaktivierte Marktpaket ersetzen und deaktiviert lassen.', 'Vervang het uitgeschakelde marktpakket en laat het uitgeschakeld.', 'Заменить отключённый пакет рынка и оставить его отключённым.')})

SOURCE_PHRASES = tuple(_PHRASES)
UI_PHRASES_BY_LANGUAGE = {
    language: {source: values[index] for source, values in _PHRASES.items()}
    for index, language in enumerate(LANGUAGE_CODES)
}
