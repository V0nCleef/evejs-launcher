# EveJS Launcher data and reinstall guide

In Settings, open **Maintenance → Show data locations**. Select a row to see its full path. Choose **Copy path** and paste it into your file manager. **Refresh** checks saved paths again. **Cancel** clears the list. The launcher lists registered folders and expected files. It cannot verify every backup, moved installation, shared folder or Docker volume. Unknown or absent entries do not prove that data is gone.

## Reinstall and keep your data

1. Note the selected playthrough, backend and paths. Close clients, stop the relevant services and exit the launcher, including the tray icon. Keep verified backups of settings, client profiles and each complete stopped world with its matching Market.
2. Keep the existing folder intact. Extract the trusted EveJS Launcher archive into a separate empty folder. Under the same user account, open the new launcher and verify your playthrough, locations and settings before starting anything.
3. If anything is missing or uncertain, close the new launcher. Keep both folders and the backups. Check the original paths and permissions before trying again. A new copy may use the same settings as the previous one.

Use **Mods** to remove individual mods. Removing a registration leaves the world files in place. Removing only the launcher binaries normally leaves external data in place. A portable folder may also contain worlds, backups or unrelated files. Erasing a world destroys its characters, assets and Market together. An ordinary portable copy cannot automatically uninstall or erase a world.

## Locations to keep

| Data | Locations |
|---|---|
| Favorites | When available, favorites use config.json under this edition’s settings. The list shows the path only. Removing this file also removes these preferences |
| Windows settings | %APPDATA%\EveJS-Launcher |
| Linux settings | $XDG_CONFIG_HOME/evejs-launcher or ~/.config/evejs-launcher |
| Launcher logs | Windows uses logs under settings. Linux uses $XDG_STATE_HOME/evejs-launcher/logs or ~/.local/state/evejs-launcher/logs |
| Server console logs | logs under settings |
| Cache | Windows uses cache under settings. Linux uses $XDG_CACHE_HOME/evejs-launcher or ~/.cache/evejs-launcher. Portrait files can also live in cache/portraits under settings |
| Preferences | config.json, orbit.ini, groups.json, character-order.json, startup_scripts.json and overview_bridge under settings. Keep the separate script files too |
| Client profiles | The default registration uses the settings folder. Others use Installations/{profile-id} under settings. Keep Profiles, Profiles-exact-accounts, px on Windows, SharedProfiles, SharedSettings and any external client settings or Proton prefixes |
| Recovery | Keep backups, client-sessions, mod state and update-runtime under settings, plus .evejs-launcher save migration and restore records under each world. Keep exported save archives separately |
| Native worlds | Keep _local/gameStore, _local/skinr/designs, mods, the matching server and Market. Older worlds may use _local/newDatabase. The usual Market path is externalservices/market-server/data/generated/market.sqlite. Local settings can change this. Keep WAL, SHM and journal files with their database |
| Docker | Keep Compose configuration, the selected engine’s volumes and bind targets. A saved project name cannot identify the correct volume. The portable viewer does not query Docker |

Do not clear shared caches, client folders, trust files or Docker resources to remove a launcher copy. If any location is shared, locked, redirected or uncertain, keep it.

## Safe removal of a portable launcher

Open **Settings → Maintenance → Show data locations**. Select the app, launcher settings, logs or cache to open a known local folder when idle. **Copy path** also works for listed files. The launcher never opens a database or executes a saved path from this list. Missing, redirected, shared or uncertain locations stay protected.

Leave **Remove launcher and keep my saves and launcher data** selected. Choose **Show instructions**. **Copy instructions** includes local launcher paths, so keep the copy private. The checklist can compare files without extracting or running the chosen archive.

