# AnkiWeb listing

Values for the upload form: sign in at <https://ankiweb.net/shared/addons> and click **Upload**.

| Field | Value |
|---|---|
| File | `dist/anki_remote.ankiaddon` (run `python scripts/build.py` first) |
| Title | Anki Remote: phone remote over Tailscale |
| Support page | https://github.com/m6lvink/Anki-Remote/issues |
| Tags | remote phone mobile tailscale review hands-free |
| Supported versions | 25.02 and newer (`min_point_version` 250200 in `addon/manifest.json`) |
| Description | Paste the contents of `description.html` |

The description loads its screenshots from the GitHub Pages site, so turn Pages on (see the README) before or right after uploading.

## Updating

1. Bump `human_version` in `addon/manifest.json`.
2. `python scripts/build.py`
3. On your AnkiWeb add-on page, choose **Update** and pick the new `.ankiaddon`. Users get it through **Tools › Add-ons › Check for Updates**. Their pairing key in `user_files/` is kept.

## Package rules (already handled by `scripts/build.py`)

- The zip holds the add-on's files at its root (`__init__.py`, `manifest.json`, `web/`, ...), not inside a folder.
- No `__pycache__` folders, `.pyc` files, `meta.json` or `user_files/`.
- The file name ends in `.ankiaddon`.
