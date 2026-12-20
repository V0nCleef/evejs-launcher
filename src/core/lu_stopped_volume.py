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
from .runtime.docker_cli import local_docker_endpoint, pin_docker_runner

_PROGRAM = b"import base64,zlib\nexec(zlib.decompress(base64.b64decode(b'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')))\n"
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
        engine=self._parse(("info","--format","{{.OSType}}|{{.ID}}"),str.strip)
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
                        and labels.get(_LABEL+"image")==iid
                        and labels.get(_LABEL+"project.config_files") and _host_path(labels[_LABEL+"project.config_files"],file)
                        and cfg.get("User")==image_config.get("User")=="node"
                        and cfg.get("WorkingDir")==image_config.get("WorkingDir")=="/app"
                        and sha256(json.dumps(sorted(cfg.get("Env") or [])).encode()).digest()==image_config["env_digest"]
                        and isinstance(signature,str) and re.fullmatch("[0-9a-f]{64}",signature)):
                    init=(signature,sha256(json.dumps((cfg,host,obj["Mounts"]),sort_keys=True).encode()).digest())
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
        from datetime import datetime
        def instant(t):
            _need(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}(?:\.[0-9]{1,9})?Z",t))
            parsed=datetime.fromisoformat(t[:19])
            _need(parsed.year>=1970)
            return parsed,int(t[20:-1].ljust(9,"0"))
        for role in roles:
            row=inv.service(role)
            seen=records.get(role)
            _need(seen and seen.exists and seen.raw_state=="exited" and seen.short_id==row[1][:12]
                  and not seen.one_off and seen.exit_code==0 and row[5] and instant(row[3])<instant(row[4]))
        init=inv.service("init")
        _need(init[6] and instant(init[4])<=instant(inv.service("server")[3]))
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
        if self._retained_init is None:
            return
        from .runtime.docker_compose import docker_container_runtime_identity
        current=inv.service("market")
        _need(inv.service("init")==self._retained_init and inv.active_market and self.started_market,_BUSY)
        identity=docker_container_runtime_identity(current[1],current[3],expected_short_id=current[1][:12])
        _need((current[1],identity)==self.started_market,_BUSY)

    def _check(self,*,stop_runtime=None,trial=False,retry=None):
        self._time()
        inv=self._inventory()
        self._check_handoff(inv)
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
        code=("NONCE=%r\nACTIVE=%r\nPRIOR=%r\n"%(nonce,active,prior)).encode("ascii")+_PROGRAM
        def verdict(text, status):
            if status==2 and text.strip()=="LIMIT "+nonce:
                return "size"
            if status==2 and text.strip()=="TIMEOUT "+nonce:
                return "timeout"
            if status==2 and text.strip()=="HELD "+nonce:
                return None
            tag,job,key,kind=text.strip().split()
            _need(status==0 and tag=="VERIFIED" and job==nonce and re.fullmatch("[a-f0-9]{64}",key)
                  and kind in ("other-seed","prior-economy","prior-policy","preserved","recorded-attempt"))
            return key,kind
        args=("run","--rm","-i","--pull","never","--network","none","--read-only","--cap-drop","ALL",
              "--security-opt","no-new-privileges","--pids-limit","32","--memory","256m","--cpus","1",
              "--user","1000:1000","--label","evejs.lu.volume.review="+nonce,
              "--volumes-from",inv.holder+":ro","--entrypoint","/usr/bin/python3",
              inv.binding[-1],"-I","-S","-B","-")
        result=self.runner.run_with_input_parsed(args,cwd=self.root,input_bytes=code,
                                                  timeout=self._timeout(166),parser=verdict)
        if result=="size":
            from ..i18n import translate_ui_phrase
            raise Refused(translate_ui_phrase('The Game database log exceeds the 2 GiB check limit. Keep the database and its log together. Contact support before restarting.'))
        if result=="timeout":
            from ..i18n import translate_ui_phrase
            raise Refused(translate_ui_phrase('Checking the Game database took too long. Keep both services stopped and retry when the system is less busy.'))
        _need(result is not None,_HOLD)
        _need(prior is None or prior[0]==result[0],_BUSY)
        _need(inv==self._inventory(),_BUSY)
        self._last=inv
        self._previous=result

    def verify(self,**flags):
        return _public(lambda:self._check(**flags))
