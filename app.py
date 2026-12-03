#!/usr/bin/env python3
"""Egyszerű HTTP felület a sparkx.py parancssori vezérlőhöz."""
import json
import os
import subprocess
import sys
import threading
import uuid
from types import SimpleNamespace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
JOBS = {}
LOCK = threading.Lock()


def base_command():
    return [sys.executable, str(ROOT / "sparkx.py")]


def run_job(job_id, command):
    job = JOBS[job_id]
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True,
                                   encoding="utf-8", errors="replace")
        job["pid"] = process.pid
        for line in process.stdout:
            with LOCK:
                job["lines"].append(line.rstrip())
        code = process.wait()
        with LOCK:
            job["status"] = "Kész" if code == 0 else f"Hiba (kilépési kód: {code})"
    except Exception as error:
        with LOCK:
            job["lines"].append(f"Szerverhiba: {error}")
            job["status"] = "Hiba"


def create_job(command):
    job_id = uuid.uuid4().hex[:10]
    with LOCK:
        JOBS[job_id] = {"status": "Fut", "lines": [], "command": command, "pid": None}
    threading.Thread(target=run_job, args=(job_id, command), daemon=True).start()
    return job_id


def options(data, require_file=False):
    command = base_command()
    ip = str(data.get("ip", "")).strip()
    if ip:
        command += ["--ip", ip]
    filename = str(data.get("file", "")).strip()
    if require_file and not filename:
        raise ValueError("Válassz egy G-code fájlt.")
    if filename:
        command += ["--file", filename]
    slot = str(data.get("slot", "")).upper()
    if slot and slot in "ABCD":
        command += ["--slot", slot]
    mappings = data.get("maps", [])
    if not isinstance(mappings, list):
        raise ValueError("Hibás CFS hozzárendelés.")
    for item in mappings:
        item = str(item).strip().upper()
        if item:
            command += ["--map", item]
    for flag, argument in (("ignoreColor", "--ignore-color"), ("noCalibration", "--no-calibration"),
                           ("noTimelapse", "--no-timelapse"), ("timelapseManual", "--timelapse-manual"),
                           ("noLight", "--no-light"), ("cfsNoAck", "--cfs-no-ack")):
        if data.get(flag):
            command.append(argument)
    return command


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, payload, code=200):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/":
            raw = (ROOT / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif self.path == "/api/config":
            self.reply({"ip": os.getenv("PRINTER_IP", "").strip()})
        elif self.path.startswith("/api/job/"):
            job_id = self.path.rsplit("/", 1)[-1]
            with LOCK:
                job = JOBS.get(job_id)
                result = dict(job) if job else None
            self.reply(result or {"error": "A feladat már nem található."}, 200 if result else 404)
        else:
            self.reply({"error": "Nincs ilyen végpont."}, 404)

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(data, dict):
                raise ValueError("Hibás kérés.")
            if self.path == "/api/test":
                from sparkx import Printer
                ip = str(data.get("ip", "")).strip() or os.getenv("PRINTER_IP", "").strip()
                if not ip:
                    raise ValueError("Add meg a nyomtató IP-címét a felületen vagy a PRINTER_IP környezeti változóban.")
                args = SimpleNamespace(ip=ip, ws_port=9999)
                with Printer(args) as printer:
                    printer.files()
                self.reply({"message": "A nyomtató elérhető és válaszol."})
                return
            elif self.path == "/api/list":
                from sparkx import Printer
                ip = str(data.get("ip", "")).strip() or os.getenv("PRINTER_IP", "").strip()
                if not ip:
                    raise ValueError("Add meg a nyomtató IP-címét a felületen vagy a PRINTER_IP környezeti változóban.")
                args = SimpleNamespace(ip=ip, ws_port=9999)
                with Printer(args) as printer:
                    files = [{"name": f.get("name") or f.get("path"), "path": f.get("path")}
                             for f in printer.files() if isinstance(f.get("path"), str) and f["path"].lower().endswith(".gcode")]
                self.reply({"files": files})
                return
            elif self.path == "/api/slots":
                command = options({"ip": data.get("ip", "")}) + ["--slots"]
            elif self.path == "/api/run":
                command = options(data, require_file=True)
                if data.get("start"):
                    command.append("--start")
                    at = str(data.get("at", "")).strip()
                    delay = data.get("delay")
                    if at:
                        command += ["--at", at]
                    elif delay not in (None, "", 0, "0"):
                        command += ["--delay", str(delay)]
            else:
                self.reply({"error": "Nincs ilyen végpont."}, 404)
                return
            self.reply({"id": create_job(command)})
        except (ValueError, json.JSONDecodeError) as error:
            self.reply({"error": str(error)}, 400)
        except Exception as error:
            self.reply({"error": str(error)}, 500)


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8080"))
    print(f"SPARKX Web GUI: http://0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
