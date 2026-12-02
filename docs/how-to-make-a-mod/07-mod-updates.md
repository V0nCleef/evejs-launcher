# 7. Offer mod updates

[Start here](00-start-here.md)

## What the player sees

When a compatible newer release exists, Mods shows an update button and a gold count badge. The player can read the release notes and choose whether to install it. Checking for updates does not install anything.

## What you add

Add `updates` to the existing schema-3 manifest. Replace this example repository and filename with your own:

![A demo mod with a gold Update v1.2.3 button](images/update-available.png)

[Open full-size image](images/update-available.png)

*Actual launcher widgets, fictional update. The gold **Update v1.2.3** button belongs to this mod. Clicking it opens the review before installation. The Configure button beside it changes settings; the switch controls activation.*

## Publish the new version

The update button needs two downloadable files on your GitHub release: your mod ZIP and a small information file ending in `.update.json`. That second file tells the launcher which mod and version it is downloading and lets it check the ZIP. The included packaging program creates it from the ZIP; the next chapter explains how.

![Demo screenshot — open to enlarge](images/release-files.png)

[Open full-size image](images/release-files.png)

Follow [14. Publish a mod update](14-publish-update.md). It explains both files and the check before you publish.

## Try it

![Demo screenshot — open to enlarge](images/update-review.png)

[Open full-size image](images/update-review.png)

Open the offered update, read the version and release notes, then choose Cancel. Nothing should be installed. After installing a real update in a test copy, check that your saved preferences remain.

## Managed Docker updates with a host helper

From Launcher 1.0.107, a player can update a loader in a stopped, locally managed Compose project on Windows or Linux. An author-owned Node helper that runs on the host needs an additional release file. Remote engines and connect-only projects cannot perform this operation.

Keep the schema-3 declarations identical across versions except for version. Declare Docker support, loader_rename, game_server restart and API v1 with install, verify, prepare_disable, prepare_remove and recover. Only prepare_profile may be added. Keep the helper and all its host inputs byte-identical. Use a single loader. Store mutable player data outside the reviewed package.

Publish the ZIP, ordinary .update.json and .managed-update.json together on the same GitHub release. The latter binds protocol, mod ID, installed and offered versions, original tree fingerprint, ZIP SHA-256, helper entry and every host input digest. Supply each dependency to the generator. Inspect the result. The player reviews the source, target and hashes and explicitly authorizes this transition.

On each host OS, enable the old ZIP in a disposable local project, stop services and close clients. Use Mods → Check for updates → Update. Verify the reloaded version, data and settings. Repeat with a controlled verification failure and confirm the original is enabled after restart. Cleanup must touch only owned effects. Recovery must tolerate repeated calls. A changed helper, changed installation or missing approval stops the operation.

[Orbit Counter](../../examples/mods/orbit-counter/evejs-launcher.mod.json) · [orbit-helper.cjs](../../examples/mods/orbit-counter/orbit-helper.cjs) · [counter-format.json](../../examples/mods/orbit-counter/counter-format.json) · [build_managed_update.py](../../examples/tools/build_managed_update.py)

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
