"""Player-facing setup captions for the private Living Universe launcher."""
from src.i18n import current_language

CODES = ("en", "de", "nl", "fr", "ru", "zh_CN", "ja", "ko")
PILOT_SIZE_LABELS = {5_000: "smaller", 10_000: "default", 15_000: "larger", 20_000: "experimental"}
_ROWS = """
title|Sandbox options|Sandbox-Optionen|Sandboxopties|Options du bac à sable|Настройки песочницы|沙盒选项|サンドボックス設定|샌드박스 옵션
subtitle|Choose how your new world starts. Review your changes before setup.|Lege die Startbedingungen deiner neuen Welt fest. Prüfe deine Änderungen vor der Einrichtung.|Kies hoe je nieuwe wereld begint. Controleer je wijzigingen voor de installatie.|Définissez les conditions de départ du nouveau monde. Vérifiez vos choix avant l’installation.|Выберите условия для нового мира. Проверьте изменения перед установкой.|设置新世界的初始条件。安装前请检查更改。|新しいワールドの初期条件を選び、セットアップ前に変更内容を確認してください。|새 월드의 시작 조건을 선택하고 설치 전에 변경 사항을 확인하세요.
livingUniversePopulationSize|AI pilots in your universe|KI-Piloten in deinem Universum|AI-piloten in je universum|Pilotes IA dans votre univers|Пилоты ИИ в вашей вселенной|宇宙中的 AI 飞行员|宇宙の AI パイロット数|우주의 AI 파일럿 수
smaller|Smaller population|Kleinere Bevölkerung|Kleinere populatie|Population réduite|Меньше пилотов|较少飞行员|少人数|소규모
default|Default|Standard|Standaard|Par défaut|По умолчанию|默认|既定値|기본값
larger|Larger population|Größere Bevölkerung|Grotere populatie|Population accrue|Больше пилотов|更多飞行员|大人数|대규모
experimental|Experimental|Experimentell|Experimenteel|Expérimental|Экспериментально|实验性|試験運用|실험적
pilotHint|More pilots need more memory and a longer first start.|Mehr Piloten benötigen mehr Speicher und verlängern den ersten Start.|Meer piloten vragen meer geheugen en verlengen de eerste opstart.|Plus de pilotes demandent plus de mémoire et allongent le premier démarrage.|Чем больше пилотов, тем больше нужно памяти и времени на первый запуск.|飞行员越多，所需内存越大，首次启动也越慢。|人数を増やすと、必要なメモリと初回起動時間が増えます。|파일럿이 많을수록 메모리가 더 필요하고 첫 시작이 오래 걸립니다.
risk|Experimental · Higher memory use. AI pilots may react more slowly.|Experimentell · Höherer Speicherbedarf. KI-Piloten reagieren eventuell langsamer.|Experimenteel · Hoger geheugengebruik. AI-piloten kunnen trager reageren.|Expérimental · Mémoire accrue. Les pilotes IA risquent de réagir plus lentement.|Экспериментально · Больше памяти. Пилоты ИИ могут реагировать медленнее.|实验性 · 内存占用更高，AI 飞行员的反应可能变慢。|試験運用 · メモリ消費が増え、AI の反応が遅くなる場合があります。|실험적 · 메모리 사용량이 늘고 AI 파일럿의 반응이 느려질 수 있습니다.
more|More options|Weitere Optionen|Meer opties|Plus d’options|Другие настройки|更多选项|その他の設定|추가 옵션
less|Hide options|Optionen ausblenden|Opties verbergen|Masquer les options|Скрыть настройки|收起选项|設定を閉じる|옵션 접기
reset|Reset to defaults|Auf Standard zurücksetzen|Standaardwaarden herstellen|Rétablir les valeurs par défaut|Вернуть значения по умолчанию|恢复默认值|既定値に戻す|기본값으로 재설정
defaults|Use the world defaults|Standardeinstellungen der Welt verwenden|Standaardinstellingen van de wereld gebruiken|Utiliser les valeurs par défaut du monde|Использовать параметры мира по умолчанию|使用世界默认设置|ワールドの既定値を使用|월드 기본값 사용
count|Changes to review · {n}|Änderungen zur Prüfung · {n}|Te controleren wijzigingen · {n}|Modifications à vérifier · {n}|Изменений для проверки · {n}|待检查的更改 · {n}|確認する変更 · {n}|검토할 변경 사항 · {n}
locked|Locked by a profile or environment setting|Durch Profil oder Umgebung gesperrt|Vergrendeld door profiel of omgeving|Verrouillé par le profil ou l’environnement|Задано профилем или окружением|已由配置或环境设置锁定|プロファイルまたは環境設定で固定|프로필 또는 환경 설정으로 잠김
relocked|An override now locks {field}. Reset to defaults before continuing.|Eine Vorgabe sperrt jetzt „{field}“. Setze die Optionen zurück, bevor du fortfährst.|Een andere instelling vergrendelt nu ‘{field}’. Herstel de standaardwaarden voordat je verdergaat.|Une règle verrouille maintenant « {field} ». Rétablissez les valeurs par défaut pour continuer.|Параметр «{field}» теперь заблокирован. Восстановите значения по умолчанию.|“{field}”已被其他设置锁定。请恢复默认值后继续。|「{field}」は上書き設定で固定されました。既定値に戻してから続行してください。|다른 설정이 ‘{field}’을 잠갔습니다. 기본값으로 재설정한 후 계속하세요.
invalid|{field} · Enter a number from {low} to {high}.|{field} · Gib eine Zahl zwischen {low} und {high} ein.|{field} · Voer een getal van {low} tot {high} in.|{field} · Saisissez un nombre entre {low} et {high}.|{field} · Введите число от {low} до {high}.|{field} · 请输入 {low} 至 {high} 之间的数字。|{field} · {low} ～ {high} の数値を入力してください。|{field} · {low}~{high} 사이의 값을 입력하세요.
unavailable|Could not verify the sandbox settings. Check the selected build and try again.|Sandbox-Einstellungen nicht prüfbar. Prüfe die ausgewählte Version und versuche es erneut.|Kan de sandboxinstellingen niet controleren. Controleer de gekozen versie en probeer het opnieuw.|Impossible de vérifier les options. Vérifiez la version sélectionnée et réessayez.|Не удалось проверить настройки. Проверьте выбранную версию и повторите попытку.|无法验证沙盒设置。请检查所选版本后重试。|設定を確認できません。選択したバージョンを確認してやり直してください。|설정을 확인하지 못했습니다. 선택한 버전을 확인하고 다시 시도하세요.
on|On|Ein|Aan|Oui|Вкл.|开启|オン|켜기
off|Off|Aus|Uit|Non|Выкл.|关闭|オフ|끄기
basics|Progression and rewards|Fortschritt und Belohnungen|Voortgang en beloningen|Progression et récompenses|Развитие и награды|成长与奖励|成長と報酬|성장과 보상
pilots|Pilots and fleets|Piloten und Flotten|Piloten en vloten|Pilotes et flottes|Пилоты и флоты|飞行员与舰队|パイロットと艦隊|파일럿과 함대
mining|Mining and hired crews|Bergbau und angeheuerte Crews|Mijnbouw en ingehuurde teams|Extraction et équipages recrutés|Добыча и наёмные экипажи|采矿与雇佣船员|採掘と雇用クルー|채굴과 고용한 승무원
timing|From first start. Starting ISK applies only to new characters. Loot affects new pirate wrecks.|Ab dem ersten Start. Start-ISK gelten nur für neue Charaktere, Beute nur für neue Piratenwracks.|Vanaf de eerste start. Start-ISK geldt alleen voor nieuwe personages, buit voor nieuwe piratenwrakken.|Dès le premier lancement. Les ISK de départ concernent les nouveaux personnages et le butin les nouvelles épaves pirates.|С первого запуска. Стартовые ISK получают только новые персонажи. Добыча меняется у новых обломков пиратских кораблей.|首次启动时生效。初始 ISK 仅适用于新角色，掉落仅影响新的海盗残骸。|初回起動時から有効です。初期 ISK は新規キャラクターに、ドロップ率は新しい海賊の残骸にのみ適用されます。|첫 시작부터 적용됩니다. 초기 ISK는 신규 캐릭터에만, 전리품 확률은 새 해적 잔해에만 적용됩니다.
soloHint|Solo share uses whole percentages. Idle wings adjust over time when splitting is on.|Solo-Anteil in ganzen Prozent. Bei aktiver Aufteilung passen sich untätige Staffeln allmählich an.|Het soloaandeel gebruikt hele procenten. Bij splitsen passen inactieve groepen zich geleidelijk aan.|La part solo est arrondie à l’entier inférieur. Si la répartition est active, les escadrilles au repos s’adaptent progressivement.|Доля одиночек округляется вниз до целого процента. При включённом разделении свободные группы постепенно перестраиваются.|单飞比例按整百分比向下取整。启用拆分后，空闲编队会逐渐调整。|単独行動の割合は整数％に切り捨てられます。分割を有効にすると待機中の部隊が徐々に調整されます。|단독 비율은 정수 퍼센트로 내림합니다. 분할을 켜면 대기 중인 편대가 점차 조정됩니다.
crewHint|Ore compression applies when a crew arrives on site.|Erzkompression gilt, wenn eine Crew am Einsatzort eintrifft.|Ertscompressie geldt zodra een team op locatie aankomt.|La compression s’applique à l’arrivée de l’équipage sur place.|Сжатие руды применяется при прибытии экипажа на место.|船员到达作业地点时应用矿石压缩设置。|鉱石圧縮はクルーが現場に到着したときに適用されます。|광석 압축은 승무원이 현장에 도착할 때 적용됩니다.

skillTrainingSpeed|Skill training speed|Trainingsgeschwindigkeit|Trainingssnelheid|Vitesse d’entraînement des compétences|Скорость изучения навыков|技能训练速度|スキルトレーニング速度|스킬 훈련 속도
industryJobSpeedMultiplier|Industry and science job speed|Industrie- und Forschungstempo|Snelheid van productie en onderzoek|Vitesse de production et de recherche|Скорость производства и исследований|工业和科研作业速度|製造・研究ジョブの速度|산업 및 연구 작업 속도
sandboxRatLootChanceMultiplier|Loot chance in pirate wrecks|Beutechance in Piratenwracks|Kans op buit in piratenwrakken|Chance de butin dans les épaves pirates|Шанс добычи в обломках пиратских кораблей|海盗残骸掉落物品的概率|海賊の残骸からのドロップ率|해적 잔해 전리품 획득 확률
newCharacterStartingIsk|Starting ISK for new characters|Start-ISK für neue Charaktere|Startkapitaal voor nieuwe personages|Solde initial des nouveaux personnages|Начальный капитал новых персонажей|新角色初始星币|新規キャラクターの初期資金|신규 캐릭터 초기 자금
livingUniverseSoloPilotPercent|Solo haulers and miners|Alleinfliegende Frachter und Bergleute|Solotransporteurs en mijnwerkers|Transporteurs et mineurs en solo|Одиночки среди перевозчиков и шахтёров|单飞的运输和采矿飞行员|単独行動の輸送・採掘パイロット|단독 운송 및 채굴 파일럿
livingUniverseOreAnomalyMiningPercent|Miners at ore anomalies|Bergleute an Erzanomalien|Mijnwerkers bij ertsanomalieën|Mineurs sur les anomalies de minerai|Шахтёры на рудных аномалиях|在矿石异常点作业的矿工|鉱石アノマリーで採掘する割合|광석 이상 공간의 채굴 파일럿
livingUniverseSoloSplitEnabled|Split and merge idle wings to match the solo share|Inaktive Staffeln je nach Solo-Anteil aufteilen oder vereinen|Inactieve groepen splitsen en samenvoegen om het soloaandeel te bereiken|Diviser et regrouper les escadrilles inactives selon la part solo|Разделять и объединять свободные группы с учётом доли одиночек|根据单飞比例拆分或合并空闲编队|単独行動の割合に応じて待機中の部隊を分割・統合|단독 비율에 맞춰 대기 중인 편대 분할 및 병합
livingUniverseNoobMinersEnabled|Rookie miners flee only after taking damage|Unerfahrene Bergleute fliehen erst bei Schaden|Beginnende mijnwerkers vluchten pas als ze schade oplopen|Les mineurs débutants ne fuient qu’après avoir subi des dégâts|Начинающие шахтёры отступают лишь после урона|新手矿工只在受到伤害后逃离|新人採掘者はダメージを受けてから離脱|초보 채굴자는 피해를 입은 후에만 도주
livingUniverseSoloHaulerLandingEnabled|Solo haulers land 10 km away|Einzelfrachter landen 10 km entfernt|Solotransporteurs landen op 10 km afstand|Les transporteurs en solo arrivent à 10 km|Перевозчики-одиночки прибывают в 10 км от цели|单飞运输船在 10 公里外着陆|単独の輸送船は 10 km 手前に到着|단독 운송선은 10 km 떨어진 지점에 도착
fleetOpFoeTagsEnabled|Keep enemies tagged in corporation fleet operations|Gegner bei Flotteneinsätzen der Corporation markiert lassen|Vijanden gemarkeerd houden bij vlootoperaties van de corporatie|Garder les ennemis marqués lors des opérations de flotte de la corporation|Сохранять метки врагов в операциях флота корпорации|在军团舰队行动中持续标记敌人|コーポレーション艦隊作戦で敵のタグを維持|코퍼레이션 함대 작전에서 적 태그 유지
miningMissionsStopAtOrderedAmount|Return once the ore order is filled|Bei Erreichen der bestellten Erzmenge zurückkehren|Terugkeren zodra de bestelde hoeveelheid erts is bereikt|Revenir dès que la quantité de minerai commandée est atteinte|Возвращаться после добычи заказанного количества руды|达到订购矿石数量后返航|注文量の鉱石を採掘したら帰還|주문한 광석 수량을 채우면 귀환
industrialHirelingOreAnomaliesEnabled|Crews mine ore anomalies|Crews bauen an Erzanomalien ab|Teams delven bij ertsanomalieën|Les équipages exploitent les anomalies de minerai|Команды добывают руду на аномалиях|船员在矿石异常点采矿|採掘班が鉱石アノマリーで採掘|승무원이 광석 이상 공간에서 채굴
industrialHirelingBoosterParkingEnabled|Crew boosters stay in range|Flottenverstärker der Crew bleiben in Reichweite|Boosters van het team blijven binnen bereik|Les vaisseaux de soutien restent à portée|Корабли усиления команды остаются в радиусе действия|船员加成舰保持在有效范围内|支援艦を効果範囲内に配置|승무원 지원함이 유효 범위 안에 대기
industrialHirelingOreCompressionEnabled|Crews compress ore|Crews komprimieren Erz|Teams comprimeren erts|Les équipages compressent le minerai|Команды сжимают руду|船员压缩矿石|採掘班が鉱石を圧縮|승무원이 광석 압축
industrialHirelingGasSitesEnabled|Hire gas harvesting crews|Gasabbau-Crews anheuern|Teams voor gaswinning inhuren|Recruter des équipes de collecte de gaz|Нанимать команды для сбора газа|雇佣采气船员|ガス採取班を雇用|가스 채집 승무원 고용
"""


def _catalog():
    result = {}
    for line in _ROWS.splitlines():
        if line:
            key, *items = line.split("|")
            result[key] = dict(zip(CODES, items, strict=True))
    return result


TEXT = _catalog()


def tr(key, **values):
    row = TEXT[key]
    return row.get(current_language(), row["en"]).format(**values)
