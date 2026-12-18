# 5. Separate settings by profile

[Start here](00-start-here.md)

**Configure** lists account profiles for the selected installation. If both scopes exist, choose profile settings first. A copied EVE client must be configured for profile and client files. Characters on the same account can share a profile.

![Demo screenshot — open to enlarge](images/profile-picker.png)

[Open full-size image](images/profile-picker.png)

## Choose the right location

- `mod` — one file in the mod package; shared by its users.
- `evejs` — a server configuration file; its path must start with `config/`.
- `profile` — private data for this mod and this profile.
- `profile_settings` — the selected profile’s actual EVE text settings. Use only known supported keys.
- `client` — the physical copied client; shared by profiles using that client.

![Demo screenshot — open to enlarge](images/storage-locations.png)

[Open full-size image](images/storage-locations.png)

Use relative paths with forward slashes and `json`, `ini` or `yaml` files. Keep server files (`mod`, `evejs`) separate from client files in each form. A profile cannot isolate a DLL installed in the shared client.

![Demo screenshot — open to enlarge](images/client-row.png)

[Open full-size image](images/client-row.png)

Set `base` to `profile` as shown below. In the quality example, save Low for A and High for B, then reopen both. The bundled `profile-options` example uses the same principle with an INI file and an intensity value.

![Demo screenshot — open to enlarge](images/profile-a.png)

[Open full-size image](images/profile-a.png)

![Demo screenshot — open to enlarge](images/profile-b.png)

[Open full-size image](images/profile-b.png)

[8. Add a helper when needed](08-helper-intro.md) · [15. Example files](15-example-files.md)

---

## Code examples

```json
{
  "id": "prefs",
  "base": "profile",
  "path": "preferences.json",
  "format": "json"
}
```
