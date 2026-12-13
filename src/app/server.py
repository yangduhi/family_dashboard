"""Local HTTP server for the Galaxy Tab S7 family dashboard PWA and state API."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from .json_store import atomic_write_json, decode_json
from .state_v2 import MAX_BODY_BYTES, StateV2Error, StateV2Store

SUPPORTED_THEMES = ("babyshark", "pororo", "tayo", "numberblocks", "numberblocks610", "carbot")
TIME_RE = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
CUSTOM_IMAGE_KEYS = (
    "mascot",
    "mascot_babyshark",
    "mascot_pororo",
    "mascot_tayo",
    "mascot_numberblocks",
    "mascot_numberblocks610",
    "mascot_carbot",
    "stamp",
    "stamp_babyshark",
    "stamp_pororo",
    "stamp_tayo",
    "stamp_numberblocks",
    "stamp_numberblocks610",
    "stamp_carbot",
    "step1",
    "step2",
    "step3",
    "step4",
)
FIXED_LOCATION: dict[str, Any] = {
    "id": "gangdong-sangil",
    "name": "서울 강동구 상일동",
    "lat": 37.5566,
    "lon": 127.1654,
}

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".ico": "image/x-icon",
    ".wav": "audio/wav",
    ".woff2": "font/woff2",
}


def default_dashboard_state(today_str: str | None = None) -> dict[str, Any]:
    """Return the initial validated dashboard state for a family tablet."""
    day = today_str or dt.date.today().isoformat()
    return {
        "theme": "babyshark",
        "childName": "친구야",
        "schoolLabel": "어린이집",
        "departureTime": "08:50",
        "prepStartTime": "07:50",
        "stepsCompleted": [False, False, False, False],
        "lastStampedDate": day,
        "location": dict(FIXED_LOCATION),
        "soundEnabled": True,
        "ttsEnabled": True,
        "customImages": {key: None for key in CUSTOM_IMAGE_KEYS},
    }


def _require_str(value: Any, name: str, *, min_len: int = 1, max_len: int = 40) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    stripped = value.strip()
    if len(stripped) < min_len or len(stripped) > max_len:
        raise ValueError(f"{name} length must be between {min_len} and {max_len}")
    return stripped


def validate_dashboard_state(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate incoming dashboard state against contracts/api/dashboard_state.schema.json."""
    if not isinstance(payload, dict):
        raise ValueError("State payload must be a JSON object")
    # Validate transport encoding before either the memory or disk commit.
    json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")

    defaults = default_dashboard_state()
    merged = {**defaults, **payload}

    allowed_top_keys = set(defaults.keys())
    extra_keys = set(merged.keys()) - allowed_top_keys
    if extra_keys:
        raise ValueError(f"Unsupported state fields: {sorted(extra_keys)}")

    theme = merged["theme"]
    if theme not in SUPPORTED_THEMES:
        raise ValueError(f"Invalid theme {theme!r}; expected one of {SUPPORTED_THEMES}")

    child_name = _require_str(merged["childName"], "childName", min_len=1, max_len=20)
    if child_name == "우리 딸":
        child_name = defaults["childName"]
    school_label = _require_str(merged["schoolLabel"], "schoolLabel", min_len=1, max_len=20)

    departure_time = merged["departureTime"]
    if not isinstance(departure_time, str) or not TIME_RE.fullmatch(departure_time):
        raise ValueError(f"Invalid departureTime {departure_time!r}; expected HH:MM")

    prep_start_time = merged["prepStartTime"]
    if not isinstance(prep_start_time, str) or not TIME_RE.fullmatch(prep_start_time):
        raise ValueError(f"Invalid prepStartTime {prep_start_time!r}; expected HH:MM")

    steps = merged["stepsCompleted"]
    if not isinstance(steps, list) or len(steps) != 4 or not all(isinstance(v, bool) for v in steps):
        raise ValueError("stepsCompleted must be an array of 4 booleans")

    last_date = merged["lastStampedDate"]
    if not isinstance(last_date, str) or not DATE_RE.fullmatch(last_date):
        raise ValueError(f"Invalid lastStampedDate {last_date!r}; expected YYYY-MM-DD")

    try:
        dt.date.fromisoformat(last_date)
    except ValueError as exc:
        raise ValueError("lastStampedDate must be a real calendar date") from exc

    loc = merged["location"]
    if not isinstance(loc, dict):
        raise ValueError("location must be an object")
    extra_loc_keys = set(loc.keys()) - {"id", "name", "lat", "lon"}
    if extra_loc_keys:
        raise ValueError(f"Unsupported location fields: {sorted(extra_loc_keys)}")
    _require_str(loc.get("id"), "location.id", min_len=1, max_len=32)
    _require_str(loc.get("name"), "location.name", min_len=1, max_len=40)
    lat = loc.get("lat")
    lon = loc.get("lon")
    if isinstance(lat, bool) or not isinstance(lat, (int, float)) or not (-90.0 <= float(lat) <= 90.0):
        raise ValueError("location.lat must be a number in [-90, 90]")
    if isinstance(lon, bool) or not isinstance(lon, (int, float)) or not (-180.0 <= float(lon) <= 180.0):
        raise ValueError("location.lon must be a number in [-180, 180]")

    sound_enabled = merged["soundEnabled"]
    tts_enabled = merged["ttsEnabled"]
    if not isinstance(sound_enabled, bool) or not isinstance(tts_enabled, bool):
        raise ValueError("soundEnabled and ttsEnabled must be booleans")

    raw_images = merged["customImages"]
    if not isinstance(raw_images, dict):
        raise ValueError("customImages must be an object")
    extra_img_keys = set(raw_images.keys()) - set(CUSTOM_IMAGE_KEYS)
    if extra_img_keys:
        raise ValueError(f"Unsupported customImages keys: {sorted(extra_img_keys)}")
    clean_images: dict[str, str | None] = {}
    for key in CUSTOM_IMAGE_KEYS:
        val = raw_images.get(key)
        if val is not None and (not isinstance(val, str) or len(val) > 2_000_000):
            raise ValueError(f"customImages.{key} must be null or a string <= 2,000,000 characters")
        clean_images[key] = val

    return {
        "theme": theme,
        "childName": child_name,
        "schoolLabel": school_label,
        "departureTime": departure_time,
        "prepStartTime": prep_start_time,
        "stepsCompleted": list(steps),
        "lastStampedDate": last_date,
        "location": dict(FIXED_LOCATION),
        "soundEnabled": sound_enabled,
        "ttsEnabled": tts_enabled,
        "customImages": clean_images,
    }


