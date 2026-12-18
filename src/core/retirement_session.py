"""Review and one-use handoff. No local discovery of an uninstaller, no mutation APIs.

The independent provider must have authenticated the account, registration,
accepted file identities, current ownership, release catalogue and stopped
state before issuing any plan. A path or matching contents do not grant rights.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hmac
from pathlib import Path
import re
import secrets
import subprocess
import time

from .data_locations import inventory, local_path
from .portable_ownership import inspect, lineage, require
from .packaged_ownership import inspect_package, _layout, _linux
from .retirement import Unit, Review, fingerprint, propose


def _sha(s):
    return type(s) is str and re.fullmatch('[a-f0-9]{64}', s)


@dataclass(frozen=True)
class Scope:
    rows: tuple
    busy: bool
    fingerprint: str


@dataclass(frozen=True)
class Envelope:
    transaction: str
    registration: str
    digest: str
    pid: int
    expires: int
    erase: bool
    tag: str


def _tag(key, purpose, payload):
    require(type(key) is bytes and len(key) >= 32, 'missing-external-key')
    return hmac.digest(key, (purpose + '|' + fingerprint(payload)).encode('ascii'), 'sha256').hex()


def inspect_review(snapshot, current, *, edition, account, build, catalog, catalog_hash,
                   protected, owners, data, erase, offline, registration):
    """For the independently trusted provider only. Produces a comparison, never a grant."""
    roots, settings, options = snapshot
    require(type(erase) is bool and type(offline) is bool and offline and
            current.busy is False and options.get('busy') is False, 'unavailable')
    require(edition == 'classic' and _sha(build) and _sha(registration) and
            _sha(catalog_hash) and _sha(catalog['archive']), 'wrong-package')
    require(roots.app is not None and type(owners) is dict and type(data) is dict and
            type(protected) is tuple and protected and all(local_path(p) == p for p in protected),
            'ownership-evidence')
    # Never open an arbitrary data path supplied by a saved preference or the UI.
    first = inventory(roots, settings, **options)
    require(current == first, 'stale-inventory')
    expected = {r.path for r in current.rows if r.kind in ('settings','world') and r.status == 'present'}
    require(str(roots.app) in owners and owners[str(roots.app)] == (account,), 'not-owned')
    require(any(r.path == str(roots.app) and r.kind == 'portable' and r.status == 'present'
                for r in current.rows), 'app-unverified')
    require(all(local_path(p) and str(local_path(p)) == p for p in owners), 'not-local')
    if erase:
        require(str(roots.config) in data and set(data) <= expected and
                set(owners) == set(data) | {str(roots.app)}, 'wrong-membership')
        require(not any(r.kind in ('volume','compose') or
                        (r.group and r.status in ('unknown','shared','redirected') and r.kind != 'client')
                        for r in current.rows), 'external-or-ambiguous')
    else:
        require(not data, 'keep-data')
    package = inspect_package(roots.app, edition, build, catalog, protected,
                              catalog_hash=catalog_hash)
    units = []
    for path in sorted(data):
        require(owners.get(path) == (account,), 'not-owned')
        p = Path(path)
        kind = 'settings' if p == roots.config else 'world'
        require(kind == 'settings' or any(r.group and r.kind == 'world' and r.path == path and
                any(q.group == r.group and q.kind == 'game' and
                    q.path == str(p/'_local/gameStore/gamestore.sqlite') for q in current.rows)
                for r in current.rows), 'not-a-registered-world')
        # Refuse unrelated or potentially sensitive files before opening any member.
        names = set(data[path])
        if kind == 'settings':
            require('config.json' in names and names <=
                    {'config.json','orbit.ini','groups.json','character-order.json','logs/launcher.log','logs/server_console.log','logs/market_console.log'}, 'private-files')
        else:
            dbs = {'_local/gameStore/gamestore.sqlite',
                   'externalservices/market-server/data/generated/market.sqlite'}
            require(dbs <= names <= {name+s for name in dbs for s in ('','-wal','-shm')},
                    'incomplete-or-unsettled')
        grant = {name: tuple(entry) for name, entry in data[path].items()}
        checked = inspect(p, edition, build, grant, protected)
        units.append(Unit(kind, path, owners[path], checked.ancestors, checked.members))
    require(inventory(roots, settings, **options) == first, 'changed-during-review')
    stamp = fingerprint((registration, asdict(current), settings, options))
    return propose(package, account, owners[str(roots.app)], Scope(current.rows, current.busy, stamp),
                   data=tuple(units), protected=protected, erase=erase, offline=offline, complete=erase)


class Authority:
    """Supervisor-side only. The launcher never receives the key.

    Supply a fresh key from the external protected store. Retain the child
    handle, exact expected registration and transaction outside the app.
    """
    def __init__(self, key, registration, child, *, clock=time.monotonic_ns):
        require(_sha(registration) and type(child) is subprocess.Popen and
                type(child.pid) is int and child.pid > 0 and
                child.poll() is None, 'no-child')
        self.key = key
        self.registration = registration
        self.child = child
        self.clock = clock
        self.pending = None
        self.spent = False
        self.verified = False

    def issue(self, expected, *, attest):
        require(self.pending is None and not self.spent and self.child.poll() is None, 'already-issued')
        require(type(expected) is Review and type(expected.erase) is bool, 'invalid-review')
        info = (secrets.token_hex(24), self.registration, expected.digest, self.child.pid,
                self.clock() + 120_000_000_000, expected.erase)
        # A separate authority (never the launcher UI) authenticates this exact
        # review against its own registration and trusted fresh evidence.
        proof = attest(info)
        require(_sha(proof) and hmac.compare_digest(proof, _tag(self.key, 'authority', info)),
                'different-registration')
        require(self.clock() <= info[4] and self.child.poll() is None, 'expired')
        self.pending = Envelope(*info, _tag(self.key, 'review', info))
        return self.pending

    def after_exit(self, returned, review_again):
        # Caller must retain the actual child handle. Never trust a pid or exit field from a file.
        require(not self.spent and self.pending is not None, 'spent')
        self.spent = True
        token = self.pending
        require(type(returned) is Envelope and asdict(returned) == asdict(token) and
                type(returned.erase) is bool and type(returned.pid) is int and
                type(returned.expires) is int, 'not-confirmed')
        info = (token.transaction, self.registration, token.digest, self.child.pid,
                token.expires, token.erase)
        require(hmac.compare_digest(token.tag, _tag(self.key, 'review', info)), 'invalid')
        require(self.clock() <= token.expires and self.child.poll() == 0 and
                self.child.wait(timeout=0) == 0, 'not-closed')
        actual = review_again()
        require(self.clock() <= token.expires and actual.digest == token.digest and
                actual.erase is token.erase, 'changed-after-close')
        self.verified = True
        return actual

    def checkpoint(self, envelope, stage, plan):
        require(self.verified and self.pending == envelope and plan.digest == envelope.digest and
                stage in ('staging','isolated','disposing','complete'), 'invalid-state')
        order = ('staging','isolated','disposing','complete')
        require(order.index(stage) == getattr(self, '_step', -1)+1, 'out-of-order')
        self._step = order.index(stage)
        state = (self.registration, envelope.transaction, plan.digest, stage)
        return _tag(self.key, 'retirement', state)


def _validate(key, registration, transaction, plan, stage, seal):
    require(type(plan) is Review and plan.targets and stage in ('staging','isolated','disposing','complete'),
            'no-target')
    state = (registration, transaction, plan.digest, stage)
    require(_sha(registration) and re.fullmatch('[0-9a-f]{48}', transaction) and
            _sha(seal) and hmac.compare_digest(_tag(key, 'retirement', state), seal), 'journal')


def recover(key, registration, transaction, plan, stage, seal, placements):
    """Classify a *trusted latest* durable checkpoint after helper interruption.
    A restored journal alone never confers authority to resume destruction.
    """
    _validate(key, registration, transaction, plan, stage, seal)
    require(len(placements) == len(plan.targets), 'missing-participant')
    if stage in ('staging', 'isolated') and all(p in ('original','isolated') for p in placements):
        return 'restore' if 'isolated' in placements else 'restart-review'
    if stage == 'complete' and all(p == 'absent' for p in placements):
        return 'reinstall'
    return 'preserve-and-recover'


def held_name(original, transaction, index):
    require(type(index) is int and index >= 0 and re.fullmatch('[0-9a-f]{48}', transaction), 'bad-transaction')
    return original.with_name('.hold-' + transaction + '-' + str(index))


def _present(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def inspect_restart(key, registration, transaction, plan, stage, seal, *, latest):
    """Reconcile a trusted, current checkpoint against the actual stopped cohort.

    The supervisor owns the trusted latest tag (rollback protection) outside
    the app and data. A conflict, incomplete purge or vanished trust anchor
    can never resume disposal. This function performs no renames or writes.
    """
    _validate(key, registration, transaction, plan, stage, seal)
    require(_sha(latest) and hmac.compare_digest(latest, seal), 'old-journal')
    placements = []
    for i, unit in enumerate(plan.targets):
        source = Path(unit.path)
        hold = held_name(source, transaction, i)
        require(lineage(source) == unit.ancestors, 'moved-path')
        before, staged = _present(source), _present(hold)
        if before == staged:
            placements.append('conflict' if before else 'absent')
            continue
        if stage not in ('staging', 'isolated'):
            placements.append('remaining')
            continue
        observed = hold if staged else source
        ordinary = {name:(s[5], expected) for name,s,expected in unit.regular if expected}
        if unit.aliases:
            aliases = {name:expected for name,_,expected in unit.aliases}
            children = _layout(ordinary, aliases, 'linux')
            parents, rows, links = _linux(observed, dict(files=ordinary,links=aliases), children)
            require(parents == unit.ancestors and links == unit.aliases, 'changed-links')
        else:
            check = inspect(observed, plan.edition, plan.build, ordinary, tuple(map(Path,plan.retained)))
            require(check.ancestors == unit.ancestors, 'replaced-ancestor')
            rows = check.members
        require(len(rows) == len(unit.regular), 'changed-members')
        for old,new in zip(unit.regular, rows):
            # A same-parent rename can change only the root directory ctime.
            if old[0] == '':
                require(new[0] == '' and new[1][:-1] == old[1][:-1], 'changed-root')
            else:
                require(old == new, 'changed-member')
        require(lineage(source) == unit.ancestors and (_present(source),_present(hold)) == (before,staged),
                'unstable')
        placements.append('isolated' if staged else 'original')
    return recover(key, registration, transaction, plan, stage, seal, placements)
