"""Reviewed same-source Market upgrades. Never run a host helper for this contract."""
from dataclasses import dataclass
import hashlib
import json
from .managed_mod_update import approved_tree_fingerprint, package_fingerprint, sha256_hex
from .mod_api_manifest import _object, ENABLED_UPDATE_ACTIONS, ENABLED_UPDATE_PROTOCOL

PROTOCOL = 'evejs-managed-market-update-v1'
SCHEMA = 6


@dataclass(frozen=True)
class MarketUpdate:
    mod_id: str
    from_version: str
    version: str
    original: str
    archive: str
    source: str
    entry: str
    helper: str


def read_contract(raw, offer, installed):
    obj = json.loads(raw, object_pairs_hook=_object)
    hashes = ('fromPackageFingerprint', 'zipSHA256', 'imageSourceSHA256', 'serverHelperSHA256')
    if (not isinstance(obj, dict) or set(obj) != {'protocol', 'id', 'fromVersion', 'version', 'serverHelper', *hashes}
            or obj['protocol'] != PROTOCOL or obj['id'] != offer.mod_id or obj['fromVersion'] != installed
            or obj['version'] != offer.version or not all(sha256_hex(obj[key]) for key in hashes)
            or offer.digest != 'sha256:' + obj['zipSHA256'] or not isinstance(obj['serverHelper'], str)):
        raise ValueError('Invalid same-source Market update evidence.')
    return MarketUpdate(offer.mod_id, installed, offer.version, obj['fromPackageFingerprint'], obj['zipSHA256'],
                        obj['imageSourceSHA256'], obj['serverHelper'], obj['serverHelperSHA256'])


def eligible(d):
    docker = getattr(d, 'docker', None)
    if not docker or not docker.image or not d.launcher_api or not d.launcher_api.enabled_update:
        return False
    spec = docker.image
    return (d.kind == 'loader' and d.activation_strategy == 'loader_rename' and d.restart_scope == 'game_server'
            and 'docker' in d.supported_backends and d.updates is not None and not d.updates.preserve_files
            and d.settings is None and not docker.host_actions and spec.service == 'market'
            and spec.recipe == 'cargo-release-v1' and spec.binary == 'market-server'
            and spec.destination == '/usr/local/bin/market-server' and not spec.overlays
            and ENABLED_UPDATE_ACTIONS.issubset(docker.server_actions)
            and d.launcher_api.enabled_update.protocol == ENABLED_UPDATE_PROTOCOL)


def supports(d, offer):
    c = getattr(offer, 'managed_market', None)
    return bool(isinstance(c, MarketUpdate) and eligible(d) and offer.metadata_verified
                and offer.managed_host is None and d.updates == offer.source and d.id == c.mod_id == offer.mod_id
                and c.from_version == d.version and c.version == offer.version
                and c.entry == d.docker.helper_path.relative_to(d.folder).as_posix()
                and offer.digest == 'sha256:' + c.archive)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_candidate(current, candidate, release, packages, archive, preview):
    from .runtime.docker_mod_images import _source_digest
    old, c = current.api_descriptor, release.managed_market
    if not supports(old, release) or not eligible(candidate):
        raise ValueError('The Docker Market update declarations changed.')
    expected = approved_tree_fingerprint(archive, preview, packages.limits, c.archive)
    if package_fingerprint(current.path, packages) != c.original or package_fingerprint(candidate.folder, packages) != expected:
        raise ValueError('The installed or staged Docker Market package changed.')
    def declaration(d):
        doc = json.loads(d.manifest_path.read_bytes(), object_pairs_hook=_object)
        doc.pop('version')
        doc['launcherApi']['enabledUpdate'].pop('fromVersions')
        return doc
    if (declaration(old) != declaration(candidate) or old.version not in candidate.launcher_api.enabled_update.from_versions
            or any(_source_digest(d.docker.image) != c.source for d in (old, candidate))
            or sha(candidate.docker.helper_path) != c.helper):
        raise ValueError('Review the changed Market source, image recipe or lifecycle before updating.')
    return expected


