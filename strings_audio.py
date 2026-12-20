"""EveJS Lab appearance, startup preferences, companion and sound controls."""

ROWS = r'''
Settings|Einstellungen|Instellingen|Paramètres|Настройки|设置|設定|설정
General|Allgemein|Algemeen|Général|Общие|常规|一般|일반
Appearance|Aussehen|Uiterlijk|Apparence|Оформление|外观|外観|외관
Sound & Lyra|Ton & Lyra|Geluid & Lyra|Son et Lyra|Звук и Лира|声音与 Lyra|音声と Lyra|사운드 및 Lyra
Client & pilots|Client & Piloten|Client & piloten|Client et pilotes|Клиент и пилоты|客户端与飞行员|クライアントとパイロット|클라이언트 및 파일럿
Runtime|Laufzeit|Runtime|Exécution|Среда запуска|运行环境|実行環境|실행 환경
Maintenance|Wartung|Onderhoud|Maintenance|Обслуживание|维护|メンテナンス|유지 관리
A Tabs|A Reiter|A Tabbladen|A Onglets|A Вкладки|A 标签页|A タブ|A 탭
B Menu|B Menü|B Menu|B Menu|B Меню|B 菜单|B メニュー|B 메뉴
Startup, installation and close behavior|Start, Installation und Schließen|Opstarten, installatie en afsluiten|Démarrage, installation et fermeture|Запуск, установка и закрытие|启动、安装与关闭行为|起動、インストール、終了時の動作|시작, 설치 및 종료 동작
Faction colors and backgrounds|Fraktionsfarben und Hintergründe|Factiekleuren en achtergronden|Couleurs et décors de la faction|Цвета и фон фракции|势力配色与背景|勢力の配色と背景|세력 색상 및 배경
Music, voice and animations|Musik, Stimme und Animationen|Muziek, stem en animaties|Musique, voix et animations|Музыка, голос и анимация|音乐、语音与动画|音楽、音声、アニメーション|음악, 음성 및 애니메이션
Client paths, launch options and hidden pilots|Clientpfade, Startoptionen und ausgeblendete Piloten|Clientpaden, startopties en verborgen piloten|Chemins du client, options de lancement et pilotes masqués|Пути клиента, параметры запуска и скрытые пилоты|客户端路径、启动选项与隐藏的飞行员|クライアントのパス、起動オプション、非表示のパイロット|클라이언트 경로, 시작 옵션 및 숨긴 파일럿
Server, Docker and startup scripts|Server, Docker und Startskripte|Server, Docker en opstartscripts|Serveur, Docker et scripts de démarrage|Сервер, Docker и сценарии запуска|服务器、Docker 和启动脚本|サーバー、Docker、起動スクリプト|서버, Docker 및 시작 스크립트
Updates and reset options|Updates und Zurücksetzen|Updates en herstelopties|Mises à jour et réinitialisation|Обновления и сброс настроек|更新与重置选项|更新とリセット|업데이트 및 초기화
Hover over Settings or click it to choose a section.|Zeige auf Einstellungen oder klicke darauf, um einen Bereich zu wählen.|Beweeg de muis over Instellingen of klik erop om een onderdeel te kiezen.|Survolez les paramètres ou cliquez dessus pour choisir une rubrique.|Наведите курсор на «Настройки» или нажмите, чтобы выбрать раздел.|将鼠标悬停在“设置”上或点击它来选择分类。|設定にカーソルを合わせるかクリックして項目を選びます。|설정에 마우스를 올리거나 클릭하여 항목을 선택하세요.
APPEARANCE|ERSCHEINUNGSBILD|UITERLIJK|APPARENCE|ОФОРМЛЕНИЕ|外观|外観|외관
View Home|Zur Startseite|Naar startpagina|Voir l’accueil|На главную|查看主页|ホームを表示|홈 보기
Applies to the interface and backgrounds.|Gilt für die Oberfläche und die Hintergründe.|Geldt voor de interface en achtergronden.|S’applique à l’interface et aux arrière-plans.|Применяется к интерфейсу и фонам.|应用于界面和背景。|画面と背景に適用されます。|인터페이스와 배경에 적용됩니다.
Applies to the interface and backgrounds in both editions.|Gilt für die Oberfläche und die Hintergründe beider Editionen.|Geldt voor de interface en achtergronden van beide edities.|S’applique à l’interface et aux arrière-plans des deux éditions.|Применяется к интерфейсу и фонам в обеих версиях.|应用于两个版本的界面和背景。|両エディションの画面と背景に適用されます。|두 에디션 모두의 인터페이스와 배경에 적용됩니다.
Reduce motion|Bewegung reduzieren|Minder beweging|Réduire les animations|Меньше анимации|减少动态效果|動きを減らす|동작 줄이기
{faction} / FACTION THEME|{faction} / FRAKTIONSDESIGN|{faction} / FACTIETHEMA|{faction} / THÈME DE FACTION|{faction} / ТЕМА ФРАКЦИИ|{faction} / 势力主题|{faction} / 勢力テーマ|{faction} / 세력 테마
{faction} interface and backgrounds|Oberfläche und Hintergründe von {faction}|Interface en achtergronden van {faction}|Interface et arrière-plans de {faction}|Интерфейс и фоны фракции {faction}|{faction} 界面和背景|{faction} の画面と背景|{faction} 인터페이스와 배경
{faction} ship|Schiff der Fraktion {faction}|Schip van {faction}|Vaisseau de la faction {faction}|Корабль фракции {faction}|{faction} 舰船|{faction} の艦船|{faction} 함선
{faction} station|Station der Fraktion {faction}|Station van {faction}|Station de la faction {faction}|Станция фракции {faction}|{faction} 空间站|{faction} のステーション|{faction} 정거장
STARTUP|STARTVERHALTEN|OPSTARTEN|DÉMARRAGE|ЗАПУСК|启动|起動|시작
STARTUP / {playthrough}|STARTVERHALTEN / {playthrough}|OPSTARTEN / {playthrough}|DÉMARRAGE / {playthrough}|ЗАПУСК / {playthrough}|启动 / {playthrough}|起動 / {playthrough}|시작 / {playthrough}
Auto-start server|Server automatisch starten|Server automatisch starten|Démarrage auto du serveur|Автозапуск сервера|自动启动服务器|サーバーを自動起動|서버 자동 시작
Auto-start market|Markt automatisch starten|Markt automatisch starten|Démarrage auto du marché|Автозапуск рынка|自动启动市场|マーケットを自動起動|마켓 자동 시작
Auto-login character|Charakter automatisch anmelden|Personage automatisch aanmelden|Connexion auto du personnage|Автовход в игру|自动登录角色|キャラクターの自動ログイン|캐릭터 자동 로그인
Close button|Schließen-Schaltfläche|Sluitknop|Bouton Fermer|Кнопка закрытия|关闭按钮|閉じるボタン|닫기 버튼
Changes save automatically. Startup switches apply to this Lab playthrough only. No services or clients will start.|Änderungen werden automatisch gespeichert. Die Startoptionen gelten nur für diesen Lab-Spielstand. Es werden keine Dienste oder Clients gestartet.|Wijzigingen worden automatisch opgeslagen. De opstartopties gelden alleen voor deze speelwereld in het Lab. Er worden geen diensten of clients gestart.|Les modifications sont enregistrées automatiquement. Les options de démarrage ne concernent que cette partie du Lab. Aucun service ni client ne sera lancé.|Изменения сохраняются автоматически. Настройки запуска действуют только для этого мира стенда. Службы и клиенты не запустятся.|更改会自动保存。启动选项仅适用于当前 Lab 存档。不会启动任何服务或客户端。|変更は自動保存されます。起動設定はこの Lab のプレイデータにのみ適用されます。サービスもクライアントも起動しません。|변경 사항은 자동으로 저장됩니다. 시작 설정은 실험실의 이 플레이 기록에만 적용됩니다. 서비스와 클라이언트는 시작되지 않습니다.
Launcher on startup|Launcher beim Start|Launcher bij opstarten|Lanceur au démarrage|Лаунчер при запуске|启动时使用的启动器|起動時のランチャー|시작 시 실행할 런처
Ask every time|Jedes Mal fragen|Elke keer vragen|Toujours demander|Всегда спрашивать|每次询问|毎回確認する|매번 묻기
Applies to all playthroughs. Click the EveJS logo to switch anytime.|Gilt für alle Spielstände. Zum Wechseln jederzeit auf das EveJS-Logo klicken.|Geldt voor alle speelwerelden. Klik op het EveJS-logo om op elk moment te wisselen.|S’applique à toutes les parties. Cliquez sur le logo EveJS pour changer à tout moment.|Действует для всех миров. Для переключения в любой момент нажмите на логотип EveJS.|适用于所有存档。点击 EveJS 标志可随时切换。|すべてのプレイデータに適用されます。EveJS ロゴをクリックするといつでも切り替えられます。|모든 플레이 기록에 적용됩니다. EveJS 로고를 클릭하면 언제든지 전환할 수 있습니다.
Pause music|Musik pausieren|Muziek pauzeren|Mettre la musique en pause|Приостановить музыку|暂停音乐|音楽を一時停止|음악 일시 정지
Play music|Musik abspielen|Muziek afspelen|Écouter la musique|Включить музыку|播放音乐|音楽を再生|음악 재생
Only the soundtrack is affected.|Dies betrifft nur die Musik.|Dit heeft alleen invloed op de muziek.|Seule la musique est concernée.|Влияет только на музыку.|仅影响背景音乐。|BGM にのみ適用されます。|배경 음악에만 적용됩니다.
All audio is muted.|Der gesamte Ton ist stummgeschaltet.|Alle geluid is gedempt.|Tous les sons sont coupés.|Все звуки отключены.|所有声音均已静音。|すべての音声がミュートされています。|모든 소리가 음소거되었습니다.
Music volume is zero.|Die Musiklautstärke liegt bei null.|Het muziekvolume staat op nul.|Le volume de la musique est à zéro.|Громкость музыки на нуле.|音乐音量为零。|音楽の音量がゼロです。|음악 볼륨이 0입니다.
Unrecognized preview audio decoder|Unbekannter Audiodecoder für die Vorschau|Onbekende audiodecoder voor de voorvertoning|Décodeur audio inconnu pour l’aperçu|Неизвестный аудиодекодер для предпросмотра|无法识别预览音频解码器|プレビュー用の音声デコーダーを認識できません|미리 듣기 오디오 디코더를 인식할 수 없습니다
Mod sounds unavailable for this client cache.|Für diesen Client-Cache sind keine Mod-Sounds verfügbar.|Modgeluiden zijn niet beschikbaar voor deze clientcache.|Les sons des mods ne sont pas disponibles pour ce cache client.|Для этого кеша клиента звуки модов недоступны.|此客户端缓存不支持模组音效。|このクライアントキャッシュでは MOD の効果音を使用できません。|이 클라이언트 캐시에서는 모드 효과음을 사용할 수 없습니다.
Mod sound output unavailable.|Tonausgabe für Mods nicht verfügbar.|Geluidsuitvoer voor mods is niet beschikbaar.|La sortie audio des mods est indisponible.|Вывод звуков модов недоступен.|无法输出模组音效。|MOD の効果音を出力できません。|모드 효과음을 출력할 수 없습니다.
LYRA · Check in|LYRA · Begrüßen|LYRA · Begroeten|LYRA · Dire bonjour|LYRA · Поздороваться|LYRA · 打招呼|LYRA · 挨拶する|LYRA · 인사하기
Click for LYRA controls or drag to move|Klicken für die LYRA-Steuerung oder ziehen zum Verschieben|Klik voor de bediening van LYRA of sleep om te verplaatsen|Cliquez pour accéder aux commandes de LYRA ou faites glisser pour la déplacer|Нажмите для управления LYRA или перетащите её в другое место|点击打开 LYRA 控制面板，拖动可移动位置|クリックで LYRA の操作パネルを開き、ドラッグで移動します|클릭하면 LYRA 제어판이 열리고 드래그하면 이동합니다
Check in|Begrüßen|Begroeten|Dire bonjour|Поздороваться|打招呼|挨拶する|인사하기
Hey, you can hear me again!|Hey, du kannst mich wieder hören!|Hé, je kunt me weer horen!|Hé, tu peux de nouveau m’entendre !|Эй, меня снова слышно!|嘿，你又能听到我的声音啦！|ねえ、また私の声が聞こえるよ！|이제 제 목소리가 다시 들리죠!
Sound restored.|Ton wieder an.|Geluid weer aan.|Son rétabli.|Звук включён.|声音已恢复。|音声が戻りました。|소리가 다시 켜졌어요.
Announcements off.|Ansagen deaktiviert.|Meldingen uit.|Annonces désactivées.|Оповещения выключены.|语音通知已关闭。|アナウンスを無効にしました。|음성 안내가 꺼졌습니다.
Scroll to adjust music volume.|Scrollen, um die Musiklautstärke zu ändern.|Scrol om het muziekvolume te regelen.|Utilisez la molette pour régler le volume de la musique.|Прокрутите колёсико, чтобы изменить громкость музыки.|滚动鼠标滚轮可调节音乐音量。|スクロールして音楽の音量を調整。|스크롤하여 음악 음량을 조절하세요.
Hover over the music icon and scroll up or down. Click to pause or resume. Try it here.|Zeige auf das Musiksymbol und scrolle nach oben oder unten. Klicke zum Pausieren oder Fortsetzen. Probier es hier aus.|Beweeg de muis over het muziekicoon en scrol omhoog of omlaag. Klik om te pauzeren of te hervatten. Probeer het hier.|Survolez l’icône de musique et faites défiler vers le haut ou le bas. Cliquez pour mettre en pause ou reprendre. Essayez ici.|Наведите курсор на значок музыки и прокрутите колёсико вверх или вниз. Щелчок ставит музыку на паузу или возобновляет её. Попробуйте здесь.|将鼠标悬停在音乐图标上，上下滚动滚轮。点击可暂停或继续播放。在这里试试吧。|音楽アイコンにカーソルを合わせ、上下にスクロールします。クリックで一時停止・再開できます。ここで試してみましょう。|음악 아이콘 위에서 위아래로 스크롤하세요. 클릭하면 일시 정지하거나 재생합니다. 여기서 직접 해 보세요.
Silent preview|Vorschau ohne Ton|Voorbeeld zonder geluid|Aperçu sans son|Предпросмотр без звука|静音预览|無音プレビュー|소리 없이 미리 보기
Qt Multimedia is unavailable|Qt Multimedia ist nicht verfügbar|Qt Multimedia is niet beschikbaar|Qt Multimedia est indisponible|Qt Multimedia недоступен|Qt Multimedia 不可用|Qt Multimedia を利用できません|Qt Multimedia를 사용할 수 없습니다
Playback failed · {detail}|Wiedergabe fehlgeschlagen · {detail}|Afspelen mislukt · {detail}|Échec de la lecture · {detail}|Ошибка воспроизведения · {detail}|播放失败 · {detail}|再生失敗 · {detail}|재생 실패 · {detail}
Check the selected audio device|Ausgewähltes Audiogerät prüfen|Controleer het gekozen audioapparaat|Vérifiez le périphérique audio sélectionné|Проверьте выбранное аудиоустройство|请检查所选音频设备|選択した音声デバイスを確認してください|선택한 오디오 장치를 확인하세요
Missing audio · {filename}|Audiodatei fehlt · {filename}|Audiobestand ontbreekt · {filename}|Fichier audio manquant · {filename}|Нет аудиофайла · {filename}|缺少音频文件 · {filename}|音声ファイルがありません · {filename}|오디오 파일 없음 · {filename}
Check the launcher message.|Sieh dir die Meldung im Launcher an.|Bekijk de melding in de launcher.|Consulte le message du lanceur.|Проверь сообщение в лаунчере.|请查看启动器消息。|ランチャーのメッセージを確認してね。|런처 메시지를 확인하세요.
Quiet on the bridge.|Ruhe auf der Brücke.|Stilte op de brug.|Silence sur la passerelle.|Тишина на мостике.|舰桥上请保持安静。|艦橋ではお静かに。|함교에서는 조용히 하세요.
Sample pilots loaded|Beispielpiloten geladen|Voorbeeldpiloten geladen|Pilotes de démonstration chargés|Примеры пилотов загружены|已加载示例飞行员|サンプルパイロットを読み込みました|예시 파일럿을 불러왔습니다
LYRA · Sound & companion|LYRA · Ton und Begleiterin|LYRA · Geluid en metgezel|LYRA · Son et assistante|LYRA · Звук и помощница|LYRA · 声音与伙伴|LYRA · サウンドとパートナー|LYRA · 사운드 및 도우미
Play or pause {track}|{track} abspielen oder pausieren|{track} afspelen of pauzeren|Lire ou mettre en pause {track}|Воспроизвести или приостановить {track}|播放或暂停《{track}》|「{track}」を再生または一時停止|{track} 재생 또는 일시 정지
L A U N C H E R V O I C E|LAUNCHER-STIMME|STEM VAN DE LAUNCHER|VOIX DU LANCEUR|ГОЛОС ЛАУНЧЕРА|启动器语音|ランチャーの音声|런처 음성
Jita IV · Moon 4|Jita IV · Mond 4|Jita IV · Maan 4|Jita IV · Lune 4|Jita IV · Луна 4|吉他 IV · 卫星 4|ジタ IV · 第4衛星|지타 IV · 4번 위성
Hear LYRA|LYRA anhören|LYRA beluisteren|Écouter LYRA|Послушать LYRA|试听 LYRA|LYRA を試聴|LYRA 미리 듣기
AUDIO MIX|TONMISCHUNG|GELUIDSMIX|MIXAGE AUDIO|МИКШЕР|混音|オーディオミキサー|오디오 믹서
Announcements|Ansagen|Aankondigingen|Annonces|Оповещения|语音播报|アナウンス|안내 음성
Interface sounds|Bedientöne|Interfacegeluiden|Sons de l’interface|Звуки интерфейса|界面音效|操作音|인터페이스 효과음
Music|Musik|Muziek|Musique|Музыка|音乐|音楽|음악
Announcements volume|Lautstärke der Ansagen|Volume van aankondigingen|Volume des annonces|Громкость оповещений|语音播报音量|アナウンスの音量|안내 음성 볼륨
Interface sounds volume|Lautstärke der Bedientöne|Volume van interfacegeluiden|Volume des sons de l’interface|Громкость звуков интерфейса|界面音效音量|操作音の音量|인터페이스 효과음 볼륨
Music volume|Musiklautstärke|Muziekvolume|Volume de la musique|Громкость музыки|音乐音量|音楽の音量|음악 볼륨
Toggle announcements|Ansagen ein- oder ausschalten|Aankondigingen in- of uitschakelen|Activer ou désactiver les annonces|Включить или отключить оповещения|开启或关闭语音播报|アナウンスのオンとオフを切り替え|안내 음성 켜기 또는 끄기
Toggle interface sounds|Bedientöne ein- oder ausschalten|Interfacegeluiden in- of uitschakelen|Activer ou désactiver les sons de l’interface|Включить или отключить звуки интерфейса|开启或关闭界面音效|操作音のオンとオフを切り替え|인터페이스 효과음 켜기 또는 끄기
Toggle music|Musik ein- oder ausschalten|Muziek in- of uitschakelen|Activer ou désactiver la musique|Включить или отключить музыку|开启或关闭音乐|音楽のオンとオフを切り替え|음악 켜기 또는 끄기
ORIGINAL SCORE|ORIGINALMUSIK|ORIGINELE MUZIEK|BANDE ORIGINALE|ОРИГИНАЛЬНЫЙ САУНДТРЕК|原创配乐|オリジナルサウンドトラック|오리지널 사운드트랙
COMPANION|BEGLEITERIN|METGEZEL|ASSISTANTE|ПОМОЩНИЦА|伙伴|パートナー|도우미
Show LYRA|LYRA anzeigen|LYRA tonen|Afficher LYRA|Показать LYRA|显示 LYRA|LYRA を表示|LYRA 표시
Animations|Animationen|Animaties|Animations|Анимация|动画|アニメーション|애니메이션
Reset position|Position zurücksetzen|Positie herstellen|Réinitialiser la position|Сбросить положение|重置位置|位置をリセット|위치 초기화
All launcher sound is muted|Der Launcher ist stummgeschaltet|Alle launchergeluiden zijn gedempt|Tous les sons du lanceur sont coupés|Все звуки лаунчера отключены|启动器已全部静音|ランチャーの全音声をミュート中|런처의 모든 소리가 음소거되었습니다
Unmute|Ton einschalten|Dempen opheffen|Rétablir le son|Включить звук|取消静音|ミュート解除|음소거 해제
Mute all|Alles stummschalten|Alles dempen|Tout couper|Отключить весь звук|全部静音|すべてミュート|모두 음소거
Stop|Stopp|Stoppen|Arrêter|Остановить|停止|停止|정지
Transmitting…|Übertragung läuft…|Bezig met uitzenden…|Transmission en cours…|Передача…|正在传输…|送信中…|송신 중…
Pause|Pause|Pauzeren|Pause|Пауза|暂停|一時停止|일시 정지
Play|Abspielen|Afspelen|Lecture|Воспроизвести|播放|再生|재생
On|Ein|Aan|Activé|Вкл.|开|オン|켬
Off|Aus|Uit|Désactivé|Выкл.|关|オフ|끔
'''

ROWS += '\nHome film sound|Ton für Startseitenfilme|Geluid van startschermvideo’s|Son des vidéos d’accueil|Звук видео на главном экране|主页视频声音|ホーム動画の音声|홈 동영상 소리\nPlay quiet background sound when Home is active and master mute is off.|Leise Hintergrundgeräusche abspielen, wenn die Startseite aktiv und der Ton eingeschaltet ist.|Speel zacht achtergrondgeluid af wanneer het startscherm actief is en het hoofdgeluid aanstaat.|Jouer un son discret quand l’accueil est actif et que le son général est activé.|Воспроизводить тихий фон, когда главный экран активен и общий звук включён.|仅在主页处于活动状态且未全局静音时，以低音量播放背景音。|ホームがアクティブで全体のミュートがオフのときだけ、小さな音量で環境音を再生します。|홈이 활성 상태이고 전체 음소거가 꺼져 있을 때만 배경음을 작게 재생합니다.\n'
