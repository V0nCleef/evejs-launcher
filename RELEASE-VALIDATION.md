# EveJS Launcher 2.1.4 validation

The Windows ZIP and Linux archive came from the same source. Only these notes and the source manifest changed afterward. We ran 413 checks on both platforms and 17 additional Windows worker checks. All passed.

| Setup | Result |
| --- | --- |
| Windows Native | Packaged Classic → Living Universe → Classic navigation and clean exit passed. |
| Windows Docker | Packaged navigation passed. Both console streams passed separately with Docker Desktop. |
| Linux Native | Packaged navigation, linked configuration directory startup and clean exit passed under WSL2. |
| Linux Docker | Packaged navigation passed. Both console streams passed separately with the WSL2 Docker daemon. |

We reproduced the blocked switch with an empty Docker folder. We replayed setup, cancellation and switching offscreen with the changed modules from each package. The replay used simulated Docker responses and isolated ports. Separate real Docker checks confirmed that active test services blocked switching, stopped containers allowed it and closing the console left both services running.

We interrupted a local 2.1.3 update during the Windows copy and before Linux startup confirmation. Both restored 2.1.3, retried successfully and preserved the test profiles and save marker. These checks used isolated installations and local archives. They did not include a new server installation or in-game login.

# EveJS Launcher 2.1.3 validation

The same 232 targeted tests passed on Windows and Linux. We used disposable worlds and isolated profiles. The Windows ZIP and Linux archive came from matching source inputs. Only the validation notes and source manifest changed afterward.

| Setup | Checks |
| --- | --- |
| Windows Native | Packaged startup, Classic and LU switching, setup choices and clean exit |
| Windows Docker | Packaged switching and exit, plus real Docker Desktop startup, stop, offline character lookup and restart using Compose 5.3.1 |
| Linux Native | Packaged startup, Classic and LU switching, setup choices and clean exit under WSL2 |
| Linux Docker | Packaged switching and exit, plus real Docker startup, stop, offline character lookup and restart using Compose 2.40.3 under WSL2 |

Both Docker runs used the launcher source with Living Universe 261219.2 and EVE build 3724492. We reproduced the reported Compose 5.7.0 label by supplying the platform digest selected by each real engine during inspection. We did not run Compose 5.7.0 itself. Game and Market restarted, their stores verified and the original client files stayed unchanged. Tests rejected unrelated images and mismatched platform metadata.

The bare Sandbox export command returned 78. The launcher's read-only path loaded the roster and character details, including with unknown version metadata. No graphical game login was part of this test.

Linux logged a Living Economy pulse still running after five seconds during shutdown. The database flush completed and the pair verified with no rejected writes observed. These checks cannot establish whether the final simulation pulse completed.

We also tested local 2.1.2 to 2.1.3 updates with the packaged code and isolated profiles. The Windows test interrupted a copy and the Linux test interrupted startup before acknowledgement. Both restored the previous installation and completed a retry with the test profiles intact. The harness supplied local archives and controlled the restart, so these checks cover recovery separately from public download discovery.

# EveJS Launcher 2.1.2 validation

We tested with isolated profiles and disposable worlds using Living Universe 261219.2, EveJS 261130.2 and EVE build 3724492. The Windows and Linux packages came from the same source. Only release validation notes and the source manifest changed afterward.

| Setup | Checks |
| --- | --- |
| Windows Native | Packaged startup, edition switching, nested Market paths and error handling |
| Windows Docker | Clean client preparation, first Game and Market startup, proxy health, shutdown, original client comparison, project conflict and settings recovery |
| Linux Native | Packaged startup, edition switching, nested Market paths, existing Linux installer Market cache verification, supervised Market startup, shutdown and restart |
| Linux Docker | Separate client preparation, first Game and Market startup, proxy health, shutdown, original client comparison, project conflict and settings recovery |

We used Docker Desktop and a separate Ubuntu WSL2 Docker daemon. The Windows test remapped three occupied loopback ports. Both fresh Docker runs used 10,000 pilots. The 231 original client files stayed unchanged. The full Docker runs preceded the settings change. Separate tests used Compose configuration and simulated stopped containers to reproduce a duplicate project, restore the original settings in the form and recheck for conflicts. The launcher still refuses shared data.

The Linux Native test used an offline build of the release's Rust Market, its Standard Market database, a synthetic Linux installer record and a private network namespace. The test excluded graphical client login and client trust. These results cover the reproduced layouts. They cannot establish the exact state of another player's installation.

We interrupted a local upgrade from 2.1.1 on both hosts. Windows restored 606 files. Linux rolled back when the candidate exited before acknowledging startup. A second attempt succeeded on each host. We verified settings, playthroughs and an unmanaged file, then opened the new builds in both runtime modes. The tests used local archives and isolated startup checks.

## Previous validation for 2.1.1

