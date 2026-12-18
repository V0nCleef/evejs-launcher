# 3. Add a Configure button

[Start here](00-start-here.md)

## What the player sees

**Configure** opens your mod’s settings window. The launcher builds the form from the fields and values you declare in the manifest.

![Demo mod row with the Configure button](images/configure-row.png)

[Open full-size image](images/configure-row.png)

Import `examples/mods/configure-demo` from [Example files](15-example-files.md). Choose **Configure** beside **Scan Settings Demo**. This demo saves a value. In a working mod your code reads that value and performs the scan.

![Demo screenshot — open to enlarge](images/configure-default.png)

[Open full-size image](images/configure-default.png)

## How the code becomes a screen

- Give the setting a clear name so players know what it changes.
- This example accepts whole numbers from **1 to 300**.
- It starts at **10** when the player has not saved a value yet.
- Clicking Save writes the chosen number into `preferences.json` in the mod folder.
- The mod must read that file to use the chosen number.
- A reminder explains when a server restart is needed. Saving does not restart the server.

![Demo screenshot — open to enlarge](images/control-integer.png)

[Open full-size image](images/control-integer.png)

Change **10** to **20**.

![Demo screenshot — open to enlarge](images/configure-dialog.png)

[Open full-size image](images/configure-dialog.png)

## Check the result

Click **Save**. Check that the imported mod’s `preferences.json` contains `"scanInterval": 20`.

![Demo screenshot — open to enlarge](images/saved-preferences.png)

[Open full-size image](images/saved-preferences.png)

Close and reopen Configure. It should still show **20**.

![Demo screenshot — open to enlarge](images/configure-reopened.png)

[Open full-size image](images/configure-reopened.png)

Try another value, then click **Cancel**. Reopen the form and confirm it still shows **20**.

No button? Check that the package has a valid schema-3 manifest and a valid, nonempty settings form declaration.

[Design Configure forms](03a-configure-forms.md) for mods with several related settings.

![Demo screenshot — open to enlarge](images/configure-layout-wide.png)

[Open full-size image](images/configure-layout-wide.png)

---

## Code examples

### Add the settings property

Insert this property inside the outer object of `evejs-launcher.mod.json`, with a comma between properties. The manifest uses schema 3. Its nested `settings` object uses schema 1.

```json
"settings": {
  "schemaVersion": 1,
  "files": [
    {
      "id": "prefs",
      "base": "mod",
      "path": "preferences.json",
      "format": "json"
    }
  ],
  "fields": [
    {
      "id": "scanInterval",
      "label": "Scan interval (seconds)",
      "description": "How often your mod should scan.",
      "type": "integer",
      "default": 10,
      "minimum": 1,
      "maximum": 300,
      "restart": "game_server",
      "file": "prefs",
      "key": [
        "scanInterval"
      ]
    }
  ]
}
```
