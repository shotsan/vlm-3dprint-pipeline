"""High-level Bambu Lab printer controller orchestrating upload, print, and monitoring."""

from pathlib import Path
from typing import Dict, Any, Optional

from vlm_pipeline.bambu.ftps_uploader import BambuFTPSClient
from vlm_pipeline.bambu.mqtt_client import BambuMQTTClient
from vlm_pipeline.config import config


class BambuPrinterController:
    """End-to-end controller for Bambu Lab printers (P2S, P1S, X1C, A1, H2D, etc.)."""

    def __init__(
        self,
        ip: Optional[str] = None,
        serial: Optional[str] = None,
        access_code: Optional[str] = None,
        model_name: Optional[str] = None
    ):
        self.ip = ip if ip is not None else config.bambu.ip
        self.serial = serial if serial is not None else config.bambu.serial
        self.access_code = access_code if access_code is not None else config.bambu.access_code
        self.model_name = model_name if model_name is not None else config.bambu.model_name

        self.ftps = BambuFTPSClient(ip=self.ip, access_code=self.access_code)
        self.mqtt = BambuMQTTClient(ip=self.ip, serial=self.serial, access_code=self.access_code)

    def configure(
        self,
        ip: str = "",
        serial: str = "",
        access_code: str = "",
        model_name: str = ""
    ) -> None:
        """Updates active printer target at runtime."""
        self.ip = ip
        self.serial = serial
        self.access_code = access_code
        self.model_name = model_name
        self.ftps = BambuFTPSClient(ip=self.ip, access_code=self.access_code)
        self.mqtt = BambuMQTTClient(ip=self.ip, serial=self.serial, access_code=self.access_code)

    def print_model(
        self,
        file_path: Path,
        auto_start: bool = True,
        print_settings: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Uploads a sliced .gcode.3mf file over local FTPS and triggers
        the automated print job via local MQTT using the user's PrintSettings.
        """
        if not self.ip or not self.serial or not self.access_code:
            return {
                "success": False,
                "error": "Printer IP, serial, and LAN access code must be configured before printing."
            }
        filename = file_path.name
        label = self.model_name or "Bambu Lab Printer"
        print(f"[Controller] Uploading {filename} to {label} at {self.ip}...")

        upload_ok = self.ftps.upload_file(file_path, remote_filename=filename)
        if not upload_ok:
            detail = f": {self.ftps.last_error}" if self.ftps.last_error else ""
            return {
                "success": False,
                "error": f"Failed to upload file to printer via FTPS{detail}"
            }

        if auto_start:
            print(f"[Controller] Triggering print job for {filename} (remote: {self.ftps.last_remote_path})...")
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
                "filename": filename,
                "remote_path": self.ftps.last_remote_path,
                "status": "PRINT_INITIATED" if start_ok else "DISPATCH_FAILED"
            }

        return {
            "success": True,
            "filename": filename,
            "status": "UPLOADED_READY_ON_SD"
        }

    def get_status(self, timeout_sec: int = 4) -> Dict[str, Any]:
        """Fetches live printer telemetry."""
        return self.mqtt.get_status(timeout_sec=timeout_sec)
