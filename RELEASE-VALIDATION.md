# EveJS Launcher 2.1.0 validation

## Downloads

The [2.1.0 release](https://github.com/V0nCleef/evejs-launcher/releases/tag/v2.1.0) includes a Windows x64 ZIP and a Linux x86-64 tarball, each with a separate SHA-256 checksum. The attached source manifest identifies the release commit. The repository manifest lists the source files, archive hashes and executable hashes. ORBIT-LOCAL.json records the build before publication. Its release flag has no effect on update selection.

## Checks and limits

Both packaged launchers opened Classic, switched to Living Universe and returned to Classic with Native and Docker profiles in offscreen checks. We ran local 2.0.0 to 2.1.0 updates on both platforms. Windows also restored the previous installation after an interrupted copy. The Linux package started with a linked configuration directory.

We used disposable worlds and the [public Living Universe 1.0 release](https://github.com/Daghie/living-universe/releases/tag/v261219.2). Native updates from 261219.1 to 261219.2 passed on Windows and Linux. We compared 21 Market tables. Only the internal persistence ownership record changed. These were test worlds without player trading history.

Fresh Docker worlds on Windows and Linux used 5,000 pilots, client build 3724492 and locally available static data. Both built their game database, reported healthy Game and Market containers and shut down cleanly. The tests used internal networks without published ports. Windows exported client records from a test client. Linux reused a matching export. A separate Linux Docker check verified the final read-only and SELinux mount flags. We did not test enforcing SELinux or Podman. Docker update previews covered 261219.1 to 261219.2. The full Docker update and volume-copy checks used earlier LU packages.

Playthrough Manager, Character Manager and market rebuilds remain experimental. Tests cover selected saves, clients and workflows. Back up Game and Market together, and keep separate backups of client settings and mod data.
