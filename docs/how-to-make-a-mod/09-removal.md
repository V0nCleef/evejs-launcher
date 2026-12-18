# 9. Remove and recover

[Start here](00-start-here.md)

## What the player sees

Disabling a mod changes whether it should run; it keeps the package. Removing a launcher-owned local package moves it out of the active mod folder into recoverable storage. **Undo Removal** can bring it back.

![Demo screenshot — open to enlarge](images/remove-confirm.png)

[Open full-size image](images/remove-confirm.png)

**EXTERNAL** means the launcher has no verified removal provider. Use **Register mods here** only for a copied or moved installation with existing records. It cannot claim an arbitrary folder. Keep the original files and registration backup.

## What the author provides

An ordinary local package uses the launcher’s package management. A mod that installs client binaries or changes source files also needs its own verified cleanup and recovery logic. A manifest alone does not make those changes reversible.

![Demo screenshot — open to enlarge](images/client-receipt.png)

[Open full-size image](images/client-receipt.png)

## Check it in a disposable installation

In a disposable installation, change a setting and note its value. Disable the mod, apply the change and check that its effect has stopped. Stop Game before removing the package.

![Demo screenshot — open to enlarge](images/settings-enabled.png)

[Open full-size image](images/settings-enabled.png)

![Demo screenshot — open to enlarge](images/loader-disabled.png)

[Open full-size image](images/loader-disabled.png)

Remove the package. Use **Undo Removal** and select the original folder. Check the restored preferences, switch and unrelated mods before enabling it again. If the destination is occupied or the archive changed, keep both copies for review.

![Demo screenshot — open to enlarge](images/undo-removal.png)

[Open full-size image](images/undo-removal.png)

![Demo screenshot — open to enlarge](images/restored-mod.png)

[Open full-size image](images/restored-mod.png)

Shared settings should use owned key contributions. On removal, the launcher can remove your contribution without deleting another mod’s unrelated keys.

![Demo screenshot — open to enlarge](images/owned-settings.png)

[Open full-size image](images/owned-settings.png)

Use **Review repair** for duplicate ownership records and **Review missing mods** for missing folders. Check the preview and keep the backup. For an interrupted move use **Recover Interrupted Operation**. For a failed version replacement use **Recover mod update** in the original installation.

[11. Integrate server source files](11-source-integration.md) · [12. Support client file mods](12-client-files.md) · [7. Offer mod updates](07-mod-updates.md)
