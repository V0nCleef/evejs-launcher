"""Local compatibility choices, separate from author compatibility declarations."""
_LANGUAGES = ("zh_CN", "ja", "ko", "fr", "de", "nl", "ru")
_ROWS = {
    "Remember selected for EveJS {version}": (
        "记住所选模组对 EveJS {version} 的批准", "選択したMODの承認を EveJS {version} 用に保存", "선택한 모드의 EveJS {version} 승인 기억",
        "Mémoriser la sélection pour EveJS {version}", "Auswahl für EveJS {version} merken", "Geselecteerde mods onthouden voor EveJS {version}", "Запомнить выбранные для EveJS {version}",
    ),
    "Forget local approvals": (
        "清除本地批准", "ローカル承認を削除", "로컬 승인 지우기", "Effacer les approbations locales", "Lokale Freigaben vergessen", "Lokale goedkeuringen wissen", "Сбросить локальные разрешения",
    ),
    "Local user approvals are separate from author support.": (
        "本地用户批准与作者支持声明相互独立。", "ローカルのユーザー承認は作者の対応宣言とは別です。", "로컬 사용자 승인은 제작자의 지원 선언과 별개입니다.",
        "Les approbations locales sont distinctes de la prise en charge par l’auteur.", "Lokale Benutzerfreigaben sind von der Unterstützung durch den Autor getrennt.", "Lokale goedkeuringen staan los van ondersteuning door de maker.", "Локальные разрешения пользователя не означают поддержку автора.",
    ),
    "Local user approval for selected mods, this installation and backend. Changes to mod files or EveJS require approval again. Author support is unchanged.": (
        "本地批准所选模组，仅适用于此安装和后端。模组文件或 EveJS 更改后需要重新批准。作者支持声明不变。",
        "選択したMODをこのインストールとバックエンドでローカル承認します。MODファイルやEveJSが変わると再承認が必要です。作者の対応宣言は変わりません。",
        "선택한 모드를 이 설치와 백엔드에서 로컬 승인합니다. 모드 파일이나 EveJS가 바뀌면 다시 승인해야 합니다. 제작자의 지원 선언은 유지됩니다.",
        "Approbation locale des mods sélectionnés pour cette installation et ce backend. Toute modification des fichiers ou d’EveJS exige une nouvelle approbation. La déclaration de l’auteur reste inchangée.",
        "Lokale Freigabe der ausgewählten Mods für diese Installation und dieses Backend. Änderungen an Mod-Dateien oder EveJS erfordern eine neue Freigabe. Die Autorenangaben bleiben unverändert.",
        "Lokale goedkeuring voor geselecteerde mods, deze installatie en deze backend. Na wijzigingen aan modbestanden of EveJS is opnieuw goedkeuring nodig. De verklaring van de maker blijft ongewijzigd.",
        "Локальное разрешение выбранных модов для этой установки и бэкенда. Изменения файлов модов или EveJS потребуют нового разрешения. Заявление автора не меняется.",
    ),
    "Select the mods to remember. Unselected mods will be reviewed next.": (
        "选择要记住的模组。随后将继续审核未选中的模组。", "承認を保存するMODを選んでください。未選択のMODは次に確認します。", "승인을 기억할 모드를 선택하세요. 선택하지 않은 모드는 다음에 검토합니다.",
        "Sélectionnez les mods à mémoriser. Les autres seront examinés ensuite.", "Mods zum Merken auswählen. Die übrigen Mods werden anschließend geprüft.", "Selecteer welke mods je wilt onthouden. Daarna beoordeel je de overige mods.", "Выберите моды для сохранения разрешения. Остальные будут рассмотрены далее.",
    ),
    "Remember {mod}": (
        "记住 {mod} 的批准", "{mod} の承認を保存", "{mod} 승인 기억", "Mémoriser {mod}", "{mod} merken", "{mod} onthouden", "Запомнить разрешение для {mod}",
    ),
    "Declares EveJS: {versions}": (
        "声明支持 EveJS：{versions}", "対応宣言の EveJS: {versions}", "지원 선언 EveJS: {versions}", "EveJS déclarés : {versions}", "Deklariert EveJS: {versions}", "Verklaarde EveJS-versies: {versions}", "Заявленные версии EveJS: {versions}",
    ),
    "Run once": (
        "仅运行一次", "今回のみ実行", "한 번 실행", "Exécuter une fois", "Einmal ausführen", "Eenmalig uitvoeren", "Запустить один раз",
    ),
    "Disable remaining mods": (
        "禁用剩余模组", "残りのMODを無効化", "나머지 모드 비활성화", "Désactiver les mods restants", "Übrige Mods deaktivieren", "Overige mods uitschakelen", "Отключить оставшиеся моды",
    ),
    "Show compatibility prompts again for this installation. Mod files and author declarations stay unchanged.": (
        "为此安装重新显示兼容性提示。模组文件和作者声明保持不变。", "このインストールで互換性の確認を再表示します。MODファイルと作者の宣言は変わりません。", "이 설치에서 호환성 확인을 다시 표시합니다. 모드 파일과 제작자의 선언은 바뀌지 않습니다.",
        "Réafficher les demandes de compatibilité pour cette installation. Les fichiers et déclarations des auteurs restent inchangés.", "Kompatibilitätsabfragen für diese Installation wieder anzeigen. Mod-Dateien und Autorenangaben bleiben unverändert.", "Compatibiliteitsvragen voor deze installatie opnieuw tonen. Modbestanden en verklaringen van makers blijven ongewijzigd.", "Снова показывать запросы совместимости для этой установки. Файлы модов и заявления авторов не меняются.",
    ),
    "Local approvals forgotten. Mod files and author declarations were not changed.": (
        "本地批准已清除。模组文件和作者声明未更改。", "ローカル承認を削除しました。MODファイルと作者の宣言は変更していません。", "로컬 승인을 지웠습니다. 모드 파일과 제작자의 선언은 바뀌지 않았습니다.",
        "Approbations locales effacées. Les fichiers et déclarations des auteurs sont inchangés.", "Lokale Freigaben gelöscht. Mod-Dateien und Autorenangaben wurden nicht geändert.", "Lokale goedkeuringen gewist. Modbestanden en verklaringen van makers zijn niet gewijzigd.", "Локальные разрешения сброшены. Файлы модов и заявления авторов не изменены.",
    ),
}
_ROWS.update({'Docker preload check': ('Docker 预加载检查',
                          'Docker のプリロード確認',
                          'Docker 사전 로드 확인',
                          'Vérification du préchargement Docker',
                          'Docker-Vorladen prüfen',
                          'Voorladen in Docker controleren',
                          'Проверка предзагрузки в Docker'),
 'Docker image unverified.': ('尚未验证 Docker 镜像。',
                              'Docker イメージは未確認です。',
                              'Docker 이미지가 확인되지 않았습니다.',
                              'Image Docker non vérifiée.',
                              'Docker-Image nicht geprüft.',
                              'Docker-image niet geverifieerd.',
                              'Образ Docker не проверен.'),
 'Docker server bind mount.': ('Docker 服务器使用绑定挂载。',
                               'Docker サーバーのバインドマウントです。',
                               'Docker 서버의 바인드 마운트입니다.',
                               'Montage lié du serveur Docker.',
                               'Bind-Mount des Docker-Servers.',
                               'Bind-mount van de Docker-server.',
                               'Привязанный каталог сервера Docker.'),
 'Refresh Mods after changing Docker projects.': ('切换 Docker 项目后请刷新模组列表。',
                                                  'Docker プロジェクトの切り替え後に MOD 一覧を更新してください。',
                                                  'Docker 프로젝트를 바꾼 후 모드 목록을 새로 고치세요.',
                                                  'Après un changement de projet Docker, actualisez la liste '
                                                  'des mods.',
                                                  'Aktualisiere nach dem Wechsel des Docker-Projekts die '
                                                  'Mod-Liste.',
                                                  'Vernieuw de modlijst na het wisselen van Docker-project.',
                                                  'После смены проекта Docker обновите список модов.'),
 'Mod selection changed before Docker startup. Refresh Mods.': ('Docker 启动前模组选择已更改。请刷新模组列表。',
                                                                'Docker の起動前に MOD の選択が変わりました。一覧を更新してください。',
                                                                'Docker 시작 전에 선택한 모드가 바뀌었습니다. 모드 목록을 새로 '
                                                                '고치세요.',
                                                                'La sélection de mods a changé avant le '
                                                                'démarrage de Docker. Actualisez la liste.',
                                                                'Die Mod-Auswahl hat sich vor dem '
                                                                'Docker-Start geändert. Aktualisiere die '
                                                                'Mod-Liste.',
                                                                'De modselectie is vóór het starten van '
                                                                'Docker veranderd. Vernieuw de modlijst.',
                                                                'До запуска Docker набор модов изменился. '
                                                                'Обновите список модов.'),
 'Preload unverified. This package has different or unreadable checks.': ('尚未验证预加载。此包的检查代码已更改或无法读取。',
                                                                          'プリロードは未確認です。このパッケージの検証コードが異なるか、読み取れません。',
                                                                          '사전 로드가 확인되지 않았습니다. 패키지의 검사 코드가 '
                                                                          '다르거나 읽을 수 없습니다.',
                                                                          'Préchargement non vérifié. Le '
                                                                          'code de vérification du paquet '
                                                                          'diffère ou est illisible.',
                                                                          'Vorladen nicht bestätigt. Der '
                                                                          'Prüfcode des Pakets weicht ab '
                                                                          'oder ist nicht lesbar.',
                                                                          'Voorladen niet bevestigd. De '
                                                                          'controlecode van het pakket wijkt '
                                                                          'af of is onleesbaar.',
                                                                          'Предзагрузка не подтверждена. Код '
                                                                          'проверки в пакете отличается или '
                                                                          'не читается.'),
 'Preload unverified. Required server files are missing or unreadable.': ('尚未验证预加载。缺少必要的服务器文件或文件无法读取。',
                                                                          'プリロードは未確認です。必要なサーバーファイルがないか、読み取れません。',
                                                                          '사전 로드가 확인되지 않았습니다. 필요한 서버 파일이 없거나 '
                                                                          '읽을 수 없습니다.',
                                                                          'Préchargement non vérifié. Des '
                                                                          'fichiers requis du serveur sont '
                                                                          'absents ou illisibles.',
                                                                          'Vorladen nicht bestätigt. '
                                                                          'Erforderliche Serverdateien '
                                                                          'fehlen oder sind nicht lesbar.',
                                                                          'Voorladen niet bevestigd. '
                                                                          'Vereiste serverbestanden '
                                                                          'ontbreken of zijn onleesbaar.',
                                                                          'Предзагрузка не подтверждена. '
                                                                          'Нужные файлы сервера отсутствуют '
                                                                          'или не читаются.'),
 'Preload unverified. File checks alone cannot confirm that this mod started.': ('尚未验证预加载。仅凭文件检查无法确认此模组是否已启动。',
                                                                                 'プリロードは未確認です。ファイルの検査だけでは '
                                                                                 'MOD の起動を確認できません。',
                                                                                 '사전 로드가 확인되지 않았습니다. 파일 '
                                                                                 '검사만으로는 모드가 시작됐는지 알 수 없습니다.',
                                                                                 'Préchargement non vérifié. '
                                                                                 'Les fichiers seuls ne '
                                                                                 'confirment pas le '
                                                                                 'démarrage du mod.',
                                                                                 'Vorladen nicht bestätigt. '
                                                                                 'Die Dateien allein belegen '
                                                                                 'keinen erfolgreichen '
                                                                                 'Mod-Start.',
                                                                                 'Voorladen niet bevestigd. '
                                                                                 'Een bestandscontrole '
                                                                                 'alleen toont niet aan dat '
                                                                                 'de mod is gestart.',
                                                                                 'Предзагрузка не '
                                                                                 'подтверждена. Проверки '
                                                                                 'файлов недостаточно, чтобы '
                                                                                 'подтвердить запуск мода.'),
 'Docker image unverified. Project files conflict with {mod} — {detail}.': ('尚未验证 Docker 镜像。项目文件与 {mod} '
                                                                            '冲突（{detail}）。',
                                                                            'Docker イメージは未確認です。プロジェクト内のファイルが '
                                                                            '{mod} と競合します（{detail}）。',
                                                                            'Docker 이미지가 확인되지 않았습니다. 프로젝트 '
                                                                            '파일이 {mod} 모드와 충돌합니다 ({detail}).',
                                                                            'Image Docker non vérifiée. Des '
                                                                            'fichiers du projet sont '
                                                                            'incompatibles avec {mod} — '
                                                                            '{detail}.',
                                                                            'Docker-Image nicht geprüft. '
                                                                            'Projektdateien sind mit {mod} '
                                                                            'inkompatibel — {detail}.',
                                                                            'Docker-image niet geverifieerd. '
                                                                            'Projectbestanden botsen met '
                                                                            '{mod} — {detail}.',
                                                                            'Образ Docker не проверен. Файлы '
                                                                            'проекта конфликтуют с модом '
                                                                            '{mod} — {detail}.'),
 '{mod} is incompatible with these server files — {detail}. Disable it or install a compatible package.': ('{mod} '
                                                                                                           '与以下服务器文件不兼容（{detail}）。请禁用该模组或安装兼容的包。',
                                                                                                           '{mod} '
                                                                                                           'は次のサーバーファイルに対応していません（{detail}）。MOD '
                                                                                                           'を無効にするか、対応するパッケージをインストールしてください。',
                                                                                                           '{mod} '
                                                                                                           '모드는 '
                                                                                                           '다음 '
                                                                                                           '서버 '
                                                                                                           '파일과 '
                                                                                                           '호환되지 '
                                                                                                           '않습니다 '
                                                                                                           '({detail}). '
                                                                                                           '모드를 '
                                                                                                           '끄거나 '
                                                                                                           '호환되는 '
                                                                                                           '패키지를 '
                                                                                                           '설치하세요.',
                                                                                                           '{mod} '
                                                                                                           'est '
                                                                                                           'incompatible '
                                                                                                           'avec '
                                                                                                           'ces '
                                                                                                           'fichiers '
                                                                                                           'du '
                                                                                                           'serveur '
                                                                                                           '— '
                                                                                                           '{detail}. '
                                                                                                           'Désactivez '
                                                                                                           'ce '
                                                                                                           'mod '
                                                                                                           'ou '
                                                                                                           'installez '
                                                                                                           'un '
                                                                                                           'paquet '
                                                                                                           'compatible.',
                                                                                                           '{mod} '
                                                                                                           'ist '
                                                                                                           'mit '
                                                                                                           'diesen '
                                                                                                           'Serverdateien '
                                                                                                           'inkompatibel '
                                                                                                           '— '
                                                                                                           '{detail}. '
                                                                                                           'Deaktiviere '
                                                                                                           'die '
                                                                                                           'Mod '
                                                                                                           'oder '
                                                                                                           'installiere '
                                                                                                           'ein '
                                                                                                           'kompatibles '
                                                                                                           'Paket.',
                                                                                                           '{mod} '
                                                                                                           'is '
                                                                                                           'niet '
                                                                                                           'compatibel '
                                                                                                           'met '
                                                                                                           'deze '
                                                                                                           'serverbestanden '
                                                                                                           '— '
                                                                                                           '{detail}. '
                                                                                                           'Schakel '
                                                                                                           'de '
                                                                                                           'mod '
                                                                                                           'uit '
                                                                                                           'of '
                                                                                                           'installeer '
                                                                                                           'een '
                                                                                                           'compatibel '
                                                                                                           'pakket.',
                                                                                                           'Мод '
                                                                                                           '{mod} '
                                                                                                           'несовместим '
                                                                                                           'с '
                                                                                                           'этими '
                                                                                                           'файлами '
                                                                                                           'сервера '
                                                                                                           '— '
                                                                                                           '{detail}. '
                                                                                                           'Отключите '
                                                                                                           'мод '
                                                                                                           'или '
                                                                                                           'установите '
                                                                                                           'совместимый '
                                                                                                           'пакет.'),
 'miningRuntime.js (Game can start with AutoMining inactive)': ('miningRuntime.js（游戏服务器可能在 AutoMining '
                                                                '未启用的情况下启动）',
                                                                'miningRuntime.js（AutoMining '
                                                                'が動作しなくてもゲームサーバーは起動できます）',
                                                                'miningRuntime.js (AutoMining이 작동하지 않아도 게임 '
                                                                '서버가 시작될 수 있음)',
                                                                'miningRuntime.js (le serveur peut démarrer '
                                                                'sans activer AutoMining)',
                                                                'miningRuntime.js (der Spielserver kann ohne '
                                                                'aktives AutoMining starten)',
                                                                'miningRuntime.js (de gameserver kan starten '
                                                                'zonder dat AutoMining actief is)',
                                                                'miningRuntime.js (игровой сервер может '
                                                                'запуститься без AutoMining)'),
 'wallet receipt (executeIdempotently)': ('钱包回执 (executeIdempotently)',
                                          'ウォレットの処理記録 (executeIdempotently)',
                                          '지갑 처리 기록 (executeIdempotently)',
                                          'reçu du portefeuille (executeIdempotently)',
                                          'Kontobeleg (executeIdempotently)',
                                          'transactiebewijs (executeIdempotently)',
                                          'квитанция кошелька (executeIdempotently)'),
 'wallet transport (walletAuthorityMirror)': ('钱包数据传输 (walletAuthorityMirror)',
                                              'ウォレットのデータ転送 (walletAuthorityMirror)',
                                              '지갑 데이터 전송 (walletAuthorityMirror)',
                                              'transmission des données du portefeuille '
                                              '(walletAuthorityMirror)',
                                              'Übertragung der Kontodaten (walletAuthorityMirror)',
                                              'overdracht van portemonneegegevens (walletAuthorityMirror)',
                                              'передача данных кошелька (walletAuthorityMirror)'),
 'wallet worker (cloneValue)': ('钱包工作进程 (cloneValue)',
                                'ウォレットの処理プロセス (cloneValue)',
                                '지갑 처리 프로세스 (cloneValue)',
                                'processus du portefeuille (cloneValue)',
                                'Kontoprozess (cloneValue)',
                                'achtergrondproces van de portemonnee (cloneValue)',
                                'рабочий процесс кошелька (cloneValue)'),
 'legacy wallet recovery': ('旧版钱包恢复',
                            '旧ウォレットの復旧',
                            '이전 지갑 복구',
                            'récupération de l’ancien portefeuille',
                            'Wiederherstellung des alten Kontos',
                            'herstel van de oude portemonnee',
                            'восстановление старого кошелька')})
