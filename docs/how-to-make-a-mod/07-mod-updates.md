# 7. Offer mod updates

[Start here](00-start-here.md)

Use **Mods → Check mod updates** to check for newer versions. Select an offer to review its notes. A listed update can still have unconfirmed EveJS support. Cancel to leave the package untouched.

![Demo screenshot — open to enlarge](images/update-available.png)

[Open full-size image](images/update-available.png)

![Demo screenshot — open to enlarge](images/update-review.png)

[Open full-size image](images/update-review.png)

Add `updates` to your schema-3 manifest before distributing the first version. Use a public GitHub repository. The asset name needs exactly one `{version}`. With the example below, tag `v1.2.3` needs `YourMod-1.2.3.zip` and `YourMod-1.2.3.update.json` on the same release.

![Demo screenshot — open to enlarge](images/release-files.png)

[Open full-size image](images/release-files.png)

Keep the source and `preserveFiles` list stable. Existing `mod` settings files are included automatically. List additional relative configuration paths only. Test a non-default value and the enabled state before and after the update with clients and test services stopped.

Test a disabled loader too. Turn it off, update while a restart is pending, then restart Game and confirm it stays off. Enable it and restart again. Repeat after rolling back. Keep the mod ID and activation strategy unchanged.

[14. Publish a mod update](14-publish-update.md) · [18. Keep mods working through EveJS updates](18-evejs-upgrades.md)

## Managed Docker updates with a host helper

From Launcher 1.0.107, a player can update a loader in a stopped, locally managed Compose project on Windows or Linux. An author-owned Node helper that runs on the host needs an additional release file. Remote engines and connect-only projects cannot perform this operation.

From 2.1.8 you can change the version and compatibility fields. Keep other declarations identical. Declare Docker support, loader_rename, game_server restart and API v1 with install, verify, prepare_disable, prepare_remove and recover. Only prepare_profile may be added. Keep the helper and all its host inputs byte-identical. Use a single loader. Store mutable player data outside the reviewed package.

Publish the ZIP, ordinary .update.json and .managed-update.json together on the same GitHub release. The latter binds protocol, mod ID, installed and offered versions, original tree fingerprint, ZIP SHA-256, helper entry and every host input digest. Supply each dependency to the generator. Inspect the result. The player reviews the source, target and hashes and explicitly authorizes this transition.

[Save example files as ZIP…](15-example-files.md) · `examples/mods/orbit-counter/` · `examples/tools/build_managed_update.py`

For Docker server mods, a plain loader can update without this third file. A portable `docker` contract or an `enabledUpdate` provider follows a different path. Check the backend before promising an in-launcher update. Test rollback by forcing verification to fail in a disposable copy.

[19. Portable Docker mods and safe ordering](19-portable-docker.md)

---

## Code examples

```json
"updates": {
  "provider": "github",
  "repository": "your-name/your-mod",
  "asset": "YourMod-{version}.zip",
  "channel": "stable",
  "tagPrefix": "v",
  "preserveFiles": []
}
```

```text
python build_mod_update_metadata.py Orbit-1.0.1.zip
python build_managed_update.py Orbit-1.0.0.zip Orbit-1.0.1.zip --input counter-format.json
```

```json
{
  "protocol": "evejs-managed-host-update-v1",
  "id": "example.orbit-counter",
  "fromVersion": "1.0.0",
  "version": "1.0.1",
  "fromPackageFingerprint": "<64 hex>",
  "zipSHA256": "<64 hex>",
  "helperEntry": "orbit-helper.cjs",
  "helperFiles": {
    "orbit-helper.cjs": "<64 hex>",
    "counter-format.json": "<64 hex>"
  }
}
```
