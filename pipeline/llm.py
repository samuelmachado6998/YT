"""Gemini client over plain REST. Works with the free tier; the key comes from GEMINI_API_KEY."""
import base64
import json
import os
import re

import requests

from .util import Fatal, config, log, retry, secret

BASE = os.environ.get("GEMINI_BASE", "https://generativelanguage.googleapis.com/v1beta")


class Unavailable(Fatal):
    """This model is no use for now; the next one takes over."""


class Busy(RuntimeError):
    retry_after = 0


@retry(tries=4, base=8)
def _call(model, body):
    key = secret("GEMINI_API_KEY")
    if not key:
        raise Fatal("GEMINI_API_KEY is not set")
    try:
        r = requests.post(f"{BASE}/models/{model}:generateContent", headers={"x-goog-api-key": key}, json=body, timeout=480)
    except requests.ReadTimeout:
        raise Unavailable("no answer in eight minutes") from None   # do not queue again behind the same slow model
    log(f"{model} answered HTTP {r.status_code} in {r.elapsed.total_seconds():.0f}s")
    if r.status_code in (429, 500, 502, 503, 504):
        quota = ", ".join(sorted(set(re.findall(r'"quotaId":\s*"([^"]+)"', r.text))))
        if "PerDay" in quota:
            raise Unavailable(f"daily free quota used up ({quota})")
        e = Busy(f"HTTP {r.status_code} {quota} {' '.join(r.text.split())[:200]}")
        m = re.search(r'"retryDelay":\s*"(\d+)', r.text)
        e.retry_after = min(75, int(m[1]) + 1) if m else 0
        raise e
    if r.status_code in (400, 401, 403, 404):
        raise Fatal(f"Gemini HTTP {r.status_code}: {r.text[:400]}")
    r.raise_for_status()
    j = r.json()
    u = j.get("usageMetadata") or {}
    log(f"tokens: {u.get('promptTokenCount', 0)} in, {u.get('candidatesTokenCount', 0) + u.get('thoughtsTokenCount', 0)} out")
    c = (j.get("candidates") or [{}])[0]
    txt = "".join(p.get("text", "") for p in c.get("content", {}).get("parts", []) if not p.get("thought"))
    if not txt:
        raise Busy(f"empty answer ({c.get('finishReason') or j.get('promptFeedback')})")
    return txt


def ask(prompt, system=None, images=(), temperature=1.0, simple=False):
    """Returns parsed JSON. Falls back to the next configured model when one is unavailable.
    Only `simple` jobs may use the helper models: a weak model writes and directs weak videos, and those go live unattended."""
    parts = [{"text": prompt}] + [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b).decode()}} for b in images]
    body = {"contents": [{"role": "user", "parts": parts}], "generationConfig": {"temperature": temperature, "responseMimeType": "application/json"}}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    models = config()["llm"]["models"] + (config()["llm"].get("helpers", []) if simple else [])
    last = None
    for m in models:
        for _ in range(2):
            try:
                t = _call(m, body)
                return json.loads(re.sub(r"^```(?:json)?|```$", "", t.strip(), flags=re.M))
            except json.JSONDecodeError as e:
                last = e
                log(f"{m} returned malformed JSON, asking again")
            except Fatal as e:
                if not isinstance(e, Unavailable) and ("not set" in str(e) or "401" in str(e) or "403" in str(e) or "API key" in str(e)):
                    raise
                last = e
                break
            except (Busy, requests.RequestException) as e:
                last = e
                break
        log(f"model {m} failed: {last}")
    if isinstance(last, json.JSONDecodeError):
        raise RuntimeError(f"no model gave a usable answer: {last}")
    raise Fatal(f"no good model is available now: {last}")   # the service is the problem, not the topic
