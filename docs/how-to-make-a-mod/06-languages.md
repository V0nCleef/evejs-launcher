# 6. Translate setting labels

[Start here](00-start-here.md)

## What the player sees

An English player sees **Quality**. A Dutch player sees **Kwaliteit**. Both edit the same setting and save the same value.

![Demo screenshot — open to enlarge](images/language-en.png)

[Open full-size image](images/language-en.png)

![Demo screenshot — open to enlarge](images/language-nl.png)

[Open full-size image](images/language-nl.png)

Replace the choice field’s `label` with the map below. A locale map needs `en` as its fallback. You can also translate `description`, `group` and each `choices[].label`. The launcher displays a plain string as supplied.

Keep `id`, `file`, `path`, `key` and the stored `value` unchanged. The displayed choice can change from High to Hoog while the file still contains `"high"`.

![Demo screenshot — open to enlarge](images/language-value.png)

[Open full-size image](images/language-value.png)

## Check it

Change the launcher language, reopen Configure, and check the labels. Change a value and confirm the saved keys are unchanged. The language selector in this guide changes only the guide; it does not change the launcher’s language or your mod settings.

[4. Choose form controls](04-controls.md)

---

## Code examples

```json
"label": {
  "en": "Quality",
  "nl": "Kwaliteit",
  "fr": "Qualité",
  "de": "Qualität",
  "ru": "Качество",
  "zh_CN": "质量",
  "ja": "品質",
  "ko": "품질"
}
```
