# EveJS Launcher 2.1.10 validation

The Windows setup test reproduced the Classic conflict message from 2.1.9 by simulating missing path-based folder IDs. The new check accepted the separate Living Universe TQ and blocked the original Classic client. The reported PC's file IDs were unavailable.

In the Windows Native wizard, the automatic file check passed after copying. Keeping and reopening the client preserved all 231 files. A separate recovery test used the 2.1.9 copy and cancel code. It verified that temporarily renaming the new client folder before cancellation and restoring its name afterwards preserved the TQ contents and shared ResFiles link. Setup accepted that existing folder. Discarding the staged server left the client intact.

Windows Docker client validation accepted both copies. On Linux, Native and Docker client checks accepted an existing TQ with a separate Proton profile and shared read-only assets. The focused suites passed 242 tests on Windows and 245 on Linux, with 14 and 2 skips respectively. These checks covered the installer and client validation. They did not start game servers or Docker containers.

Both packaged launchers opened in Native and Docker modes and switched between Classic and Living Universe. Offline upgrade rehearsals from 2.1.9 covered interruption, rollback and retry. Settings, profiles and a sample save survived both paths. The Windows test used the bundled worker in a harness. The Linux test used the bundled agent with an interrupted restart before acknowledgement. A repeat check waited for the old Linux launcher to finish writing its first-start preferences before comparing files.
