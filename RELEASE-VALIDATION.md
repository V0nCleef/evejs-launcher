# EveJS Launcher 2.1.13 verification

## What we tested

| Setup | Checks |
| --- | --- |
| Windows Native | LU 1.0.2 to 1.0.3 migration with the Windows setup and Market build, character selection, settings, chat and gateway |
| Windows managed Docker | Windows Compose configuration, storage identity, profile recovery, chat and gateway |
| Linux Native | LU 1.0.2 to 1.0.3 migration with the Linux Market build, character selection, Proton settings, chat and gateway |
| Linux managed Docker | Linux Compose configuration, storage identity, profile recovery, Proton settings, chat and gateway |

We tested both packages in isolated installations. Each executable opened Classic and Living Universe in both backend modes with the interface running offscreen. We interrupted a local launcher update from 2.1.12, checked recovery and repeated it successfully on each OS. Settings, profiles and the test save survived.

- **World migration.** The official Native tools moved a disposable world from LU 261223.1 to 261229.3 on each OS. We checked the world ID, data level change, database integrity and settings. The contents of all 20 Market tables matched across the move, covering 927,547 rows. Input copies stayed intact.
- **Chat.** We reproduced the certificate failure with EVE build 3724492's SSL library on Windows and under GE-Proton 11-11. The tests used two temporary issuers with the same name, a 140-certificate bundle and isolated chat and gateway endpoints. We checked both client bundles after switching worlds and switching back. Certificate verification stayed enabled.
- **Profiles.** We exercised character selection, shared and individual settings, rollback and recovery with a matching transfer record. The launcher refused mismatched accounts, clients and storage. Multi-account tests used a simulated client start.
- **Docker.** We installed both official LU packages into disposable folders and validated their Compose configurations with each platform's Compose tool. Both builds used an isolated Linux Docker engine for Node TLS checks and a round trip between two real test volumes. The test containers published no ports.
- **Setup and updater.** We tested folder choices, one and multiple playthroughs, cancellation, retry and recovery using simulated update operations in the packaged interface. Startup, installer and profile regression runs covered 1,418 distinct cases across the two operating systems.

These checks used the actual client TLS library and isolated test services. This release run did not include a full in-game login, live gameplay or a full Docker world migration.
