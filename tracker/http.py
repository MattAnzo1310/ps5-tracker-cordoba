import gzip
import json
import time
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"


def request(url: str, data: bytes | None = None, headers: dict | None = None,
            retries: int = 2, timeout: int = 30) -> bytes:
    h = {"User-Agent": UA, "Accept": "application/json", "Accept-Language": "es-AR,es;q=0.9"}
    h.update(headers or {})
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
                # Algunas tiendas (Sony Store) mandan gzip aunque no lo pidamos.
                if body[:2] == b"\x1f\x8b":
                    body = gzip.decompress(body)
                return body
        except Exception:
            if attempt == retries:
                raise
            time.sleep(2 * (attempt + 1))


def get_json(url: str, headers: dict | None = None):
    return json.loads(request(url, headers=headers))