1. Stop Game and Market and close every game client. Finish pending updates, backups and transfers. Check the playthrough list and all the paths. Close any other launcher copies, including those in the tray.
2. Use an original archive for this exact edition, version and operating system. The standard file names are EveJS-Launcher-V1.zip on Windows and EveJS-Launcher-Linux-x86_64.tar.gz on Linux. Use a separate trusted source for the SHA-256. A checksum stored next to an unknown download cannot establish its origin.
3. In the guide, paste the full path of a local archive outside the launcher, settings and playthrough folders. Paste the 64 hexadecimal characters of the SHA-256 and choose **Compare files**. A match describes the program files and supported links at the time of inspection. It cannot prove who owns this copy. No comparison enables an automatic removal.
4. Exit the launcher completely. Back up the settings and profiles plus each stopped world and its matching Market, including SQLite companions. Verify the backup. Keep all existing backups, clients, shared files, certificates, mods, scripts and Docker data.
5. Extract the same edition to a different empty folder. Under the same account, confirm that you still have your settings, playthroughs and expected data paths. Exit the new launcher before retiring the old one.
6. Only if the old program folder still matches the trusted archive exactly and contains nothing else, move that single folder to the Recycle Bin or Trash. Keep it recoverable. If anything was moved, replaced, added, shared or left uncertain, keep both folders and obtain help. Never erase a playthrough by removing a registration or deleting individual database files.

The copy of this guide inside the extracted program is at _internal/docs/data-locations.md. If needed, copy it somewhere outside the program **after** comparing the files. Do not put an archive, checklist or backup in the program folder.

### Other local records

- The launcher writes its rotating diagnostics in logs/launcher.log under its state location. On Windows this is the settings folder. On Linux the state location is separate. Server console logs remain under the settings folder, including logs/native/{root-digest}/ and logs/native_mod_status/ when used.
- Keep config.json.before-installation-profiles and any config.json.{timestamp}.broken recovery copies. Client session records are in client-sessions/. Never copy account secrets into support messages.
- Keep the matching backups/character_creation, backups/character_deletion and backups/docker_character_creation directories when present. Check each separately chosen backup destination as well.
- Preserving a settings folder does not recreate a removed world or a missing client. A drive or folder change may require selecting the existing playthrough again.

### If a supervised removal was interrupted

An independently managed installation can report the verified outcome and a reference in Maintenance. Preserve the reference, original folders and isolated copies together. Stop all services, keep any verified matching backups and request recovery assistance. Do not retry a partial deletion. A verified restoration requires a fresh review before another removal.

## When you explicitly want to delete settings and saves

Select **Remove launcher and delete my EveJS saves and launcher data** and choose **Show instructions**. An ordinary portable copy cannot verify ownership or authorize deletion. The guide reviews the risks without changing any files, scheduling a removal or asking you to type a confirmation. Every item stays protected. Cancel to leave the review.

1. Return to the list and check each registered playthrough individually. Use **Copy path** for the selected item. **Copy instructions** includes local launcher paths only. Keep both copies private. A missing path might belong to a moved world, an offline drive or another account. Check old registrations and manual exports separately.
2. Close clients, finish updates and transfers, stop Game and Market and exit all launcher copies including the tray. Check for other users. Do not remove a shared or uncertain location.
3. Before any destructive request, verify a separate restorable backup of the complete stopped world, matching Market, sidecars, profiles, settings, scripts and mods. Check its restoration in a separate empty location with the matching software. Keep backups and recovery records outside the targets.
4. Ask the installation owner to verify the exact targets and exclusions against every copy. If you manage the installation yourself, check the original records and current storage together. Treat the settings, program and each complete world as different decisions. Never choose data to delete solely from a path, archive match or saved project name. If ownership, backups or the recovery procedure cannot be verified, stop here.
5. For Docker, have the administrator identify the engine, Compose project, actual volumes, bind targets and every dependent service. A volume can contain both Game and Market. Leave external or shared resources intact and never run a global prune.
6. Only a verified owner with a complete recovery plan should perform an irreversible removal, after a separate confirmation of the exact scope. Keep unrelated applications, clients, trust files, shared caches and other users’ data intact. Never delete an individual database, WAL, SHM or journal file.

## If anything goes wrong

Keep Game and Market stopped. Preserve the reference, original directories, pending records, isolated copies and backups. If you moved only the old program to recoverable trash, restore it to its original location only if the destination is empty. Do not merge directories or overwrite newer files. If data may have changed, have the complete matching backup checked and restored together in a separate location. Verify the registration, paths, Game and matching Market before starting services. Do not repeat an interrupted removal.

The path list shows the launcher log under the state folder and Native console logs under the settings folder. Additional backups can exist outside the list. Keep configuration and group recovery files ending in .broken, the original configuration backup, manual exports and the backup destination you chose. A program-only reinstall cannot recreate deleted data.


Keep config.json.before-unsupported-profiles if present. It can contain the original registration list from before incompatible entries were filtered. Keep it private alongside your other recovery copies.
