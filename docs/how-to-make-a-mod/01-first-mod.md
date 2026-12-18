# 1. Make your first package

[Start here](00-start-here.md)

From [Example files](15-example-files.md), extract `examples/mods/hello-loader` outside the server’s mods folder. Or create the two files below in a new `hello-loader` folder. Check the real extensions, especially `loader.js.disabled`.

![Demo screenshot — open to enlarge](images/package-files.png)

[Open full-size image](images/package-files.png)

## Try it in the launcher

Open **Mods → Add Folder** and select `hello-loader`. You can also ZIP the folder and use **Add ZIP**.

![Demo screenshot — open to enlarge](images/import-folder.png)

[Open full-size image](images/import-folder.png)

Find **Hello Loader Example** in the list. It starts disabled. A copied installation may ask you to register its recorded mods before importing. Confirm the destination first. [Enable and test it](02-activation.md).

![Demo screenshot — open to enlarge](images/loader-imported.png)

[Open full-size image](images/loader-imported.png)

For your own mod, choose a unique `id` and keep it across releases. `displayName` appears in the list. `supportedBackends` should name only the runtimes you have tested.

![Demo screenshot — open to enlarge](images/package-manifest.png)

[Open full-size image](images/package-manifest.png)

![Demo screenshot — open to enlarge](images/package-loader.png)

[Open full-size image](images/package-loader.png)

---

## Code examples

```text
hello-loader/
  evejs-launcher.mod.json
  loader.js.disabled
```

```json
{
  "schemaVersion": 3,
  "id": "hello-loader",
  "displayName": "Hello Loader Example",
  "version": "1.0.0",
  "description": "Logs one line when this example preload is selected.",
  "kind": "loader",
  "supportedBackends": [
    "native",
    "docker"
  ],
  "activation": {
    "strategy": "loader_rename"
  },
  "restart": "game_server"
}
```

```javascript
"use strict";

// This example has no gameplay hooks, timers, filesystem writes or DB access.
// Node does not load this file while it remains a disabled loader.
process.stdout.write("[hello-loader] Selected launcher preload is running.\n");
```
