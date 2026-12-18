# 8. Add a helper when needed

[Start here](00-start-here.md)

## When you need this

A Configure form can save values without a helper. Add a helper only when your mod needs executable preparation: for example, converting a saved preference into profile settings before EVE starts.

![Demo screenshot — open to enlarge](images/configure-default.png)

[Open full-size image](images/configure-default.png)

## What the player sees

The player uses the normal mod or launch action. The launcher runs the declared helper, checks its reply and shows any failure. There is no arbitrary script button to add to the form.

![Demo screenshot — open to enlarge](images/helper-launch.png)

[Open full-size image](images/helper-launch.png)

## Use a complete working example

Get `profile-options` from [15. Example files](15-example-files.md). This example turns a saved preference into a setting used when a profile starts. The helper receives the chosen values and sends back its proposed changes. The launcher checks those changes before saving them.

In the schema-3 manifest, declare the API v1 helper and only the actions it implements. For `prepare_profile`, read the JSON at `--request`. Check the action and protocol, then read the typed values in `settings.profile`.

![Demo screenshot — open to enlarge](images/helper-request.png)

[Open full-size image](images/helper-request.png)

Write the complete JSON reply to `--result`. Echo `evejs_launcher_mod_v1` and the original `requestId`. See `examples/mods/profile-options/helper.js` for success and failure replies. Standard output alone cannot complete the request.

![Demo screenshot — open to enlarge](images/helper-reply.png)

[Open full-size image](images/helper-reply.png)

Use the paths supplied by the launcher. Request shared setting changes through contributions so the launcher can track ownership and restore them later. Do not replace whole shared files to change one key.

![Demo screenshot — open to enlarge](images/helper-result.png)

[Open full-size image](images/helper-result.png)

Test success, failure and cancellation in a disposable setup.

![Demo screenshot — open to enlarge](images/helper-failure.png)

[Open full-size image](images/helper-failure.png)

[5. Separate settings by profile](05-profiles.md) · [13. React to client start and exit](13-client-events.md) · [18. Keep mods working through EveJS updates](18-evejs-upgrades.md) · [19. Portable Docker mods and safe ordering](19-portable-docker.md)

---

## Code examples

```json
"launcherApi": {
  "version": 1,
  "minLauncherVersion": "1.0.53",
  "helper": {"runtime": "node", "path": "helper.js"},
  "capabilities": ["prepare_profile"]
}
```
