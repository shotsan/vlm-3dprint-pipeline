"""MQTT Client for Bambu Lab telemetry and print dispatch."""

import json
import ssl
import time
from typing import Dict, Any, Optional, Callable
from vlm_pipeline.config import config


class BambuMQTTClient:
    """Communicates with Bambu Lab printer local MQTT broker (Port 8883, TLS)."""

    def __init__(
        self,
        ip: Optional[str] = None,
        serial: Optional[str] = None,
        access_code: Optional[str] = None
    ):
        self.ip = ip or config.bambu.ip
        self.serial = serial or config.bambu.serial
        self.access_code = access_code or config.bambu.access_code
        self.user = config.bambu.mqtt_user
        self.report_topic = f"device/{self.serial}/report"
        self.request_topic = f"device/{self.serial}/request"
        self.latest_status: Dict[str, Any] = {}

    def get_status(self, timeout_sec: int = 4) -> Dict[str, Any]:
        """Polls live printer status (temperatures, state, progress). Never fabricates telemetry."""
        if not self.ip or not self.serial:
            return {
                "online": False,
                "gcode_state": "NOT_CONFIGURED",
                "error": "No printer IP or serial configured."
            }
        if not self.access_code:
            return {
                "online": False,
                "gcode_state": "AUTH_REQUIRED",
                "error": "Printer LAN Access Code not configured."
            }

        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            return {
                "online": False,
                "gcode_state": "UNAVAILABLE",
                "error": "paho-mqtt is not installed; live MQTT telemetry unavailable."
            }

        status_received = False
        connect_rc: Optional[int] = None

        def on_connect(client, userdata, flags, rc):
            nonlocal connect_rc
            connect_rc = rc
            if rc == 0:
                client.subscribe(self.report_topic)
                payload = {"pushing": {"command": "pushall", "version": 1, "sequence_id": "1"}}
                client.publish(self.request_topic, json.dumps(payload))

        def on_message(client, userdata, msg):
            nonlocal status_received
            try:
                data = json.loads(msg.payload.decode())
                if "print" in data:
                    self.latest_status = data["print"]
                    status_received = True
            except Exception:
                pass

        client_kwargs: Dict[str, Any] = {"client_id": f"vlm_agent_{int(time.time())}"}
        if hasattr(mqtt, "CallbackAPIVersion"):
            client_kwargs["callback_api_version"] = mqtt.CallbackAPIVersion.VERSION1
        client = mqtt.Client(**client_kwargs)
        client.username_pw_set(self.user, self.access_code)

        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        client.tls_set_context(context)

        client.on_connect = on_connect
        client.on_message = on_message

        try:
            client.connect(self.ip, config.bambu.port_mqtt, keepalive=10)
            client.loop_start()

            start_t = time.time()
            while time.time() - start_t < timeout_sec and not status_received:
                if connect_rc is not None and connect_rc != 0:
                    break
                time.sleep(0.1)

            client.loop_stop()
            client.disconnect()

            if connect_rc is not None and connect_rc != 0:
                reason = "Authentication failed (check 8-digit LAN Access Code)" if connect_rc in (4, 5) else f"MQTT refused connection (rc={connect_rc})"
                return {
                    "online": False,
                    "gcode_state": "AUTH_FAILED" if connect_rc in (4, 5) else "REFUSED",
                    "error": reason
                }

            if status_received and self.latest_status:
                result = dict(self.latest_status)
                result["online"] = True
                return result
            if connect_rc == 0:
                return {
                    "online": True,
                    "gcode_state": "CONNECTED",
                    "note": "Authenticated via local MQTT TLS; awaiting next telemetry push."
                }
            return {
                "online": False,
                "gcode_state": "UNREACHABLE",
                "error": "Timed out connecting to printer MQTT port 8883 (check IP / LAN Only mode)."
            }
        except Exception as e:
            return {"online": False, "error": str(e), "gcode_state": "OFFLINE"}

    def send_print_job(
        self,
        filename: str,
        plate_id: int = 1,
        bed_type: str = "textured_plate",
        timelapse: bool = False,
        bed_levelling: bool = True,
        flow_cali: bool = True,
        vibration_cali: bool = True,
        use_ams: bool = False,
        ams_slot: int = 0,
        remote_path: Optional[str] = None,
    ) -> bool:
        """Dispatches an already-uploaded 3MF project to print on the configured Bambu printer."""
        if not self.ip or not self.serial or not self.access_code:
            return False
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            print("[BambuMQTT] paho-mqtt not installed. Cannot send print job.")
            return False

        client_kwargs: Dict[str, Any] = {"client_id": f"vlm_print_{int(time.time())}"}
        if hasattr(mqtt, "CallbackAPIVersion"):
            client_kwargs["callback_api_version"] = mqtt.CallbackAPIVersion.VERSION1
        client = mqtt.Client(**client_kwargs)
        client.username_pw_set(self.user, self.access_code)

        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        client.tls_set_context(context)

        clean_path = (remote_path or f"/{filename}").lstrip("/")
        print_cmd: Dict[str, Any] = {
            "command": "project_file",
            "param": f"Metadata/plate_{plate_id}.gcode",
            "subtask_name": filename,
            "url": f"ftp:///{clean_path}",
            "bed_type": bed_type,
            "timelapse": bool(timelapse),
            "bed_levelling": bool(bed_levelling),
            "flow_cali": bool(flow_cali),
            "vibration_cali": bool(vibration_cali),
            "use_ams": bool(use_ams),
            "sequence_id": "2",
        }
        if use_ams:
            print_cmd["ams_mapping"] = [int(ams_slot)]

        payload = {"print": print_cmd}

        try:
            client.connect(self.ip, config.bambu.port_mqtt, keepalive=10)
            client.loop_start()
            client.publish(self.request_topic, json.dumps(payload), qos=1)
            time.sleep(1)
            client.loop_stop()
            client.disconnect()
            return True
        except Exception as e:
            print(f"[BambuMQTT] Print dispatch failed: {e}")
            return False
