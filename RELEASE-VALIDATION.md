# EveJS Launcher 2.1.16 verification

## Linking existing Living Universe worlds

Windows and Linux tests exercised the existing-world dialog, configuration save and reload. Native installations retained their Game and Market files. On both Docker engines, stopped and healthy local Compose projects linked as Connect-only without replacing the containers. Tests also covered a mismatched project folder, changed storage identity and missing Market database. The launcher checks database headers when both services are healthy.

## In-game checks

We used disposable copies of a paired save and Market with LU 1.0.3 (261229.3) and EVE client build 3724492. Windows ran Docker Desktop. Linux ran Docker Engine under WSL2 with Proton. Both used the same saved pilot in two different Compose layouts.

| Setup | Existing project | Login | Market stations quoting Tritanium |
| --- | --- | --- | ---: |
| Windows Docker | Launcher Compose | Docked | 814 |
| Windows Docker | Original LU Compose | Docked | 815 |
| Linux Docker | Launcher Compose | Docked | 815 |
| Linux Docker | Original LU Compose | Docked | 809 |

All five saved characters across three accounts appeared in the launcher. After logout we checked the selected pilot's wallet balances, ship and location, the world identity, the skill row count and all character account assignments. All 810 original order IDs and 603 trade receipt keys remained. Database checks passed. The Market tests queried live prices without placing orders. Simulated stock changed during play.

## Observations and limits

The Windows stock fixture initially lacked the certificate tooling. Restoring the dependency from the prepared test setup allowed the normal certificate check to pass. In one Windows session the client logged an Achievements badge error. It did not repeat in the stock Compose session. On both platforms LU sometimes checkpointed while an economy calculation was still running. Shutdown finished with no rejected writes reported. These checks cover login and save retention, not every background simulation step.

## Packages and updates

Gameplay used launcher source. Both packaged launchers passed offscreen startup, switching between Classic and Living Universe, and shutdown checks in Native and Docker modes. Local update tests exercised rollback and retry from 2.1.15 to 2.1.16 on both platforms using isolated settings and the release archives.
