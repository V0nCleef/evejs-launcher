# EveJS Launcher 2.1.15 verification

## In-game checks

We logged into Living Universe with EVE client build 3724492, opened Achievements, selected Industry and inspected Calm Down Miner. All tests used disposable installations.

| Setup | Test world | Achievement score | Mining progress |
| --- | --- | ---: | ---: |
| Linux Native | Windows save transferred to LU 1.0.2 | 1,120 | 715,318 / 2,500,000 |
| Linux managed Docker | Windows save migrated to LU 1.0.3 | 1,120 | 715,318 / 2,500,000 |
| Windows Native | Fresh pilot on LU 1.0.3 | 0 | 0 / 2,500,000 |
| Windows managed Docker | Windows save migrated to LU 1.0.3 | 1,120 | 715,318 / 2,500,000 |

The Linux Native test reproduced the panel failure on 2.1.14. The saved progress matched the working panel on 2.1.15. Linux ran under WSL with GE-Proton11-11 and software rendering. The Native comparison disabled NPC pilots, Living Economy and Living Conflict on the test copy. Both Docker tests ran the simulation. Industry could take about a minute to populate on the busy world.

Windows Docker logged a Living Economy pulse that exceeded the five-second wait at shutdown. LU checkpointed without waiting for it and completed its save. Both Docker setups passed the Game and Market integrity checks after logout. We verified removal of the temporary Windows test certificates.

## Package and updater checks

Gameplay used the launcher source. The Linux package contains the same Proton component used in the in-game tests. Both packaged launchers passed offscreen startup, edition switching and exit checks for Native and Docker.

Local package tests exercised the 2.1.14 to 2.1.15 update on both operating systems. We interrupted startup, verified rollback, retried and checked that the launcher settings and playthrough profiles survived. These tests used local archives and isolated settings.
