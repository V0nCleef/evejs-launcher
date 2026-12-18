# EveJS Launcher 2.0

Start your EveJS server, launch a group of pilots, and manage saves and mods on Windows or Linux. The **Playthrough** selector keeps the controls pointed at the installation you choose.

[Download the latest release](https://github.com/V0nCleef/evejs-launcher/releases/latest) · [Release notes](https://github.com/V0nCleef/evejs-launcher/releases) · [Build a mod](docs/how-to-make-a-mod/) · [EveJS Discord](https://discord.gg/HVTfKeqX3t)

![Home with Game and Market online, Quick Launch cards and recent activity](screenshots/home.png)

**Already using the launcher?** Back up your save, then check for a launcher update in Settings. After the update, choose a faction and check the playthrough in the footer. Your installed mods have their own updates under **Mods**.

*These Windows screenshots use example playthroughs, numbered pilots, sample mods and simulated service and update states. Open a screenshot for a closer look.*

## Start playing

You need an existing EveJS installation and a separate, matching EVE client to play. The portable launcher includes its own runtime. Download the package for your system, extract the **whole folder**, and keep `_internal` beside the executable.

| System | Download | Start |
| --- | --- | --- |
| Windows x64 | `EveJS-Launcher-V1.zip` | `EveJS-Launcher-V1.exe` |
| Linux x86-64 | `EveJS-Launcher-Linux-x86_64.tar.gz` | Run `./evejs-launcher` in the extracted folder |

The Windows filename still contains **V1** so existing launchers can find the update. Check the version in the footer.

1. **Pick a faction.** Click to preview a theme. Hold the left mouse button to confirm, or use the arrow keys and Enter. Change it later under **Settings → Appearance**.
2. **Connect your installation.** On first setup, choose Native or Docker Compose. Select the EveJS root and the copied client's `tq` folder. Linux requires a prepared client and Proton setup. Run the setup checks for your chosen runtime.
3. **Start services.** Open EveJS and check the playthrough. If the launcher manages your services, choose **Start Stack**. Wait for Game and Market to come online. For a connect-only stack, start the services outside the launcher.
4. **Launch your pilots.** Open **Characters** to create or launch one pilot. **Launch All** starts the selected group or all visible eligible accounts. If the server is still starting, let it finish before retrying.

<details>
<summary>First visit · faction choice, setup and the welcome screen</summary>

![The four faction previews on Choose your style](screenshots/factions.png)

![Setup wizard showing the runtime, EveJS root and copied EVE client fields](screenshots/setup.png)

Choose **Open EveJS** on the welcome screen. There’s a little Easter egg hidden in the launcher.

![The interactive welcome screen with the Open EveJS button](screenshots/arrival.png)

</details>

## Find your way around

Lyra offers a short introduction on your first visit to 2.0. **Don’t show on startup** is checked by default. Choose **Skip tour** any time. The first time you open **Saves**, Lyra offers a separate walkthrough. Press **F1** or select **Guide** for all 23 lessons. The tour log shows up to seven at once.

Open **Tour log** and jump to a step such as **Add a mod**. The example shows how to choose a ZIP or folder and recognize an update. It leaves your files alone.

![Lyra's Add a mod demonstration with Tour log and Skip tour](screenshots/tour.png)

<details>
<summary>Command search, Lyra and sound controls</summary>

**Ctrl+K** opens command search. Type a few letters, choose a match with the arrow keys and press Enter. Try `sound` to jump to the mixer.

![Command search filtered to sound controls](screenshots/commands.png)

Drag Lyra to move her. Right-click for quick actions or hold the right mouse button to open her settings. You can hide her, pause idle chatter or mute her voice.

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

Keep separate settings per account or choose a shared layout. With an automatic shared source, the first character you launch becomes the source. Close clients before changing it. Keep a backup of your client settings. Personal drone groups remain separate where recovery can verify their ownership.

![Client and pilots showing the copied client, separate settings and launch delay](screenshots/client.png)

</details>

## Saves

Use **Saves → Back Up Save** before an upgrade. Stop the relevant services and close clients first. The verified `.evejs-save.zip` pairs Game and Market and includes saved portraits and ship skin designs when present. Keep the matching EveJS release, external mod data and client settings separately.

<details>
<summary>Back up, restore, copy or move a complete playthrough</summary>

![Back Up Save with the source playthrough selected](screenshots/saves.png)

**Restore from File** shows the EveJS version the archive needs. Register a compatible destination and check its name before replacing its save.

![Restore from File showing the destination and file picker](screenshots/restore.png)

**Copy or Move** works between compatible registered installations. Check both versions and the save format. Review the destination backup, Market choice and optional client settings before confirming. Copy keeps the source save. Treat Move as destructive. Resolve open orders and escrow before starting with a fresh market.

![Copy or Move with source, destination and Market choices](screenshots/copy-move.png)

</details>

### Playthrough Manager and Character Manager · Experimental

**Back up Game and Market together before using these tools.** They can change your saves. We’ve tested selected configurations, but we can’t guarantee a transfer or rebuild will work with every playthrough. Keep separate backups of client settings and mod data too.

Choose **Playthrough** in the footer to open **Playthrough Manager**. Register an existing installation or choose **New from this version** to start a separate playthrough. Choose a fresh Market or copy an eligible one. Each playthrough keeps its own Market.

![Playthrough Manager with two installed worlds and the active Market controls](screenshots/playthroughs.png)

**Rebuild Market** replaces the active playthrough’s Market and can erase price history and orders. Close clients and stop Game and Market. Check the playthrough name and read the review before confirming. Unresolved orders, escrow or pending activity can block a rebuild.

Open **Saves → Character Manager**. Your current playthrough is on the left. Other playthroughs are on the right. The **Character Hangar** at the bottom holds pilots outside a playthrough. You only need one playthrough to see your pilots.

![Character Manager with five sample pilots and an empty destination playthrough](screenshots/pilot-hangar.png)

- Hold or double-click a card to inspect a pilot. Star favorites to keep them near the top. Ctrl-click to select several.
- Drag pilots to another playthrough to review compatibility and personal assets. Check both versions before confirming. A move changes the source save. An exact copy leaves the original in place. If a destination cannot keep everything, review any losses or cancel.
- Right-click to create a template or copy supported character settings. Templates exclude orders. Check whether a setting applies to the whole account before pasting.
- Export one ZIP per eligible pilot. Import only trusted files. Successful imports appear selected in the Hangar. Drop them on a playthrough for a separate compatibility check.

Pilot transfer support currently covers eligible EveJS 261126.2 and 261130.2 saves. A matching version alone doesn’t guarantee compatibility. For an entire world, use **Copy or Move** instead.

## Mods

Select the correct playthrough first. Choose **Add ZIP** or **Add Folder** for a compatible package from a trusted source. Review what the mod changes, enable it, then use the apply action for your runtime. Some changes need a Game restart or a fresh client connection.

![Mods showing package import, an example update and the apply action](screenshots/mods.png)

<details>
<summary>Configure, update or remove a mod</summary>

- **Configure** edits settings when the author provides a form. Enabling a mod is a separate step.
- **Check mod updates** looks for compatible releases. Select a gold update button to review the offered version. Updating the launcher leaves existing mod packages in place.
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
<summary>Update EveJS, the launcher or a mod</summary>

| What you want to update | Where to start |
| --- | --- |
| The launcher application | **Settings → Maintenance → Check for Updates** |
| The EveJS server | **Tools → Update EveJS from ZIP** on supported setups |
| One installed mod | **Mods → Check mod updates** |

![Maintenance with automatic checks and manual launcher update controls](screenshots/maintenance.png)

For an EveJS server upgrade, stop services and close clients. Use the original release ZIP and create or verify a backup. On Windows, review the target folder and backend in the official updater. On Linux Native, use **Update an existing installation** in [Linux Setup](https://github.com/Daghie/evejs-linux-setup/releases). Linux Docker and connect-only installations follow their deployment's update procedure.

![Example server ZIP review showing the backup requirement before opening the updater](screenshots/evejs-update.png)

</details>

## Runtime and data

<details>
<summary>Automatic startup, Native and Docker Compose</summary>

**Settings → General** controls automatic startup. When it is off, use **Start Stack** before launching pilots. Keep a separate playthrough for each installation. Changing runtimes does not migrate a world.

![General settings with auto-start and close behavior](screenshots/general.png)

**Native** runs services directly on your system. Prepare a supported EveJS installation and its dependencies first.

![Runtime settings for a Native installation](screenshots/native-settings.png)

**Docker Compose** uses an existing Compose project. **Managed** lets the launcher control supported services. **Connect only** observes a stack you manage elsewhere. Use Compose v2 with Linux containers and local, loopback-bound endpoints. Test the setup before starting.

![Docker runtime with the Compose file and control policy](screenshots/docker-settings.png)

</details>

<details>
<summary>Locate data, reinstall safely and troubleshoot</summary>

Open **Settings → Maintenance → Show data locations**. Select a row to copy its path. Review the list before reinstalling. The portable launcher's removal review does not erase your saves.

![Data locations with settings, log paths and the keep-data option](screenshots/locations.png)

- **Windows settings** live in `%APPDATA%\EveJS-Launcher`.
- **Linux settings** use `$XDG_CONFIG_HOME/evejs-launcher` or `~/.config/evejs-launcher`. Logs use the corresponding state directory.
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
