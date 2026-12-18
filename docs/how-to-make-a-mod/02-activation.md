# 2. Enable and restart

[Start here](00-start-here.md)

Switch on **Hello Loader Example**. The switch records your choice. **RESTART REQUIRED** means the change still needs verification. **RUNTIME UNVERIFIED** means the launcher cannot confirm what is running.

![Demo screenshot — open to enlarge](images/loader-enabled.png)

[Open full-size image](images/loader-enabled.png)

Close test clients first. Start Game if stopped. Otherwise use **Apply & Restart Server** on Native or **Apply & Recreate Server** on managed Docker. Recreating the server disconnects players. Connect-only Docker is read-only.

![Demo screenshot — open to enlarge](images/apply-restart.png)

[Open full-size image](images/apply-restart.png)

In the new Game log, look for this exact line.

`[hello-loader] Selected launcher preload is running.`

![Demo screenshot — open to enlarge](images/console-loaded.png)

[Open full-size image](images/console-loaded.png)

Turn it off and apply again. Check the latest run only. The line should be absent. A Vanilla start also omits loaders, so use normal startup for the positive test.

![Demo screenshot — open to enlarge](images/loader-disabled.png)

[Open full-size image](images/loader-disabled.png)

![Demo screenshot — open to enlarge](images/console-disabled.png)

[Open full-size image](images/console-disabled.png)

[10. Dependencies and load order](10-dependencies.md) · [18. Keep mods working through EveJS updates](18-evejs-upgrades.md) · [19. Portable Docker mods and safe ordering](19-portable-docker.md)

---

## Code examples

```json
{
  "activation": {
    "strategy": "loader_rename"
  },
  "restart": "game_server"
}
```
