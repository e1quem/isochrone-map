from threading import RLock
from tqdm import tqdm
import signal
import os

tqdm.set_lock(RLock())

DEBUG = os.environ.get('ISOCHRONE_DEBUG') == '1'

def debug(*args, **kwargs):
    if DEBUG:
        kwargs.setdefault('flush', True)
        print(*args, **kwargs)

def install_silent_exit():
    def exit_now(*_args):
        os._exit(130)

    signal.signal(signal.SIGINT, exit_now)
    signal.signal(signal.SIGTERM, exit_now)

def progress(iterable=None, total=None, desc=None, unit='it'):
    return tqdm(iterable, total=total, desc=desc, disable=DEBUG, leave=True, ncols=80, unit=unit)
