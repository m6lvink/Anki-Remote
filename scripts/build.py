"""Package addon/ into dist/anki_remote.ankiaddon (a zip Anki installs from file)."""

import os
import zipfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SRC = os.path.join(ROOT, "addon")
OUT = os.path.join(ROOT, "dist", "anki_remote.ankiaddon")
SKIP_DIRS = {"__pycache__", "user_files"}
SKIP_FILES = {"meta.json"}


def build() -> str:
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for folder, dirs, files in os.walk(SRC):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for name in sorted(files):
                if name in SKIP_FILES or name.endswith(".pyc"):
                    continue
                path = os.path.join(folder, name)
                z.write(path, os.path.relpath(path, SRC).replace(os.sep, "/"))
    return OUT


if __name__ == "__main__":
    out = build()
    with zipfile.ZipFile(out) as z:
        print(f"{out}: {len(z.namelist())} files, {os.path.getsize(out) // 1024} KB")
