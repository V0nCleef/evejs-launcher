# 11. Integrate server source files

[Start here](00-start-here.md)

## What the player sees

A source integration can have its own Mods row, toggle and Configure form. A packaged overlay starts disabled. Enabling runs its declared installer before recording the enabled state; disabling or removing runs cleanup. Undo restores it disabled.

![Demo screenshot — open to enlarge](images/source-row.png)

[Open full-size image](images/source-row.png)

## Start from a working example

Extract `source-overlay-demo` from [Example files](15-example-files.md). Stop your disposable server. Copy `example-source.js` to `server/launcher-overlay-demo.js` only if that file does not exist. Import the package, configure one region, enable it and compare the file. Disable it and verify the original text returns. The test file has no gameplay effect.

![Demo screenshot — open to enlarge](images/source-options.png)

[Open full-size image](images/source-options.png)

An existing source patch can use on/off value in a settings file instead. The mod must check its enabled flag before creating entities, timers or other effects. [1. Make your first package](01-first-mod.md).

![Demo screenshot — open to enlarge](images/source-files.png)

[Open full-size image](images/source-files.png)
