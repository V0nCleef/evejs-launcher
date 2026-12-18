# 19. Portable Docker mods and safe ordering

[Start here](00-start-here.md)

For Managed Docker, put container actions in `docker.serverHelper.actions` and host actions in `docker.hostActions`. Declare both sets in `launcherApi.capabilities` without assigning any action twice. Use `prepare_host` for host checks. Store persistent data in `runtime.modDataRoot`. The Node example below uses Docker schema 1 (Launcher 1.0.80+). Connect-only mode cannot run maintenance.

**Sort by dependencies** previews saved and proposed order from declared requirements and load rules. Review the preview, then choose **Save order**. Mods without rules keep their relative order. Disabled mods stay disabled; saving does not restart Game. Missing requirements, conflicts, cycles or a changed installation prevent saving. Sorting cannot repair incompatible mods or shared login code. The image uses fictional mods in the actual preview dialog.

Shared login delivery composes compatible client initializers without replacing native authentication. An OK receipt only proves the initializer returned; UI, RPC and HUD readiness need a separate acknowledgement. Reconnect, rollback and both runtimes require their own tests.

![Demo screenshot — open to enlarge](images/dependency-sort-preview.png)

[Open full-size image](images/dependency-sort-preview.png)

Stop the whole project for a plain loader update. A reviewed Node host helper requires a third release file, `.managed-update.json`, for one exact upgrade. Build it with `examples/tools/build_managed_update.py` from both ZIPs and every unchanged host input. For packages with a `docker` object, document manual upgrade and recovery. [Review the release steps](14-publish-update.md).

---

## Code examples

[Docker contract](reference/portable-docker.md) · [Helper example](../../examples/mods/portable-helper-demo/README.md) · [Manifest](../../examples/mods/portable-helper-demo/evejs-launcher.mod.json) · [Helper](../../examples/mods/portable-helper-demo/helper.cjs)

```json
{
  "schemaVersion": 3,
  "id": "portable-helper-demo",
  "displayName": "Portable Helper Example",
  "version": "1.0.0",
  "description": "A Docker Node helper with one owned persistent receipt; no gameplay changes.",
  "kind": "loader",
  "supportedBackends": ["docker"],
  "activation": {"strategy": "loader_rename"},
  "restart": "game_server",
  "launcherApi": {
    "version": 1,
    "minLauncherVersion": "1.0.80",
    "helper": {"runtime": "node", "path": "helper.cjs"},
    "capabilities": ["install", "verify", "prepare_server_start", "prepare_disable", "prepare_remove", "recover"]
  },
  "docker": {
    "schemaVersion": 1,
    "dataDirectory": "portable-helper-demo",
    "serverHelper": {
      "runtime": "node", "path": "helper.cjs",
      "actions": ["install", "verify", "prepare_server_start", "prepare_disable", "prepare_remove", "recover"]
    },
    "hostActions": []
  }
}
```
