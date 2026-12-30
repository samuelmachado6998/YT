"""Loads the MPFB (MakeHuman) character generator headlessly from vendor/mpfb2."""
import os
from pathlib import Path

import bpy

VENDOR = Path(os.environ.get("MPFB_SRC", Path(__file__).resolve().parent.parent / "vendor/mpfb2/src/mpfb"))
_PKG = "bl_ext.user_default.mpfb"


def load():
    import addon_utils

    if not VENDOR.exists():
        raise FileNotFoundError(f"MPFB not found at {VENDOR}. Run scripts/setup.sh first.")
    root = Path(bpy.utils.user_resource("EXTENSIONS", path="user_default", create=True))
    link = root / "mpfb"
    if not link.exists():
        if link.is_symlink():
            link.unlink()
        link.symlink_to(VENDOR.resolve(), target_is_directory=True)
    addon_utils.extensions_refresh()
    if addon_utils.enable(_PKG, default_set=True) is None:
        raise RuntimeError("MPFB failed to register")
    import importlib

    svc = lambda m, k: getattr(importlib.import_module(f"{_PKG}.services.{m}"), k)
    return svc("humanservice", "HumanService"), svc("targetservice", "TargetService"), VENDOR / "data/targets"
