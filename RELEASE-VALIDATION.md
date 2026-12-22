# EveJS Launcher 2.1.6 validation

The Windows and Linux packages were built from the same source. The validation report and source manifest were finalized after packaging. The Windows ZIP passed its CRC check, and the Linux archive preserved the executable permission.

## Local mod updates and Lyra

The focused suites passed 263 tests on Windows and 263 on Linux under WSL2, with no skips. Tests used disposable installations and offscreen Qt windows.

| Setup | Add ZIP | Lyra alerts | Packaged startup |
| --- | --- | --- | --- |
| Windows Native | Passed | Passed | Passed |
| Windows managed Docker | Passed | Passed | Passed |
| Linux Native | Passed | Passed | Passed |
| Linux managed Docker | Passed | Passed | Passed |

The Add ZIP tests covered canceling and confirming a replacement. The Docker UI cases queried real local Docker engines with separate stopped Compose projects. Additional tests simulated failures and project changes. They covered enabled and disabled loaders, legacy folders, changed files, pending activation, rollback and recovery. The alert tests checked right-click dismissal, left-click details and new errors in the main window and a dialog.

These checks cover the launcher workflow. They did not run third-party mod code, start game services or log into the game. Local replacement is limited to standalone loaders. Settings kept inside the replaced folder need a separate backup.

## Portable update

Using local copies of the release archives, both platforms recovered from an interrupted 2.1.5 to 2.1.6 update and completed a retry. The tests verified profile and configuration preservation. Both packaged launchers opened Classic and Living Universe in Native and Docker modes and exited cleanly.

Windows used the bundled update worker with a controlled handoff. Linux interrupted startup before acknowledgement and verified the rollback relaunch.
