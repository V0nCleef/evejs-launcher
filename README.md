# EveJS Launcher 2.1

Choose **EveJS Classic** to keep playing your current world, or **Living Universe** to set up a world with AI pilots. Manage both from one launcher on Windows and Linux.

[Download the launcher](https://github.com/V0nCleef/evejs-launcher/releases/latest) · [What's new](https://github.com/V0nCleef/evejs-launcher/releases) · [Living Universe](https://github.com/Daghie/living-universe) · [Build a mod](docs/how-to-make-a-mod/) · [Discord](https://discord.gg/HVTfKeqX3t)

![The edition chooser with New Eden in EveJS Classic and The Forge in Living Universe](screenshots/editions.png)

**Coming from 2.0?** Your current EveJS playthroughs are under **EveJS Classic**. Check the name in the footer before starting Game or Market. You can keep playing Classic without installing Living Universe.

To switch editions, close your clients, stop Game and Market, then click the **EveJS logo** in the top-left corner. The Living Universe tab appears only when you’re using that edition.

## Install or update

**Already have the launcher?** Close your clients, stop Game and Market, and back up your save. Open **Settings → Maintenance → Check for Updates**. Your mods update separately under **Mods → Check mod updates**.

**First install?** Download the archive for your system and extract the whole folder. Keep `_internal` beside the executable.

| System | Download | Start |
| --- | --- | --- |
| Windows x64 | `EveJS-Launcher-V1.zip` | `EveJS-Launcher-V1.exe` |
| Linux x86-64 | `EveJS-Launcher-Linux-x86_64.tar.gz` | Run `./evejs-launcher` in the extracted folder |

The Windows filename keeps **V1** so older launchers can find the update. The footer shows the installed version.

## Choose your world

| What you want to do | Where to start |
| --- | --- |
| Play an existing EveJS save | Open **EveJS Classic** and select your playthrough in the footer. |
| Connect a new Classic installation | Choose Native or Docker Compose in setup. Select the EveJS server folder and your copied EVE client. |
| Start a Living Universe world | Choose **Set up Living Universe**. The public LU package includes its matching EveJS server and Standard Market. |
| Link a prepared Native LU world | Choose **Use existing LU setup** and select the installed server folder. |

### Two client folders, one graphics cache

You supply the EVE game files. Each edition uses its own `tq` folder. If both editions use EVE build **3724492**, the launcher can copy the smaller client files and link both copies to the same large `ResFiles` folder.

**Keep the shared cache where it is.** Moving or deleting it can break both clients. Keep the live EVE installation separate.

- **Classic → LU** · Choose **Set up a separate TQ for Living Universe**, then **Create Living Universe TQ from EveJS Classic**.
- **LU → Classic** · In Classic setup, use the matching LU client as your copy source.
- **Already have an LU client?** Choose **Use an existing Living Universe TQ**. On Linux, choose its server folder or the prepared client folder. The launcher reads the saved paths. You’ll need Steam and Proton to run the client.

<details>
<summary>Living Universe setup and Sandbox options</summary>

**New Windows installation** · Install Node.js 26.13.1 or later in the 26.x series. For Docker, start Docker Desktop with Linux containers and Compose v2. Install 64-bit Python 3.10 or later so the launcher can export the client records. Pick a new or empty local server folder. Allow at least 4 GiB for the download stage, plus space for setup and world data.

**Fresh EVE files on Windows Docker** · Choose **Set up a separate TQ for Living Universe**. Select the extracted EVE 3724492 folder containing `tq`, `ResFiles` and `index_tranquility.txt`, or select `tq` itself. Under **New LU client folder**, choose a different, empty folder outside the server and original game files. Click **Check files**. After you review setup, the launcher prepares a dedicated client and shares only the graphics cache. Keep the original folder in place. You can skip Classic and Native setup entirely. For a client already prepared by LU Native, choose **Use an existing Living Universe TQ** instead.

**Link an existing LU Docker world** · Open **Use existing LU setup** and tick **Docker**. Select the original LU server folder containing `compose.yaml` or the launcher's `compose.lu-public.json`. On Windows select its dedicated `tq`. On Linux select its prepared client setup folder containing `.evejs-linux.conf`. Choose **Link this world**. The launcher checks the local Compose project and the original Game and Market mounts. It saves a **Connect-only** playthrough. Start, stop and update the project using its original Docker tools.

Keep both containers for linking. If another playthrough is selected, stop Game and Market in Docker first. Use **Stop** so the containers stay available. If they were removed, verify the original project and data volume before bringing it back using the original installation. Never delete the volume or run a fresh setup over the save. The launcher checks both database headers once both services are healthy.

**Docker project conflict** · Default is a playthrough name. If two playthroughs point at the same project, compare both in **Settings → Runtime → Show advanced Docker options**. For a launcher-created LU world, choose **Use original LU project**, check the Compose file, then test and save. Keep each world's original project name so Docker can find its volumes.

**Existing Linux installation** · Keep the hidden `.evejs-linux-runtime` folder next to the server if your Linux installer created it. The launcher can verify the cached LU Market against the server and its sources. If verification fails, use **Build Market** in Linux maintenance. Keep both databases and their companion files together.

**New Linux installation** · Start in the launcher. Choose **Living Universe** → **Set up a separate TQ for Living Universe**. Select the extracted EVE folder containing `tq`, `ResFiles` and `index_tranquility.txt`, or select `tq` itself. Choose separate new or empty server and client folders, then confirm Steam and Proton. You can start with just the game files. For Classic, choose **Set up EveJS Classic** and select the original EveJS release ZIP or the extracted server.

Use EVE build **3724492**, Node.js 26.13.1 or later in the 26.x series and OpenSSL. Native setup also needs npm, Python 3, Rust with Cargo, make and a C/C++ compiler. Managed Docker needs a local engine and Compose. The Linux package includes the Python runtime for reading EVE records through Proton. Server dependencies, game data and Docker images may still require an internet connection.

**First Docker start** · Setup prepares about 500 MB of client records in the new world folder. On Linux the launcher checks for matching records and can export them directly through Proton. Docker reads these files to build the game database. Your TQ and shared graphics cache stay outside the containers.

**If Game or Market won't start** · Stop both services and close any database viewer. Keep the whole world together and back it up before trying again. Never delete `-wal`, `-shm` or journal files. A transaction log can still hold recent orders. If startup stays blocked, share the launcher log entry for the failed check, your operating system and your selected backend. Keep your save private.

**Existing Native installation** · On Windows, select the server folder and its configured LU `tq` folder. On Linux, select the server folder containing `.evejs-linux.conf`. The launcher can read the client location from that file when the path is valid. An existing Linux world also needs a matching installation record from the launcher, the LU installer or LU’s own updater. The launcher verifies recorded files when linking a world deployed by the updater.

**Restarting after a failed start** · Stop both services and close any database viewers. Use **Start Stack** on your existing world. The launcher closes its LU Monitor before stopping Market and checks committed transactions before restarting. If it still refuses, keep the full world and its backup, including all SQLite companion files. Deleting a transaction log can lose recent orders.

![Living Universe setup with the public release, Native runtime and client copy options](screenshots/lu-setup.png)

**Already downloaded LU?** Choose **Install from file** and select the official `LU-<version>.tar.zst`. Keep the matching `.sha256` file beside it or select it separately. The launcher checks the package offline. If it doesn’t recognize the release, paste the SHA-256 you obtained separately from the [official release page](https://github.com/Daghie/living-universe/releases). Setup may still need internet access for dependencies.

![Install from file with the LU archive and checksum fields](screenshots/lu-file.png)

Choose the AI pilot population before the first start. **10,000** is selected by default. Choose **5,000** to use less memory or **15,000** for a busier world. Only **20,000** is experimental. Open **More options** to adjust skill training, industry speed, loot and starting ISK, then review your choices.

![Sandbox options with AI pilot counts and progression settings](screenshots/lu-sandbox.png)

After downloading, choose **Cancel → Continue later** to pause before setup. Reopen Living Universe to continue at step 3, even after restarting the launcher. **Go back** keeps the wizard open. **Discard installation** asks before removing eligible files the wizard created.

When you’re ready, stop other local EveJS services and close EVE. Choose **Run LU Native setup** and follow the prompts, or choose **Set up LU Docker**. After setup succeeds, select **Finish** to register the world.

If you’ve played a development build, keep that world separate and choose a new folder for the public release.

</details>

## Launch a pilot

1. Check the active playthrough in the footer.
2. Choose **Start Stack** if the launcher manages your services. For a connect-only setup, start them externally.
3. Wait for Game and Market to come online. A new LU world can take several minutes to prepare, even after Market is ready.
4. Choose **Quick Launch** on Home or open **Characters**. A pilot who still needs an appearance must finish creation in the client.

**Cancelling during startup** · If you see **Waiting for LU…**, leave the launcher open. Game needs to finish opening the world before it can save and stop. That can take a few minutes. The launcher waits for Game to stop before closing Market. If Game can’t confirm a clean stop, check both consoles before trying again.

**After an interrupted shutdown** · Stop both services and close any database viewers. Keep the entire world together, including any SQLite `-wal`, `-shm` and `-journal` files. Choose **Start Stack**. The launcher checks recent transactions before allowing startup. If verification fails, preserve the files and check the Game and Market logs before retrying.

![Home with Game and Market online, Quick Launch cards and recent activity](screenshots/home.png)

*Screenshots show the Windows launcher with sample playthroughs, pilots and simulated service states. Open any image for a closer look.*

<details>
<summary>First visit · faction choice and Classic setup</summary>

Pick a faction to preview its theme. Hold the left mouse button to confirm or use the arrow keys and Enter. Change it later under **Settings → Appearance**.

![The four faction previews on Choose your style](screenshots/factions.png)

![Classic setup with the runtime, EveJS root and client fields](screenshots/setup.png)

</details>

## Find your way around

Lyra offers a short introduction on your first visit. **Don’t show on startup** is checked by default. Choose **Skip tour** any time. The first time you open **Saves**, Lyra offers a separate walkthrough. Press **F1** or select **Guide** for the full tour. The tour log shows up to seven at once.

Open **Tour log** and jump to a step such as **Add a mod**. The example shows how to choose a ZIP or folder and recognize an update. It leaves your files alone.

![Lyra's Add a mod demonstration with Tour log and Skip tour](screenshots/tour.png)

<details>
<summary>Command search, Lyra and sound controls</summary>

**Ctrl+K** opens command search. Type a few letters, choose a match with the arrow keys and press Enter. Try `sound` to jump to the mixer.

![Command search filtered to sound controls](screenshots/commands.png)

Drag Lyra to move her. Right-click for quick actions or hold the right mouse button to open her settings. You can hide her, pause idle chatter or mute her voice.

Click Lyra’s error bubble to read the details. Right-click the bubble to dismiss all current alerts. The logs stay available, and new errors still appear.

![Lyra's quick actions beneath her on Home](screenshots/companion.png)

The **Meet Lyra** lesson demonstrates those gestures.

![Meet Lyra lesson with the companion highlighted](screenshots/lyra.png)

In **Settings → Sound & Lyra**, adjust announcements, interface sounds and music separately. The speaker in the title bar controls master mute. Music, voice and master mute are separate controls.

![Sound and Lyra showing individual levels and the music selection](screenshots/audio-settings.png)

**Ctrl+,** opens Appearance. Choose Amarr, Caldari, Gallente or Minmatar. The Home scene plays once and holds its closing frame. Returning from another tab can replay it.

![Appearance with four faction themes and a background preview](screenshots/appearance.png)

</details>

## Characters and playthroughs

Search by character, account or ship. Select a pilot to inspect their details. **Manage Groups** lets you save a launch list. Each account launches once per group. Cancelling the queue leaves already launched clients open.

![Characters with Create Character, roster filters and group launch controls](screenshots/characters.png)

<details>
<summary>New pilots, hidden characters and client settings</summary>

On an empty roster, choose **Create Character**. You can sign in to a local account and finish creation in EVE. Creating a new account during sign-in requires the server's `devAutoCreateAccounts` setting. If an existing pilot is missing, verify the selected playthrough, choose **Refresh** and check **Settings → Client & pilots** for hidden entries.

Keep separate settings per account or choose a shared layout. With an automatic shared source, the first character you launch becomes the source. Close clients before changing it. Other pilots can change anti-aliasing, shader quality, upscaling and frame generation without changing the source character’s settings. Keep a backup of your client settings. Personal drone groups remain separate where recovery can verify their ownership.

**If anti-aliasing switches off after a restart**, open **Esc → Display & Graphics** in EVE. Set **Shader Quality** to **High** first, then choose your **Anti-Aliasing** level. Return to the game and quit normally. Client build 3724492 disables anti-aliasing on startup with Low or Medium shaders. This applies to both settings modes. The launcher leaves the choice of shader quality to you.

![Client and pilots showing the copied client, separate settings and launch delay](screenshots/client.png)

</details>

## Saves

### Update your Living Universe playthroughs

Close EVE and open the updater on the **Living Universe** tab. With one playthrough, click **Update**. With several, tick the worlds you want and click **Update selected**. The launcher shows both the public LU version and the build number. **LU 1.0.2** (261223.1) and **LU 1.0.3** (261229.3) use the same EVE client build 3724492.

On Windows and Linux, the launcher downloads the release once and updates the selected worlds in order. It asks launcher-managed services to stop safely. Stop any services you started outside the launcher yourself. For the move from 1.0.2 to 1.0.3, the launcher keeps your original, copies Game and Market together and checks startup before switching. Native uses a separate server folder. Managed Docker uses a separate project and volume. Windows may ask you to trust a new local certificate.

Wait for **Updated and verified**, then start your playthrough from Home. **Cancel safely** waits for a safe stopping point. If an update fails, earlier successful updates stay in place and the remaining worlds are skipped. Use **Local file, rollback or recovery…** for manual packages or recovery. Externally managed Docker projects and mods that require manual preparation need separate attention.

Keep the original installation and backup until you've checked your pilots and Market. Changes made in the new world stay there if you return to the original.

### Backups

For **Classic**, use **Saves → Back Up Save** before an upgrade. For **Living Universe**, keep a separate backup of your complete world and its matching Market before changing versions. Stop the relevant services and close clients first. The verified `.evejs-save.zip` pairs Game and Market and includes saved portraits and ship skin designs when present. Keep the matching EveJS release, external mod data and client settings separately.

<details>
<summary>Back up, restore, copy or move a complete playthrough</summary>

![Back Up Save with the source playthrough selected](screenshots/saves.png)

**Restore from File** shows the EveJS version the archive needs. Register a compatible destination and check its name before replacing its save.

![Restore from File showing the destination and file picker](screenshots/restore.png)

**Copy or Move** works between compatible Classic installations. Keep LU worlds separate. Check both versions and the save format. Review the destination backup and Market choice. To bring over compatible client preferences as well, tick the client settings box. It starts unchecked. Copy keeps the source save. Treat Move as destructive. Resolve open orders and escrow before starting with a fresh market.

![Copy or Move with source, destination and Market choices](screenshots/copy-move.png)

</details>

### Playthrough Manager and Character Manager · Experimental

**Back up Game and Market together before using these tools.** They can change your saves. We’ve tested selected configurations, but we can’t guarantee a transfer or rebuild will work with every playthrough. Keep separate backups of client settings and mod data too.

Close your clients and stop Game and Market. Click **Playthrough** in the footer, then choose the button next to the edition you want. **Add** also offers a fresh start for the active edition.

- **Start fresh EveJS Classic** creates a separate playthrough from the selected version. Choose a fresh Market or copy an eligible one.
- **Start fresh Living Universe** opens the LU setup wizard. Choose a new, empty server folder. You can reuse a compatible LU client. Each world keeps its own saves and Market. If **Resume LU setup** appears, finish or discard that pending setup first.

Keep the old server folder and Docker volumes in place. You can switch back to the original playthrough later.

![Playthrough Manager with two installed worlds and the active Market controls](screenshots/playthroughs.png)

**Rebuild Market** replaces the active playthrough’s Market and can erase price history and orders. Close clients and stop Game and Market. Check the playthrough name and read the review before confirming. Unresolved orders, escrow or pending activity can block a rebuild.

Open **Saves → Character Manager**. Your current playthrough is on the left. Other playthroughs are on the right. The **Character Hangar** at the bottom holds pilots outside a playthrough. You only need one playthrough to see your pilots.

![Character Manager with five sample pilots and an empty destination playthrough](screenshots/pilot-hangar.png)

- Hold or double-click a card to inspect a pilot. Star favorites to keep them near the top. Ctrl-click to select several.
- Drag pilots to another playthrough to review compatibility and personal assets. Check both versions before confirming. A move changes the source save. An exact copy leaves the original in place. If a destination cannot keep everything, review any losses or cancel.
- Right-click to create a template or copy supported character settings. Templates exclude orders. Check whether a setting applies to the whole account before pasting.
- Export one ZIP per eligible pilot. Import only trusted files. Successful imports appear selected in the Hangar. Drop them on a playthrough for a separate compatibility check.

**Classic** supports eligible EveJS 261126.2 and 261130.2 saves. Matching version numbers alone don’t guarantee compatibility.

**Living Universe** accepts new templates on supported saves. Right-click a pilot, choose **Use as template**, give the new pilot a unique name and ID, then drag the template from the Hangar to the stopped LU playthrough. Use the same login account. Market orders stay in the original world. Direct moves and exact copies into LU are unavailable.

## Mods

Check the edition and playthrough first. **NPC Market Buyers is Classic only.** Check each mod’s compatibility before using it with Living Universe. Choose **Add ZIP** or **Add Folder** for a compatible package from a trusted source. Review what the mod changes, enable it, then use the apply action for your runtime. Some changes need a Game restart or a fresh client connection.

![Mods showing package import, an example update and the apply action](screenshots/mods.png)

<details>
<summary>Configure, update or remove a mod</summary>

- **Configure** edits settings when the author provides a form. Enabling a mod is a separate step.
- **Check mod updates** looks for compatible releases. Select a gold update button to review the offered version. Updating the launcher leaves existing mod packages in place.
- **Add ZIP** also updates standalone loader mods. Close EVE and stop Game first. For managed Docker, stop the whole project. Choose the new ZIP and check the folder and version before clicking **Replace mod**. The launcher matches the mod ID, or the exact folder name for older mods without an ID. It keeps load order and enabled state. **Back up settings and edits inside that folder first.** The new ZIP replaces the entire folder. Mods with custom setup or cleanup steps still need their own updater.
- **Sort by dependencies** previews a load order. Review it before applying changes.
- Use the package's removal action when available. **Undo Removal** can recover supported local packages while their recovery files remain available.
- If a helper asks you to stop services, stop Game and Market and wait for both to go offline before retrying.
- Participating mods can share the in-game **MODS** menu. The button appears when enabled mods register usable entries. See [the menu contract](docs/how-to-make-a-mod/17-shared-menu.md).

</details>

<details>
<summary>Startup scripts and the illustrated mod guide</summary>

**Add script** registers a Windows `.bat` or Linux `.sh` for the selected installation. **Start with server** runs it after a successful launcher-managed Game start. Market-only starts and connect-only monitoring do not trigger it. Removing an entry leaves the script file in place.

![Add startup script with a sample batch file and Start with server checked](screenshots/scripts.png)

Choose **Make a mod** to search the illustrated guide, export examples or hand the guide to your AI assistant. Start with a disposable installation and the [first package tutorial](docs/how-to-make-a-mod/01-first-mod.md). Later chapters cover configuration forms, localization, dependencies, client integration, updates and [portable Docker packages](docs/how-to-make-a-mod/19-portable-docker.md).

![Build an EveJS Mod with chapter navigation, search and zoom](screenshots/mod-guide.png)

</details>

## Tools and updates

**Tools** lists supported utilities from the selected EveJS installation. Search or filter by category. Each card shows availability and prerequisites. Available actions depend on your platform, installed files and runtime permissions.

![Tool Deck with search, filters and available utilities](screenshots/tools.png)

<details>
<summary>Update the launcher, a server or a mod</summary>

| What you want to update | Where to start |
| --- | --- |
| The launcher application | **Settings → Maintenance → Check for Updates** |
| Living Universe | Open **Update Living Universe** for the selected LU installation. |
| The Classic server | **Tools → Update EveJS from ZIP** on supported setups |
| One installed mod | **Mods → Check mod updates** |

![Maintenance with automatic checks and manual launcher update controls](screenshots/maintenance.png)

For a Classic server upgrade, stop services and close clients. Use the original release ZIP and create or verify a backup. On Windows, review the target folder and backend in the official updater. On Linux Native, choose **Update EveJS from ZIP** in this launcher. Review the release and confirm the backup before updating. Linux Docker and connect-only installations follow their deployment's update procedure.

![Example server ZIP review showing the backup requirement before opening the updater](screenshots/evejs-update.png)

</details>

## Runtime and data

<details>
<summary>Automatic startup, Native and Docker Compose</summary>

**Settings → General** controls automatic startup. When it is off, use **Start Stack** before launching pilots. Keep a separate playthrough for each installation. Changing runtimes does not migrate a world.

![General settings with auto-start and close behavior](screenshots/general.png)

**Native** runs services directly on your system. Prepare a supported EveJS installation and its dependencies first.

![Runtime settings for a Native installation](screenshots/native-settings.png)

**Docker Compose** can connect to an existing project. **Managed** lets the launcher control supported services. **Connect only** observes a stack you manage elsewhere. Use Compose v2 with Linux containers and local, loopback-bound endpoints. Test the setup before starting.

![Docker runtime with the Compose file and control policy](screenshots/docker-settings.png)

</details>

<details>
<summary>Locate data, reinstall safely and troubleshoot</summary>

Open **Settings → Maintenance → Show data locations**. Select a row to copy its path. Review the list before reinstalling. Back up your playthroughs before removing a launcher installation.

![Data locations with settings, log paths and the keep-data option](screenshots/locations.png)

- **Windows settings** live in `%APPDATA%\EveJS-Launcher`.
- **Linux settings** use `$XDG_CONFIG_HOME/evejs-launcher` or `~/.config/evejs-launcher`. Logs use the corresponding state directory.
- **Playthrough folder unavailable** means the saved folder is missing or inaccessible. Reconnect its drive or choose a different installation. The original entry stays in your list. If it used Docker, start the local Docker engine so the launcher can check for any running services.
- **Client launch failed** means you should check Game and Proxy readiness first. A running process can still be loading. If the queue is active, cancel the remaining launches, wait for the services and retry.
- **Mod helper failed** means you should inspect `launcher.log` for the failed action and its diagnostics folder. Remove private names, paths, credentials and tokens before sharing logs.
- **Missing portrait** after moving EveJS can mean its generated Character images were left behind. Check the original installation before overwriting anything.

</details>

<details>
<summary>Run from source and build</summary>

Check out the matching release tag and use a Python virtual environment. Install `requirements.txt` on Windows or `requirements-linux.txt` on Linux, then run `python main.py`. For packaging, use `build.bat` or `scripts/build_linux.sh`. See [BUILDING.md](BUILDING.md).

[DLSS5](https://github.com/V0nCleef/EveJS-DLSS5) is a separate optional package.

</details>

## Support and licence

Report issues on [GitHub](https://github.com/V0nCleef/evejs-launcher/issues) or ask in [EveJS Discord](https://discord.gg/HVTfKeqX3t). Include the launcher version, operating system, runtime and the error.

EveJS Launcher is licensed under [GNU GPL v3](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for bundled components. EVE and EVE Online are trademarks of CCP hf. This project is independent of CCP Games.
