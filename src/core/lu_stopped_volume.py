"""Observe a selected, launcher-generated local LU project before a Docker boot."""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from time import monotonic
from uuid import uuid4

from . import lu_docker_sandbox as sandbox
from .lu_archive_review import _identity, _object, _read
from .lu_docker import COMPOSE_NAME, DATA_ROOT
from .lu_docker_records import CONTAINER_RECORDS, ENV_KEY, RECORDS
from .runtime.docker_cli import DockerCommandError, local_docker_endpoint, pin_docker_runner

from .lu_volume_reader import SOURCE
import base64
import zlib

# Docker CLI input has a hard byte limit. Keep the actual reader reviewable.
_PROGRAM = (b"import base64,zlib\nexec(zlib.decompress(base64.b85decode(" +
            repr(base64.b85encode(zlib.compress(SOURCE.encode("utf-8"), 9))).encode("ascii") + b")))\n")
_LABEL = "com.docker.compose."
_UNVERIFIED = ("Cannot verify the selected LU project, image and world volume. "
               "Keep Game and Market together. Stop the stack and check its saved configuration.")
_BUSY = ("The LU world is in use. Stop Game and Market and close any other volume users before starting again.")
_RUNNING = ("Restart or recreation cannot inspect a running LU Game safely. "
            "Choose Stop All, wait for both services to stop, then Start.")
_HOLD = ("This LU world may run first-start cleanup and lose V3 stock, or its stores could not be verified. "
         "Stop both services and check this world and its backup before trying again.")


class Refused(ValueError):
    pass


def _need(condition, reason=_UNVERIFIED):
    if not condition:
        raise Refused(reason)


def _public(call):
    try:
        return call()
    except Refused:
        raise
    except Exception:
        # Never pass CLI output, local paths, stderr or private metadata to Qt.
        raise Refused(_UNVERIFIED) from None


def selected(target, explicit=False):
    if explicit or target.compose_file.name.casefold()==COMPOSE_NAME.casefold() or (target.project_name or "").startswith("lu-public-"):
        return True
    from .lu_authors import lu_source_registration
    return lu_source_registration(str(target.project_directory)) is not None


def pinned(runner,target):
    def bind():
        endpoint=local_docker_endpoint(runner,target.project_directory)
        _need(endpoint and endpoint.startswith(("unix:///","npipe://")))
        return pin_docker_runner(runner,endpoint)
    return _public(bind)


def _host_path(value, expected):
    if not isinstance(value,str):
        return False
    if os.name=="nt":
        for prefix in ("/run/desktop/mnt/host/", "/host_mnt/","/mnt/"):
            if value.startswith(prefix) and value[len(prefix)+1:len(prefix)+2]=="/":
                value=value[len(prefix)]+":"+value[len(prefix)+1:]
                break
    return Path(value)==expected and ".." not in Path(value).parts


def _ids(raw):
    lines=raw.splitlines()
    _need(len(lines)<=3 and len(set(lines))==len(lines)
          and all(re.fullmatch("[0-9a-f]{64}",cid) for cid in lines), _BUSY)
    return tuple(sorted(lines))


@dataclass(frozen=True)
class Inventory:
    binding: tuple
    members: tuple
    holder: str

    def service(self, role):
        return next((row for row in self.members if row[0]==role),None)

    @property
    def active_market(self):
        row=self.service("market")
        return row is not None and row[2]=="running"


def _instant(t):
    from datetime import datetime
    _need(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}(?:\.[0-9]{1,9})?Z",t))
    parsed=datetime.fromisoformat(t[:19])
    _need(parsed.year>=1970)
    return parsed,int(t[20:-1].ljust(9,"0"))


