# EveJS Launcher 2.1.8 validation

The Windows and Linux packages opened in Native and Docker modes and switched between Classic and Living Universe. Disposable upgrades from 2.1.7 exercised rollback, retry and profile preservation. The Windows check ran the packaged updater worker in a harness. The Linux check interrupted startup before acknowledgement and verified the rollback relaunch.

The mod checks exercised AutoMining 1.2.46 to 1.2.47, both enabled and disabled, on Classic 261223.2 and Living Universe 261223.1 server inputs. All eight cases on each operating system passed. The managed cases used Docker Desktop and a separate Linux engine, with networkless Compose fixtures. Each checked refusal while running, update when stopped, activation state, retained settings, helper actions and loader behavior inside a container. Native rollback after interruption and the previous Classic 261130.2 inputs were checked separately.

The focused launcher suites passed 252 tests on Windows and 251 on Linux. A PowerShell example runs only on Windows. The author guide was regenerated and checked.

These checks used local release metadata and isolated test data. They did not exercise a live character, a full mining session or changes to a played world. A successful file check confirms a match with the author’s declared inputs. It cannot certify third-party code or guarantee that a running container uses those files.
