"""Client-copy scanner captions for all launcher languages."""
SOURCE_PHRASES = (
    "Scan contacts", "Source client", "TQ files", "Shared game assets", "Copy verification",
    "Checked", "Copied", "Linked", "Verified", "Pending",
)

_VALUES = {
    "nl": ("Scancontacten", "Bronclient", "TQ-bestanden", "Gedeelde gamebestanden", "Kopiecontrole",
           "Gecontroleerd", "Gekopieerd", "Gekoppeld", "Geverifieerd", "In afwachting"),
    "de": ("Scankontakte", "Quellclient", "TQ-Dateien", "Gemeinsame Spieldateien", "Kopierprüfung",
           "Geprüft", "Kopiert", "Verknüpft", "Verifiziert", "Ausstehend"),
    "fr": ("Contacts du scanner", "Client source", "Fichiers TQ", "Ressources de jeu partagées", "Vérification de la copie",
           "Contrôlé", "Copié", "Associé", "Vérifié", "En attente"),
    "ru": ("Контакты сканера", "Исходный клиент", "Файлы TQ", "Общие ресурсы игры", "Проверка копии",
           "Проверен", "Скопировано", "Подключено", "Подтверждено", "Ожидание"),
    "zh_CN": ("扫描目标", "源客户端", "TQ 文件", "共享游戏资源", "副本校验",
              "已检查", "已复制", "已链接", "已验证", "等待中"),
    "ja": ("スキャン対象", "コピー元クライアント", "TQファイル", "共有ゲームデータ", "コピーの検証",
           "確認済み", "コピー済み", "リンク済み", "検証済み", "待機中"),
    "ko": ("스캔 대상", "원본 클라이언트", "TQ 파일", "공유 게임 리소스", "복사본 검증",
           "확인됨", "복사됨", "연결됨", "검증됨", "대기 중"),
}

UI_PHRASES_BY_LANGUAGE = {
    language: dict(zip(SOURCE_PHRASES, values, strict=True)) for language, values in _VALUES.items()
}
