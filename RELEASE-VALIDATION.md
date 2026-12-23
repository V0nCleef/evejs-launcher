# EveJS Launcher 2.1.7 validation

## Expanded Classic preview · release on hold

Fresh-start regression checks exercise Playthrough Manager and Add for both editions, including mixed profiles, cancellation and pending LU setup. These exercise the UI up to the installer or Classic creation dialog. A fresh start must preserve the previous playthrough.

The direct Docker Market test must run under an init process, as the release image does with tini. A bare Market process running as PID 1 ignored normal termination and Docker killed it after the grace period. Check for a separate Market PID, elapsed stop time, exit code, restart persistence and SQLite integrity. A forced exit (137) fails the test.

The local preview adds EveJS Classic 261223.2. Both packaged launchers opened and closed in Native and Docker modes. The supplied ZIP passed both layout checks on Windows and Linux under WSL2. A disposable Windows Native copy started Game and Market together with AutoMining 1.2.46 and the local Buyers 0.1.41 candidate, then stopped both and passed database checks.

The Classic Docker upgrade check uses a stopped launcher-created 261130.2 project, a verified backup and the original 261223.2 ZIP. Verify Game and Market health before updating, after updating and again after a cold restart. Check the running Game version, retained project and volumes, paired archive and both databases. A successful ZIP check alone cannot establish that the services will start. On Linux, check the bind-mounted settings with a different host and container user ID.

Both Docker engines passed startup after upgrading and after a cold restart. The Native checks used disposable worlds. Windows reached a station with five server mods loaded. After a normal close request timed out, the test client needed separate cleanup. Linux Native upgraded Classic from 261130.2 to 261223.2 and logged in through GE-Proton with AutoMining 1.2.46 and NPC Market Buyers 0.1.41. A fresh Classic client originally failed to open the manifest. Repeating the copy with the complete client setup resolved that failure.

On Linux Native, interrupting a restore after the directory exchange returned the complete upgraded world. A successful restore then reproduced the pre-upgrade installation and kept the upgraded copy. Verification covered program and data fingerprints and SQLite integrity. This exercise used the launcher maintenance code. It did not simulate power loss.

The earlier results below cover AutoMining on the previous host. The new login checks do not establish live mining, order settlement or Docker gameplay. Buyers 0.1.40 is incompatible with Classic 261223.2. Coordinate availability of a compatible Buyers package before publication.

## AutoMining 1.2.43 to 1.2.46

All 16 upgrade cases passed. Each row covers Classic and Living Universe, starting with AutoMining enabled and disabled on each edition.

| Launcher environment | Upgrade cases | Activate and toggle after update | Packaged startup |
| --- | --- | --- | --- |
| Windows Native | 4/4 | Passed | Passed |
| Windows Docker Desktop | 4/4 | Passed | Passed |
| Linux Native under WSL2 | 4/4 | Passed | Passed |
| Linux Docker Engine under WSL2 | 4/4 | Passed | Passed |

The tests used the published mod archives with local release metadata and disposable settings. The launcher preserved the selected state, checked the pending restart record, and left the test player settings and game markers intact. Additional tests rejected mixed and unreadable files and verified recovery after interrupting a disabled update.

The Docker cases used two independent engines and real Compose projects. Each update was refused while services were running and accepted after they stopped. Network-isolated test containers stood in for Game and Market. After restarting, the server container received the updated files and the selected edition's mining runtime. Each run checked 266 file hashes, loaded AutoMining, exercised its helper, and passed 130 mod tests, four warp cases and 12 manual recall cases. These checks cover mod updates and activation. Full game servers and player login were outside this test.

## Launcher update and recovery

Both packages came from the same source. The packaged launchers opened both editions in Native and Docker modes and closed cleanly. The Windows ZIP passed its CRC check and the Linux archive retained executable permissions.

Using local archives, the Windows update worker recovered from an interrupted copy. The Linux updater recovered when the new process exited before acknowledging startup. Both retried successfully from 2.1.6 to 2.1.7 and preserved the test profiles and configuration.

## Additional filesystem checks

Two unrelated Windows Docker override tests required symbolic link privileges unavailable on the test account. Those cases passed on Linux. Five Windows directory redirection checks passed using NTFS junctions, including the Docker override parent folder.
