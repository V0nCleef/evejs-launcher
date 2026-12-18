# Build an EveJS mod

[Start here](00-start-here.md) or open **Mods → Make a mod** in the launcher.
For your first run, export the examples from [chapter 15](15-example-files.md),
unpack the ZIP outside the server's mods folder and import `examples/mods/hello-loader`
into a disposable installation. Check the Game log with the loader enabled, then
disable it and repeat. Keep your played saves out of the test.

## Chapters

- [1. Make your first package](01-first-mod.md)
- [2. Enable and restart](02-activation.md)
- [3. Add a Configure button](03-configure.md)
- [3a. Design Configure forms](03a-configure-forms.md)
- [4. Choose form controls](04-controls.md)
- [5. Separate settings by profile](05-profiles.md)
- [6. Translate setting labels](06-languages.md)
- [7. Offer mod updates](07-mod-updates.md)
- [8. Add a helper when needed](08-helper-intro.md)
- [9. Remove and recover](09-removal.md)
- [10. Dependencies and load order](10-dependencies.md)
- [11. Integrate server source files](11-source-integration.md)
- [12. Support client file mods](12-client-files.md)
- [13. React to client start and exit](13-client-events.md)
- [14. Publish a mod update](14-publish-update.md)
- [15. Example files](15-example-files.md)
- [16. Add an in-game settings window](16-ingame-settings.md)
- [17. Share an in-game Mods menu](17-shared-menu.md)
- [18. Keep mods working through EveJS updates](18-evejs-upgrades.md)
- [19. Portable Docker mods and safe ordering](19-portable-docker.md)

## Using the guide

Choose the guide language independently of the launcher. Open screenshots for a
closer look. Code samples at the end of each chapter keep their original field names.
**Hand off to your AI** copies the current chapter and supporting material to your
clipboard. Review the text before sharing it.

The [technical reference](reference/) covers the exact contracts for package authors.
Test every runtime you declare. Connect-only Docker cannot change installed mods.
