"""Read only LU economy records. No vendor, player or character inventory reads."""
_SEP = "\x1f"
_COLLECTIONS = {
    # Runtime counter prefix: (stored key suffix, row identity).
    "stationTrades": ("StationTradesV2", "tradeID"), "jobs": ("JobsV2", "jobID"),
    "miningDeposits": ("DepositsV2", "depositID"), "industryJobs": ("IndustryJobsV2", "jobID"),
    "industryDailyTotals": ("IndustryDailyTotalsV1", "totalID"),
    "industryPilots": ("IndustryPilotsV2", "pilotID"),
    "industryBlueprints": ("IndustryBlueprintsV2", "blueprintAssetID"),
    "replacementDemands": ("ReplacementDemandsV2", "demandID"),
    "campaignDemands": ("CampaignDemandsV2", "demandID"), "salvageSites": ("SalvageSitesV2", "siteID"),
    "salvageJobs": ("SalvageJobsV2", "jobID"), "procurementOrders": ("ProcurementOrdersV2", "orderID"),
    "npcRestockLines": ("NpcRestockLinesV1", "lineKey"), "tradeWarCampaigns": ("TradeWarCampaignsV1", "id"),
    "reprocessingRuns": ("ReprocessingRunsV2", ""), "miningDemands": ("MiningDemandsV2", ""),
    "industryT1AccessGrants": ("T1AccessGrantsV2", ""), "refineEarmarks": ("RefineEarmarksV2", ""),
    "miningDemandWatch": ("MiningDemandWatchV2", ""), "eventChunks": ("EventChunkV1", ""),
}
_FINAL = {"removed", "database_in_use", "unsupported_scope", "daemon_too_old", "failed", "receipt_save_failed"}


def _require(test):
    if not test:
        raise ValueError("The saved Living Economy could not be verified.")


def _timestamp(value):
    return type(value) is int and 0 < value <= 9007199254740991


# npcRuntimeState is a generated view. The host SQLite may predate JSONB. Read
# the underlying four ordinary tables and the exact scope.value object instead
# of executing a world's SQL views, invoking Node or loading a native extension.
_SCOPE = """
 SELECT s.legacy_key,d.row_id,v.node_id,v.value_kind
 FROM main.npc_runtime_scopes s
 LEFT JOIN main.npc_runtime_scope_contents c ON c.parent_id=s.row_id
 LEFT JOIN main.npc_state_documents d ON d.legacy_key=c.snapshot_key
 LEFT JOIN main.npc_state_values t ON t.document_id=d.row_id AND t.parent_node_id IS NULL AND t.value_kind='object'
 LEFT JOIN main.npc_state_values v ON v.document_id=d.row_id AND v.parent_node_id=t.node_id AND v.member_key='value'
"""


class _Row:
    def __init__(self, db, doc, node):
        self.db, self.doc, self.node = db, doc, node

    def get(self, name, default=None):
        rows = self.db.execute("""SELECT node_id,value_kind,integer_value,text_value
            FROM main.npc_state_values WHERE document_id=? AND parent_node_id=? AND member_key=? LIMIT 2""",
            (self.doc, self.node, name)).fetchall()
        if not rows:
            return default
        (node, kind, number, text), = rows
        if kind == "object":
            return _Row(self.db, self.doc, node)
        if kind == "integer":
            return number
        if kind == "text":
            return text
        if kind in ("true", "false"):
            return kind == "true"
        raise ValueError("Unexpected economy field.")


def _row(db, suffix):
    rows = db.execute(_SCOPE+" WHERE s.legacy_key=? LIMIT 2", ("livingEconomy"+suffix,)).fetchall()
    if not rows:
        return None
    (_, document, node, kind), = rows
    _require(kind == "object")
    return _Row(db, document, node)


def _safe(row):
    # This is the runtime's "new world" discriminator, not first pilot login.
    _require(_timestamp(row.get("createdAtMs")))
    policy = row.get("localPricingPolicy")
    if policy is None:
        return "prior-economy"
    _require(isinstance(policy, _Row))
    if policy.get("enabled") is False and policy.get("opening") == "existing-world-preserved":
        return "preserved"
    _require(policy.get("enabled") is True and policy.get("opening") == "new-world")
    revision = policy.get("starterSeedRemovalRevision")
    if revision is None:
        _require(policy.get("starterSeedRemoval") is None)
        return "prior-policy"
    item = policy.get("starterSeedRemoval")
    _require(type(revision) is int and revision == 1 and isinstance(item, _Row))
    _require(type(item.get("revision")) is int and item.get("revision") == revision
             and _timestamp(item.get("atMs")) and item.get("status") in _FINAL)
    # A recorded failure prevents a retry too. It is not proof of seed preservation.
    return "recorded-attempt"


def _collection_count(db, suffix, field):
    name = "livingEconomy"+suffix
    sep = ":" if suffix == "EventChunkV1" else _SEP
    prefix = name+sep
    ids = set()
    def add(key, row):
        _require(isinstance(key, str) and key and "/" not in key and _SEP not in key
                 and key not in {"__proto__", "prototype", "constructor"} and len(ids)<250000)
        if field:
            saved = row.get(field)
            _require(type(saved) in (str,int) and str(saved) == key)
        ids.add(key)
    container = _row(db, suffix)
    if container is not None:
        for node, key, kind in db.execute("""SELECT node_id,member_key,value_kind FROM main.npc_state_values
                WHERE document_id=? AND parent_node_id=?""", (container.doc,container.node)):
            _require(kind=="object")
            add(key, _Row(db,container.doc,node))
    hi = name+chr(ord(sep)+1)
    for key, doc, node, kind in db.execute(_SCOPE+" WHERE s.legacy_key>=? AND s.legacy_key<?", (prefix, hi)):
        _require(kind=="object" and key.startswith(prefix))
        add(key[len(prefix):],_Row(db, doc, node))
    return len(ids)


def verify_economy(db):
    legacy = _row(db, "")
    manifest = _row(db, "StorageV2")
    meta = _row(db, "MetaV2")
    if not manifest and not meta:
        _require(legacy is not None)
        return _safe(legacy)
    _require(manifest and meta and manifest.get("status") == "complete")
    version = manifest.get("storageSchemaVersion")
    _require(type(version) is int and version in (2,3,4,5))
    _require(_timestamp(manifest.get("snapshotUpdatedAtMs")))
    revision = meta.get("rowSplitRevision")
    if revision is not None:
        _require(type(revision) is int and revision in (1,2) and revision == manifest.get("rowSplitRevision"))
    if revision == 2:
        for suffix in ("CareerCoverageV2","StockInputWatchV2","ProcurementV2"):
            _require(_row(db,suffix))
    if meta.get("metaHotLayout") is not None:
        _require(meta.get("metaHotLayout")==1)
        for suffix in ("MetaHotV1","MetricsV1","IndustryHistoryV1","FactionMarketsV1","StationTradingV1"):
            _require(_row(db,suffix))
    authoritative = manifest.get("countsAuthoritative",False)
    _require(type(authoritative) is bool)
    for index,(key,(suffix,field)) in enumerate(_COLLECTIONS.items()):
        count = _collection_count(db,suffix,field)
        if authoritative:
            expected = manifest.get(key+"Count")
            if expected is None and index >= 12 and not count:
                continue
            _require(type(expected) is int and expected == count)
    # The newer legacy document may win, and a damaged split can fall back
    # to legacy. Require both possible authorities to be safe when both exist.
    if legacy:
        _safe(legacy)
    return _safe(meta)
