from threading import RLock
from pathlib import Path
from tqdm import tqdm
import signal
import time
import os

tqdm.set_lock(RLock())

DEBUG = os.environ.get('ISOCHRONE_DEBUG') == '1'
_PROGRESS_SIGNALED = False

def debug(*args, **kwargs): # prints logs
    if DEBUG:
        kwargs.setdefault('flush', True)
        print(*args, **kwargs)

def install_silent_exit():
    def exit_now(*_args):
        os._exit(130)

    signal.signal(signal.SIGINT, exit_now)
    signal.signal(signal.SIGTERM, exit_now)

def progress(iterable=None, total=None, desc=None, unit='it'):
    """Retourne une barre tqdm  et gère le spinner
    """
    global _PROGRESS_SIGNALED
    marker = os.environ.get('ISOCHRONE_PROGRESS_MARKER')
    if marker and not _PROGRESS_SIGNALED:
        _PROGRESS_SIGNALED = True
        marker_path = Path(marker)
        marker_path.touch()
        deadline = time.monotonic() + 2
        while marker_path.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
    return tqdm(iterable, total=total, desc=desc, disable=DEBUG, leave=True, ncols=80, unit=unit)
