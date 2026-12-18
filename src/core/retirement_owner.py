"""Independent account owner. Discovery, saved preferences and UI replies confer no rights.

The application may receive a read-only registration and two inherited pipes.
Only the bootstrap retains the account key, attempted registration and child handle.
No environment lookup, filesystem adoption, executable selection or CLI here.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import hmac
import json
from pathlib import Path
import re
import time

from .data_locations import inventory, local_path
from .portable_ownership import inspect, require
from .retirement import Review, Unit, fingerprint
from .retirement_session import Authority, Envelope, inspect_review, _tag
from .volume_review import Pair


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True,
                      separators=(',', ':'), allow_nan=False).encode('ascii')


def unpack(payload):
    require(type(payload) is bytes and 0 < len(payload) <= 8_388_608, 'message-length')
    row = json.loads(payload)
    require(type(row) is dict and canonical(row)==payload, 'malformed')
    return row


def valid_digest(value):
    return type(value) is str and bool(re.fullmatch('[a-f0-9]{64}', value))


def identities(unit):
    return tuple((name, st[0], st[1]) for name, st, _ in unit.regular + unit.aliases)


@dataclass(frozen=True)
class Enrollment:
    """A trusted bootstrap provides this at creation. Never derive it from a profile."""
    account: str
    edition: str
    build: str
    protected: tuple
    members: dict
    owners: dict
    identities: dict
    catalog: dict
    catalog_hash: str
    settings: str
    backup: str
    license: str

    @property
    def seal(self):
        return fingerprint(asdict(self))

    def compare(self, snapshot, current, erase, pairs=()):
        roots, settings, options = snapshot
        require(current == inventory(roots, settings, **options) and current.busy is False and
                self.settings == fingerprint(settings) and valid_digest(self.license), 'stale-selection')
        require(type(erase) is bool and type(pairs) is tuple and
                all(type(p) is Pair and valid_digest(p.digest) for p in pairs), 'ambiguous')
        require(not erase or valid_digest(self.backup), 'no-backup')
        app = str(roots.app)
        args = dict(edition=self.edition, account=self.account, build=self.build,
                    catalog=self.catalog, catalog_hash=self.catalog_hash, offline=True,
                    protected=tuple(map(Path, self.protected)), registration=self.seal)
        require(self.owners.get(app)==(self.account,), 'not-exclusive')
        require(set(self.identities)==set(self.owners)=={app,*self.members}, 'missing-owner')
        owners = {app:self.owners[app]}
        direct = erase and not pairs
        plan = inspect_review(snapshot, current, owners=self.owners if direct else owners,
                              data=self.members if direct else {}, erase=direct, **args)
        if pairs:
            self._verify_pairs(settings, current, pairs)
            if erase:
                # The only host data for this layout is an exclusively owned private
                # preference folder. The project root and Compose file stay intact.
                home = str(roots.config)
                require(set(self.members)=={home} and self.owners[home]==(self.account,) and
                        'config.json' in self.members[home] and set(self.members[home]) <=
                        {'config.json','orbit.ini','groups.json','character-order.json','logs/launcher.log','logs/server_console.log','logs/market_console.log'},
                        'private-files')
                require(any(r.path==home and r.kind=='settings' and r.status=='present'
                            for r in current.rows), 'shared-settings')
                exclusions = list(args['protected']) + [roots.app]
                for r in current.rows:
                    if not r.path or r.status=='absent':
                        continue
                    p = Path(r.path)
                    if r.kind=='profiles' and p==roots.config/'SharedSettings' and r.status=='external':
                        continue
                    if r.group and r.kind in ('world','client','compose') or r.status in ('shared','redirected','external'):
                        exclusions.append(p)
                data = inspect(roots.config, self.edition, self.build,
                               {k:tuple(v) for k,v in self.members[home].items()}, tuple(exclusions))
                unit = Unit('settings', home, self.owners[home], data.ancestors, data.members)
                plan = replace(plan, erase=True, targets=plan.targets+(unit,),
                               retained=tuple(sorted({str(x) for x in exclusions if x!=roots.app})))
            plan = replace(plan, inventory=fingerprint((plan.inventory,[asdict(p) for p in pairs])))
        for u in plan.targets:
            require(identities(u)==self.identities[u.path] and u.owners==(self.account,), 'replaced')
        require(inventory(roots,settings,**options)==current, 'changed')
        return plan

    def _verify_pairs(self, settings, current, pairs):
        # Only the fully witnessed single managed layout. Do not mix host saves,
        # multiple projects, duplicate registrations or connect-only consumers.
        entries = settings.get('installation_profiles', [dict(id='default',settings=settings)])
        require(len(pairs)==len(entries)==1, 'ambiguous-project')
        p, entry = pairs[0], entries[0]
        cfg = entry['settings']
        require(cfg.get('runtime_backend')=='docker_compose' and cfg.get('docker_control_policy')=='managed'
                and (entry['id'],cfg.get('docker_project_name'))==(p.profile,p.project)
                and p.engine and len(p.members)==2 and len({name for _,name in p.members})==2
                and local_path(cfg.get('docker_compose_file')) and local_path(cfg.get('evejs_root')),
                'unmanaged')
        for r in current.rows:
            if r.group and r.kind!='volume':
                require(r.status not in ('shared','unknown','redirected') and
                        not (r.kind=='world' and r.status=='external'), 'unsafe-volume')
        require(any(r.group and r.kind=='world' and r.status=='present' and r.path==cfg['evejs_root']
                    for r in current.rows), 'missing-project')


class Controller:
    """The owner is a direct parent. A clean process exit is independently necessary."""
    def __init__(self, account_key, registration, child, observe):
        require(type(registration) is Enrollment and callable(observe), 'unregistered')
        self.registration = registration
        self.observe = observe
        self.authority = Authority(account_key, registration.seal, child)

    def verify(self, erase):
        reg = self.registration
        require(reg.seal == self.authority.registration, 'changed-registration')
        snapshot, current, pairs, exclusive, backup = self.observe()
        require(exclusive is True and (not erase or backup==reg.backup), 'not-exclusive')
        return reg.compare(snapshot, current, erase, pairs)

    def issue(self, request):
        require(type(request) is dict and set(request)=={'erase','digest'} and
                type(request['erase']) is bool and valid_digest(request['digest']), 'bad-request')
        plan = self.verify(request['erase'])
        require(plan.digest==request['digest'], 'different-plan')
        auth = self.authority

        def attest(info):
            _, reg, digest, pid, _, erase = info
            require(reg==self.registration.seal and digest==plan.digest and
                    pid==auth.child.pid and erase is plan.erase, 'wrong-scope')
            return _tag(auth.key, 'authority', info)

        return auth.issue(plan, attest=attest)

    def closed(self, answer):
        token = Envelope(**answer)
        return self.authority.after_exit(token, lambda: self.verify(token.erase))


def decode_plan(obj):
    def tuples(value):
        if type(value) is list:
            return tuple(map(tuples,value))
        return value
    targets = tuple(Unit(**{k:tuples(v) for k,v in u.items()}) for u in obj['targets'])
    return Review(**dict(obj,targets=targets,retained=tuple(obj['retained'])))


class Progress:
    """The store implements atomic compare/exchange outside all participants.

    A trusted anchor stores the latest signed state. A standalone file recovered
    from the installation cannot authorize a transition. A restarted owner may
    only offer restoration, never resume a destructive step.
    """
    next_steps = {None:('confirmed',), 'confirmed':('isolating','restoring'),
                  'isolating':('parked','restoring'), 'parked':('disposing','restoring'),
                  'disposing':('removed','restoring'), 'restoring':('restored',),
                  'removed':(), 'restored':()}

    def __init__(self, key, registration, store):
        require(valid_digest(registration), 'invalid-registration')
        self.key, self.registration, self.store = key, registration, store
        self.stage, self.head, self.sequence = None, '', 0
        self._approved = None

    def start(self, controller, answer):
        require(self.stage is None and type(controller) is Controller and
                self.registration==controller.authority.registration and
                hmac.compare_digest(self.key,controller.authority.key), 'authority')
        self.plan = controller.closed(answer)
        token = controller.authority.pending
        self.transaction = token.transaction
        self._approved = self.plan.digest
        self.deadline = token.expires
        self.advance('confirmed')

    def advance(self, stage):
        require(stage in self.next_steps[self.stage], 'invalid-transition')
        if stage not in ('restoring','restored'):
            require(self._approved==self.plan.digest, 'no-new-grant')
            if stage != 'removed':
                require(time.monotonic_ns() <= self.deadline, 'expired')
        row = dict(registration=self.registration, transaction=self.transaction,
                   plan=asdict(self.plan), stage=stage, sequence=self.sequence+1,
                   previous=self.head)
        tag = _tag(self.key, 'progress', row)
        require(self.store.swap(self.head, tag, canonical(row)) is True, 'stale')
        self.head, self.stage, self.sequence = tag, stage, self.sequence+1

    def resume(self):
        require(self.stage is None, 'used')
        tag, body = self.store.current()
        row = unpack(body)
        require(valid_digest(tag) and hmac.compare_digest(_tag(self.key, 'progress', row),tag) and
                self.registration==row['registration'] and row['stage'] in self.next_steps and
                type(row['sequence']) is int and row['sequence']>0 and
                re.fullmatch('[a-f0-9]{48}',row['transaction']), 'stale')
        self.head, self.stage, self.sequence = tag,row['stage'],row['sequence']
        self.transaction = row['transaction']
        self.plan = decode_plan(row['plan'])
        require(type(self.plan.erase) is bool and self.plan.targets and
                canonical(asdict(self.plan))==canonical(row['plan']), 'corrupt')
        return self.stage

    def outcome(self):
        require(self.stage in self.next_steps and self.stage is not None, 'no-registration')
        tag, body = self.store.current()
        require(tag==self.head and hmac.compare_digest(_tag(self.key, 'progress', unpack(body)),tag),
                'different-anchor')
        code = {'removed':'erased' if self.plan.erase else 'kept',
                'restored':'restored'}.get(self.stage,'interrupted')
        return code, self.transaction[:12]


def retire(progress, tx):
    """Execute only after clean child join under a live one-use approval.

    The exclusive participant implements exact handle checks before staging
    and before disposal. The caller must retain verified recovery material.
    """
    require(type(progress) is Progress and progress.stage=='confirmed' and
            progress._approved==progress.plan.digest and tx.plan==progress.plan,
            'no-grant')
    tx.check()
    progress.advance('isolating')
    tx.park()
    tx.check()
    progress.advance('parked')
    with tx.hold() as release:
        progress.advance('disposing')
        release()
    tx.verify_removed()
    progress.advance('removed')


def restore(progress, tx):
    """A fresh supervisor may only restore after independent verification."""
    require(type(progress) is Progress and progress.stage in (
        'confirmed','isolating','parked','disposing','restoring') and tx.plan==progress.plan,
        'not-recoverable')
    tx.preflight_restore()
    if progress.stage!='restoring':
        progress.advance('restoring')
    tx.restore()
    tx.verify_restored()
    progress.advance('restored')
