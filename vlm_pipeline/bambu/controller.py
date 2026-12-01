"""High-level Bambu Lab printer controller supporting BOTH Local LAN Mode and Bambu Cloud Mode."""

from pathlib import Path
from typing import Dict, Any, Optional

from vlm_pipeline.bambu.ftps_uploader import BambuFTPSClient
from vlm_pipeline.bambu.mqtt_client import BambuMQTTClient
from vlm_pipeline.bambu.cloud_client import BambuCloudClient
from vlm_pipeline.config import config


class BambuPrinterController:
    """Dual-mode controller for Bambu Lab printers (P2S, P1S, X1C, A1, etc.): Local LAN + Bambu Cloud."""

    def __init__(
        self,
        ip: Optional[str] = None,
        serial: Optional[str] = None,
        access_code: Optional[str] = None,
        model_name: Optional[str] = None,
        connection_mode: str = "lan",
        cloud_session_file: Optional[Path] = None,
    ):
        self.ip = ip if ip is not None else config.bambu.ip
        self.serial = serial if serial is not None else config.bambu.serial
        self.access_code = access_code if access_code is not None else config.bambu.access_code
        self.model_name = model_name if model_name is not None else config.bambu.model_name
        self.printer_name: str = ""
        self.connection_mode: str = connection_mode if connection_mode in ("lan", "cloud") else "lan"

        self.ftps = BambuFTPSClient(ip=self.ip, access_code=self.access_code)
        self.mqtt = BambuMQTTClient(ip=self.ip, serial=self.serial, access_code=self.access_code)
        self.cloud = BambuCloudClient(session_file=cloud_session_file)

    def set_mode(self, mode: str) -> None:
        if mode in ("lan", "cloud"):
            self.connection_mode = mode

    def configure(
        self,
        ip: str = "",
        serial: str = "",
        access_code: str = "",
        model_name: str = "",
        printer_name: str = "",
        connection_mode: Optional[str] = None,
    ) -> None:
        """Updates active printer target at runtime."""
        if ip or connection_mode == "lan":
            self.ip = ip
        if serial:
            self.serial = serial
        if access_code is not None:
            self.access_code = access_code
        if model_name:
            self.model_name = model_name
        if printer_name:
            self.printer_name = printer_name
        if connection_mode in ("lan", "cloud"):
            self.connection_mode = connection_mode

        self.ftps = BambuFTPSClient(ip=self.ip, access_code=self.access_code)
        self.mqtt = BambuMQTTClient(ip=self.ip, serial=self.serial, access_code=self.access_code)

    def print_model(
        self,
        file_path: Path,
        auto_start: bool = True,
        print_settings: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Dispatches a sliced .gcode.3mf file via the active connection mode:
        - 'lan': Local implicit FTPS upload + local TLS MQTT project_file
        - 'cloud': Bambu Cloud upload + Bambu Cloud MQTT project_file
        """
        if self.connection_mode == "cloud":
            return self.cloud.upload_and_print(
                serial=self.serial,
                file_path=file_path,
                print_settings=print_settings,
            )

        # Local LAN Mode
        if not self.ip or not self.serial or not self.access_code:
            return {
                "success": False,
                "mode": "lan",
                "error": "Printer IP, serial, and LAN access code must be configured for Local LAN mode."
            }
        filename = file_path.name
        label = self.model_name or "Bambu Lab Printer"
        print(f"[Controller] Uploading {filename} to {label} at {self.ip} (LAN mode)...")

        upload_ok = self.ftps.upload_file(file_path, remote_filename=filename)
        if not upload_ok:
            detail = f": {self.ftps.last_error}" if self.ftps.last_error else ""
            return {
                "success": False,
                "mode": "lan",
                "fallback_available": True,
                "error": f"Failed to upload file to printer via FTPS{detail}"
            }

        if auto_start:
            print(f"[Controller] Triggering LAN print job for {filename} (remote: {self.ftps.last_remote_path})...")
            mqtt_kwargs: Dict[str, Any] = {
                "filename": filename,
                "remote_path": self.ftps.last_remote_path,
            }
            if print_settings is not None:
                mqtt_kwargs.update({
                    "bed_type": print_settings.mqtt_bed_type(),
                    "timelapse": print_settings.timelapse,
                    "bed_levelling": print_settings.bed_levelling,
                    "flow_cali": print_settings.flow_cali,
                    "vibration_cali": print_settings.vibration_cali,
                    "use_ams": print_settings.use_ams,
                    "ams_slot": print_settings.ams_slot,
                })
            start_ok = self.mqtt.send_print_job(**mqtt_kwargs)
            return {
                "success": start_ok,
                "mode": "lan",
                "filename": filename,
                "remote_path": self.ftps.last_remote_path,
                "status": "LAN_PRINT_INITIATED" if start_ok else "DISPATCH_FAILED"
            }

        return {
            "success": True,
            "mode": "lan",
            "filename": filename,
            "remote_path": self.ftps.last_remote_path,
            "status": "UPLOADED_READY_ON_STORAGE"
        }

    def get_status(self, timeout_sec: int = 4) -> Dict[str, Any]:
        """Fetches live printer telemetry via active mode (Local LAN MQTT or Bambu Cloud MQTT)."""
        if self.connection_mode == "cloud":
            return self.cloud.get_status(serial=self.serial, timeout_sec=timeout_sec)
        return self.mqtt.get_status(timeout_sec=timeout_sec)
