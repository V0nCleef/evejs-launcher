# EveJS Launcher

A Windows launcher for your local EveJS server and EVE clients. Start Game and Market, launch characters and groups, manage mods, and open maintenance tools from one place. Choose Native or Docker Compose to match your EveJS installation.

[Download the latest release](https://github.com/V0nCleef/evejs-launcher/releases/latest) · [Release notes](https://github.com/V0nCleef/evejs-launcher/releases) · [How to make a mod](docs/how-to-make-a-mod/) · [EveJS Discord](https://discord.gg/HVTfKeqX3t)

![EveJS Launcher v1.0.56 Home page](screenshots/home.png)

*Screenshots show the v1.0.56 interface with fictional demo characters and mods. Online service states and the offered mod update are examples; no game services were started for these captures. Click an image to see it at full size.*

## Changes in 1.0.86

- Fix a launcher freeze during background-worker retirement and show the correct Start Stack status colours.
- Support the reviewed EveJS 261115.2 Native configuration layout.
- Preserve each character's personal drone groups when updating EveJS or changing the shared layout source.
- For older missing memberships, close EVE, open **Settings → Recover drone groups**, choose the saved source installation and review the batch before restoring. Recovery uses exact saved drone identities and current ownership. Native and verified Docker database binds are supported; volume-only recovery needs an inventory export.

**Close behavior:** minimizing keeps monitoring and your setup running. Exit uses your existing shutdown settings.

## Changes in 1.0.84

- Update the launcher while stable Native servers, Docker containers and EVE clients keep running.
- Recover verified Native server controls, client tracking and console output after the launcher restarts.
- Observe Docker afresh without restarting or recreating containers. Externally managed services stay externally managed.
- Keep active service, character and mod operations protected. If an update cannot be prepared, keep the current launcher available to retry.

**Upgrading from 1.0.83:** stop services once to install this release. Updates started from 1.0.84 onward can keep your setup running.

## Changes in 1.0.80

- Link several existing EveJS installations with named profiles. Each keeps its own character/client settings; switching never moves saves or starts/stops services.
- Use portable Docker mod helpers and verified image contributions. Mods need an actual Docker implementation; editing a support list cannot port a Windows installer.
- Review **Mods → Sort by dependencies**, then save the proposed order. It uses declared relationships, preserves unconstrained order, and blocks unresolved requirements and conflicts. Saving does not restart services.
- Load Docker rosters independently of Config Editor's selected character. Reviewed Advanced character creation uses scoped backups and rollback; Simple creation checks the selected server's account-creation capability.
- Keep successfully running containers alive when readiness or image verification is uncertain. Retry verification or explicitly Stop; clients requiring unverified mod changes remain blocked.
- Click **Open launcher logs** in the bottom status area. The normal Windows log is `%APPDATA%\EveJS-Launcher\logs\launcher.log`, with up to three rotated backups.

Mod authors can use the [portable Docker and login guide](docs/how-to-make-a-mod/19-portable-docker.md).

Use **Installation** in the bottom status row to select a linked world. **Add**,
**Edit**, **Rename** and **Remove** manage its launcher registration; on narrower
windows the same actions are in the adjacent menu. Removing a registration leaves
the installation, saves and mods in place. The launcher blocks switching during
operations that still own the selected world.

## Install and start

You need Windows 10 or 11, an existing EveJS installation, and an EVE client prepared for EveJS. The launcher does not include the game client or server.

1. Download **EveJS-Launcher-V1.zip** from the [latest release](https://github.com/V0nCleef/evejs-launcher/releases/latest).
2. Extract the **complete folder**, then run `EveJS-Launcher-V1.exe`. Keep `_internal` beside it. You do not need Python for a release build.
3. Follow the setup wizard. Select your EveJS root and EVE client folder, then choose the runtime that your installation uses.
4. For Docker, run **Test Docker setup** before continuing.
5. On Home, choose **Start Stack**. Market starts first, followed by Game.
6. When both are Online, open **Characters** and launch a character or group.

| Runtime | What it needs | What the launcher does |
| --- | --- | --- |
| **Native** | Node.js and npm; a built Market Server binary or the Rust/Cargo tools to build it | Runs Game and Market directly on Windows. Docker Desktop is not required. |
| **Docker Compose — Managed** | Docker Desktop in Linux-container mode, Compose v2, and an existing EveJS Compose project | Starts, stops, and maintains the selected stack. |
| **Docker Compose — Connect only** | An existing Docker stack controlled elsewhere | Shows status and logs without changing containers. |

Changing runtime does **not** move characters, market data, or server data. The launcher never silently switches runtimes.

## Startup scripts

On **Mods**, the **Startup Scripts** section below the mod list accepts your own `.bat` files. Choose **Add .bat file**, give the entry a name, and optionally enter command arguments. **Start with server** runs it after a successful Game start or restart through the launcher, including managed Docker starts. Market-only starts, failed Game starts, and connect-only monitoring do not trigger scripts. Use **Run now** to start an entry manually.

Scripts are saved per physical EveJS installation. Their working directory is the batch file's folder, and each script opens its own console. A running batch wrapper is not launched again automatically; a completed wrapper may have left another program running, which the launcher cannot detect generically. Status refers to the batch file, not the readiness of programs it starts. Scripts and their tools remain independent when the server or launcher closes. **Remove** removes the launcher entry, leaving the original file untouched.

## Home: services and group launches

Home shows separate Game, Market, and client states, recent activity, stack controls, and your selected character group. Open service consoles from the status controls to inspect output.

For Native Game, the enabled loader mods determine the startup mode automatically: no enabled loaders means **Vanilla**; enabled loaders means **Modded**. There is no server-script selector and no separate modded `.bat` file to configure. Restart Game after changing server mods.

Services started elsewhere are detected as externally managed. The launcher does not claim them as its own or force-stop them.

## Characters: launch one pilot or a group

![Characters page with a selected fictional three-pilot group](screenshots/characters.png)

- Browse characters from the selected EveJS installation, with portraits, wallet and ship information. Select a card for more detail.
- Search, filter, hide characters, and create named launch groups with **Manage Groups**.
- Launch one character, all visible characters, or the selected group. Launches are staggered, and the same account cannot be launched twice at once.
- Cancel a launch queue without closing clients that already started.
- **Simple New Character** signs into the entered account automatically when Auto-Login is enabled and supported, then lets you create your character in-game. The server stays running and the client's debug console stays hidden on supported clients. New accounts require the server's `devAutoCreateAccounts` setting; existing clients may stay open.

  Account-only login starts with an independent profile. Once the character exists, launches from its roster card use your configured shared character settings.
- **Advanced Character Create** reveals starter-character, GM, and overview-copy settings. Close EVE clients first. The launcher stops its services briefly, backs up and verifies the changes, then restores the prior service state. Services started elsewhere must be stopped from their original console first.
- **Settings → Copy overview once** works on Native and Docker with the Overview Bridge and Separate client settings. Launch the source pilot once to capture its overview, close EVE, then choose the recipients in Settings. Each recipient imports the overview on their next login.
- On Native, deletion requires services and clients to be offline, makes a backup, and asks for typed confirmation.

Each account uses its own launcher profile. Normal login stays inside the EVE client. Compatible Native installations can opt into **Auto-Login Character** after the launcher verifies the supported client and local server setup; real account passwords are not stored.

## Mods: install, configure, update, and recover

![Mods page showing Configure, an available update, and the Make a mod guide button](screenshots/mods.png)

Use **Add ZIP** or **Add Folder** to import a compatible package, or **Open Mod Folder** to inspect the selected installation's mods. The buttons a mod offers depend on what its author supports.

| Control | What it does |
| --- | --- |
| **Enable switch** | Changes whether the mod is configured to run. Server mods need a Game restart. |
| **Configure** | Opens the settings form supplied by the mod. It may include switches, number fields, lists, translated labels, and settings for individual profiles. |
| **Check mod updates** | Looks for compatible releases. Checking does not install anything. |
| **Sort by dependencies** | Previews the declared load order. Review and save it, then apply server changes when ready. |
| **Gold Update button** | Opens the offered version and release notes for review before installation. The Mods badge counts updates you can install on the selected backend. |
| **Actions** | Shows supported package actions, such as client preparation or removal. |
| **Remove / Undo Removal** | Removes supported local packages and restores them from launcher recovery storage where available. |
| **Apply & Restart Server** | Applies configured server-mod changes through the normal restart flow and checks the resulting state. |

The launcher supports loader packages, declared source integrations, settings-only packages, and compatible client-file integrations. It also supports declared dependencies, load order, helper programs, and client start/exit events. It does not guess how an arbitrary source patch should be enabled or removed.

Compatible mod updates preserve declared settings files. Other mutable files must be declared by the mod author. Source integrations and client-file packages can have their own removal and recovery rules; follow the actions offered by that package.

Managed Docker can update supported loader mods directly. Stop Game and Market before updating, then start the stack to load the new mod. If a mod needs a separate Docker update procedure, its row shows the available version and explains why the launcher cannot install it.

## Shared in-game MODS menu

Version 1.0.69 adds one **MODS** button to the native in-game Neocom. Clicking it opens entries registered by participating enabled mods. The button stays hidden when no usable entries are registered. Mod authors opt in; existing mods do not automatically gain an entry, and AutoMining is not required.

Mods register their own localized labels and window-opening callbacks with menu API v1. The same registry supplies a separate top-level **MODS** category in native Insider, which retains its account restrictions. Start a fresh modded Game and reconnect after enabling a participating mod. Native and Managed Docker use the selected profile's frozen mod launch plan.

See [17. Share an in-game Mods menu](docs/how-to-make-a-mod/17-shared-menu.md) for the manifest declaration, complete registration example, cleanup, compatibility and testing.

## How to make a mod

![The illustrated launcher guide with feature navigation and the AI handoff button](screenshots/mod-guide.png)

Open **Mods → Make a mod**, or read [How to make a mod on GitHub](docs/how-to-make-a-mod/).

The guide starts with a small package, then covers Configure forms, controls, profiles, translations, updates, helpers, removal, dependencies, server integration, client files, client events, and publishing. Pick only the features your mod needs.

Every topic includes screenshots that show what the instructions mean in the launcher. Code examples are at the bottom, below a clear divider. The launcher version also lets you:

- Choose English, Simplified Chinese, Japanese, Korean, French, German, Dutch, or Russian for explanations. Code and filenames stay literal.
- Search the current page, enlarge text, resize or maximize the window, and open screenshots at full size.
- Download the bundled example files as a ZIP.
- Copy the current feature's prompt using **Hand off to your AI**, then paste it into the tool you use.

The guide explains launcher support. Your mod still supplies its own gameplay or graphics behaviour.

## Tools: utilities from your EveJS installation

![Tool Deck showing searchable utilities and their requirements](screenshots/tools.png)

Tool Deck finds supported utilities in the selected EveJS `tools` folder. Search by name or filter by category. Each card shows its requirements, availability, and actions. Destructive or system-changing operations ask for confirmation.

**Update EveJS from ZIP** opens the updater for the selected installation. Stop Game and Market and close EVE clients. In the update dialog, use **Create Save Backup…** or confirm that you already have a backup of this playthrough. Select the original wrapped ZIP from the EveJS Discord. On Windows, confirm the folder and backend in the official updater, then choose Preview or Update now. Managed Docker requires a local Docker Desktop project and a standard Compose layout that keeps the same project, volumes and network across the update. Connect-only Docker installations use the administrator’s update procedure.

On Linux Native, the same button opens the verified Linux Setup wizard with the installation and ZIP selected. Choose **Update an existing installation** there. Linux Docker uses the deployment’s own update procedure. The reviewed launcher bundles are EveJS 261125.3, 261126.2 and 261130.2. If a newer bundle or a different Linux Setup version is required, use the matching tools from EveJS or [Linux Setup](https://github.com/Daghie/evejs-linux-setup/releases).

For an update or Setup failure, save the updater log and use the support channel in the [EveJS Discord](https://discord.gg/HVTfKeqX3t). Report a failure to open the updater or an incorrect prefilled path to the launcher project.

## Saves

- **Back Up Save** exports Game and Market together in a verified `.evejs-save.zip`. It includes saved portraits and ship skin designs when present. Keep the matching EveJS release ZIP for reinstalling program files. Back up external mod settings and EVE client settings separately.
- **Restore from File** opens a save archive and shows the EveJS version it needs. Prepare and register an installation on that version, stop Game and Market, and choose it as the destination. The launcher checks both databases and backs up the destination before replacing its save. A clean reinstall is a suitable destination.
- **Copy or Move** transfers a save directly between registered installations. Its existing Market and client settings choices stay in that section.

Character cards offer **Close Client…** for clients the launcher started. When the launcher reopens, it reattaches running clients whose process identity and installation still match. This uses records saved by the launcher at startup of each client.

Available tools depend on your EveJS installation and runtime. They are not bundled into the launcher.

<details>
<summary>Supported tool categories and examples</summary>

| Category | Tools |
| --- | --- |
| Client & Setup | Client Setup Wizard, Blue DLL Patcher, Client Code Grabber |
| Configuration | Server Config Editor |
| Data & Content | Local Database Creator, Reset Local Databases, New Eden Store Editor |
| Market | Market Seed Builder, Market Seed Builder GUI, TQ Market Snapshot Seeder v2, Rust & MSVC Market Setup |

Native actions use known wrapper files. Managed Docker offers supported Compose actions when the project provides the required services. Connect-only mode keeps container-changing actions unavailable.

</details>

## Settings: paths, runtime, audio, and readability

![Native settings with generic example paths and launch preferences](screenshots/native-settings.png)

Settings contains the EveJS and client paths, proxy address, runtime selection, launch delay, service auto-start, compatible auto-login, hidden characters, update checks, and local-data maintenance. Unsaved changes are tracked before you leave the page.

Under **Settings → Client → EVE Settings**, **Separate settings per account (default)** keeps the existing behavior. Choose **Shared settings**, then select the character whose settings and window layout everyone should use. The launcher finds its settings automatically. Each client keeps its own account and character auto-login.

Leave **Shared profile** on **First character launched (automatic)** to let the launcher choose for you. That first character becomes the saved source profile; later characters receive its settings and layout.

Only changes saved by the selected source character update the shared profile. Other characters keep their own drone groups, group membership and per-ship favourite groups across relaunches. Their other session changes are replaced by the source profile at the next launch. The launcher can recover personal drone groups from a previous matching local session if its saved settings are still available. Close all EVE clients before changing the source. After all clients close, the next launch captures the source's saved changes for the next group of clients.

Each client uses its own working copy so another character cannot overwrite the source, including common preferences and characters on the same account. Original separate settings are kept, and settings are backed up before replacement. Previously configured custom folders are imported automatically; there is no folder picker to configure.

Shared settings support the verified Windows EVE client build 3396210 and a local IPv4 Game endpoint. The folder must be on a local drive; network shares are not supported.

The language selector changes the launcher interface between eight languages. **Reduce motion** pauses optional interface motion. Version 1.0.56 increases the small text throughout the interface; the guide also has its own **A− / A+** controls.

### Docker setup

![Docker settings showing the selected control policy and read-only setup check](screenshots/docker-settings.png)

Normally leave **Compose File** blank to use `<EveJS Root>\compose.yaml`. Leave the advanced **Compose Project Name** blank unless you need to match an existing custom project name. Choose **Managed** or **Connect only**, then use **Test Docker setup**.

The setup test checks the selected project without starting containers or initializing data. Docker Desktop must use Linux containers, the project must provide the expected Game and Market services, and published EveJS endpoints must bind to loopback. An uninitialized project can pass setup checks while still needing its normal initialization steps.

### Audio and LYRA

![Audio settings with separate music and voice controls](screenshots/audio-settings.png)

Control music and voice independently, including their volume. The title bar provides music mute and previous/next controls. The launcher can play bundled music and supported local tracks.

**LYRA** is the bundled English (UK), prerecorded voice pack for launcher events. It is separate from EVE's Aura. Use **Preview LYRA** to hear it, choose whether results are announced, and set how much music plays while LYRA speaks. Announcements run locally.

## Launcher updates and saved settings

The launcher checks GitHub Releases when automatic checks are enabled. You can also check manually in Settings. The update window shows download and installation progress, then restarts the launcher.

The updater replaces the launcher executable and its `_internal` folder. Your launcher configuration lives separately in `%APPDATA%\EveJS-Launcher`; updating the launcher does not migrate or replace your EveJS game data.

Launcher updates can keep stable servers and EVE clients running. The restarted launcher restores verified Native process ownership and client tracking, while Docker is observed afresh without restarting containers. Externally started services remain externally managed. Wait for active service, character or mod operations to finish before updating. An older launcher that still requires stopped services keeps that restriction for the one-time upgrade to this behavior.

<details>
<summary>Local files and defaults</summary>

| Item | Location or default |
| --- | --- |
| Launcher settings | `%APPDATA%\EveJS-Launcher\config.json` |
| Account profiles | `%APPDATA%\EveJS-Launcher\Profiles` |
| Launcher logs | `%APPDATA%\EveJS-Launcher\logs` |
| Client proxy | `http://127.0.0.1:26002` |
| Delay between launches | 3 seconds |
| Auto-start Game / Market | Off |
| Auto-Login Character | Off |
| Music / voice volume | 50% / 100% |
| Automatic update interval | 6 hours |

Settings are saved atomically. If the configuration is malformed, the launcher backs it up before recovering with defaults.

</details>

## Common questions

**A mod fails to install or enable. Where is the log?** Open `%APPDATA%\EveJS-Launcher\logs` in File Explorer and attach `launcher.log` after retrying the failed action. Version 1.0.68 and newer record failures even if the mod never becomes active. Search for `Mod helper` to find the mod version, action, elapsed time and `diagnostics=` folder containing the helper's `result.json`, `stdout.log` and `stderr.log` when available. Older records rotate into `launcher.log.1` through `launcher.log.3`.

**My mod is enabled, but nothing changed.** Restart Game for server-mod changes. Configure changes a mod's preferences; it does not enable the mod. Some packages apply changes when a client next starts instead. Follow the package's instructions.

**A tool is unavailable.** Check that it exists in the selected EveJS installation and that its prerequisites are met, then Refresh. Runtime and control-policy restrictions can also disable an action.

**A service is marked External.** It was started outside this launcher instance. Stop it through the process or console that owns it.

**A portrait is missing after moving EveJS.** Portraits are generated by EveJS and are separate from the game database. Transfer the generated Character images too, or let the server regenerate them.

**Can I move just the EXE?** No. Keep the extracted application folder together, including `_internal`.

## Optional DLSS5 package

[EveJS-DLSS5](https://github.com/V0nCleef/EveJS-DLSS5) is a separate optional project. It is not bundled with the launcher, and a launcher update does not install it. See that project's current package, supported client build, requirements, installation instructions, and component licences.

Compatible packages can expose their setup and removal actions on Mods. Follow the package instructions and keep its saved installation receipts and backups. Do not stack separate installations on the same physical client.

## Running from source

Python 3.11 or newer is recommended.

```text
git clone https://github.com/V0nCleef/evejs-launcher.git
cd evejs-launcher
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python main.py
```

The application uses PyQt6. Build the complete Windows application folder with `python -m PyInstaller build.spec`; distribute the entire onedir output. Match a released binary to its release tag when inspecting or rebuilding its source.

Tests live in `tests`. Guide maintenance instructions are in [the guide reference folder](docs/how-to-make-a-mod/reference/MAINTAINING.md).

## Support and licence

Use [GitHub issues](https://github.com/V0nCleef/evejs-launcher/issues) or the [EveJS Discord](https://discord.gg/HVTfKeqX3t) for support. Include the launcher version, runtime, and the relevant error. Remove private account details, passwords, and tokens from public reports.

EveJS Launcher is free and open-source software licensed under the [GNU General Public License version 3](LICENSE). You may use, copy, modify, and redistribute it, including commercially, under the GPLv3 terms. Distributed modified versions must keep the same freedoms and provide their corresponding source.

Packaged dependency licences and source links are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Each release provides its matching source through its tag and GitHub source archives.

EVE Online and EVE are registered trademarks of CCP hf. This project is not affiliated with CCP Games.
