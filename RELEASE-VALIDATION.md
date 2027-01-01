# EveJS Launcher 2.1.14 verification

We tested fresh Living Universe 1.0.3 installations with EveJS 261223.2 and EVE client build 3724492. Each test used a separate world, settings and writable client copy. All four installations built new game data and started Game and Market.

| Setup | Checks that passed |
| --- | --- |
| Windows Native | Server and Market build, official client configuration, certificate trust, Home startup, LU Monitor market query, clean shutdown and both SQLite integrity checks |
| Windows managed Docker | Fresh data volume, container health, certificate enrollment and recheck, clean shutdown and verification of the stopped stores |
| Linux Native | Installer error and retry, separate Proton settings, dependencies and Market build, registration, Home startup, TLS checks and clean shutdown |
| Linux managed Docker | Fresh data volume, separate Proton settings, container health, loopback ports, read-only client records, shutdown and verification of the stopped stores |

## Download checks

We compared the downloader code inside both Linux packages on the same isolated HTTPS fixture. Version 2.1.13 reproduced an unknown issuer error. Version 2.1.14 succeeded with the trusted host CA and with a custom CA. A wrong hostname and an untrusted issuer still failed.

Linux Native setup retried the full CCP archive from an HTTPS test mirror in the same wizard. Its checksum matched the expected file and a direct download from CCP. Windows and Docker used the verified cached archive. Regression tests also covered the shared Classic download path.

## Scope

Linux ran on Ubuntu under WSL. We did not test CachyOS directly. The fresh installation checks used the launcher source and official setup tools, with Windows Native setup split into server and client phases. Linux Docker logged a slow economy pulse at shutdown, completed its save and passed the stopped-store check. A Windows Docker test cleanup initially stopped on a launcher lock file. The isolated cleanup was verified separately.

The packaged apps passed offscreen Native and Docker startup checks. Local 2.1.13 to 2.1.14 update tests covered interrupted startup, rollback, retry and profile preservation on both operating systems. We did not perform a full in-game login or migrate a played world in this run.
