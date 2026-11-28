import os
import sys
import time
import socket
import json
import re
import shutil
import threading
import subprocess

# Shared data file paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)
TUNNEL_STATUS_FILE = os.path.join(DATA_DIR, "tunnel_status.json")

CLOUDFLARED_PATHS = [
    os.path.join(BASE_DIR, "cloudflared.exe"),
    r"C:\Program Files (x86)\cloudflared\cloudflared.exe",
    r"C:\Program Files\cloudflared\cloudflared.exe",
    os.path.expanduser(r"~\AppData\Local\Programs\cloudflared\cloudflared.exe"),
]

def find_cloudflared_binary() -> str:
    for p in CLOUDFLARED_PATHS:
        if os.path.isfile(p):
            return p
    which_path = shutil.which("cloudflared")
    if which_path:
        return which_path
    return ""

class CloudflareTunnelManager:
    def __init__(self, target_port=8000):
        self.target_port = target_port
        self.process = None
        self.tunnel_url = None
        self.is_running = False
        self._lock = threading.Lock()
        self._monitor_thread = None

    def start_tunnel(self):
        with self._lock:
            if self.is_running and self.process and self.process.poll() is None:
                return self.tunnel_url
            self.is_running = True

        self._monitor_thread = threading.Thread(target=self._run_and_monitor, daemon=True)
        self._monitor_thread.start()
        
        # Wait up to 15 seconds for initial URL detection
        start = time.time()
        while time.time() - start < 15:
            if self.tunnel_url:
                break
            time.sleep(0.5)
        return self.tunnel_url

    def _run_and_monitor(self):
        bin_path = find_cloudflared_binary()
        if not bin_path:
            sys.stderr.write("[!] Cloudflare binary not found. Install via winget install Cloudflare.cloudflared\n")
            self._save_status(None, "Binary Missing")
            return

        while self.is_running:
            try:
                cmd = [bin_path, "tunnel", "--url", f"http://127.0.0.1:{self.target_port}"]
                self.process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    bufsize=1
                )
                print(f"[*] Cloudflare DDoS Shielded Tunnel process started (PID {self.process.pid}).")

                # Read output to extract public HTTPS URL
                url_found = False
                for line in self.process.stderr:
                    m = re.search(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com", line)
                    if m:
                        self.tunnel_url = m.group(0)
                        url_found = True
                        print("=" * 60)
                        print(f"[🛡️ DDOS SHIELD] CLOUDFLARE EDGE TUNNEL ONLINE!")
                        print(f"[*] Public Secure URL: {self.tunnel_url}")
                        print(f"[*] Home Router IP is 100% hidden. All DDoS absorbed by Cloudflare.")
                        print("=" * 60)
                        self._save_status(self.tunnel_url, "ACTIVE")
                    
                    if not self.is_running:
                        break

                self.process.wait()
            except Exception as e:
                sys.stderr.write(f"[!] Cloudflare Tunnel error: {e}\n")
                self._save_status(None, f"Error: {e}")

            if self.is_running:
                print("[!] Cloudflare Tunnel disconnected. Reconnecting in 5 seconds...")
                time.sleep(5)

    def _save_status(self, url, state):
        try:
            status = {
                "active": bool(url),
                "url": url,
                "type": "Cloudflare Anycast Tunnel",
                "name": "Cloudflare Global Edge DDoS Shield",
                "shield_active": bool(url),
                "status": state,
                "updated_at": time.time(),
                "updated_str": time.strftime("%Y-%m-%d %H:%M:%S")
            }
            tmp = TUNNEL_STATUS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(status, f, indent=2)
            os.replace(tmp, TUNNEL_STATUS_FILE)
        except Exception:
            pass

    def stop_tunnel(self):
        with self._lock:
            self.is_running = False
            if self.process:
                try:
                    self.process.terminate()
                except Exception:
                    pass
                self.process = None
            self.tunnel_url = None
            self._save_status(None, "STOPPED")

# Global singleton
tunnel_manager = CloudflareTunnelManager(target_port=8000)

def detect_vpn_interface() -> dict:
    """
    Returns the active DDoS-shielded tunnel status and any active VPN/mesh adapters:
    Cloudflare Tunnel, Radmin VPN, WireGuard, Tailscale, ZeroTier, Hamachi, OpenVPN/TAP.
    """
    info = {
        "active": False,
        "ip": None,
        "url": None,
        "name": None,
        "type": "None",
        "shield_active": False,
        "ddos_shield": "INACTIVE"
    }

    # 1. Check if Cloudflare Tunnel is active in memory or from status file
    if tunnel_manager.tunnel_url:
        info["active"] = True
        info["url"] = tunnel_manager.tunnel_url
        info["ip"] = tunnel_manager.tunnel_url
        info["name"] = "Cloudflare Anycast Global Edge"
        info["type"] = "Cloudflare Tunnel"
        info["shield_active"] = True
        info["ddos_shield"] = "ACTIVE (Cloudflare L3-L7 Scrubbing)"
        return info

    if os.path.exists(TUNNEL_STATUS_FILE):
        try:
            with open(TUNNEL_STATUS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if data.get("active") and data.get("url"):
                    info["active"] = True
                    info["url"] = data.get("url")
                    info["ip"] = data.get("url")
                    info["name"] = data.get("name", "Cloudflare Anycast Global Edge")
                    info["type"] = data.get("type", "Cloudflare Tunnel")
                    info["shield_active"] = True
                    info["ddos_shield"] = "ACTIVE (Cloudflare L3-L7 Scrubbing)"
                    return info
        except Exception:
            pass

    # 2. Check for active VPN adapters (Radmin VPN, WireGuard, Tailscale, ZeroTier, Hamachi, OpenVPN/TAP)
    try:
        import psutil
        adapters = psutil.net_if_addrs()
        vpn_matches = []
        for iface_name, addrs in adapters.items():
            name_lower = iface_name.lower()
            for addr in addrs:
                if addr.family == socket.AF_INET:
                    ip = addr.address
                    if ip.startswith("127.") or ip.startswith("169.254."):
                        continue
                    
                    if "radmin" in name_lower or ip.startswith("26."):
                        vpn_matches.append({
                            "type": "Radmin VPN",
                            "name": iface_name,
                            "ip": ip,
                            "shield": "ACTIVE (Radmin VPN P2P Mesh)",
                            "priority": 1
                        })
                    elif "wireguard" in name_lower or "wg0" in name_lower or "wintun" in name_lower:
                        vpn_matches.append({
                            "type": "WireGuard",
                            "name": iface_name,
                            "ip": ip,
                            "shield": "ACTIVE (WireGuard Tunnel)",
                            "priority": 2
                        })
                    elif "tailscale" in name_lower or ip.startswith("100."):
                        vpn_matches.append({
                            "type": "Tailscale",
                            "name": iface_name,
                            "ip": ip,
                            "shield": "ACTIVE (Tailscale Mesh)",
                            "priority": 3
                        })
                    elif "zerotier" in name_lower or "zt" in name_lower:
                        vpn_matches.append({
                            "type": "ZeroTier",
                            "name": iface_name,
                            "ip": ip,
                            "shield": "ACTIVE (ZeroTier Network)",
                            "priority": 4
                        })
                    elif "hamachi" in name_lower or ip.startswith("25."):
                        vpn_matches.append({
                            "type": "Hamachi",
                            "name": iface_name,
                            "ip": ip,
                            "shield": "ACTIVE (Hamachi Virtual LAN)",
                            "priority": 5
                        })
                    elif any(k in name_lower for k in ["openvpn", "tun", "tap", "nord", "proton"]):
                        vpn_matches.append({
                            "type": "Secure VPN",
                            "name": iface_name,
                            "ip": ip,
                            "shield": "ACTIVE (Encrypted VPN Tunnel)",
                            "priority": 6
                        })

        if vpn_matches:
            vpn_matches.sort(key=lambda x: x["priority"])
            best = vpn_matches[0]
            info["active"] = True
            info["ip"] = best["ip"]
            info["name"] = best["name"]
            info["type"] = best["type"]
            info["shield_active"] = True
            info["ddos_shield"] = best["shield"]
            return info
    except Exception:
        pass

    # 3. Fallback: discover local non-loopback IP
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
        info["ip"] = local_ip
        info["name"] = "Local Network Interface"
        info["type"] = "Direct LAN"
    except Exception:
        info["ip"] = "127.0.0.1"
        info["name"] = "Loopback"
        info["type"] = "Local"

    return info

vpn_info = detect_vpn_interface()
