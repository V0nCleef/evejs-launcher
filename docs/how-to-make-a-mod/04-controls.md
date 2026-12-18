# 4. Choose form controls

[Start here](00-start-here.md)

## What each type looks like

| `type` | Player sees | Example |
| --- | --- | --- |
| `boolean` | On/off switch | Show hints |
| `integer` | Whole-number input | 10 seconds |
| `number` | Decimal-number input | 0.5 strength |
| `string` | Text box | A profile label |
| `choice` | Drop-down list | Low / High |

![Real settings controls with fictional example values](images/controls.png)

[Open full-size image](images/controls.png)

Each field needs a unique `id`, a `default` of the declared type and its own file/key pair. Set `minimum`, `maximum` and `step` for numbers, or `maxLength` for text. For an on/off switch stored as 0 or 1 use `"storage": "numeric_boolean"` with a Boolean default.

![Demo screenshot — open to enlarge](images/control-boolean.png)

[Open full-size image](images/control-boolean.png)

![Demo screenshot — open to enlarge](images/control-integer.png)

[Open full-size image](images/control-integer.png)

![Demo screenshot — open to enlarge](images/control-number.png)

[Open full-size image](images/control-number.png)

![Demo screenshot — open to enlarge](images/control-string.png)

[Open full-size image](images/control-string.png)

## A drop-down example

Add the example to `settings.fields` in [Configure](03-configure.md). Keep the file ID `prefs`. The two options store `"low"` or `"high"`. Check that the default matches one choice exactly, including its type.

![Demo screenshot — open to enlarge](images/control-choice.png)

[Open full-size image](images/control-choice.png)

Group related fields with `group`. Reveal `"advanced": true` fields before searching. Search appears at eight fields in the current form and matches visible labels, descriptions, groups and section titles.

![Demo screenshot — open to enlarge](images/advanced-hidden.png)

[Open full-size image](images/advanced-hidden.png)

![Demo screenshot — open to enlarge](images/advanced-shown.png)

[Open full-size image](images/advanced-shown.png)

![Demo screenshot — open to enlarge](images/advanced-search.png)

[Open full-size image](images/advanced-search.png)

[3a. Design Configure forms](03a-configure-forms.md) · [6. Translate setting labels](06-languages.md)

---

## Code examples

```json
{
  "id": "quality",
  "label": "Quality",
  "type": "choice",
  "default": "high",
  "choices": [
    {
      "value": "low",
      "label": "Low"
    },
    {
      "value": "high",
      "label": "High"
    }
  ],
  "file": "prefs",
  "key": [
    "quality"
  ]
}
```
