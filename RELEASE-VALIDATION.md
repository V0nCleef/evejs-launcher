# EveJS Launcher 2.1.12 validation

## Living Universe updates

We migrated disposable copies of a played LU 1.0.2 world (261223.1) and its matching Market to LU 1.0.3 (261229.3). The original remained separate. The migration comparison included 810 orders, 19,842 market types, 815,042 stock rows and 603 fill receipts. We checked the pilot, wallet, skills, ship, location and portraits. Live market counts can change when simulation resumes.

| Setup | Gameplay and data checks |
| --- | --- |
| Windows Native | NPC readiness, docked login, Market quote, first-start confirmation and both database integrity checks passed. |
| Windows Docker Desktop | Docked login, gateway, Market quote, shutdown, Game and Market pair and integrity checks passed. |
| Linux Native | Proton showed the docked station. Market was available, both services exited cleanly and both database checks passed. |
| Linux Docker Engine | The server confirmed the Proton client was docked for 106 seconds. Gateway, Market, pairing and integrity checks passed. The final client capture was black, so we could not verify the rendered hangar. |

Linux ran under WSL. Linux Docker used 10,000 pilots. The 15,000-pilot setting was checked separately. Windows Native logged a corporation receipt warning and drained its persistence queue. Windows Docker reported a pending economy pulse at shutdown and completed the final flush with no rejected writes. These runs did not qualify every third-party mod.

## Packaged interface and launcher upgrade

Fourteen offscreen workflows used Qt and modules from the packaged executables. They covered a single world, two selected worlds alongside a current one, cancellation during download and retry on all four setups, plus pending Native first-start recovery on each OS. The multi-world test used one download and checked that Classic and the unselected world stayed unchanged. Release feeds, services and migration work used fixtures for these interface checks. We ran gameplay and real migrations separately.

Both packaged launchers opened and exited in Native and Docker modes. Isolated upgrades from 2.1.11 exercised interrupted installation, rollback, retry and successful startup. Both preserved the baseline profiles, settings and neighboring file. Archive members, executable hashes and bundled versions passed verification.

The focused regression suites passed 295 tests on Windows and 294 on Linux. Linux skipped one Windows-only junction test.
