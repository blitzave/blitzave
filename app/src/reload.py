"""The development app's new engine (dev.rs). Not in the app people install."""

import importlib
import sys


def newest():
    """The engine's code as it is on disk now: its host module, imported again. If the new
    code can't be imported, the old modules go back and the error goes on up."""
    old = {name: sys.modules.pop(name) for name in ours()}
    importlib.invalidate_caches()
    try:
        return importlib.import_module("blitzave.host")
    except BaseException:
        for name in ours():
            del sys.modules[name]
        sys.modules.update(old)
        raise


def ours():
    return [name for name in sys.modules if name.split(".")[0] == "blitzave"]
