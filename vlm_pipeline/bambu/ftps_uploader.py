"""FTPS uploader for Bambu Lab printers (P2S, P1S, X1C, A1, etc.) over local LAN."""

import ftplib
import socket
import ssl
from pathlib import Path
from typing import Optional
from vlm_pipeline.config import config


class ImplicitFTP_TLS(ftplib.FTP_TLS):
    """FTP_TLS subclass supporting implicit TLS on port 990 + TLS session reuse required by Bambu Lab vsftpd."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._sock = None

    @property
    def sock(self):
        return self._sock

    @sock.setter
    def sock(self, value):
        if value is not None and not isinstance(value, ssl.SSLSocket):
            value = self.context.wrap_socket(value, server_hostname=self.host)
        self._sock = value

    def connect(self, host: str = "", port: int = 990, timeout: float = 30, source_address=None):
        if host != "":
            self.host = host
        if port > 0:
            self.port = port
        if timeout != -999:
            self.timeout = timeout
        if source_address is not None:
            self.source_address = source_address

        raw_sock = socket.create_connection(
            (self.host, self.port),
            self.timeout,
            source_address=self.source_address
        )
        self.af = raw_sock.family
        self.sock = raw_sock
        self.file = self.sock.makefile("r", encoding=self.encoding)
        self.welcome = self.getresp()
        return self.welcome

    def ntransfercmd(self, cmd, rest=None):
        """Reuses control channel TLS session for passive data connections (required by Bambu vsftpd)."""
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(
                conn,
                server_hostname=self.host,
                session=self.sock.session
            )
        return conn, size

    def storbinary(self, cmd, fp, blocksize=8192, callback=None, rest=None):
        """Uploads binary file without blocking on TLS unwrap (Bambu vsftpd drops close_notify)."""
        self.voidcmd("TYPE I")
        with self.transfercmd(cmd, rest) as conn:
            while True:
                buf = fp.read(blocksize)
                if not buf:
                    break
                conn.sendall(buf)
                if callback:
                    callback(buf)
        return self.voidresp()


class BambuFTPSClient:
    """Uploads print files directly to Bambu Lab storage via implicit FTPS (handles /cache and /)."""

    def __init__(self, ip: str = None, access_code: str = None, port: int = 990):
        self.ip = ip if ip is not None else config.bambu.ip
        self.access_code = access_code if access_code is not None else config.bambu.access_code
        self.port = port
        self.user = config.bambu.mqtt_user
        self.last_error: Optional[str] = None
        self.last_remote_path: Optional[str] = None

    def upload_file(self, local_path: Path, remote_filename: str = None) -> bool:
        """Uploads a .gcode.3mf file to /cache (preferred on P2S/X1C/H2D) or root /."""
        self.last_error = None
        self.last_remote_path = None
        if not remote_filename:
            remote_filename = local_path.name

        if not self.ip or not self.access_code:
            self.last_error = "Printer IP or LAN Access Code is not configured."
            return False

        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE

        ftps = None
        try:
            ftps = ImplicitFTP_TLS(context=context)
            ftps.connect(host=self.ip, port=self.port, timeout=15)
            ftps.login(user=self.user, passwd=self.access_code)
            ftps.prot_p()  # Enforce data protection (PBSZ 0, PROT P)
            ftps.set_pasv(True)

            # Inspect visible root entries to pick writable target (/cache on P2S/X1C/H2D vs / on P1S/A1)
            root_entries = []
            try:
                root_entries = ftps.nlst()
                print(f"[BambuFTPS] Root listing on {self.ip}: {root_entries}")
            except Exception as list_err:
                print(f"[BambuFTPS] Could not list root directory: {list_err}")

            normalized = {e.strip("/").lower() for e in root_entries}
            candidate_targets = []
            if "cache" in normalized:
                candidate_targets.append(("cache", f"/cache/{remote_filename}"))
                candidate_targets.append(("", f"/{remote_filename}"))
            else:
                candidate_targets.append(("", f"/{remote_filename}"))
                candidate_targets.append(("cache", f"/cache/{remote_filename}"))

            errors = []
            for target_dir, full_remote_path in candidate_targets:
                try:
                    ftps.cwd("/")
                    if target_dir:
                        ftps.cwd(target_dir)
                    with open(local_path, "rb") as f:
                        ftps.storbinary(f"STOR {remote_filename}", f)
                    self.last_remote_path = full_remote_path
                    print(f"[BambuFTPS] Uploaded successfully to {full_remote_path}")
                    try:
                        ftps.quit()
                    except Exception:
                        ftps.close()
                    return True
                except Exception as attempt_err:
                    print(f"[BambuFTPS] Attempt {full_remote_path} failed: {attempt_err}")
                    errors.append(f"{full_remote_path}: {attempt_err}")

            joined = " | ".join(errors)
            hint = ""
            if "553" in joined:
                hint = (
                    " (Hint: 553 means storage is not writable via LAN FTPS — "
                    "check that USB/SD storage is inserted and not full, or enable LAN Only + Developer Mode on the P2S screen.)"
                )
            self.last_error = f"{joined}{hint}"
            return False
        except Exception as e:
            self.last_error = str(e)
            print(f"[BambuFTPS] Upload failed: {e}")
            return False
        finally:
            if ftps is not None:
                try:
                    ftps.close()
                except Exception:
                    pass
