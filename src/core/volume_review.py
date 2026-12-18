"""Read-only comparison with an externally registered, independently witnessed pair.
No lookup by project name, file-based registration, engine calls or mutation authority.
"""
from dataclasses import dataclass
import hashlib
import json
import re


@dataclass(frozen=True)
class Pair:
    members: tuple
    digest: str
    project: str
    profile: str
    engine: str


def _check(ok):
    if not ok:
        raise ValueError('volume-evidence')


def _digest(obj):
    raw = json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _hash(value):
    return type(value) is str and bool(re.fullmatch('[a-f0-9]{64}', value))


def _identifier(name):
    return type(name) is str and bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', name))


def inspect_pair(claim, observe, *, edition, owner, profile, engine):
    """Trusted caller supplies the registered claim and independently acquired live provider."""
    try:
        _check(edition == 'classic' and claim.edition == edition)
        _check(owner and owner == claim.owner and profile == claim.profile and _identifier(profile))
        _check(engine and engine == claim.engine and _identifier(claim.project))
        _check(type(claim.revision) is int and claim.revision > 0 and _hash(claim.compose) and _hash(claim.evidence))
        _check(type(claim.roles) is tuple and len(claim.roles) == len(set(claim.roles)))
        _check({'server','market'} <= set(claim.roles) and all(map(_identifier, claim.roles)))
        _check(type(claim.members) is tuple and len(claim.members) == 2 and
               all(type(t) is tuple and len(t) == 2 and _identifier(t[1]) for t in claim.members))
        members = dict(claim.members)
        logical = ('evejs-data','evejs-logs')
        _check(set(members) == set(logical) and len(set(members.values())) == 2)
        d = observe()
        _check(type(d) is dict and _digest(d) == claim.evidence)
        _check(d['edition'] == edition and d['engine'] == engine and d['project'] == claim.project)
        _check(d['profile'] == profile and type(d['revision']) is int and d['revision'] == claim.revision)
        _check(d['compose'] == claim.compose and d['otherClaims'] == [] and d['bindings'] == [] and d['offline'] is True)
        services, volumes = d['services'], d['volumes']
        _check(type(services) is dict and set(services) == set(claim.roles))
        _check(type(volumes) is dict and set(volumes) == set(members))
        ids = set()
        for role, item in services.items():
            _check(item['project'] == claim.project and item['owner'] == owner and item['role'] == role)
            _check(item['state'] in ('created','exited') and item['stopped'] is True and item['restart'] == 'no')
            _check(_hash(item['id']) and item['id'] not in ids)
            ids.add(item['id'])
        roots = set()
        for i, key in enumerate(logical):
            v = volumes[key]
            _check(v['logical'] == key and v['name'] == members[key] and v['owner'] == owner)
            _check(v['project'] == claim.project and v['driver'] == v['scope'] == 'local')
            _check(v['external'] is False and v['options'] == {} and v['verified'] is True)
            _check(v['time'] and _hash(v['labelDigest']) and _hash(v['fingerprint']))
            _check(v['mounts'] == ([services['server']['id']] if i else sorted(ids)))
            r = v['roots']
            _check(type(r) is list and len(r) == 5 and all(type(n) is str and re.fullmatch('[0-9]{1,24}', n) for n in r))
            identity = (int(r[0]), int(r[1]))
            _check(identity[1] > 0 and identity not in roots)
            roots.add(identity)
        _check(_digest(d) == claim.evidence)
        return Pair(claim.members, claim.evidence, claim.project, profile, engine)
    except Exception:
        raise ValueError('volume-evidence') from None