def _init_image_matches(image, container):
    """Only trust the exact image or its engine-selected platform manifest."""
    iid = image["Id"]
    label = container["Config"]["Labels"].get(_LABEL + "image")
    if container["Image"] != iid:
        return False
    if label == iid:
        return True

    # With the containerd store, Compose can record a platform manifest
    # while image inspect and container.Image both identify the parent index.
    # The daemon records the actual child on the container independently of
    # Compose's labels. Never accept arbitrary siblings, tags or prefixes.
    index = image.get("Descriptor")
    manifest = container.get("ImageManifestDescriptor")
    if not isinstance(index, dict) or not isinstance(manifest, dict):
        return False
    platform = manifest.get("platform")
    return (
        index.get("digest") == iid
        and index.get("mediaType") in (
            "application/vnd.oci.image.index.v1+json",
            "application/vnd.docker.distribution.manifest.list.v2+json",
        )
        and isinstance(label, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", label) is not None
        and manifest.get("digest") == label
        and manifest.get("mediaType") in (
            "application/vnd.oci.image.manifest.v1+json",
            "application/vnd.docker.distribution.manifest.v2+json",
        )
        and isinstance(platform, dict) and platform.get("os") == image["Os"] == "linux"
        and isinstance(image.get("Architecture"), str) and image["Architecture"] != ""
        and platform.get("architecture") == image["Architecture"]
        and (platform.get("variant") or "") == (image.get("Variant") or "")
    )


class Gate:
    """One bounded operation. Never retain a prior approval across clicks."""
    def __init__(self,runner,target,*,image=None):
        self.runner=runner
        self.target=target
        self.root=target.project_directory
        self.expected_image=image
        self._binding=None
        self._previous=None
        self._last=None
        self._until=0
        self._retained_init=None
        self.started_market=None

    def _time(self):
        # Per-operation watchdog covers both inventory reads, a bounded
        # helper (156 s watchdog) and Docker process startup and retirement.
        self._until=monotonic()+190

    def _timeout(self,limit=7):
        left=self._until-monotonic()
        _need(left>=1)
        return min(limit,left)

    def _parse(self,args,parser):
        return self.runner.run_parsed(args,cwd=self.root,parser=parser,timeout=self._timeout())

    def _engine_identity(self):
        # A busy engine can briefly stall just after the world flush. Only
        # repeat this read. Never retry a mutation or reuse an earlier ID.
        args = ("info", "--format", "{{.OSType}}|{{.ID}}")
        for limit in (7, 18):
            try:
                return self.runner.run_parsed(args, cwd=self.root, parser=str.strip,
                                              timeout=self._timeout(limit))
            except DockerCommandError as error:
                if not error.result.timed_out:
                    raise
        raise Refused("Docker did not respond while checking the LU world. "
                      "Wait for Docker to finish starting or stopping, then try again.")

    def _inventory(self):
        from .lu_docker_update import _existing_world
        world=_existing_world(self.root)
        _need(world.target==self.target)
        project=world.project
        file=world.target.compose_file
        doc, fid=_read(file,65536)
        services=_object(doc)["services"]
        expected_entry=services["server"].get("entrypoint")
        with_records=services["init"].get("environment",{}).get(ENV_KEY)==CONTAINER_RECORDS
        engine=self._engine_identity()
        _need(re.fullmatch(r"linux\|[A-Za-z0-9:-]{12,128}",engine))

        def volume(raw):
            obj=_object(raw)
            labels=obj["Labels"]
            _need(obj["Name"]==world.volume and obj["Driver"]==obj["Scope"]=="local"
                  and obj.get("Options") in ({},None) and labels[_LABEL+"project"]==project
                  and labels[_LABEL+"volume"]=="world" and obj["CreatedAt"] and obj["Mountpoint"])
            return obj["CreatedAt"],obj["Mountpoint"]
        vol=self._parse(("volume","inspect","--format","{{json .}}",world.volume),volume)
        image_config={}
        def image(raw):
            obj=_object(raw)
            frozen=obj["Config"]
            init_env=list(frozen.get("Env") or [])
            if with_records:
                _need(not any(s.startswith(ENV_KEY+"=") for s in init_env))
                init_env.append(ENV_KEY+"="+CONTAINER_RECORDS)
            image_config.update({k:obj.get(k) for k in ("Id", "Descriptor", "Os", "Architecture", "Variant")})
            image_config.update(Entrypoint=frozen["Entrypoint"],User=frozen.get("User"),
                                WorkingDir=frozen.get("WorkingDir"),
                                env_digest=sha256(json.dumps(sorted(init_env)).encode()).digest())
            _need(re.fullmatch("sha256:[0-9a-f]{64}",obj["Id"]) and obj["Os"]=="linux"
                  and set(frozen.get("Volumes") or {})=={DATA_ROOT}
                  and frozen["Entrypoint"]==["/usr/bin/tini","-g","--","/app/docker/entrypoint.sh"]
                  and not any(item.startswith(("LD_PRELOAD=","LD_LIBRARY_PATH=","LD_AUDIT=")) for item in frozen.get("Env") or ()))
            return obj["Id"]
        iid=self._parse(("image","inspect","--format","{{json .}}",project+":local"),image)
        _need(self.expected_image is None or self.expected_image==iid)
        binding=(_identity(self.root),fid,sha256(doc).digest(),engine,vol,iid)
        _need(self._binding is None or binding==self._binding)
        self._binding=binding
        def members(filter_value):
            return self._parse(("ps","-aq","--no-trunc","--filter",filter_value),_ids)
        ids=members("label="+_LABEL+"project="+project)
        _need(ids and ids==members("volume="+world.volume),_BUSY)
        def inspect(raw):
            obj=_object(raw)
            cfg=obj["Config"]
            labels=cfg["Labels"]
            role=labels[_LABEL+"service"]
            state=obj["State"]
            _need(obj["Id"]==cid and obj["Image"]==iid and labels[_LABEL+"project"]==project
                  and _host_path(labels[_LABEL+"project.working_dir"],self.root)
                  and any(_host_path(labels[_LABEL+"project.config_files"].removesuffix(extension),file)
                          for extension in ("",",-"))
                  and labels[_LABEL+"oneoff"].lower()=="false"
                  and role in ("server","market","init") and cfg["Cmd"]==[role])
            if role=="server" and expected_entry is not None:
                _need(cfg.get("Entrypoint")==expected_entry and cfg.get("WorkingDir")=="/app"
                      and cfg.get("User")==image_config.get("User")=="node"
                      and not any(item.startswith(("NODE_OPTIONS=","EVEJS_LIVING_UNIVERSE_POPULATION_SIZE="))
                                  and item.split("=",1)[1] for item in cfg.get("Env") or ()))
            status=state["Status"]
            _need(status in ("created","exited","running") and state["Running"] is (status=="running")
                  and all(state[k] is False for k in ("Paused","Restarting","Dead")),_BUSY)
            _need(role!="init" or status!="running",_BUSY)
            host=obj["HostConfig"]
            _need(not host.get("VolumesFrom") and not host.get("Privileged")
                  and not any((row.get("VolumeOptions") or {}).get("Subpath") for row in host.get("Mounts") or ()))
            want={DATA_ROOT:world.volume}
            if role=="init" and with_records:
                want[CONTAINER_RECORDS]=self.root/RECORDS
                _need([v for v in cfg.get("Env") or [] if v.startswith(ENV_KEY+"=")]==[ENV_KEY+"="+CONTAINER_RECORDS])
            if role=="server":
                want.update({DATA_ROOT+"/logs":project+"-logs","/app/config":self.root/"config",
                             DATA_ROOT+"/certs":self.root/"_local/certs"})
            for m in obj["Mounts"]:
                source=want.pop(m["Destination"])
                _need(m["RW"] is (m["Destination"]!=CONTAINER_RECORDS) and not m.get("Subpath"))
                if isinstance(source,Path):
                    _need(m["Type"]=="bind" and _host_path(m["Source"],source))
                else:
                    _need(m["Type"]=="volume" and m["Name"]==source and m["Driver"]=="local")
                    if source==world.volume:
                        _need(m["Source"]==vol[1])
            _need(not want)
            # Extra evidence only for reusing a successful init. Never expose
            # inspect data (in particular environment values) outside this parser.
            clean = (type(state.get("ExitCode")) is int and state["ExitCode"] == 0
                     and state.get("OOMKilled") is False and state.get("Error") == ""
                     and state.get("Pid") == 0 and status == "exited")
            init = None
            if role == "init":
                entry = image_config["Entrypoint"]
                signature = labels.get(_LABEL+"config-hash")
                if (cfg.get("Entrypoint")==entry and obj.get("Path")==entry[0]
                        and obj.get("Args")==entry[1:]+["init"]
                        and cfg.get("Image")==project+":local"
                        and _init_image_matches(image_config, obj)
                        and labels.get(_LABEL+"project.config_files") and _host_path(labels[_LABEL+"project.config_files"],file)
                        and cfg.get("User")==image_config.get("User")=="node"
                        and cfg.get("WorkingDir")==image_config.get("WorkingDir")=="/app"
                        and sha256(json.dumps(sorted(cfg.get("Env") or [])).encode()).digest()==image_config["env_digest"]
                        and isinstance(signature,str) and re.fullmatch("[0-9a-f]{64}",signature)):
                    # The engine returns resolved mounts in map iteration order.
                    # Each destination has already been checked exactly once.
                    mounts=sorted(obj["Mounts"],key=lambda mount:mount["Destination"])
                    init=(signature,sha256(json.dumps((cfg,host,mounts),sort_keys=True).encode()).digest())
            return role,cid,status,state["StartedAt"],state["FinishedAt"],clean,init
        records=[]
        for cid in ids:
            records.append(self._parse(("inspect","--type","container","--format","{{json .}}",cid),inspect))
        roles={r[0]:r for r in records}
        _need(len(roles)==len(ids))
        holder=next((roles[r][1] for r in ("init","market") if r in roles and roles[r][2]!="running"),None)
        _need(holder)
        return Inventory(binding,tuple(sorted(records)),holder)

    def has_running_market(self):
        return bool(self._last and self._last.active_market)

    def _checked_init(self, records):
        # A cold read-only approval in this action is required. An alternate
        # seed on its own does not establish that Game has ever been played.
        inv=self._last
        if (self._previous is None or self._previous[1] not in
                ("recorded-attempt","prior-economy","prior-policy","preserved")):
            return False
        roles=("init","server","market")
        if any(not inv.service(k) or inv.service(k)[2]!="exited" for k in roles):
            return False
        for role in roles:
            row=inv.service(role)
            seen=records.get(role)
            _need(seen and seen.exists and seen.raw_state=="exited" and seen.short_id==row[1][:12]
                  and not seen.one_off and seen.exit_code==0 and row[5] and _instant(row[3])<_instant(row[4]))
        init=inv.service("init")
        _need(init[6] and _instant(init[4])<=_instant(inv.service("server")[3]))
        # Recompute the Compose service hash on the already pinned endpoint.
        # Missing CLI support or an unrecognised format never grants reuse.
        args=self.target.compose_args(self.runner.executable,"config","--hash=init")
        _need(self._parse(args,lambda text:text.split()==["init",init[6][0]]))
        _need(self._inventory()==inv,_BUSY)
        self._retained_init=init
        return True

    def retain_init(self, records):
        return _public(lambda:self._checked_init(records))

    def _check_handoff(self, inv):
        if self._retained_init is None and self.started_market is None:
            return False
        from .runtime.docker_compose import docker_container_runtime_identity
        current=inv.service("market")
        _need(inv.active_market and self.started_market,_BUSY)
        identity=docker_container_runtime_identity(current[1],current[3],expected_short_id=current[1][:12])
        _need((current[1],identity)==self.started_market,_BUSY)
        new=inv.service("init")
        if self._retained_init is not None:
            _need(new==self._retained_init,_BUSY)
            return False
        # A normal Compose "up market" replays init on stopped stacks.
        # Permit a validated SQLite index refresh across this one handoff.
        old=self._last.service("init") if self._last else None
        return bool(old and new and not self._last.active_market and old[:3]==new[:3]
                    and old[2]=="exited" and old[5] and new[5]
                    and new[6] and old[6]==new[6]
                    and _instant(old[4]) <= _instant(new[3]) < _instant(new[4]) <= _instant(current[3]))

    def _check(self,*,stop_runtime=None,trial=False,retry=None):
        self._time()
        inv=self._inventory()
        init_replayed=self._check_handoff(inv)
        game=inv.service("server")
        if game and game[2]=="running":
            _need(stop_runtime is not None and not trial,_RUNNING)
            _need(stop_runtime==(game[1],game[3]) and inv==self._inventory(),_BUSY)
            self._last=inv
            return game[1]
        _need(stop_runtime is None,_BUSY)
        # When Game is running the marker is expected. On a stopped installation
        # it is recovery evidence. Keep it through every start/recreate route.
        try:
            sandbox.profile(self.root, required=_object(_read(self.target.compose_file,65536)[0])
                            ["services"]["server"].get("entrypoint") is not None)
        except (ValueError, OSError):
            raise Refused(sandbox.PROBLEM) from None
        if self._last and not retry:
            previous=self._last.service("server")
            if previous and previous[2]=="running":
                _need(game and game[1]==previous[1] and game[2]=="exited" and game[3]==previous[3],_BUSY)
            else:
                _need(previous==game,_BUSY)
        _need(not trial or not inv.active_market,_BUSY)
        if retry:
            _need(game and (game[1],game[3])==retry and game[2]=="exited" and inv.active_market)
        nonce=uuid4().hex
        prior=None if retry else self._previous
        active=inv.active_market
        if prior and not init_replayed:
            prior=prior[:3]
        code=("NONCE=%r\nACTIVE=%r\nPRIOR=%r\n"%(nonce,active,prior)).encode("ascii")+_PROGRAM
        def verdict(text, status):
            if status==2 and text.strip()=="LIMIT "+nonce:
                return "size"
            if status==2 and text.strip()=="TIMEOUT "+nonce:
                return "timeout"
            if status==2 and text.strip()=="MARKETBUSY "+nonce:
                return "market-busy"
            if status==2 and text.strip()=="BUSY "+nonce:
                return "busy"
            if status==2 and text.strip()=="HELD "+nonce:
                return None
            tag,job,key,kind,market_digest,handoff=text.strip().split()
            _need(status==0 and tag=="VERIFIED" and job==nonce and re.fullmatch("[a-f0-9]{64}",key)
                  and kind in ("other-seed","prior-economy","prior-policy","preserved","recorded-attempt"))
            _need(market_digest=="live" if active else re.fullmatch("[a-f0-9]{64}",market_digest))
            _need(re.fullmatch(r"[a-f0-9]{64}(?:\.[a-f0-9]{64})?",handoff))
            return key,kind,market_digest,handoff
        args=("run","--rm","-i","--pull","never","--network","none","--read-only","--cap-drop","ALL",
              "--security-opt","no-new-privileges","--pids-limit","32","--memory","256m","--cpus","1",
              "--user","1000:1000","--label","evejs.lu.volume.review="+nonce,
              "--volumes-from",inv.holder+":ro","--entrypoint","/usr/bin/python3",
              inv.binding[-1],"-I","-S","-B","-")
        result=self.runner.run_with_input_parsed(args,cwd=self.root,input_bytes=code,
                                                  timeout=self._timeout(166),parser=verdict)
        if result=="market-busy":
            from .lu_playthrough_gate import _MARKET_IN_USE
            raise Refused(_MARKET_IN_USE)
        if result=="busy":
            from .lu_playthrough_gate import _IN_USE
            raise Refused(_IN_USE)
        if result=="size":
            from ..i18n import translate_ui_phrase
            raise Refused(translate_ui_phrase('A Game or Market transaction log exceeds the 2 GiB check limit. Keep both stores and all log files together. Contact support before restarting.'))
        if result=="timeout":
            from ..i18n import translate_ui_phrase
            raise Refused(translate_ui_phrase('Checking the Game and Market databases took too long. Keep both services stopped and retry when the system is less busy.'))
        _need(result is not None,_HOLD)
        if prior:
            _need(prior[0]==result[0] or (init_replayed and active and prior[3]==result[3]),_BUSY)
            _need(active or prior[2]==result[2],_BUSY)
        _need(inv==self._inventory(),_BUSY)
        self._last=inv
        self._previous=result

    def verify(self,**flags):
        return _public(lambda:self._check(**flags))