We tested the 2.1.1 fixes in disposable worlds with Living Universe 261219.2, EveJS 261130.2 and EVE build 3724492. No player saves were used.

Windows and Linux packaged launchers completed local updates from 2.1.0, including rollback after interruption and a successful retry. Both packages opened Classic, switched to Living Universe and returned to Classic in Native and managed Docker modes. The packages use the same tested source. Only release documentation and the source manifest changed afterward.

On Windows Native and both Docker hosts we started and restarted worlds with 10,000 pilots. Linux Native used 5,000 pilots to leave memory for GE-Proton. A completed pilot signed in automatically and reached a station. The client stayed connected for over three minutes. The test stopped before undocking. Docker checks covered service readiness and launch parameters without starting the EVE client.

Two Linux Docker trials missed the first Home click. A traced repeat passed. Separate tests reproduced a brief delay after roster loading. The final Home fix passed focused checks on all four setups, including switching targets mid-click. Full service runs and the broad regression suite preceded this UI adjustment. We repeated package startup, navigation and update checks on the final builds.

The edition chooser and playthrough selector preserve unavailable entries. Choosing another folder requires a recent service check. For a missing Docker project the launcher checks the local Linux engine and its containers without loading the missing Compose file. This check only permits navigation. It cannot authorize changes to saves. A busy or unverifiable engine still blocks the switch.

We reproduced the startup refusal after a read-only query on Windows and Linux. We also interrupted a test writer with a 121,232,056-byte Market transaction log. Game and Market restarted on Native and managed Docker on both systems. The last synthetic transaction survived. The tests cannot establish the contents of another player’s save. A busy database, damaged log or inconsistent world remains a reason to block startup.

The Docker Monitor checks requested a real price before and after restart. Each test checked the response and confirmed that the Monitor process and relay stopped before Market closed. The early tests used a private network. The desktop checks use loopback ports on disposable installations.

Testing on Windows reproduced WinError 6 after the setup console closed. The wizard handled stale standard handles and still refused a failed setup step. These checks used harmless PowerShell steps and left certificate trust and firewall settings alone. A real Windows directory lock cleared after two failed rename attempts. Cancellation, replacement and permanent denial preserved the original files.

Linux tests used isolated Ubuntu WSL environments with existing dependencies and shared read-only game assets. The launcher prepared a fresh client from extracted EVE files. The client reader exported 56 files using GE-Proton. Separate checks used cached records to prepare fresh worlds. The link wizard checked a real LU installer record and the 6,707-file deployment record created by LU’s updater.

Further testing exposed two startup races. Cancelling while LU was opening its store could interrupt the last initial save. A Docker character refresh could also overlap the stopped-world check. The launcher waits for initial service readiness before cancelling Game and pauses offline character exports during startup. The Docker check accepts a timestamp change on the Game index only across a verified initialization with matching contents.

A busy Living Economy simulation can still report a five-second timeout on an in-flight update. LU requests a durable checkpoint. Clean exits and database checks cannot establish whether the final simulation tick finished.

These checks do not cover the original users’ machines, enforcing SELinux, Podman, changes to Windows certificate trust or arbitrary custom market seeds. The Standard Market remains the fresh LU default.

---

# EveJS Launcher 2.1.0 validation

## Downloads

The [2.1.0 release](https://github.com/V0nCleef/evejs-launcher/releases/tag/v2.1.0) includes a Windows x64 ZIP and a Linux x86-64 tarball, each with a separate SHA-256 checksum. The attached source manifest identifies the release commit. The repository manifest lists the source files, archive hashes and executable hashes. ORBIT-LOCAL.json records the build before publication. Its release flag has no effect on update selection.

## Checks and limits

Both packaged launchers opened Classic, switched to Living Universe and returned to Classic with Native and Docker profiles in offscreen checks. We ran local 2.0.0 to 2.1.0 updates on both platforms. Windows also restored the previous installation after an interrupted copy. The Linux package started with a linked configuration directory.

We used disposable worlds and the [public Living Universe 1.0 release](https://github.com/Daghie/living-universe/releases/tag/v261219.2). Native updates from 261219.1 to 261219.2 passed on Windows and Linux. We compared 21 Market tables. Only the internal persistence ownership record changed. These were test worlds without player trading history.

Fresh Docker worlds on Windows and Linux used 5,000 pilots, client build 3724492 and locally available static data. Both built their game database, reported healthy Game and Market containers and shut down cleanly. The tests used internal networks without published ports. Windows exported client records from a test client. Linux reused a matching export. A separate Linux Docker check verified the final read-only and SELinux mount flags. We did not test enforcing SELinux or Podman. Docker update previews covered 261219.1 to 261219.2. The full Docker update and volume-copy checks used earlier LU packages.

Playthrough Manager, Character Manager and market rebuilds remain experimental. Tests cover selected saves, clients and workflows. Back up Game and Market together, and keep separate backups of client settings and mod data.
