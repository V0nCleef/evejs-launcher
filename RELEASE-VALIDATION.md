# EveJS Launcher 2.1.9 validation

The Windows and Linux packages opened in Native and Docker modes and switched between Classic and Living Universe. Disposable upgrades from 2.1.8 exercised rollback and retry. Both preserved the selected playthrough, both installation entries, preferences, a sample save and an unmanaged file. Windows used the bundled updater worker in a harness. Linux used the bundled agent with an interrupted restart before acknowledgement.

Eight in-game restart checks on Windows and Linux covered Classic Native and Living Universe Docker. With Shader Quality set to High, anti-aliasing persisted at Medium with separate settings and Low with shared settings. These checks used the same graphics code as the packages. EVE build 3724492 disables anti-aliasing at startup with Low or Medium shaders.

Separate installation tests used disposable public Living Universe 261219.2 worlds with cached inputs and client build 3724492. Game and Market started and stopped on Windows and Linux with Native and Docker. Stopped databases verified. Living Universe reported an unfinished economy calculation at its shutdown checkpoint. The checks do not establish whether that calculation persisted.

Windows copy checks covered a temporary lock and a destination in a path containing spaces. The source client stayed unchanged. The reported failure on the original drive was not independently reproduced. The Windows Docker test runner refused to remove a client after setup created a lock file. A separate control reproduced the lock, verified the certificate changes and confirmed cleanup. Linux Docker failure messages were checked separately.

The focused suites passed 220 checks on Windows and 269 on Linux. Upgrade and rollback checks used local archives and isolated settings. No played world was used.
