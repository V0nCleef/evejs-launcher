# EveJS Launcher 2.0.0 validation

## Downloads

Use the Windows x64 ZIP or Linux x86-64 tarball from the [release](https://github.com/V0nCleef/evejs-launcher/releases/tag/v2.0.0). Each has a separate SHA-256 checksum. The source manifest attached to the release records the final Git commit. The repository manifest records the build inputs and archive hashes.

The archives preserve the tested binaries and their build metadata. ORBIT-LOCAL.json identifies the pre-publication build used for testing. Its release flag records how the build was made. It does not select an update channel or authorize an update.

## Checks and limits

Both packages passed nine startup and navigation checks, package inspection and local update and rollback exercises. We used disposable worlds to check Windows and Linux with Native and Docker. We tested settings and overview transfer between two pilots, station portrait uploads, and saving an appearance when a pilot requires redesign. The client checks used the game test harness with launcher code matched to the packages. We tested Docker storage separately from the in-game client sessions.

Playthrough Manager, Character Manager and Rebuild Market remain experimental. The checks cover selected workflows and versions. They do not cover every combination of saves, mods and installations. Back up Game and Market together before using these features. Keep separate backups of client settings and mod data.
