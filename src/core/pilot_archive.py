"""Deterministic, data-only archive for one portable pilot.

Never extract a member. Never accept a ZIP compression method or filesystem
attribute from the sender. The recipient must explicitly trust the source.
Integrity is not authentication. A restore still needs the ordinary local
identity, privilege, collision, station, Market and staging checks.
"""
from __future__ import annotations

from functools import wraps
from hashlib import sha256
import json
import math
import re
import struct
import zlib

from . import hangar_capsule as capsule

MAX_BYTES = 17 * 1024 * 1024
MAX_CAPSULE_BYTES = 16 * 1024 * 1024
MAX_PHOTO_BYTES = 64 * 1024
_BAD = "Invalid or unsupported pilot ZIP. Choose an original single-pilot launcher export."
_UNSUPPORTED = "This pilot contains records outside the portable format. Keep the original in the Character Hangar."
_PNG = b"\x89PNG\r\n\x1a\n"
_LOCAL = struct.Struct("<IHHHHHIIIHH")
_INDEX = struct.Struct("<IHHHHHHIIIHHHHHII")
_END = struct.Struct("<IHHHHIIH")
_SAFE_ID = 2**53 - 1


class ArchiveError(ValueError):
    pass


def _check(test, reason=_BAD):
    if not test:
        raise ArchiveError(reason)


