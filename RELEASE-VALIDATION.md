# EveJS Launcher 2.1.11 validation

The installer, Sandbox and pairing checks covered both public LU releases on Windows and Linux with Native and managed Docker. LU 1.0.2 uses EveJS 261130.2 and world level 1. LU 1.0.3 uses EveJS 261223.2 and level 2. Both use EVE client 3724492.

## Migration and gameplay

We migrated copies of a played world with its matching Market to a clean 1.0.3 installation without launcher mods. We compared the pilot, wallet, skills, ship, location, portraits and Market contents before simulation. Checks included preservation of the source and integrity of the migrated databases.

| Setup | Result |
| --- | --- |
| Windows Native | Docked login, cargo, regional Market, live quote and clean stop passed. |
| Linux Native | Proton login, cargo, regional Market, live quote and clean stop passed. |
| Linux Docker Engine | Proton login, cargo, regional Market, live quote, clean shutdown and restart passed on SSD. |
| Windows Docker Desktop | The earlier gameplay run reached the station and verified cargo and Market. After the restart fix, two service restarts, stops and database checks passed. The final client login was not repeated because the Windows certificate confirmation timed out. |

Linux ran under WSL. On slower storage LU sometimes exceeded its own shutdown deadlines and exited with code 78. The launcher refused to treat this as a clean shutdown. Use fast storage for large worlds. Combat and mod compatibility were outside these checks.

## Installer and updates

Windows setup checks simulated missing folder IDs on the two release archives. They covered matching directories, mismatches and Sandbox preparation. The original reporter's filesystem was unavailable.

The focused suites passed 765 tests on Windows and 814 on Linux, with 56 and 7 skips respectively. Both packaged launchers opened in Native and Docker modes. Offline update rehearsals from 2.1.10 exercised rollback and retry with preserved profiles and settings. The archives and executable hashes matched their build records.
