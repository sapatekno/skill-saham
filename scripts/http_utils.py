#!/usr/bin/env python3
from __future__ import annotations

import csv
import io
import json
import ssl
import urllib.parse
import urllib.request
from typing import Any, Dict, List

USER_AGENT = "skill-saham/1.0 (+https://local.workspace)"
TIMEOUT = 8
CTX = ssl.create_default_context()


class HttpError(Exception):
    pass


def _request(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=CTX) as resp:
            return resp.read()
    except Exception as exc:
        raise HttpError(str(exc)) from exc


def get_json(url: str) -> Dict[str, Any]:
    raw = _request(url)
    return json.loads(raw.decode("utf-8"))


def get_text(url: str) -> str:
    raw = _request(url)
    return raw.decode("utf-8", errors="replace")


def parse_csv(text: str) -> List[Dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text))
    return [dict(row) for row in reader]


def q(value: str) -> str:
    return urllib.parse.quote(value, safe="")