_ROWS['Continue with startup checks this time? This choice does not confirm that the mods work.'] = ('这次要继续启动检查吗？该选择无法确认模组是否正常工作。', '今回の起動チェックを続けますか？この選択で Mod の動作が確認されるわけではありません。', '이번 시작 검사를 계속할까요? 이 선택은 모드가 작동함을 확인해 주지 않습니다.', 'Poursuivre les vérifications de démarrage cette fois-ci ? Ce choix ne confirme pas que les mods fonctionnent.', 'Die Startprüfungen diesmal fortsetzen? Diese Wahl bestätigt nicht, dass die Mods funktionieren.', 'Deze keer doorgaan met de opstartcontroles? Deze keuze bevestigt niet dat de mods werken.', 'Продолжить проверки запуска в этот раз? Ваш выбор не подтверждает работоспособность модов.')
_ROWS.update({'NPC Market Buyers is blocked. This package cannot verify Living Universe wallet and Market safeguards before replacing Market. Leave it disabled or use a reviewed update.': ('已阻止 '
                                                                                                                                                                                'NPC '
                                                                                                                                                                                'Market '
                                                                                                                                                                                'Buyers。此版本在替换市场服务前无法验证 '
                                                                                                                                                                                'Living '
                                                                                                                                                                                'Universe '
                                                                                                                                                                                '的钱包和市场保护措施。请保持禁用或改用已审核的更新。',
                                                                                                                                                                                'NPC '
                                                                                                                                                                                'Market '
                                                                                                                                                                                'Buyers '
                                                                                                                                                                                'をブロックしました。この版では市場サービスを置き換える前に '
                                                                                                                                                                                'Living '
                                                                                                                                                                                'Universe '
                                                                                                                                                                                'のウォレットと市場の保護機能を確認できません。無効のままにするか、審査済みの更新版を使用してください。',
                                                                                                                                                                                'NPC '
                                                                                                                                                                                'Market '
                                                                                                                                                                                'Buyers가 '
                                                                                                                                                                                '차단되었습니다. '
                                                                                                                                                                                '이 '
                                                                                                                                                                                '버전은 '
                                                                                                                                                                                '마켓을 '
                                                                                                                                                                                '교체하기 '
                                                                                                                                                                                '전에 '
                                                                                                                                                                                'Living '
                                                                                                                                                                                'Universe의 '
                                                                                                                                                                                '지갑 '
                                                                                                                                                                                '및 '
                                                                                                                                                                                '마켓 '
                                                                                                                                                                                '보호 '
                                                                                                                                                                                '기능을 '
                                                                                                                                                                                '확인할 '
                                                                                                                                                                                '수 '
                                                                                                                                                                                '없습니다. '
                                                                                                                                                                                '비활성 '
                                                                                                                                                                                '상태로 '
                                                                                                                                                                                '두거나 '
                                                                                                                                                                                '검토된 '
                                                                                                                                                                                '업데이트를 '
                                                                                                                                                                                '사용하세요.',
                                                                                                                                                                                'NPC '
                                                                                                                                                                                'Market '
                                                                                                                                                                                'Buyers '
                                                                                                                                                                                'est '
                                                                                                                                                                                'bloqué. '
                                                                                                                                                                                'Cette '
                                                                                                                                                                                'version '
                                                                                                                                                                                'ne '
                                                                                                                                                                                'peut '
                                                                                                                                                                                'pas '
                                                                                                                                                                                'vérifier '
                                                                                                                                                                                'les '
                                                                                                                                                                                'protections '
                                                                                                                                                                                'du '
                                                                                                                                                                                'portefeuille '
                                                                                                                                                                                'et '
                                                                                                                                                                                'du '
                                                                                                                                                                                'marché '
                                                                                                                                                                                'de '
                                                                                                                                                                                'Living '
                                                                                                                                                                                'Universe '
                                                                                                                                                                                'avant '
                                                                                                                                                                                'de '
                                                                                                                                                                                'remplacer '
                                                                                                                                                                                'le '
                                                                                                                                                                                'marché. '
                                                                                                                                                                                'Laissez '
                                                                                                                                                                                'le '
                                                                                                                                                                                'mod '
                                                                                                                                                                                'désactivé '
                                                                                                                                                                                'ou '
                                                                                                                                                                                'installez '
                                                                                                                                                                                'une '
                                                                                                                                                                                'mise '
                                                                                                                                                                                'à '
                                                                                                                                                                                'jour '
                                                                                                                                                                                'vérifiée.',
                                                                                                                                                                                'NPC '
                                                                                                                                                                                'Market '
                                                                                                                                                                                'Buyers '
                                                                                                                                                                                'ist '
                                                                                                                                                                                'gesperrt. '
                                                                                                                                                                                'Vor '
                                                                                                                                                                                'dem '
                                                                                                                                                                                'Ersetzen '
                                                                                                                                                                                'des '
                                                                                                                                                                                'Marktes '
                                                                                                                                                                                'kann '
                                                                                                                                                                                'diese '
                                                                                                                                                                                'Version '
                                                                                                                                                                                'den '
                                                                                                                                                                                'Schutz '
                                                                                                                                                                                'von '
                                                                                                                                                                                'Wallet '
                                                                                                                                                                                'und '
                                                                                                                                                                                'Markt '
                                                                                                                                                                                'in '
                                                                                                                                                                                'Living '
                                                                                                                                                                                'Universe '
                                                                                                                                                                                'nicht '
                                                                                                                                                                                'prüfen. '
                                                                                                                                                                                'Lassen '
                                                                                                                                                                                'Sie '
                                                                                                                                                                                'die '
                                                                                                                                                                                'Mod '
                                                                                                                                                                                'deaktiviert '
                                                                                                                                                                                'oder '
                                                                                                                                                                                'installieren '
                                                                                                                                                                                'Sie '
                                                                                                                                                                                'ein '
                                                                                                                                                                                'geprüftes '
                                                                                                                                                                                'Update.',
                                                                                                                                                                                'NPC '
                                                                                                                                                                                'Market '
                                                                                                                                                                                'Buyers '
                                                                                                                                                                                'is '
                                                                                                                                                                                'geblokkeerd. '
                                                                                                                                                                                'Deze '
                                                                                                                                                                                'versie '
                                                                                                                                                                                'kan '
                                                                                                                                                                                'de '
                                                                                                                                                                                'beveiliging '
                                                                                                                                                                                'van '
                                                                                                                                                                                'de '
                                                                                                                                                                                'portemonnee '
                                                                                                                                                                                'en '
                                                                                                                                                                                'de '
                                                                                                                                                                                'markt '
                                                                                                                                                                                'in '
                                                                                                                                                                                'Living '
                                                                                                                                                                                'Universe '
                                                                                                                                                                                'niet '
                                                                                                                                                                                'controleren '
                                                                                                                                                                                'voordat '
                                                                                                                                                                                'de '
                                                                                                                                                                                'markt '
                                                                                                                                                                                'wordt '
                                                                                                                                                                                'vervangen. '
                                                                                                                                                                                'Laat '
                                                                                                                                                                                'de '
                                                                                                                                                                                'mod '
                                                                                                                                                                                'uit '
                                                                                                                                                                                'of '
                                                                                                                                                                                'gebruik '
                                                                                                                                                                                'een '
                                                                                                                                                                                'gecontroleerde '
                                                                                                                                                                                'update.',
                                                                                                                                                                                'Мод '
                                                                                                                                                                                'NPC '
                                                                                                                                                                                'Market '
                                                                                                                                                                                'Buyers '
                                                                                                                                                                                'заблокирован. '
                                                                                                                                                                                'Эта '
                                                                                                                                                                                'версия '
                                                                                                                                                                                'не '
                                                                                                                                                                                'может '
                                                                                                                                                                                'проверить '
                                                                                                                                                                                'защиту '
                                                                                                                                                                                'кошелька '
                                                                                                                                                                                'и '
                                                                                                                                                                                'рынка '
                                                                                                                                                                                'Living '
                                                                                                                                                                                'Universe '
                                                                                                                                                                                'перед '
                                                                                                                                                                                'заменой '
                                                                                                                                                                                'рынка. '
                                                                                                                                                                                'Оставьте '
                                                                                                                                                                                'мод '
                                                                                                                                                                                'отключённым '
                                                                                                                                                                                'или '
                                                                                                                                                                                'установите '
                                                                                                                                                                                'проверенное '
                                                                                                                                                                                'обновление.'),
 'AutoMining is blocked. This package can leave mining inactive even when Game starts. Leave it disabled or use an update reviewed for Living Universe mining.': ('已阻止 '
                                                                                                                                                                  'AutoMining。即使游戏服务启动，自动采矿也可能未启用。请保持禁用或改用已通过 '
                                                                                                                                                                  'Living '
                                                                                                                                                                  'Universe '
                                                                                                                                                                  '采矿审核的更新。',
                                                                                                                                                                  'AutoMining '
                                                                                                                                                                  'をブロックしました。ゲームサーバーが起動しても自動採掘が動作しない場合があります。無効のままにするか、Living '
                                                                                                                                                                  'Universe '
                                                                                                                                                                  'の採掘機能で検証済みの更新版を使用してください。',
                                                                                                                                                                  'AutoMining이 '
                                                                                                                                                                  '차단되었습니다. '
                                                                                                                                                                  '게임 '
                                                                                                                                                                  '서버가 '
                                                                                                                                                                  '시작돼도 '
                                                                                                                                                                  '자동 '
                                                                                                                                                                  '채굴이 '
                                                                                                                                                                  '작동하지 '
                                                                                                                                                                  '않을 '
                                                                                                                                                                  '수 '
                                                                                                                                                                  '있습니다. '
                                                                                                                                                                  '비활성 '
                                                                                                                                                                  '상태로 '
                                                                                                                                                                  '두거나 '
                                                                                                                                                                  'Living '
                                                                                                                                                                  'Universe '
                                                                                                                                                                  '채굴 '
                                                                                                                                                                  '기능과의 '
                                                                                                                                                                  '호환성을 '
                                                                                                                                                                  '검토한 '
                                                                                                                                                                  '업데이트를 '
                                                                                                                                                                  '사용하세요.',
                                                                                                                                                                  'AutoMining '
                                                                                                                                                                  'est '
                                                                                                                                                                  'bloqué. '
                                                                                                                                                                  'Le '
                                                                                                                                                                  'minage '
                                                                                                                                                                  'automatique '
                                                                                                                                                                  'peut '
                                                                                                                                                                  'rester '
                                                                                                                                                                  'inactif '
                                                                                                                                                                  'même '
                                                                                                                                                                  'si '
                                                                                                                                                                  'le '
                                                                                                                                                                  'serveur '
                                                                                                                                                                  'de '
                                                                                                                                                                  'jeu '
                                                                                                                                                                  'démarre. '
                                                                                                                                                                  'Laissez '
                                                                                                                                                                  'le '
                                                                                                                                                                  'mod '
                                                                                                                                                                  'désactivé '
                                                                                                                                                                  'ou '
                                                                                                                                                                  'utilisez '
                                                                                                                                                                  'une '
                                                                                                                                                                  'mise '
                                                                                                                                                                  'à '
                                                                                                                                                                  'jour '
                                                                                                                                                                  'vérifiée '
                                                                                                                                                                  'pour '
                                                                                                                                                                  'le '
                                                                                                                                                                  'minage '
                                                                                                                                                                  'dans '
                                                                                                                                                                  'Living '
                                                                                                                                                                  'Universe.',
                                                                                                                                                                  'AutoMining '
                                                                                                                                                                  'ist '
                                                                                                                                                                  'gesperrt. '
                                                                                                                                                                  'Der '
                                                                                                                                                                  'automatische '
                                                                                                                                                                  'Bergbau '
                                                                                                                                                                  'kann '
                                                                                                                                                                  'trotz '
                                                                                                                                                                  'gestartetem '
                                                                                                                                                                  'Spielserver '
                                                                                                                                                                  'inaktiv '
                                                                                                                                                                  'bleiben. '
                                                                                                                                                                  'Lassen '
                                                                                                                                                                  'Sie '
                                                                                                                                                                  'die '
                                                                                                                                                                  'Mod '
                                                                                                                                                                  'deaktiviert '
                                                                                                                                                                  'oder '
                                                                                                                                                                  'verwenden '
                                                                                                                                                                  'Sie '
                                                                                                                                                                  'ein '
                                                                                                                                                                  'für '
                                                                                                                                                                  'den '
                                                                                                                                                                  'Bergbau '
                                                                                                                                                                  'in '
                                                                                                                                                                  'Living '
                                                                                                                                                                  'Universe '
                                                                                                                                                                  'geprüftes '
                                                                                                                                                                  'Update.',
                                                                                                                                                                  'AutoMining '
                                                                                                                                                                  'is '
                                                                                                                                                                  'geblokkeerd. '
                                                                                                                                                                  'Automatische '
                                                                                                                                                                  'mijnbouw '
                                                                                                                                                                  'kan '
                                                                                                                                                                  'uit '
                                                                                                                                                                  'blijven '
                                                                                                                                                                  'als '
                                                                                                                                                                  'de '
                                                                                                                                                                  'gameserver '
                                                                                                                                                                  'start. '
                                                                                                                                                                  'Laat '
                                                                                                                                                                  'de '
                                                                                                                                                                  'mod '
                                                                                                                                                                  'uit '
                                                                                                                                                                  'of '
                                                                                                                                                                  'gebruik '
                                                                                                                                                                  'een '
                                                                                                                                                                  'update '
                                                                                                                                                                  'die '
                                                                                                                                                                  'is '
                                                                                                                                                                  'gecontroleerd '
                                                                                                                                                                  'voor '
                                                                                                                                                                  'mijnbouw '
                                                                                                                                                                  'in '
                                                                                                                                                                  'Living '
                                                                                                                                                                  'Universe.',
                                                                                                                                                                  'Мод '
                                                                                                                                                                  'AutoMining '
                                                                                                                                                                  'заблокирован. '
                                                                                                                                                                  'Автодобыча '
                                                                                                                                                                  'может '
                                                                                                                                                                  'не '
                                                                                                                                                                  'включиться '
                                                                                                                                                                  'даже '
                                                                                                                                                                  'при '
                                                                                                                                                                  'запуске '
                                                                                                                                                                  'игрового '
                                                                                                                                                                  'сервера. '
                                                                                                                                                                  'Оставьте '
                                                                                                                                                                  'мод '
                                                                                                                                                                  'отключённым '
                                                                                                                                                                  'или '
                                                                                                                                                                  'установите '
                                                                                                                                                                  'обновление, '
                                                                                                                                                                  'проверенное '
                                                                                                                                                                  'для '
                                                                                                                                                                  'добычи '
                                                                                                                                                                  'в '
                                                                                                                                                                  'Living '
                                                                                                                                                                  'Universe.')})