def _guard(fn):
    @wraps(fn)
    def checked(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ArchiveError:
            raise
        except (ValueError, KeyError, TypeError, IndexError, AttributeError,
                RuntimeError, ArithmeticError, struct.error, zlib.error):
            raise ArchiveError(_BAD) from None
    return checked


def _zip(members):
    """Fixed ASCII names, sizes and offsets. DOS epoch, regular files only."""
    data, directory = bytearray(), bytearray()
    for name, value in members:
        fields = (20, 0, 0, 0, 33, zlib.crc32(value), len(value), len(value), len(name), 0)
        directory.extend(_INDEX.pack(0x02014B50, 0x0314, *fields, 0, 0, 0, 0o100600 << 16, len(data)))
        directory.extend(name)
        data.extend(_LOCAL.pack(0x04034B50, *fields))
        data.extend(name)
        data.extend(value)
    footer = _END.pack(0x06054B50, 0, 0, len(members), len(members), len(directory), len(data), 0)
    return bytes(data + directory + footer)


def _members(raw):
    _check(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES)
    offset = 0
    values = []
    for expected, limit in ((b"manifest.json", 2048), (b"pilot.json", MAX_CAPSULE_BYTES),
                            (b"portrait.png", MAX_PHOTO_BYTES)):
        if len(values) == 2 and raw.startswith(b"PK\x01\x02", offset):
            break
        magic, version, flags, method, _, _, crc, size, expanded, length, extra = _LOCAL.unpack_from(raw, offset)
        _check(magic == 0x04034B50 and version == 20 and flags == method == extra == 0
               and length == len(expected) and 0 < size == expanded <= limit)
        offset += _LOCAL.size
        _check(raw.startswith(expected, offset))
        offset += length
        value = raw[offset:offset + size]
        _check(len(value) == size and zlib.crc32(value) == crc)
        values.append((expected, value))
        offset += size
    # Byte-for-byte reconstruction also binds directory names, attributes,
    # member order, offsets, CRCs, counts and the exact physical end of file.
    _check(_zip(values) == raw)
    return values[0][1], values[1][1], values[2][1] if len(values) == 3 else b""


def _portrait(data):
    _check(type(data) is bytes and len(data) <= MAX_PHOTO_BYTES)
    if not data:
        return
    _check(data.startswith(_PNG))
    pos, color, density = len(_PNG), None, False
    packed = bytearray()
    while pos < len(data):
        size, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + 12 + size
        _check(end <= len(data))
        part = data[pos + 8:end - 4]
        _check(zlib.crc32(kind + part) == struct.unpack_from(">I", data, end - 4)[0])
        if pos == len(_PNG):
            _check(kind == b"IHDR" and size == 13)
            width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", part)
            _check(width == height == 80 and depth == 8 and color in (2, 6)
                   and compression == filtering == interlace == 0)
        elif kind == b"pHYs" and not packed and not density:
            x, y, unit = struct.unpack(">IIB", part)
            _check(unit == 1 and 0 < x <= 100000 and 0 < y <= 100000)
            density = True
        elif kind == b"IDAT" and size:
            packed.extend(part)
        else:
            _check(kind == b"IEND" and size == 0 and end == len(data) and packed)
            break
        pos = end
    _check(pos < len(data))
    stride = 1 + 80 * (3 if color == 2 else 4)
    decoder = zlib.decompressobj()
    pixels = decoder.decompress(packed, 80 * stride + 1)
    _check(decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail
           and len(pixels) == 80 * stride and all(x <= 4 for x in pixels[::stride]))


def _int(value, minimum=0, maximum=_SAFE_ID):
    _check(type(value) is int and minimum <= value <= maximum)
    return value


def _number(value, minimum=0, maximum=_SAFE_ID):
    _check(type(value) in (float, int) and math.isfinite(value) and minimum <= value <= maximum)


def _fields(value, allowed, required=""):
    _check(type(value) is dict and set(required.split()) <= value.keys() <= set(allowed.split()), _UNSUPPORTED)


def _label(value, limit=120):
    _check(type(value) is str and len(value) <= limit and value.isprintable()
           and not any(c in value for c in "<>\\/"), _UNSUPPORTED)


def _bounded(raw):
    _check(type(raw) is bytes and 0 < len(raw) <= MAX_CAPSULE_BYTES)
    _check(raw.count(b",") + raw.count(b":") < 1_000_000)
    # Bound nesting before the general JSON decoder allocates its object graph.
    depth = count = 0
    quoted = False
    for token in re.finditer(rb'\\.|"|[\[\]{}]', raw):
        symbol = token[0]
        if symbol == b'"':
            quoted = not quoted
        elif not quoted:
            opening = symbol in (b"[", b"{")
            count += opening
            depth += 1 if opening else -1
            _check(0 <= depth <= 32 and count <= 160000)
    _check(not quoted and depth == 0)
    envelope = json.loads(raw.decode("utf8"), object_pairs_hook=capsule.mapping._object)
    _check(type(envelope) is list and len(envelope) == 2 and capsule._encode(envelope) == raw)
    checksum, body = envelope
    _check(capsule._is_digest(checksum) and checksum == capsule._hash(body))
    return body


def _tick(value):
    _check(type(value) is str and re.fullmatch(r"[0-9]{1,19}", value) and int(value) < 2**63)


def _character(c, pilot, owner, *, local_template=False):
    ids = ("characterID charID accountId bloodlineID ancestryID raceID typeID corporationID schoolID factionID "
           "stationID homeStationID cloneStationID solarSystemID constellationID regionID shipID shipTypeID")
    timestamps = "createDateTime startDateTime logoffDate timeLastCloneJump"
    zero = "allianceID worldSpaceID unreadMailCount upcomingEventCount unprocessedNotifications allianceMemberStartDate skillQueueEndTime"
    null = ("deletePrepareDateTime lockTypeID skillTypeID toLevel trainingStartTime trainingEndTime queueEndTime "
            "finishSP trainedSP appearanceInfo portraitInfo structureID empireID")
    arrays = "marketTransactions skillHistory boosters implants jumpClones finishedSkills"
    fields = ("characterName gender securityRating title description balance aurBalance plexBalance balanceChange "
              "walletJournal plexVaultTransactions skillPoints shipName bounty daysLeft userType petitionMessage "
              "shortName employmentHistory standingData characterAttributes respecInfo freeSkillPoints appearance "
              "paperDollState tutorialEntryMode tutorialFirstLoginHandoff airNpeState airNpeRevealOnFirstLogin "
              "nesIntroState securityStatus")
    _fields(c, " ".join((ids, timestamps, zero, null, arrays, fields)),
            "accountId characterName corporationID stationID solarSystemID shipID shipTypeID balance skillPoints")
    for k in ids.split():
        if k in c:
            _int(c[k], 1, _SAFE_ID if local_template and k == "shipID" else 2**31 - 1)
    _check(c["accountId"] == owner and c.get("characterID", pilot) == c.get("charID", pilot) == pilot)
    _int(c["corporationID"], 1000000, 1999999)
    _int(c["stationID"], 60000000, 60999999)
    _int(c["solarSystemID"], 30000000, 39999999)
    name = c["characterName"]
    _check(type(name) is str and re.fullmatch(r"[A-Za-z0-9' -]{3,37}", name)
           and name == " ".join(name.split()) and name.count(" ") <= 2
           and not name.lower().startswith(("gm ", "ccp ", "isd "))
           and name.lower() not in ("elysian", "john elysian"))
    _label(c.get("shipName", ""))
    for k in timestamps.split():
        if k in c:
            _tick(c[k])
    for k in zero.split():
        _int(c.get(k, 0), 0, 0)
    _check(all(c.get(k) is None for k in null.split())
           and all(c.get(k, []) == [] for k in arrays.split()), _UNSUPPORTED)
    for k in ("title", "description", "petitionMessage"):
        _check(c.get(k, "") == "", _UNSUPPORTED)
    for k, expected in (("shortName", "none"), ("tutorialEntryMode", "disabled"),
                        ("tutorialFirstLoginHandoff", "none"), ("airNpeRevealOnFirstLogin", False),
                        ("userType", 30)):
        _check(type(c.get(k, expected)) is type(expected) and c.get(k, expected) == expected, _UNSUPPORTED)
    for k in ("daysLeft", "paperDollState", "airNpeState", "nesIntroState", "gender", "plexBalance"):
        _int(c.get(k, 0), 0, 2**31 - 1)
    for k in ("balance", "skillPoints", "bounty", "freeSkillPoints"):
        _number(c.get(k, 0))
    for k in ("aurBalance", "balanceChange"):
        _number(c.get(k, 0), 0, 0)
    for k in ("securityRating", "securityStatus"):
        _number(c.get(k, 0), -10, 10)
    if "appearance" in c:
        appearance = c["appearance"]
        _fields(appearance, "hair eyes")
        _int(appearance.get("hair", 0))
        eyes = appearance.get("eyes", [])
        _check(type(eyes) is list and len(eyes) <= 2)
        for eye in eyes:
            _int(eye)
    if "characterAttributes" in c:
        _fields(c["characterAttributes"], "charisma intelligence memory perception willpower")
        for value in c["characterAttributes"].values():
            _number(value, 0, 100)
    if "respecInfo" in c:
        r = c["respecInfo"]
        _fields(r, "freeRespecs lastRespecDate nextTimedRespec")
        _int(r["freeRespecs"])
        for k in ("lastRespecDate", "nextTimedRespec"):
            if r.get(k) is not None:
                _tick(r[k])
    jobs = c.get("employmentHistory", [])
    _check(type(jobs) is list and len(jobs) <= 100)
    for job in jobs:
        _fields(job, "corporationID startDate deleted")
        _int(job["corporationID"], 1000000, 1999999)
        _tick(job["startDate"])
        _int(job["deleted"], 0, 1)
    standings = c.get("standingData", {})
    _fields(standings, "char corp npc")
    for group in standings.values():
        _check(type(group) is list and len(group) <= 10000)
        for relation in group:
            _fields(relation, "fromID toID standing")
            for k in ("fromID", "toID"):
                n = _int(relation[k], 1)
                _check(n == pilot or 500000 <= n < 2000000)
            _number(relation["standing"], -10, 10)
    if "walletJournal" in c or "plexVaultTransactions" in c:
        capsule.mapping._starter_balance(c, pilot)
        isk, plex = c["walletJournal"][0], c["plexVaultTransactions"][0]
        _fields(isk, "transactionID transactionDate referenceID entryTypeID ownerID1 ownerID2 accountKey amount "
                "balance description currency sortValue")
        _fields(plex, "transactionID transactionDate amount balance categoryMessageID summaryMessageID summaryText reason")
        for field in ("entryTypeID", "ownerID1", "ownerID2", "referenceID", "accountKey", "currency", "sortValue"):
            _int(isk[field])
        for field in ("categoryMessageID", "summaryMessageID", "amount", "balance"):
            _int(plex[field])


def _item(v, key, pilot, *, local_template=False):
    required = "itemID typeID ownerID locationID flagID quantity stacksize singleton groupID categoryID"
    _fields(v, required + " customInfo itemName mass volume capacity radius shipID shipTypeID shipName "
            "careerBoundCharacterID spaceState conditionState moduleState", required)
    for k in ("itemID", "typeID", "ownerID", "locationID", "groupID", "categoryID"):
        wide = local_template and k in ("itemID", "locationID")
        _int(v[k], 1, _SAFE_ID if wide else 2**31 - 2)
    _check(str(v["itemID"]) == key and v["ownerID"] == pilot and v["itemID"] != pilot)
    _int(v["flagID"], 0, 65535)
    n = _int(v["singleton"], 0, 2)
    quantity = _int(v["quantity"], -2, 2**31 - 1)
    stack = _int(v["stacksize"], 1, 2**31 - 1)
    _check((n == 0 and quantity == stack) or (n > 0 and quantity == -n and stack == 1))
    _check(v.get("spaceState") is None and v.get("customInfo", "") == "")
    if "careerBoundCharacterID" in v:
        _check(_int(v["careerBoundCharacterID"]) in (0, pilot))
    for k in ("itemName", "shipName"):
        _label(v.get(k, ""))
    for k in ("mass", "volume", "capacity", "radius"):
        _number(v.get(k, 0))
    for k, ref in (("shipID", "itemID"), ("shipTypeID", "typeID")):
        if k in v:
            _check(v["categoryID"] == 6 and _int(v[k]) == v[ref])
    for k in ("moduleState", "conditionState"):
        state = v.get(k, {})
        allowed = "damage charge armorDamage shieldCharge incapacitated online"
        if local_template and k == "moduleState" and v["categoryID"] == 7:
            _int(state.get("skillPoints", 0), 0, 0)
            allowed += " skillPoints"
        _fields(state, allowed)
        for field, value in state.items():
            if field in ("incapacitated", "online"):
                _check(type(value) is bool)
            else:
                _number(value)


def _skills(book, pilot):
    _check(type(book) is dict and 0 < len(book) <= 5000)
    required = ("itemID typeID ownerID locationID flagID categoryID groupID skillLevel trainedSkillLevel "
                "skillPoints trainedSkillPoints inTraining")
    for key, skill in book.items():
        _fields(skill, required + " groupName itemName published effectiveSkillLevel virtualSkillLevel skillRank "
                "trainingStartSP trainingDestinationSP trainingStartTime trainingEndTime", required)
        for k in ("itemID", "typeID", "ownerID", "locationID", "flagID", "categoryID", "groupID"):
            _int(skill[k], 1)
        _check(skill["ownerID"] == skill["locationID"] == pilot and str(skill["typeID"]) == key
               and (skill["itemID"] < 2**31 - 1 or skill["itemID"] == pilot * 100000 + skill["typeID"])
               and skill["itemID"] != pilot and skill["flagID"] == 7 and skill["categoryID"] == 16
               and skill["inTraining"] is False and type(skill.get("published", True)) is bool
               and skill.get("trainingStartTime") is None and skill.get("trainingEndTime") is None)
        for k in ("groupName", "itemName"):
            _label(skill.get(k, ""))
        for k in ("trainedSkillLevel", "skillLevel", "effectiveSkillLevel", "virtualSkillLevel"):
            if skill.get(k) is not None:
                _int(skill[k], 0, 5)
        for k in ("trainedSkillPoints", "skillPoints", "trainingStartSP", "trainingDestinationSP"):
            _int(skill.get(k, 0))
        _number(skill.get("skillRank", 1), 0, 1000)


def _mail(mail, pilot, name):
    if not mail:
        return
    (key, message), (inbox_key, inbox) = mail
    _fields(message, "messageID senderID toListID toCorpOrAllianceID title body sentDate createdAt toCharacterIDs")
    mid = _int(message["messageID"], 1, 2**31 - 2)
    _tick(message["sentDate"])
    _check(message["createdAt"] == message["sentDate"] and key == "messages\x1f" + str(mid)
           and _int(message["senderID"]) == 140000004 and message["toCharacterIDs"] == [pilot]
           and _int(message["toCharacterIDs"][0]) == pilot
           and message.get("toListID") is None and message.get("toCorpOrAllianceID") is None
           and message["title"] == "Welcome to EveJS Elysian")
    # Only the exact stock welcome message may carry rich text.
    body = message["body"]
    prefix = "Welcome to EveJS Elysian, "
    _check(type(body) is str and body.startswith(prefix + name + ".")
           and sha256((prefix + "{name}" + body[len(prefix) + len(name):]).encode()).hexdigest() ==
           "f6b4c45cd016e9526b6b824f202c65a4bf19f4d61cc2aaa6fd9c21052f17f83b", _UNSUPPORTED)
    _fields(inbox, "_meta labels statuses")
    _check(inbox_key == "mailboxes\x1f" + str(pilot) and inbox["_meta"] == {"nextLabelMask": 16}
           and _int(inbox["_meta"]["nextLabelMask"]) == 16 and type(inbox["statuses"]) is dict
           and inbox["labels"] == {} and list(inbox["statuses"]) == [str(mid)])
    status = inbox["statuses"][str(mid)]
    _fields(status, "messageID statusMask labelMask")
    _check(_int(status["messageID"]) == mid and _int(status["labelMask"]) == 1)
    _int(status["statusMask"], 0, 1)


def _graph_hash(d, rows):
    # _map writes SP as an integer, while stock SQLite projects that column as REAL.
    records = list(rows)
    view, key, character = rows[0]
    records[0] = [view, key, dict(character, skillPoints=d["skill_points"])]
    origin, owner = d["origin_version"], d["source_account_id"]
    return capsule._hash([origin, origin, owner, owner, True, records])


def _portable(blob, exporting, *, local_template=False):
    body = _bounded(blob)
    d, rows = body["details"], body["rows"]
    _check(type(rows) is list and 3 <= len(rows) <= 50005)
    pilot = _int(d["pilot_id"], 140000001, 2**31 - 2)
    owner = _int(d["source_account_id"], 1, 2**31 - 2)
    _check(type(d["name"]) is str and type(d["version"]) is str and type(d["origin_version"]) is str)
    assets, mail, order = {}, [], []
    character = None
    for view, key, value in rows:
        # This allowlist is fixed, never derived from an archive manifest.
        _check(type(key) is str and type(value) is dict and type(view) is str)
        if view == "characters":
            character = value
            _check(key == str(pilot))
            if exporting and "settings" in value:
                _check(type(value["settings"]) is dict, _UNSUPPORTED)
                _character({k: v for k, v in value.items() if k != "settings"}, pilot, owner)
            else:
                _character(value, pilot, owner, local_template=local_template)
            order.append(0)
        elif view == "walletAuthorityState":
            _fields(value, "characterID balance")
            _check(_int(value["characterID"]) == pilot and key == "character:" + str(pilot))
            _number(value["balance"])
            order.append(1)
        elif view == "skills":
            _check(key == str(pilot))
            _skills(value, pilot)
            order.append(2)
        elif view == "items":
            _item(value, key, pilot, local_template=local_template)
            assets[value["itemID"]] = value
            order.append(3)
        elif view == "mail":
            mail.append((key, value))
            order.append(4)
        else:
            raise ArchiveError(_UNSUPPORTED)
    _check(order == sorted(order) and order[0] == 0 and order.count(0) == order.count(2) == 1
           and order.count(1) <= 1 and 0 < len(assets) <= 50000)
    _check(list(map(str, assets)) == sorted(map(str, assets)))
    _mail(mail, pilot, d["name"])
    for item in assets.values():
        seen = set()
        while item["locationID"] in assets:
            _check(item["itemID"] not in seen and len(seen) < 64)
            seen.add(item["itemID"])
            item = assets[item["locationID"]]
        _check(item["flagID"] == 4)
    ship = assets[character["shipID"]]
    _check(ship["categoryID"] == 6 and ship["typeID"] == character["shipTypeID"]
           and ship["locationID"] == character["stationID"])
    for station, system in body["stations"]:
        _int(station, 60000000, 60999999)
        _int(system, 30000000, 39999999)
        _check(system == capsule.mapping.STATIONS.get(station, system))
    _check([character["stationID"], character["solarSystemID"]] in body["stations"])
    _check(capsule.describe(blob) == d and _graph_hash(d, rows) == d["digest"])
    if exporting and "settings" in character:
        del character["settings"]
        d["digest"] = _graph_hash(d, rows)
        blob = capsule._encode([capsule._hash(body), body])
        _check(capsule.describe(blob) == d)
    return blob, d


def _manifest(blob, photo, d):
    fields = ("name", "pilot_id", "origin_version", "items", "ships", "skills", "skill_points", "wallet_cents")
    return capsule._encode(dict(format="evejs-pilot-zip-1", pilot={k: d[k] for k in fields},
                                payload_sha256=sha256(blob).hexdigest(),
                                portrait_sha256=sha256(photo).hexdigest() if photo else None))


@_guard
def encode(blob: bytes, photo: bytes) -> bytes:
    """Export a verified local capsule. Omit any embedded character settings."""
    _portrait(photo)
    blob, details = _portable(blob, True)
    members = [(b"manifest.json", _manifest(blob, photo, details)), (b"pilot.json", blob)]
    if photo:
        members.append((b"portrait.png", photo))
    raw = _zip(members)
    _check(len(raw) <= MAX_BYTES)
    return raw


@_guard
def decode(raw: bytes) -> tuple[bytes, bytes]:
    """Validate all framing, members, identities and portable graph before returning data."""
    metadata, blob, photo = _members(raw)
    _portrait(photo)
    blob, details = _portable(blob, False)
    _check(metadata == _manifest(blob, photo, details))
    return blob, photo

