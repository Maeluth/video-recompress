"""Авто-обновление."""

import urllib.request
import json
import threading

CURRENT_VERSION = "2.7"
UPDATE_URL = "https://api.github.com/repos/Maeluth/video-recompress/releases/latest"


def check_update(callback=None):
    """
    Проверяет наличие новой версии на GitHub.
    callback(version, url) — вызывается если есть обновление.
    """
    def _check():
        try:
            req = urllib.request.Request(
                UPDATE_URL,
                headers={"User-Agent": "VideoToolkit/2.2", "Accept": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())
            latest = data.get("tag_name", "").lstrip("v")
            if latest and latest != CURRENT_VERSION:
                url = data.get("html_url", "")
                assets = data.get("assets", [])
                download_url = assets[0]["browser_download_url"] if assets else url
                if callback:
                    callback(latest, download_url)
        except Exception:
            pass

    t = threading.Thread(target=_check, daemon=True)
    t.start()
