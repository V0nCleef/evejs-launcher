"""No destructive reset. Preserve only a recognized pair's explicit preview mode."""
from hashlib import sha256
from pathlib import Path
import stat

TOOL="reset-local-databases"
BAT="ResetLocalDatabases.bat"
PAIR={
    BAT:"9c11f996ac019ce0af69caddf49f67f0763506a568c91b0208df2b89c928d53d",
    "ResetLocalDatabases.ps1":"1c459e6c01cfd48167b8514057274f2d4cb46541ac52e5f44b93f7385f24d3f9",
}
RISK=("Reset can erase saves, player characters, assets, portrait files and chat. "
      "The standard Market database stays behind. Back up Game and Market together. "
      "Reset is unavailable until paired recovery is verified.")
UNKNOWN="The preview scripts could not be verified. No script was run. The risks below apply to the standard layout."
STALE="The selected reset tool changed. Refresh Tools and review the installation."

def verified(root, entrypoint):
    """Match both reviewed files after normalizing CRLF. Never infer from a version."""
    try:
        base=Path(root)
        if not base.is_absolute() or base.resolve(strict=True)!=base or "!" in str(base):
            return False
        folder=base/"tools"/"DatabaseCreator"
        if entrypoint!=folder/BAT:
            return False
        for path in (base,base/"tools",folder):
            info=path.lstat()
            if not stat.S_ISDIR(info.st_mode) or getattr(info,"st_file_attributes",0)&0x400:
                return False
        for name,digest in PAIR.items():
            path=folder/name
            info=path.lstat()
            if not stat.S_ISREG(info.st_mode) or getattr(info,"st_file_attributes",0)&0x400 or info.st_size>65536:
                return False
            with path.open("rb") as file:
                data=file.read(65537)
            if len(data)!=info.st_size or sha256(data.replace(b"\r\n",b"\n")).hexdigest()!=digest:
                return False
        return True
    except (OSError,ValueError,TypeError,RuntimeError):
        return False

# This card stays visible on all hosts. Disabled actions must explain why.
_LOCALES=("zh_CN","ja","ko","fr","de","nl","ru")
_TEXT={
    "Preview only":("仅预览","プレビューのみ","미리보기 전용","Aperçu uniquement","Nur Vorschau","Alleen voorbeeld","Только просмотр"),
    "Reset unavailable":("无法重置","リセット不可","초기화 불가","Réinitialisation indisponible","Zurücksetzen gesperrt","Reset niet beschikbaar","Сброс недоступен"),
    RISK:(
        "重置可能删除存档、玩家角色、资产、头像文件和聊天记录。标准市场数据库会保留。请同时备份游戏和市场。在验证两者可以一起恢复之前，无法重置。",
        "リセットするとセーブデータ、プレイヤーキャラクター、資産、肖像ファイル、チャットが消えるおそれがあります。標準のマーケットデータベースは残ります。ゲームとマーケットを一緒にバックアップしてください。両方を一緒に復元できると確認するまでリセットは利用できません。",
        "초기화하면 저장 데이터, 플레이어 캐릭터, 자산, 초상화 파일과 채팅이 삭제될 수 있습니다. 기본 마켓 데이터베이스는 남습니다. 게임과 마켓을 함께 백업하세요. 두 데이터를 함께 복구할 수 있는지 확인되기 전까지 초기화할 수 없습니다.",
        "La réinitialisation peut effacer les sauvegardes, personnages, actifs, fichiers de portraits et discussions. La base du marché standard reste en place. Sauvegardez ensemble le jeu et le marché. Réinitialisation indisponible tant que leur restauration conjointe reste à vérifier.",
        "Das Zurücksetzen kann Spielstände, Spielercharaktere, Vermögen, Porträtdateien und Chats löschen. Die reguläre Marktdatenbank bleibt bestehen. Sichere Spiel und Markt gemeinsam. Das Zurücksetzen bleibt gesperrt, bis die gemeinsame Wiederherstellung geprüft ist.",
        "Een reset kan opgeslagen spellen, spelerspersonages, bezittingen, portretbestanden en chats wissen. De standaardmarktdatabase blijft staan. Maak samen een back-up van het spel en de markt. Reset blijft uitgeschakeld tot gezamenlijk herstel is geverifieerd.",
        "Сброс может удалить сохранения, персонажей игроков, имущество, файлы портретов и переписку. Стандартная база рынка останется. Создайте общую резервную копию игры и рынка. Сброс недоступен до проверки совместного восстановления.",
    ),
    UNKNOWN:(
        "无法验证预览脚本。未运行任何脚本。以下风险适用于标准目录结构。",
        "プレビュー用スクリプトを検証できないため実行しませんでした。以下は標準構成でのリスクです。",
        "미리보기 스크립트를 검증할 수 없어 실행하지 않았습니다. 다음 위험은 기본 구성에 해당합니다.",
        "Les scripts d’aperçu n’ont pas pu être vérifiés. Aucun script exécuté. Les risques suivants concernent la configuration standard.",
        "Die Vorschauskripte konnten nicht geprüft werden. Kein Skript wurde ausgeführt. Die folgenden Risiken gelten für die Standardkonfiguration.",
        "De voorbeeldscripts konden niet worden geverifieerd. Er is geen script uitgevoerd. De onderstaande risico’s gelden voor de standaardindeling.",
        "Не удалось проверить скрипты просмотра. Скрипты не запускались. Риски ниже относятся к стандартной конфигурации.",
    ),
    STALE:(
        "所选重置工具已更改。请刷新工具并检查安装。",
        "選択したリセットツールが変わりました。ツール一覧を更新し、インストール先を確認してください。",
        "선택한 초기화 도구가 변경되었습니다. 도구 목록을 새로 고친 후 설치 경로를 확인하세요.",
        "L’outil de réinitialisation sélectionné a changé. Actualisez les outils et vérifiez l’installation.",
        "Das gewählte Rücksetzwerkzeug hat sich geändert. Aktualisiere die Werkzeuge und prüfe die Installation.",
        "Het geselecteerde resetprogramma is gewijzigd. Vernieuw de hulpmiddelen en controleer de installatie.",
        "Выбранный инструмент сброса изменился. Обновите список инструментов и проверьте установку.",
    ),
}
SOURCE_PHRASES=tuple(_TEXT)
UI_PHRASES_BY_LANGUAGE={code:{k:values[i] for k,values in _TEXT.items()} for i,code in enumerate(_LOCALES)}
