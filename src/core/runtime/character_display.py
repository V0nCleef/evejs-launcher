"""Fixed, read-only Docker projection for current character display values."""

from ..evejs_compatibility import SHARED_STORE_APPLICATION_ID, SHARED_STORE_SCHEMA_VERSIONS

# No shell, server imports, writes, account secrets or wallet histories. The
# provider validates the exact argv and the returned projection separately.
DISPLAY_SCRIPT = r'''
const fs = require('node:fs');
const Database = require('/app/server/node_modules/better-sqlite3');
const root = '/var/lib/evejs/gameStore';
const id = process.argv[1];
if (id !== undefined && !/^[1-9][0-9]*$/.test(id)) throw Error('Invalid character ID');
const db = new Database(root + '/gamestore.sqlite', {readonly:true, fileMustExist:true});
const finite = x => typeof x === 'number' && Number.isFinite(x);
try {
  db.pragma('query_only = ON');
  db.exec('BEGIN');
  const sharedStore = db.pragma('application_id', {simple:true}) === SHARED_STORE_APP_ID;
  const typedWallet = sharedStore && SHARED_STORE_SCHEMAS.includes(db.pragma('user_version', {simple:true}));
  const hasWallet = !sharedStore && !!db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='walletAuthorityState'").get();
  let sql = `SELECT c.key AS id, json_extract(c.json,'$.balance') AS balance,
    json_extract(c.json,'$.securityStatus') AS securityStatus, json_extract(c.json,'$.securityRating') AS securityRating,
    json_extract(c.json,'$.solarSystemID') AS systemID, json_extract(c.json,'$.solarSystemName') AS systemName,
    json_extract(c.json,'$.shipName') AS shipName, json_extract(c.json,'$.shipTypeID') AS shipTypeID,
    json_extract(c.json,'$.skillPoints') AS skillPoints`;
  if (typedWallet) sql += ", w.balance_cents / 100.0 AS authoritativeBalance";
  if (hasWallet) sql += ", json_extract(w.json,'$.balance') AS authoritativeBalance";
  sql += ' FROM characters c';
  if (typedWallet) {
    const hasKey = db.pragma('table_info(character_wallets)').some(column => column.name === 'legacy_key');
    sql += " LEFT JOIN character_wallets w ON " + (hasKey ? "w.legacy_key = 'character:' || c.key" : "w.character_id = c.key");
  }
  if (hasWallet) sql += " LEFT JOIN walletAuthorityState w ON w.key = 'character:' || c.key";
  if (id !== undefined) sql += ' WHERE c.key = ?';
  sql += ' LIMIT 10001';
  const rows = id === undefined ? db.prepare(sql).all() : db.prepare(sql).all(id);
  if (rows.length > 10000) throw Error('Too many characters');
  let systems = [];
  try { systems = JSON.parse(fs.readFileSync(root + '/data/solarSystems/data.json','utf8')).solarSystems || []; }
  catch (error) { if (error.code !== 'ENOENT') throw error; }
  const names = new Map(systems.map(s => [Number(s.solarSystemID),s]));
  const systemRows = db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='solarSystems'").get()
    ? db.prepare('SELECT json FROM solarSystems WHERE key=?') : null;
  const players = rows.map(row => {
    const system = names.get(Number(row.systemID));
    const result = {characterId:row.id};
    const balance = finite(row.authoritativeBalance) ? row.authoritativeBalance : row.balance;
    if (finite(balance)) result.balance = balance;
    const security = finite(row.securityStatus) ? row.securityStatus : row.securityRating;
    if (finite(security)) result.securityStatus = security;
    if (typeof row.shipName === 'string') result.shipName = row.shipName;
    if (Number.isSafeInteger(row.shipTypeID) && row.shipTypeID >= 0) result.shipTypeID = row.shipTypeID;
    if (finite(row.skillPoints)) result.skillPoints = row.skillPoints;
    if (system) {
      result.solarSystemName = system.solarSystemName;
      const sec = system.securityStatus ?? system.security;
      if (finite(sec)) result.solarSystemSecurity = sec;
    } else if (row.systemID || row.systemName) {
      const saved = systemRows?.get(String(row.systemID));
      result.solarSystemName = row.systemName || (saved && JSON.parse(saved.json).solarSystemName) || String(row.systemID);
    }
    return result;
  });
  process.stdout.write(JSON.stringify({players}));
} finally { db.close(); }
'''.strip().replace('SHARED_STORE_APP_ID', str(SHARED_STORE_APPLICATION_ID)).replace(
    'SHARED_STORE_SCHEMAS', str(list(SHARED_STORE_SCHEMA_VERSIONS)),
)
