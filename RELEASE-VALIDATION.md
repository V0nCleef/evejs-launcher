# EveJS Launcher 2.1.5 validation

The Windows and Linux packages use the same source. The release archives retain the tested executables and include the final changelog heading. The source manifest and this report were finalized after packaging.

## Portable update

We used the packaged 2.1.4 and 2.1.5 launchers with disposable installations and local copies of the archives. Both platforms recovered from an interrupted update, then completed the retry. Existing configuration and account profiles survived rollback and upgrade. Both updated packages opened Classic and Living Universe in Native and Docker modes and exited cleanly.

The Windows test exercised the bundled update worker with a controlled handoff. The Linux test interrupted startup before acknowledgement and verified the rollback relaunch. Linux ran under WSL2. These rehearsals used local archives in place of the network download.

## Game and Market

The full client checks used launcher source and separate test worlds. They included real EVE client logins and stopped database checks. The regression suites passed 478 tests on Windows and 493 on Linux. Two Windows-specific cases were skipped on Linux and covered on Windows.

| Setup | Result |
| --- | --- |
| Windows Native | Market shutdown passed with the inherited Ctrl+C issue reproduced separately. A test pilot reached station for 77 seconds on retry. Both services exited cleanly and the certificate store was restored. |
| Windows Docker | Verified trust for the selected client, restarted the stack, stayed docked for 77 seconds and verified both stores after shutdown. The original Windows trust list was restored. |
| Linux Native | Proton login stayed docked for 182 seconds. Certificate checks passed before and after login. Game and Market exited cleanly on both stops. |
| Linux Docker | Proton login stayed docked for 78 seconds. Shutdown and the stopped Game and Market checks passed. |

## Limitations

A Windows Native login stalled in a deeply nested test profile. The retry used a fresh, shorter profile path with the same world, client and pilot. The cause remains unconfirmed. Linux logged some refused connections during isolated tests, including a request for achievement content on Docker. The pilots stayed connected.

The launcher now explains an expired Living Universe backup lease. Living Universe controls lease renewal and backup duration. The launcher leaves those safeguards in place.
