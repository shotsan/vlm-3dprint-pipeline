"""Bambu Lab Cloud API & Cloud MQTT client (supports Cloud Mode without enabling LAN Only Mode)."""

import hashlib
import json
import os
import ssl
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests


CLOUD_REGIONS: Dict[str, Dict[str, str]] = {
    "global": {
        "api_base": "https://api.bambulab.com",
        "mqtt_host": "us.mqtt.bambulab.com",
    },
    "cn": {
        "api_base": "https://api.bambulab.cn",
        "mqtt_host": "cn.mqtt.bambulab.com",
    },
}

DEFAULT_HEADERS = {
    "User-Agent": "bambu_network_agent/01.09.05.01",
    "X-BBL-Client-Name": "OrcaSlicer",
    "X-BBL-Client-Type": "slicer",
    "X-BBL-Client-Version": "01.09.05.51",
    "X-BBL-Language": "en-US",
    "X-BBL-OS-Type": "linux",
    "Accept": "application/json",
    "Content-Type": "application/json",
}


class BambuCloudClient:
    """Authenticates with Bambu Cloud, lists bound printers, polls Cloud MQTT, and dispatches cloud prints."""

    def __init__(self, session_file: Optional[Path] = None, region: str = "global"):
        self.session_file = session_file
        self.region = region if region in CLOUD_REGIONS else "global"
        self.access_token: str = os.getenv("BAMBU_CLOUD_TOKEN", "")
        self.uid: str = os.getenv("BAMBU_CLOUD_UID", "")
        self.email: str = os.getenv("BAMBU_CLOUD_EMAIL", "")
        self._load_session()

    @property
    def api_base(self) -> str:
        return CLOUD_REGIONS.get(self.region, CLOUD_REGIONS["global"])["api_base"]

    @property
    def mqtt_host(self) -> str:
        return CLOUD_REGIONS.get(self.region, CLOUD_REGIONS["global"])["mqtt_host"]

    @property
    def is_authenticated(self) -> bool:
        return bool(self.access_token)

    def _auth_headers(self) -> Dict[str, str]:
        h = dict(DEFAULT_HEADERS)
        if self.access_token:
            h["Authorization"] = f"Bearer {self.access_token}"
        return h

    def _load_session(self) -> None:
        if not self.session_file or not self.session_file.exists():
            return
        try:
            data = json.loads(self.session_file.read_text(encoding="utf-8"))
            self.region = data.get("region", self.region)
            self.access_token = data.get("access_token", self.access_token)
            self.uid = str(data.get("uid", self.uid))
            self.email = data.get("email", self.email)
        except Exception:
            pass

    def _save_session(self) -> None:
        if not self.session_file:
            return
        try:
            self.session_file.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "region": self.region,
                "access_token": self.access_token,
                "uid": self.uid,
                "email": self.email,
                "saved_at": time.time(),
            }
            self.session_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            try:
                os.chmod(self.session_file, 0o600)
            except OSError:
                pass
        except Exception:
            pass

    def logout(self) -> None:
        self.access_token = ""
        self.uid = ""
        self.email = ""
        if self.session_file and self.session_file.exists():
            try:
                self.session_file.unlink()
            except OSError:
                pass

    def _fetch_uid(self) -> str:
        """Resolves the numeric Bambu user ID (required for Cloud MQTT username u_<uid>)."""
        if not self.access_token:
            return ""
        try:
            res = requests.get(
                f"{self.api_base}/v1/design-user-service/my/preference",
                headers=self._auth_headers(),
                timeout=12,
            )
            if res.ok:
                data = res.json()
                uid = data.get("uid") or (data.get("data") or {}).get("uid")
                if uid:
                    self.uid = str(uid)
                    return self.uid
        except Exception:
            pass

        # Fallback: decode JWT payload for 'uid' / 'sub' if token is JWT
        try:
            import base64
            parts = self.access_token.split(".")
            if len(parts) >= 2:
                padded = parts[1] + "=" * ((4 - len(parts[1]) % 4) % 4)
                claims = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
                uid = claims.get("uid") or claims.get("sub") or ""
                if uid:
                    self.uid = str(uid)
                    return self.uid
        except Exception:
            pass
        return self.uid

    def set_token(self, access_token: str, region: str = "global", email: str = "") -> Dict[str, Any]:
        """Authenticates directly with a Bambu Cloud Bearer access token."""
        self.region = region if region in CLOUD_REGIONS else "global"
        self.access_token = access_token.strip()
        if email:
            self.email = email.strip()
        self._fetch_uid()
        devices = self.get_devices()
        if devices.get("error"):
            err = devices["error"]
            self.access_token = ""
            return {"status": "ERROR", "error": f"Token rejected by Bambu Cloud: {err}"}
        self._save_session()
        return {
            "status": "AUTHENTICATED",
            "uid": self.uid,
            "email": self.email,
            "region": self.region,
            "devices": devices.get("devices", []),
        }

    def login(self, email: str, password: str, region: str = "global") -> Dict[str, Any]:
        """Step 1 of Bambu Cloud login (returns AUTHENTICATED or VERIFY_CODE_REQUIRED)."""
        self.region = region if region in CLOUD_REGIONS else "global"
        self.email = email.strip()

        try:
            res = requests.post(
                f"{self.api_base}/v1/user-service/user/login",
                headers=DEFAULT_HEADERS,
                json={"account": self.email, "password": password, "apiError": ""},
                timeout=15,
            )
        except Exception as e:
            return {"status": "ERROR", "error": f"Network error reaching Bambu Cloud: {e}"}

        if res.status_code == 403 or "cloudflare" in res.text.lower():
            return {
                "status": "ERROR",
                "error": (
                    f"Bambu Cloud returned HTTP {res.status_code} (anti-bot/Cloudflare challenge). "
                    "You can paste your Bambu Cloud Access Token directly, or use Bambu Connect / .3MF download."
                ),
            }

        try:
            data = res.json()
        except Exception:
            return {"status": "ERROR", "error": f"Unexpected response from Bambu Cloud (HTTP {res.status_code})."}

        token = data.get("accessToken")
        if token:
            self.access_token = token
            self._fetch_uid()
            self._save_session()
            dev_res = self.get_devices()
            return {
                "status": "AUTHENTICATED",
                "uid": self.uid,
                "email": self.email,
                "region": self.region,
                "devices": dev_res.get("devices", []),
            }

        login_type = data.get("loginType", "")
        if login_type == "verifyCode":
            # Trigger email verification code delivery
            try:
                requests.post(
                    f"{self.api_base}/v1/user-service/user/sendemail/code",
                    headers=DEFAULT_HEADERS,
                    json={"email": self.email, "type": "codeLogin"},
                    timeout=12,
                )
            except Exception:
                pass
            return {
                "status": "VERIFY_CODE_REQUIRED",
                "email": self.email,
                "message": "Bambu Lab sent a 6-digit verification code to your email. Enter it below to complete sign-in.",
            }

        err_msg = data.get("error") or data.get("message") or f"Login failed (HTTP {res.status_code})"
        return {"status": "ERROR", "error": str(err_msg)}

    def verify_code(self, email: str, code: str, region: Optional[str] = None) -> Dict[str, Any]:
        """Step 2 of Bambu Cloud login: submits the 6-digit email verification code."""
        if region and region in CLOUD_REGIONS:
            self.region = region
        self.email = email.strip()

        try:
            res = requests.post(
                f"{self.api_base}/v1/user-service/user/login",
                headers=DEFAULT_HEADERS,
                json={"account": self.email, "code": code.strip()},
                timeout=15,
            )
            data = res.json()
        except Exception as e:
            return {"status": "ERROR", "error": f"Verification request failed: {e}"}

        token = data.get("accessToken")
        if token:
            self.access_token = token
            self._fetch_uid()
            self._save_session()
            dev_res = self.get_devices()
            return {
                "status": "AUTHENTICATED",
                "uid": self.uid,
                "email": self.email,
                "region": self.region,
                "devices": dev_res.get("devices", []),
            }

        err_msg = data.get("error") or data.get("message") or f"Invalid verification code (HTTP {res.status_code})"
        return {"status": "ERROR", "error": str(err_msg)}

    def get_devices(self) -> Dict[str, Any]:
        """Fetches real bound Bambu Lab printers from the authenticated Bambu Cloud account."""
        if not self.access_token:
            return {"devices": [], "error": "Not signed in to Bambu Cloud."}
        try:
            res = requests.get(
                f"{self.api_base}/v1/iot-service/api/user/bind",
                headers=self._auth_headers(),
                timeout=12,
            )
            if not res.ok:
                if res.status_code == 403 and ("<html" in res.text.lower() or "cloudflare" in res.text.lower()):
                    return {
                        "devices": [],
                        "error": "Bambu Cloud API blocked third-party Python request (Cloudflare HTTP 403). Use 'Open in Bambu Studio' for Cloud printing or switch to Local LAN Mode.",
                    }
                return {"devices": [], "error": f"HTTP {res.status_code}: {res.text[:200]}"}
            data = res.json()
            raw_devices = data.get("devices") or []
            parsed: List[Dict[str, Any]] = []
            for d in raw_devices:
                prod = d.get("dev_product_name") or d.get("dev_model_name") or "Bambu Lab Printer"
                model_name = prod if prod.lower().startswith("bambu") else f"Bambu Lab {prod}"
                parsed.append({
                    "serial": d.get("dev_id", ""),
                    "name": d.get("name", ""),
                    "model_name": model_name,
                    "model_code": d.get("dev_model_name", ""),
                    "online": bool(d.get("online", False)),
                    "print_status": d.get("print_status", ""),
                    "nozzle_diameter": d.get("nozzle_diameter", 0.4),
                    "connect_mode": "cloud",
                })
            return {"devices": parsed}
        except Exception as e:
            return {"devices": [], "error": str(e)}

    def get_status(self, serial: str, timeout_sec: int = 4) -> Dict[str, Any]:
        """Polls live printer telemetry over Bambu Cloud MQTT (us.mqtt.bambulab.com:8883)."""
        if not self.access_token:
            return {"online": False, "gcode_state": "AUTH_REQUIRED", "error": "Sign in to Bambu Cloud first."}
        if not serial:
            return {"online": False, "gcode_state": "NOT_CONFIGURED", "error": "No printer serial selected."}
        if not self.uid:
            self._fetch_uid()
        if not self.uid:
            return {"online": False, "gcode_state": "AUTH_FAILED", "error": "Could not resolve Bambu Cloud UID."}

        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            return {"online": False, "gcode_state": "UNAVAILABLE", "error": "paho-mqtt is not installed."}

        latest: Dict[str, Any] = {}
        status_received = False
        connect_rc: Optional[int] = None
        report_topic = f"device/{serial}/report"
        request_topic = f"device/{serial}/request"

        def on_connect(client, userdata, flags, rc):
            nonlocal connect_rc
            connect_rc = rc
            if rc == 0:
                client.subscribe(report_topic)
                client.publish(
                    request_topic,
                    json.dumps({"pushing": {"command": "pushall", "version": 1, "sequence_id": "1"}}),
                )

        def on_message(client, userdata, msg):
            nonlocal status_received, latest
            try:
                data = json.loads(msg.payload.decode("utf-8", errors="replace"))
                if "print" in data:
                    latest = data["print"]
                    status_received = True
            except Exception:
                pass

        client_kwargs: Dict[str, Any] = {"client_id": f"vlm_cloud_{int(time.time())}"}
        if hasattr(mqtt, "CallbackAPIVersion"):
            client_kwargs["callback_api_version"] = mqtt.CallbackAPIVersion.VERSION1
        client = mqtt.Client(**client_kwargs)
        client.username_pw_set(f"u_{self.uid}", self.access_token)

        ctx = ssl.create_default_context()
        client.tls_set_context(ctx)
        client.on_connect = on_connect
        client.on_message = on_message

        try:
            client.connect(self.mqtt_host, 8883, keepalive=15)
            client.loop_start()
            start_t = time.time()
            while time.time() - start_t < timeout_sec and not status_received:
                if connect_rc is not None and connect_rc != 0:
                    break
                time.sleep(0.1)
            client.loop_stop()
            client.disconnect()

            if connect_rc is not None and connect_rc != 0:
                return {
                    "online": False,
                    "gcode_state": "AUTH_FAILED" if connect_rc in (4, 5) else "REFUSED",
                    "error": f"Bambu Cloud MQTT rejected auth (rc={connect_rc}). Try signing in again.",
                }

            if status_received and latest:
                res = dict(latest)
                res["online"] = True
                return res

            # Even if pushall didn't reply in 4s, check Cloud device list online status
            dev_res = self.get_devices()
            for d in dev_res.get("devices", []):
                if d.get("serial") == serial:
                    return {
                        "online": bool(d.get("online")),
                        "gcode_state": d.get("print_status") or ("IDLE" if d.get("online") else "OFFLINE"),
                        "note": "Status from Bambu Cloud device registry",
                    }

            if connect_rc == 0:
                return {"online": True, "gcode_state": "CONNECTED"}

            return {"online": False, "gcode_state": "OFFLINE", "error": "Cloud MQTT connection timed out."}
        except Exception as e:
            return {"online": False, "gcode_state": "OFFLINE", "error": str(e)}

    def upload_and_print(
        self,
        serial: str,
        file_path: Path,
        print_settings: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Uploads a sliced .gcode.3mf to Bambu Cloud storage and dispatches a cloud print task."""
        if not self.access_token:
            return {
                "success": False,
                "fallback_available": True,
                "error": "Not signed in to Bambu Cloud. Sign in under Printer Settings or use Bambu Connect / Download .3MF.",
            }
        if not serial:
            return {"success": False, "fallback_available": True, "error": "No printer serial configured."}
        if not self.uid:
            self._fetch_uid()

        file_bytes = file_path.read_bytes()
        file_md5 = hashlib.md5(file_bytes).hexdigest()
        filename = file_path.name

        # Step 1: Request presigned S3 upload URL from Bambu Cloud
        upload_url = None
        remote_url = None
        last_err = ""

        try:
            res = requests.get(
                f"{self.api_base}/v1/iot-service/api/s3/signedurl",
                headers=self._auth_headers(),
                params={"filename": filename, "size": len(file_bytes)},
                timeout=15,
            )
            if res.ok:
                j = res.json()
                upload_url = j.get("url") or (j.get("data") or {}).get("url")
                remote_url = j.get("file_url") or (upload_url.split("?")[0] if upload_url else None)
            else:
                last_err = f"Cloud signedurl HTTP {res.status_code}: {res.text[:180]}"
        except Exception as e:
            last_err = str(e)

        if not upload_url:
            return {
                "success": False,
                "fallback_available": True,
                "error": (
                    f"Bambu Cloud file upload endpoint rejected third-party request ({last_err}). "
                    "Bambu's Authorization Control firmware requires Bambu Connect / Bambu Studio to sign Cloud prints — "
                    "use 'Open in Bambu Connect' or 'Download .3MF', or enable LAN Only + Developer Mode for direct LAN dispatch."
                ),
            }

        # Step 2: Upload .gcode.3mf bytes to presigned URL
        try:
            put_res = requests.put(
                upload_url,
                data=file_bytes,
                headers={"Content-Type": "application/octet-stream"},
                timeout=60,
            )
            if not put_res.ok:
                return {
                    "success": False,
                    "fallback_available": True,
                    "error": f"Cloud S3 upload failed (HTTP {put_res.status_code}). Use Bambu Connect or Download .3MF.",
                }
        except Exception as e:
            return {
                "success": False,
                "fallback_available": True,
                "error": f"Cloud upload failed: {e}",
            }

        # Step 3: Send project_file command via Bambu Cloud MQTT
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            return {"success": False, "fallback_available": True, "error": "paho-mqtt is not installed."}

        bed_type = print_settings.mqtt_bed_type() if print_settings else "textured_plate"
        print_cmd: Dict[str, Any] = {
            "command": "project_file",
            "param": "Metadata/plate_1.gcode",
            "subtask_name": filename,
            "url": remote_url,
            "md5": file_md5,
            "bed_type": bed_type,
            "timelapse": bool(print_settings.timelapse) if print_settings else False,
            "bed_levelling": bool(print_settings.bed_levelling) if print_settings else True,
            "flow_cali": bool(print_settings.flow_cali) if print_settings else True,
            "vibration_cali": bool(print_settings.vibration_cali) if print_settings else True,
            "use_ams": bool(print_settings.use_ams) if print_settings else False,
            "sequence_id": "2",
        }
        if print_settings and print_settings.use_ams:
            print_cmd["ams_mapping"] = [int(print_settings.ams_slot)]

        client_kwargs: Dict[str, Any] = {"client_id": f"vlm_cloud_print_{int(time.time())}"}
        if hasattr(mqtt, "CallbackAPIVersion"):
            client_kwargs["callback_api_version"] = mqtt.CallbackAPIVersion.VERSION1
        client = mqtt.Client(**client_kwargs)
        client.username_pw_set(f"u_{self.uid}", self.access_token)
        client.tls_set_context(ssl.create_default_context())

        try:
            client.connect(self.mqtt_host, 8883, keepalive=15)
            client.loop_start()
            client.publish(f"device/{serial}/request", json.dumps({"print": print_cmd}), qos=1)
            time.sleep(1.2)
            client.loop_stop()
            client.disconnect()
            return {
                "success": True,
                "status": "CLOUD_PRINT_INITIATED",
                "filename": filename,
                "remote_path": remote_url,
                "mode": "cloud",
            }
        except Exception as e:
            return {
                "success": False,
                "fallback_available": True,
                "error": f"Cloud MQTT dispatch failed: {e}",
            }
