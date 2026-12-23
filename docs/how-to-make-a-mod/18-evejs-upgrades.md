# 18. Keep mods working through EveJS updates

[Start here](00-start-here.md)

This chapter describes the Native 1.0.74 contract. For the separate Docker 1.0.80 contract, see [portable Docker mods](19-portable-docker.md).

With a supported Native updater, refresh Mods and check for warnings before updating in place. The launcher prepares protections for installed mods, including disabled packages, and declared server settings. Keep persistent data under the resolved data root, usually `_local/<your-mod-id>/`. Back up databases separately.

Use `prepare_server_start` for an enabled Native loader or JSON-activated source integration (Launcher 1.0.74+). Verify before Game or Market starts. Leave healthy files untouched and reject unknown changes. [Managed Docker](19-portable-docker.md) requires a separate server action with Market already running.

Version declarations are advisory: users can try an unlisted EveJS release with Run anyway. Actual helper failures and source guards still apply. No launcher code change or author registration is needed.

If your mod changes Market source files, provide a disable step that restores the exact original files. Test disabling it before a Classic upgrade and enabling it again afterwards. Verify that settings, orders and balances survive. A supported version in the manifest cannot override a failed file check.

![Mods — example installation](images/mods-overview.png)

[Open full-size image](images/mods-overview.png)

---

## Code examples

[Upgrade contract](reference/evejs-upgrades.md) · [Runnable example](../../examples/mods/native-startup-demo/README.md) · [Helper source](../../examples/mods/native-startup-demo/helper.js)