_ROWS.update({'Restored {mod} {version} and kept it disabled. This installation blocks activation. Review the warning in Mods.': ('已恢复 '
                                                                                                                     '{mod} '
                                                                                                                     '{version} '
                                                                                                                     '并保持禁用。此安装阻止启用该模组。请查看模组页面中的警告。',
                                                                                                                     '{mod} '
                                                                                                                     '{version} '
                                                                                                                     'を復元し、無効のままにしました。この環境では有効化がブロックされています。MOD '
                                                                                                                     'ページの警告を確認してください。',
                                                                                                                     '{mod} '
                                                                                                                     '{version}을 '
                                                                                                                     '복구하고 '
                                                                                                                     '비활성 '
                                                                                                                     '상태로 '
                                                                                                                     '유지했습니다. '
                                                                                                                     '이 '
                                                                                                                     '설치 '
                                                                                                                     '환경에서는 '
                                                                                                                     '활성화가 '
                                                                                                                     '차단됩니다. '
                                                                                                                     '모드 '
                                                                                                                     '페이지의 '
                                                                                                                     '경고를 '
                                                                                                                     '확인하세요.',
                                                                                                                     '{mod} '
                                                                                                                     '{version} '
                                                                                                                     'a '
                                                                                                                     'été '
                                                                                                                     'restauré '
                                                                                                                     'et '
                                                                                                                     'reste '
                                                                                                                     'désactivé. '
                                                                                                                     'Cette '
                                                                                                                     'installation '
                                                                                                                     'bloque '
                                                                                                                     'son '
                                                                                                                     'activation. '
                                                                                                                     'Consultez '
                                                                                                                     'l’avertissement '
                                                                                                                     'dans '
                                                                                                                     'Mods.',
                                                                                                                     '{mod} '
                                                                                                                     '{version} '
                                                                                                                     'wurde '
                                                                                                                     'wiederhergestellt '
                                                                                                                     'und '
                                                                                                                     'bleibt '
                                                                                                                     'deaktiviert. '
                                                                                                                     'Diese '
                                                                                                                     'Installation '
                                                                                                                     'blockiert '
                                                                                                                     'die '
                                                                                                                     'Aktivierung. '
                                                                                                                     'Beachten '
                                                                                                                     'Sie '
                                                                                                                     'den '
                                                                                                                     'Warnhinweis '
                                                                                                                     'unter '
                                                                                                                     'Mods.',
                                                                                                                     '{mod} '
                                                                                                                     '{version} '
                                                                                                                     'is '
                                                                                                                     'hersteld '
                                                                                                                     'en '
                                                                                                                     'blijft '
                                                                                                                     'uitgeschakeld. '
                                                                                                                     'Deze '
                                                                                                                     'installatie '
                                                                                                                     'blokkeert '
                                                                                                                     'activering. '
                                                                                                                     'Bekijk '
                                                                                                                     'de '
                                                                                                                     'waarschuwing '
                                                                                                                     'onder '
                                                                                                                     'Mods.',
                                                                                                                     'Мод '
                                                                                                                     '{mod} '
                                                                                                                     '{version} '
                                                                                                                     'восстановлен '
                                                                                                                     'и '
                                                                                                                     'оставлен '
                                                                                                                     'отключённым. '
                                                                                                                     'Активация '
                                                                                                                     'для '
                                                                                                                     'этой '
                                                                                                                     'установки '
                                                                                                                     'заблокирована. '
                                                                                                                     'См. '
                                                                                                                     'предупреждение '
                                                                                                                     'в '
                                                                                                                     'разделе '
                                                                                                                     'модов.')})
_ROWS['Mod blocked. The installation looks incomplete. Check the folder and edition, then retry.'] = (
    '模组已被阻止。安装似乎不完整。请检查文件夹和版本后重试。',
    'インストールが不完全なため、MOD をブロックしました。フォルダーとエディションを確認して再試行してください。',
    '설치가 불완전한 것 같아 모드를 차단했습니다. 폴더와 에디션을 확인한 후 다시 시도하세요.',
    'Mod bloqué. L’installation semble incomplète. Vérifiez le dossier et l’édition, puis réessayez.',
    'Mod blockiert. Die Installation scheint unvollständig. Prüfe Ordner und Edition und versuche es erneut.',
    'Mod geblokkeerd. De installatie lijkt onvolledig. Controleer de map en editie en probeer het opnieuw.',
    'Мод заблокирован. Похоже, установка неполная. Проверьте папку и редакцию, затем повторите попытку.',
)
SOURCE_PHRASES = tuple(_ROWS)
UI_PHRASES_BY_LANGUAGE = {language: {key: values[index] for key, values in _ROWS.items()} for index, language in enumerate(_LANGUAGES)}
