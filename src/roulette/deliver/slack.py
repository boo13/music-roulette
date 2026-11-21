from __future__ import annotations

import json
import urllib.request


def post(text: str, webhook_url: str) -> bool:
    if not webhook_url:
        return False
    request = urllib.request.Request(
        webhook_url,
        data=json.dumps({"text": text}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return 200 <= response.status < 300
    except Exception:
        return False
