# 14. Publish a mod update

[Start here](00-start-here.md)

Use one mod version across the manifest, tag and ZIP. Here the mod is `1.2.3`. A server release such as `261130.2` belongs in `compatibility.evejsVersions`. That list describes tested versions. Unlisted or unknown servers can still see an offer. Check actual files and client builds in your mod.

![Demo screenshot — open to enlarge](images/update-available.png)

[Open full-size image](images/update-available.png)

1. Prepare the mod ZIP. Its name and the version inside the mod must agree: for this example, use `YourMod-1.2.3.zip` and version 1.2.3. First check that this ZIP imports and works in a spare test installation.

![Demo screenshot — open to enlarge](images/release-zip.png)

[Open full-size image](images/release-zip.png)

2. Create the small update information file. It tells the launcher the mod name, version and ZIP filename. The included `build_mod_update_metadata.py` program creates it from your ZIP. Get the program from [15. Example files](15-example-files.md). It needs Python installed. In the folder containing both files, open a terminal and run the command under “Code examples”. It creates `YourMod-1.2.3.update.json` beside the ZIP. Opening the program as text does not run it.

![Demo screenshot — open to enlarge](images/release-information.png)

[Open full-size image](images/release-information.png)

3. For an approved release tagged `v1.2.3`, attach `YourMod-1.2.3.zip` and `YourMod-1.2.3.update.json` to the declared repository. Add release notes. The [Managed Docker](19-portable-docker.md) host helper path needs a third file. Keep rehearsals local.

![Demo screenshot — open to enlarge](images/release-files.png)

[Open full-size image](images/release-files.png)

4. Check the player’s experience in a spare installation with an older version. Use Check mod updates, open the offered update and check the version and notes. Cancel once to check that nothing installs. Then update the test copy and confirm that your saved settings still work. Publish only a real version you have tested.

![Demo screenshot — open to enlarge](images/update-review.png)

[Open full-size image](images/update-review.png)

![Demo screenshot — open to enlarge](images/configure-reopened.png)

[Open full-size image](images/configure-reopened.png)

For a supported Native loader that must preserve work in progress, declare `launcherApi.enabledUpdate` with exact `fromVersions`. Snapshot in `prepare_update`, replace in `apply_update`, then finalize in `commit_update` or restore in `rollback_update`. Test retries after a lost reply. The handoff includes the full update contract.

## Check server files before startup

If your loader depends on exact scripts, test each server first. Run the example command below and paste the output into your manifest under `compatibility.preload`. Launcher 2.1.8 checks one complete set at a time. Add a tested set with your next mod update. Keep the runtime checks in your loader, especially for Docker.

`reference/manifest.md` · `compatibility.preload`

---

## Code examples

```powershell
python build_mod_update_metadata.py YourMod-1.2.3.zip
```

```text
python tools/build_preload_profile.py MyMod --root Classic --root LivingUniverse --server server/src/services/mining/miningRuntime.js --input lib/guard.js
```
