"""Real-time Bambu Lab LAN SSDP Discovery (UDP multicast 239.255.255.250:2021/1990)."""

import socket
import struct
import threading
import time
from typing import Dict, Any, List, Optional


# Official Bambu Lab DevModel.bambu.com hardware codes -> marketing names
BAMBU_MODEL_MAP: Dict[str, str] = {
    "N7": "Bambu Lab P2S",
    "C12": "Bambu Lab P1S",
    "C11": "Bambu Lab P1P",
    "3DPrinter-X1-Carbon": "Bambu Lab X1C",
    "BL-P001": "Bambu Lab X1C",
    "3DPrinter-X1": "Bambu Lab X1",
    "C13": "Bambu Lab X1E",
    "N2S": "Bambu Lab A1",
    "N1": "Bambu Lab A1 mini",
    "O1D": "Bambu Lab H2D",
}


def parse_ssdp_packet(raw_text: str, source_ip: str) -> Optional[Dict[str, Any]]:
    """Parses a Bambu Lab SSDP NOTIFY HTTP-style payload into structured printer metadata."""
    if "bambulab-com:device:3dprinter" not in raw_text.lower() and "bambu.com" not in raw_text.lower():
        return None

    headers: Dict[str, str] = {}
    for line in raw_text.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()

    model_code = headers.get("devmodel.bambu.com", "")
    model_name = BAMBU_MODEL_MAP.get(model_code, f"Bambu Lab ({model_code})" if model_code else "Bambu Lab Printer")

    return {
        "ip": headers.get("location", source_ip),
        "serial": headers.get("usn", ""),
        "name": headers.get("devname.bambu.com", ""),
        "model_code": model_code,
        "model_name": model_name,
        "connect_mode": headers.get("devconnect.bambu.com", "unknown"),  # "lan" or "cloud"
        "bind_state": headers.get("devbind.bambu.com", "unknown"),
        "firmware": headers.get("devversion.bambu.com", ""),
        "security_link": headers.get("devseclink.bambu.com", ""),
        "last_seen": time.time(),
    }


def scan_bambu_printers(timeout_sec: float = 3.5) -> List[Dict[str, Any]]:
    """Actively listens for Bambu Lab SSDP multicast broadcasts on UDP 2021 (and 1990)."""
    mcast_grp = "239.255.255.250"
    discovered: Dict[str, Dict[str, Any]] = {}

    for port in (2021, 1990):
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            sock.bind(("", port))
            mreq = struct.pack("4sl", socket.inet_aton(mcast_grp), socket.INADDR_ANY)
            try:
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
            except OSError:
                pass

            sock.settimeout(0.5)
            deadline = time.time() + timeout_sec
            while time.time() < deadline:
                try:
                    data, addr = sock.recvfrom(4096)
                    parsed = parse_ssdp_packet(data.decode("utf-8", errors="replace"), addr[0])
                    if parsed:
                        key = parsed["serial"] or parsed["ip"]
                        discovered[key] = parsed
                except socket.timeout:
                    if discovered:
                        break
        except OSError:
            continue
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

        if discovered:
            break

    return list(discovered.values())


class BambuDiscoveryService:
    """Background daemon that continuously tracks live Bambu Lab printers on the LAN."""

    def __init__(self, stale_after_sec: float = 90.0):
        self.stale_after_sec = stale_after_sec
        self._printers: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._listen_loop, daemon=True, name="bambu-ssdp-discovery")
        self._thread.start()

    def _listen_loop(self) -> None:
        mcast_grp = "239.255.255.250"
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            sock.bind(("", 2021))
            mreq = struct.pack("4sl", socket.inet_aton(mcast_grp), socket.INADDR_ANY)
            try:
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
            except OSError:
                pass
            sock.settimeout(2.0)

            while self._running:
                try:
                    data, addr = sock.recvfrom(4096)
                    parsed = parse_ssdp_packet(data.decode("utf-8", errors="replace"), addr[0])
                    if parsed:
                        key = parsed["serial"] or parsed["ip"]
                        with self._lock:
                            self._printers[key] = parsed
                except socket.timeout:
                    continue
                except OSError:
                    time.sleep(2.0)
        except OSError:
            pass
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    def get_printers(self, rescan_if_empty: bool = False) -> List[Dict[str, Any]]:
        now = time.time()
        with self._lock:
            live = [
                p for p in self._printers.values()
                if (now - p.get("last_seen", 0)) <= self.stale_after_sec
            ]
        if not live and rescan_if_empty:
            found = scan_bambu_printers(timeout_sec=3.0)
            with self._lock:
                for p in found:
                    key = p["serial"] or p["ip"]
                    self._printers[key] = p
            return found
        return live