def make_handler(web_dir: Path, store: dict[str, Any], state_file: Path | None = None,
                 state_v2_file: Path | None = None):
    """Create a request handler serving static PWA files and dashboard state endpoints."""
    web_root = web_dir.resolve()
    v2_store = StateV2Store(state_v2_file)
    legacy_write_lock = threading.Lock()
    legacy_state_available = False
    legacy_read_failed = False
    if "state" not in store:
        if state_file is not None:
            try:
                loaded = decode_json(state_file.read_text(encoding="utf-8"))
                if not isinstance(loaded, dict) or set(loaded) != set(default_dashboard_state()):
                    raise ValueError("Incomplete saved state")
                store["state"] = validate_dashboard_state(loaded)
                legacy_state_available = True
            except FileNotFoundError:
                store["state"] = default_dashboard_state()
            except (OSError, ValueError, RecursionError, OverflowError):
                store["state"] = default_dashboard_state()
                legacy_read_failed = True
        else:
            store["state"] = default_dashboard_state()

    def save_legacy(payload):
        nonlocal legacy_state_available
        with legacy_write_lock:
            if legacy_read_failed:
                raise StateV2Error(500, "STATE_READ_FAILED")
            previous = store["state"]
            candidate = {**previous, **payload}
            if isinstance(payload.get("customImages"), dict):
                candidate["customImages"] = {**previous["customImages"], **payload["customImages"]}
            validated = validate_dashboard_state(candidate)
            if state_file is not None:
                atomic_write_json(state_file, validated, indent=2)
                legacy_state_available = True
            store["state"] = validated
            return validated

    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self) -> None:
            req_path = urlparse(self.path).path
            if req_path == "/api/health":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "items": len(store.get("items", [])),
                        "app": "family_dashboard",
                        "themes": list(SUPPORTED_THEMES),
                        "stateApiVersions": [1, 2],
                        "legacyStateAvailable": legacy_state_available,
                    },
                )
                return

            if req_path == "/api/state":
                if legacy_read_failed:
                    self._send_json(500, {"ok": False, "error": "STATE_READ_FAILED"})
                else:
                    self._send_json(200, store["state"])
                return

            if req_path == "/api/v2/state":
                try:
                    self._send_json(200, v2_store.read())
                except StateV2Error as exc:
                    self._send_json(exc.status, {"ok": False, "error": exc.code})
                return

            rel_path = "index.html" if req_path == "/" else unquote(req_path).lstrip("/")
            target = (web_root / rel_path).resolve()
            if not target.is_relative_to(web_root) or not target.is_file():
                self.send_response(404)
                self.end_headers()
                return

            mime = MIME_TYPES.get(target.suffix.lower(), "application/octet-stream")
            body = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            req_path = urlparse(self.path).path
            if req_path == "/api/v2/state":
                self._post_v2()
                return
            if req_path != "/api/state":
                self.send_response(404)
                self.end_headers()
                return

            try:
                raw = self._read_body()
                if raw is None:
                    return
                payload = decode_json(raw.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("State payload must be a JSON object")
                validated = save_legacy(payload)
            except (ValueError, RecursionError, OverflowError):
                self._send_json(400, {"ok": False, "error": "INVALID_STATE"})
                return
            except StateV2Error as exc:
                self._send_json(exc.status, {"ok": False, "error": exc.code})
                return

            except OSError:
                self._send_json(500, {"ok": False, "error": "Unable to persist dashboard state"})
                return
            self._send_json(200, validated)

        def _reject_upload(self, status: int, code: str) -> None:
            # Windows may reset the connection before the client receives the
            # error if we close a socket with unread request bytes.
            self._send_json(status, {"ok": False, "error": code})
            try:
                self.wfile.flush()
                self.connection.shutdown(socket.SHUT_WR)
                self.connection.settimeout(0.1)
                deadline = time.monotonic() + 0.25
                while time.monotonic() < deadline and self.rfile.read1(65536):
                    pass
            except OSError:
                pass

        def _read_body(self) -> bytes | None:
            lengths = self.headers.get_all("Content-Length", [])
            if (len(self.headers.get_all("Content-Type", [])) != 1
                    or self.headers.get_content_type() != "application/json"
                    or self.headers.get("Transfer-Encoding") is not None
                    or len(lengths) != 1 or not re.fullmatch(r"[0-9]+", lengths[0])):
                self._reject_upload(400, "INVALID_STATE")
                return None
            digits = lengths[0].lstrip("0") or "0"
            if len(digits) > len(str(MAX_BODY_BYTES)) or int(digits) > MAX_BODY_BYTES:
                self._reject_upload(413, "PAYLOAD_TOO_LARGE")
                return None
            length = int(digits)
            if length == 0:
                self._reject_upload(400, "INVALID_STATE")
                return None
            self.connection.settimeout(5)
            try:
                raw = self.rfile.read(length)
            except OSError as exc:
                raise StateV2Error(400, "INVALID_STATE") from exc
            if len(raw) != length:
                raise StateV2Error(400, "INVALID_STATE")
            return raw

        def _post_v2(self) -> None:
            try:
                raw = self._read_body()
                if raw is None:
                    return
                payload = decode_json(raw.decode("utf-8"))
                result = v2_store.write(payload)
            except (ValueError, RecursionError, OverflowError):
                self._send_json(400, {"ok": False, "error": "INVALID_STATE"})
            except StateV2Error as exc:
                self._send_json(exc.status, {"ok": False, "error": exc.code})
            else:
                self._send_json(200, result)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    return Handler


class DashboardHTTPServer(ThreadingHTTPServer):
    # Chromium can open speculative connections alongside the PWA's full offline bundle.
    request_queue_size = 64


def start_server(
    web_dir: Path,
    store: dict[str, Any] | None = None,
    host: str = "127.0.0.1",
    port: int = 0,
    state_file: Path | None = None,
    state_v2_file: Path | None = None,
) -> DashboardHTTPServer:
    """Start an HTTPServer bound to host:port serving the dashboard web directory."""
    backing_store = store if store is not None else {"items": []}
    if state_file is not None and state_v2_file is not None and state_file.resolve() == state_v2_file.resolve():
        raise ValueError("v1 and v2 state files must be distinct")
    return DashboardHTTPServer((host, port), make_handler(web_dir, backing_store, state_file=state_file,
                                                          state_v2_file=state_v2_file))


def _discover_lan_ips() -> list[str]:
    ips: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, family=socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            ip = sock.getsockname()[0]
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips


def default_state_file(project_root: Path) -> Path:
    """Return the default runtime state path outside project-control's work/ ledger."""
    return project_root / ".local" / "dashboard_state.json"


def default_state_v2_file(project_root: Path) -> Path:
    return project_root / ".local" / "dashboard_state_v2.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Family Dashboard local server for Galaxy Tab S7")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8080, help="Listen port (default: 8080)")
    parser.add_argument(
        "--state-file",
        default=None,
        help="Runtime state JSON file path (default: .local/dashboard_state.json)",
    )
    parser.add_argument("--state-v2-file", default=None,
                        help="Optional v2 mirror path (default: .local/dashboard_state_v2.json)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    project_root = Path(__file__).resolve().parents[2]
    web_dir = project_root / "web"
    state_file = Path(args.state_file).expanduser() if args.state_file else default_state_file(project_root)
    state_v2_file = Path(args.state_v2_file).expanduser() if args.state_v2_file else default_state_v2_file(project_root)
    server = start_server(web_dir, host=args.host, port=args.port, state_file=state_file,
                          state_v2_file=state_v2_file)
    actual_port = server.server_port

    address = "127.0.0.1" if args.host == "0.0.0.0" else server.server_address[0]
    print(f"[family_dashboard] 서버 시작: http://{address}:{actual_port}")
    if args.host == "0.0.0.0":
        for ip in _discover_lan_ips():
            print(f"[갤럭시 탭 S7 접속 주소] http://{ip}:{actual_port}")
    print("종료하려면 Ctrl+C 를 누르세요.")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n서버를 종료합니다.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
