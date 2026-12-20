"""Private compatibility checks for transfers that cross the two game editions."""
import re

from .save_migration import declared_game_tables, verify_stock_game
from .save_migration_storage import SaveMigrationError, plain

_TABLE = re.compile(r"[A-Za-z][A-Za-z0-9_]*\Z")


def _is_lu(installation):
    return (installation.settings.get("installation_kind") == "living_universe"
            or (installation.root / "server/src/gameStore/rootSplitStorage.js").is_file())


def verify_game(db, request, destination_tables):
    source_lu = _is_lu(request.source)
    target_lu = _is_lu(request.destination)
    if source_lu == target_lu:
        verify_stock_game(db, request, destination_tables)
        return

    source_tables = declared_game_tables(request.source.root)
    source_code = plain(request.source.root / "server/src/gameStore/sqliteStore.js")
    target_code = plain(request.destination.root / "server/src/gameStore/sqliteStore.js")
    lu_code = (source_code if source_lu else target_code).read_text(encoding="utf-8")
    if "rowSubsplit" not in lu_code or request.source.version != "261115.2":
        raise SaveMigrationError("These two game builds have not been verified for cross-edition save transfers.")

    tables = db.execute("SELECT name FROM sqlite_schema WHERE type='table'").fetchall()
    for (table,) in tables:
        if table.startswith(("_", "sqlite_")):
            continue
        if not _TABLE.fullmatch(table):
            raise SaveMigrationError("The game save contains an unsupported table name.")
        if table not in source_tables:
            if db.execute(f'SELECT 1 FROM "{table}" LIMIT 1').fetchone():
                raise SaveMigrationError(f"The source contains extra playthrough data in {table}.")
            continue
        if table not in destination_tables:
            if db.execute(f'SELECT 1 FROM "{table}" LIMIT 1').fetchone():
                raise SaveMigrationError(
                    f"The destination cannot read the saved world data in {table}. "
                    "Keep playing this world in Living Universe or use a matching destination.")
            continue
        if not source_lu:
            continue
        # Stock's row storage joins one grouped level. Chunk rows and the
        # fork's specialized storage manifests cannot be read as stock records.
        if db.execute(
            f'SELECT 1 FROM "{table}" WHERE key LIKE \'%_splitStorage%\' '
            "OR length(key) - length(replace(key, char(31), '')) > 1 LIMIT 1"
        ).fetchone():
            raise SaveMigrationError(
                f"This save uses Living Universe-specific storage in {table}. "
                "A conversion is required before the stock server can read it.")