def capture(current, operation, offer):
    """Pin installed image and verify immutable base, author inputs and binary without mounting user data."""
    from .runtime.docker_mod_images import _registry, _source_digest, base_inputs_digest
    from .runtime.docker_cli import DockerCommandRunner, local_docker_endpoint, pin_docker_runner
    from .runtime.docker_compose import ComposeInspector
    d = current.api_descriptor
    c = offer.managed_market
    before = _registry(operation.evejs_root).get(d.id)
    if _source_digest(d.docker.image) != c.source:
        raise ValueError('The installed Market source is outside the approved transition.')
    if not current.active:
        return before
    target = operation.docker_base_target_factory()
    root = operation.evejs_root
    if (not before or before['version'] != current.version or before['service'] != 'market'
            or before['manifestSha256'] != sha(d.manifest_path) or before['sourceSha256'] != c.source
            or before['baseInputsSha256'] != base_inputs_digest(target)):
        raise ValueError('Recover the installed Market image before attempting an update.')
    cli = DockerCommandRunner()
    endpoint = local_docker_endpoint(cli,root)
    if not endpoint:
        raise ValueError('A local Docker engine is required.')
    cli = pin_docker_runner(cli, endpoint)
    report = ComposeInspector(cli).preflight(target)
    if (not report.ok or not report.records or not report.config or
            any(r.exists and r.raw_state not in {'created','exited','dead'} for r in report.records.values())):
        raise ValueError('Stop all project services before reviewing the Market image.')
    base = report.config.services['market'].image
    def read(*args):
        return cli.run(args,cwd=root,timeout=30).stdout.strip()
    spec = d.docker.image
    key = hashlib.sha256(json.dumps((before['baseImage'], c.source, before['manifestSha256'],
        spec.recipe,spec.toolchain,spec.binary,spec.destination,spec.overlays)).encode()).hexdigest()
    if (not base or read('image','inspect','--format','{{.Id}}',base) != before['baseImage']
            or read('image','inspect','--format','{{.Id}}',before['image']) != before['image']):
        raise ValueError('The base or installed Market image changed.')
    labels = json.loads(read('image','inspect','--format','{{json .Config.Labels}}',before['image']))
    if (not isinstance(labels,dict) or labels.get('org.evejs-launcher.owner') != 'mod-image-v1'
            or labels.get('org.evejs-launcher.input') != key):
        raise ValueError('The installed image does not belong to the approved Market build.')
    actual = read('run','--rm','--pull','never','--network','none','--read-only','--cap-drop=ALL',
                  '--label','org.evejs-launcher.action=verify-market-image','--cpus','1','--memory','128m',
                  '--security-opt=no-new-privileges','--entrypoint','/usr/bin/sha256sum',
                  before['image'],spec.destination).split()
    if actual != [before['artifactSha256'], spec.destination]:
        raise ValueError('Installed Market executable verification failed.')
    return before


def bind(packages, data, review, expected, provider, stage, current):
    c = review.offer.managed_market
    for folder, digest in [(provider, expected), (stage, expected), (current.path, c.original)]:
        if package_fingerprint(folder, packages) != digest:
            raise ValueError('A reviewed Market package changed before handoff.')
    if current.active != review.enabled or data['dockerImageBefore'] != review.before:
        raise ValueError('The Market image or activation changed before handoff.')
    data.update(schemaVersion=SCHEMA, enabled=review.enabled, marketApproval=dict(
        protocol=PROTOCOL, root=review.installation, client=review.client, docker=review.docker,
        archive=c.archive, oldTree=c.original, newTree=expected, manifest=sha(stage/'evejs-launcher.mod.json')))


def approval(journal, data):
    return dict(journal=str(journal.resolve()), **{k:v for k,v in data.items() if k not in ('rollbackFrom','phase')})


def guard_for(operation, guard, binding):
    from .mod_updates import _directory_identity, _require_docker_update_identity
    def check():
        guard()
        if (operation.backend != 'docker' or operation.docker_control_policy != 'managed'
                or _directory_identity(operation.evejs_root) != binding['root']
                or _directory_identity(operation.client_root) != binding['client']):
            raise ValueError('Return to the reviewed Docker installation and client.')
        _require_docker_update_identity(operation,binding['docker'],host_update=True)
    return check


def publish(descriptor, data, guard):
    """Same executable, new manifest ownership. Use the existing write-ahead image transaction."""
    from .runtime.docker_mod_images import _registry, _image_transaction, _source_digest, _atomic
    root = descriptor.root
    before = data['dockerImageBefore']
    manifest = sha(descriptor.manifest_path)
    path, tx = _image_transaction(root, data['dockerImageTransaction'],descriptor.id)
    if (not before or before != tx['before'] or tx['phase'] != 'prepared' or tx['after'] is not None
            or _source_digest(descriptor.docker.image) != before['sourceSha256']
            or manifest != data['marketApproval']['manifest']):
        raise ValueError('Market image ownership changed during update.')
    registry = _registry(root)
    if registry.get(descriptor.id) != before:
        raise ValueError('The previous Market binding changed.')
    after = dict(before,version=descriptor.version,manifestSha256=manifest)
    def write(file,value):
        _atomic(file,json.dumps(value,sort_keys=True,indent=2).encode())
    tx.update(after=after,phase='publishing')
    write(path,tx)
    guard()
    if _registry(root) != registry:
        raise ValueError('The image registry changed during update.')
    registry[descriptor.id] = after
    write(root/'.evejs-launcher/docker-images.json',dict(schemaVersion=1,mods=registry))
    tx['phase']='applied'
    write(path,tx)


def check_binding(root, data):
    from .runtime.docker_mod_images import _registry, _image_transaction
    expected = data['dockerImageBefore']
    if data['enabled']:
        _, tx = _image_transaction(root, data['dockerImageTransaction'],data['modId'])
        expected = dict(expected,version=data['newVersion'],manifestSha256=data['marketApproval']['manifest'])
        if (tx['before'] != data['dockerImageBefore'] or tx['after'] != expected
                or tx['phase'] not in {'applied','committed'}):
            raise ValueError('The selected Market image transaction changed.')
    if _registry(root).get(data['modId']) != expected:
        raise ValueError('The Market image binding changed before commit.')
