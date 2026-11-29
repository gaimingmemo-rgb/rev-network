"""
PROJECT REVISION // ECOSYSTEM AUTO-UPDATER RUNTIME v2.5
Checks origin server for ecosystem updates pushed by ZarTo from the Admin Deck.
When an update is detected, downloads the latest binary/package and triggers auto-restart.
Dynamically reads tunnel_status.json for the live Cloudflare URL — never hardcoded.
"""

import os
import sys
import time
import json
import threading
import urllib.request
import urllib.parse
import subprocess
from pathlib import Path

# --- Dynamic Origin Server Discovery ---
def _get_origin_servers():
    """
    Build the list of origin servers at runtime.
    1. Always try localhost first (fastest).
    2. Try the live Cloudflare tunnel URL from tunnel_status.json (dynamic — changes on each restart).
    3. Never hardcode a tunnel URL.
    """
    servers = ["http://127.0.0.1:8000", "http://localhost:8000"]

    # Locate tunnel_status.json relative to this file OR via known project structure
    candidates = [
        Path(__file__).resolve().parent.parent / "Website" / "data" / "tunnel_status.json",
        Path.home() / "Desktop" / "Projects" / "Website" / "data" / "tunnel_status.json",
    ]
    for candidate in candidates:
        if candidate.exists():
            try:
                with open(candidate, "r", encoding="utf-8") as f:
                    d = json.load(f)
                    url = d.get("url", "").strip()
                    if url and url.startswith("http"):
                        servers.append(url)
                        break
            except Exception:
                pass
    return servers


class EcosystemUpdater:
    def __init__(self, app_name: str, current_version: str = "v2.5", check_interval: int = 30):
        self.app_name = app_name
        self.current_version = current_version
        self.check_interval = check_interval
        self._stop_event = threading.Event()
        self._thread = None
        self.is_updating = False
        # Resolve servers fresh at init (picks up latest tunnel URL)
        self._servers = _get_origin_servers()

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._update_loop,
            daemon=True,
            name=f"{self.app_name}-Updater"
        )
        self._thread.start()
        print(f"[*] {self.app_name} Auto-Updater Daemon active (Version: {self.current_version}, Interval: {self.check_interval}s)")

    def stop(self):
        self._stop_event.set()

    def _update_loop(self):
        # Initial check after 5 seconds to let UI finish rendering
        time.sleep(5)
        while not self._stop_event.is_set():
            try:
                self.check_for_updates()
            except Exception:
                pass
            self._stop_event.wait(self.check_interval)

    def check_for_updates(self) -> bool:
        if self.is_updating:
            return False

        # Refresh server list each check cycle to pick up new tunnel URLs
        self._servers = _get_origin_servers()

        for srv in self._servers:
            url = (
                f"{srv}/api/updates/check"
                f"?app={urllib.parse.quote(self.app_name)}"
                f"&version={urllib.parse.quote(self.current_version)}"
            )
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": f"Rev-Updater/{self.current_version} ({self.app_name})"}
                )
                with urllib.request.urlopen(req, timeout=4) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode("utf-8"))
                        if data.get("update_available"):
                            print(f"\n[⚡ UPDATE DETECTED] {self.app_name}: {self.current_version} → {data.get('latest_version')}")
                            dl_url = data.get("download_url")
                            if dl_url:
                                if not dl_url.startswith("http"):
                                    dl_url = f"{srv}{dl_url}"
                                self.apply_update(dl_url, data.get("latest_version", "v2.5"))
                                return True
                        return False  # Up to date — stop trying other servers
            except Exception:
                continue
        return False

    def apply_update(self, download_url: str, new_version: str):
        self.is_updating = True
        print(f"[*] Downloading update from {download_url}...")
        try:
            temp_dir = Path.home() / "Project Revision" / "Updates"
            temp_dir.mkdir(parents=True, exist_ok=True)

            filename = download_url.split("/")[-1].split("?")[0]
            if not filename.endswith((".exe", ".zip")):
                filename = f"{self.app_name}-Setup.exe"

            target_path = temp_dir / filename
            urllib.request.urlretrieve(download_url, str(target_path))
            print(f"[*] Update package downloaded to {target_path}")

            if filename.endswith(".exe"):
                print("[*] Launching updated installer & restarting application...")
                subprocess.Popen(
                    [str(target_path)],
                    creationflags=subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0
                )
                time.sleep(1)
                os._exit(0)

            elif filename.endswith(".zip"):
                import zipfile
                print(f"[*] Extracting package to app directory...")
                app_dir = Path(__file__).resolve().parent
                with zipfile.ZipFile(str(target_path), "r") as z:
                    z.extractall(str(app_dir))
                print("[*] Package extracted. Restarting application...")
                subprocess.Popen([sys.executable] + sys.argv)
                time.sleep(1)
                os._exit(0)

        except Exception as e:
            print(f"[!] Update application error: {e}")
            self.is_updating = False


def enable_ecosystem_autoupdate(app_name: str, version: str = "v2.5") -> EcosystemUpdater:
    """Global helper for quick integration into main.py"""
    updater = EcosystemUpdater(app_name=app_name, current_version=version)
    updater.start()
    return updater


if __name__ == "__main__":
    app_name = sys.argv[1] if len(sys.argv) > 1 else "Rev-Launcher"
    updater = enable_ecosystem_autoupdate(app_name)
    print("Testing auto-updater check...")
    updater.check_for_updates()
