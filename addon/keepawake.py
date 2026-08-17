"""Keep the desktop display awake while a phone is connected."""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Optional

ES_CONTINUOUS = 0x80000000
ES_DISPLAY_REQUIRED = 0x00000002


class KeepAwake:
    def __init__(self) -> None:
        self._on = False
        self._proc: Optional[subprocess.Popen] = None

    def set(self, on: bool) -> None:
        if on == self._on:
            return
        self._on = on
        if sys.platform == "win32":
            import ctypes

            flags = ES_CONTINUOUS | (ES_DISPLAY_REQUIRED if on else 0)
            ctypes.windll.kernel32.SetThreadExecutionState(flags)
        elif sys.platform == "darwin":
            if on:
                # -w ties caffeinate to Anki's lifetime, so it can't outlive a crash.
                self._proc = subprocess.Popen(["caffeinate", "-d", "-w", str(os.getpid())])
            elif self._proc:
                self._proc.terminate()
                self._proc = None
        # ponytail: Linux has no single standard API (systemd-inhibit/xdg-screensaver); add if asked.
