"""Registry: SCENES[aud] = dict(desktop=[Step], mobile=[Step], meta=...). Helpers are in acts.py."""
import importlib
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from acts import *  # noqa: F401,F403

SCENES = {}
for _a in ("edu", "gov", "vc", "quant"):
    try:
        SCENES[_a] = importlib.import_module("scenes_" + _a).SCENE
    except ModuleNotFoundError:
        pass
