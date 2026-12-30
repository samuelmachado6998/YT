import functools
import json
import os
import random
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


class Fatal(Exception):
    """An error that retrying cannot fix (bad credentials, exhausted quota, invalid configuration)."""


def secret(name):
    """A key from the environment, without the spaces, quotes or line breaks that copying on a phone can add."""
    return os.environ.get(name, "").strip().strip("\"'").strip()


def log(*a):
    print(time.strftime("[%H:%M:%S]"), *a, flush=True)


def config():
    return yaml.safe_load((ROOT / "config/config.yaml").read_text())


def retry(tries=5, base=2.0, cap=90.0):
    """Exponential backoff with jitter. Fatal errors are raised immediately."""

    def deco(fn):
        @functools.wraps(fn)
        def run(*a, **k):
            for i in range(tries):
                try:
                    return fn(*a, **k)
                except Fatal:
                    raise
                except Exception as e:
                    if i == tries - 1:
                        raise
                    wait = min(cap, base * 2 ** i) * random.uniform(.7, 1.3) * float(os.environ.get("CURI_BACKOFF", 1))
                    wait = max(wait, getattr(e, "retry_after", 0) or 0)
                    log(f"{fn.__name__}: {type(e).__name__}: {str(e)[:200]} -> retry {i + 1}/{tries - 1} in {wait:.0f}s")
                    time.sleep(wait)

        return run

    return deco


def save(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False))
    tmp.replace(path)


def gh_output(**kv):
    p = os.environ.get("GITHUB_OUTPUT")
    for k, v in kv.items():
        line = f"{k}={v if isinstance(v, str) else json.dumps(v)}"
        if p:
            with open(p, "a") as f:
                f.write(line + "\n")
        else:
            print(line, file=sys.stderr)
