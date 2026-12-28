"""Local HTTP server for the Galaxy Tab S7 family dashboard PWA and state API."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from .domain_sync import (
    CUSTOM_IMAGE_KEYS,
    DEFAULTS,
    FIXED_LOCATION,
    LIMITS,
    PATTERNS,
    SUPPORTED_THEMES,
)
from .json_store import (
    AssetPort,
    ClockPort,
    FilesystemAssetPort,
    JsonFilePort,
    StatePort,
    SystemClock,
)
from .state_v2 import MAX_BODY_BYTES, StateV2Error, StateV2Store

TIME_RE = re.compile(PATTERNS["time"].removesuffix("$") + r"\Z")
DATE_RE = re.compile(PATTERNS["date"].removesuffix("$") + r"\Z")
_SURROGATE_RE = re.compile(r"[\ud800-\udfff]")
_MAX_IMAGE_LEN = LIMITS["maxImageLength"]
_CHILD_MAX = LIMITS["childNameMaxLength"]
_SCHOOL_MAX = LIMITS["schoolLabelMaxLength"]
_LOC_ID_MAX = LIMITS["locationIdMaxLength"]
_LOC_NAME_MAX = LIMITS["locationNameMaxLength"]
_LEGACY_REPLACED_NAME = DEFAULTS["legacyReplacedChildName"]
_DEFAULT_CHILD_NAME = DEFAULTS["childName"]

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


def default_dashboard_state(today_str: str | None = None, *, clock: ClockPort | None = None) -> dict[str, Any]:
    """Return the initial validated dashboard state for a family tablet."""
    day = today_str or (clock.today_iso() if clock is not None else dt.date.today().isoformat())
    return {
        "theme": DEFAULTS["theme"],
        "childName": _DEFAULT_CHILD_NAME,
        "schoolLabel": DEFAULTS["schoolLabel"],
        "departureTime": DEFAULTS["departureTime"],
        "prepStartTime": DEFAULTS["prepStartTime"],
        "stepsCompleted": [False, False, False, False],
        "lastStampedDate": day,
        "location": dict(FIXED_LOCATION),
        "soundEnabled": True,
        "ttsEnabled": True,
        "customImages": {key: None for key in CUSTOM_IMAGE_KEYS},
    }


def _check_utf8(value: str) -> None:
    if not value.isascii() and _SURROGATE_RE.search(value) is not None:
        raise ValueError("Invalid Unicode surrogate")


def _require_str(value: Any, name: str, *, min_len: int = 1, max_len: int = 40) -> str:
    if type(value) is not str:
        raise ValueError(f"{name} must be a string")
    _check_utf8(value)
    stripped = value.strip()
    if len(stripped) < min_len or len(stripped) > max_len:
        raise ValueError(f"{name} length must be between {min_len} and {max_len}")
    return stripped


def validate_dashboard_state(payload: dict[str, Any], *, clock: ClockPort | None = None) -> dict[str, Any]:
    """Validate and normalize incoming v1 dashboard state."""
    if type(payload) is not dict:
        raise ValueError("State payload must be a JSON object")

    defaults = default_dashboard_state(clock=clock)
    merged = {**defaults, **payload}

    allowed_top_keys = set(defaults.keys())
    extra_keys = set(merged.keys()) - allowed_top_keys
    if extra_keys:
        raise ValueError(f"Unsupported state fields: {sorted(extra_keys)}")

    theme = merged["theme"]
    if type(theme) is not str or theme not in SUPPORTED_THEMES:
        raise ValueError(f"Invalid theme {theme!r}; expected one of {SUPPORTED_THEMES}")

    child_name = _require_str(merged["childName"], "childName", min_len=1, max_len=_CHILD_MAX)
    if child_name == _LEGACY_REPLACED_NAME:
        child_name = defaults["childName"]
    school_label = _require_str(merged["schoolLabel"], "schoolLabel", min_len=1, max_len=_SCHOOL_MAX)

    departure_time = merged["departureTime"]
    if type(departure_time) is not str or not TIME_RE.match(departure_time):
        raise ValueError(f"Invalid departureTime {departure_time!r}; expected HH:MM")

    prep_start_time = merged["prepStartTime"]
    if type(prep_start_time) is not str or not TIME_RE.match(prep_start_time):
        raise ValueError(f"Invalid prepStartTime {prep_start_time!r}; expected HH:MM")

    steps = merged["stepsCompleted"]
    if type(steps) is not list or len(steps) != 4 or not all(type(v) is bool for v in steps):
        raise ValueError("stepsCompleted must be an array of 4 booleans")

    last_date = merged["lastStampedDate"]
    if type(last_date) is not str or not DATE_RE.match(last_date):
        raise ValueError(f"Invalid lastStampedDate {last_date!r}; expected YYYY-MM-DD")

    try:
        dt.date.fromisoformat(last_date)
    except ValueError as exc:
        raise ValueError("lastStampedDate must be a real calendar date") from exc

    loc = merged["location"]
    if type(loc) is not dict:
        raise ValueError("location must be an object")
    extra_loc_keys = set(loc.keys()) - {"id", "name", "lat", "lon"}
    if extra_loc_keys:
        raise ValueError(f"Unsupported location fields: {sorted(extra_loc_keys)}")
    _require_str(loc.get("id"), "location.id", min_len=1, max_len=_LOC_ID_MAX)
    _require_str(loc.get("name"), "location.name", min_len=1, max_len=_LOC_NAME_MAX)
    lat = loc.get("lat")
    lon = loc.get("lon")
    if type(lat) not in (int, float) or not math.isfinite(lat) or not (-90.0 <= float(lat) <= 90.0):
        raise ValueError("location.lat must be a number in [-90, 90]")
    if type(lon) not in (int, float) or not math.isfinite(lon) or not (-180.0 <= float(lon) <= 180.0):
        raise ValueError("location.lon must be a number in [-180, 180]")

    sound_enabled = merged["soundEnabled"]
    tts_enabled = merged["ttsEnabled"]
    if type(sound_enabled) is not bool or type(tts_enabled) is not bool:
        raise ValueError("soundEnabled and ttsEnabled must be booleans")

    raw_images = merged["customImages"]
    if type(raw_images) is not dict:
        raise ValueError("customImages must be an object")
    extra_img_keys = set(raw_images.keys()) - set(CUSTOM_IMAGE_KEYS)
    if extra_img_keys:
        raise ValueError(f"Unsupported customImages keys: {sorted(extra_img_keys)}")
    clean_images: dict[str, str | None] = {}
    for key in CUSTOM_IMAGE_KEYS:
        val = raw_images.get(key)
        if val is not None:
            if type(val) is not str or len(val) > _MAX_IMAGE_LEN:
                raise ValueError(f"customImages.{key} must be null or a string <= 2,000,000 characters")
            _check_utf8(val)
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


def _clone_v1(state: dict[str, Any]) -> dict[str, Any]:
    return {
        **state,
        "stepsCompleted": list(state["stepsCompleted"]),
        "location": dict(state["location"]),
        "customImages": dict(state["customImages"]),
    }


class LegacyStateStore:
    """Thread-safe v1 dashboard state store backed by an injectable StatePort."""

    def __init__(
        self,
        state_file: Path | None = None,
        *,
        port: StatePort | None = None,
        clock: ClockPort | None = None,
        backing_store: dict[str, Any] | None = None,
    ) -> None:
        self._port = port if port is not None else (JsonFilePort(state_file, indent=2) if state_file is not None else None)
        self._clock = clock if clock is not None else SystemClock()
        self._backing_store = backing_store
        self._lock = threading.Lock()
        self._available = False
        self._read_failed = False

        if backing_store is not None and "state" in backing_store:
            self._state = validate_dashboard_state(backing_store["state"], clock=self._clock)
        elif self._port is not None:
            try:
                loaded = self._port.load()
                if loaded is None:
                    self._state = default_dashboard_state(clock=self._clock)
                else:
                    if type(loaded) is not dict or set(loaded) != set(default_dashboard_state(clock=self._clock)):
                        raise ValueError("Incomplete saved state")
                    self._state = validate_dashboard_state(loaded, clock=self._clock)
                    self._available = True
            except (OSError, UnicodeError, ValueError, RecursionError, OverflowError):
                self._state = default_dashboard_state(clock=self._clock)
                self._read_failed = True
        else:
            self._state = default_dashboard_state(clock=self._clock)

        if self._backing_store is not None and "state" not in self._backing_store:
            self._backing_store["state"] = _clone_v1(self._state)
        self._cached_bytes = (
            b"" if self._read_failed
            else json.dumps(self._state, ensure_ascii=False, allow_nan=False).encode("utf-8")
        )

    @property
    def available(self) -> bool:
        with self._lock:
            return self._available

    def read(self) -> dict[str, Any]:
        with self._lock:
            if self._read_failed:
                raise StateV2Error(500, "STATE_READ_FAILED")
            return _clone_v1(self._state)

    def read_json_bytes(self) -> bytes:
        with self._lock:
            if self._read_failed:
                raise StateV2Error(500, "STATE_READ_FAILED")
            return self._cached_bytes

    def update(self, payload: Any) -> dict[str, Any]:
        with self._lock:
            if self._read_failed:
                raise StateV2Error(500, "STATE_READ_FAILED")
            if type(payload) is not dict:
                raise ValueError("State payload must be a JSON object")
            previous = self._state
            candidate = {**previous, **payload}
            if type(payload.get("customImages")) is dict:
                candidate["customImages"] = {**previous["customImages"], **payload["customImages"]}
            validated = validate_dashboard_state(candidate, clock=self._clock)
            encoded = json.dumps(validated, ensure_ascii=False, allow_nan=False).encode("utf-8")
            if self._port is not None:
                self._port.save(validated)
                self._available = True
            self._state = validated
            self._cached_bytes = encoded
            if self._backing_store is not None:
                self._backing_store["state"] = _clone_v1(validated)
            return _clone_v1(validated)


def _json_response(status: int, body: bytes) -> tuple[int, dict[str, str], bytes]:
    return (
        status,
        {
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Length": str(len(body)),
        },
        body,
    )


def _json_error(status: int, code: str) -> tuple[int, dict[str, str], bytes]:
    return _json_response(status, json.dumps({"ok": False, "error": code}, ensure_ascii=False).encode("utf-8"))


class DashboardRouter:
    """Framework-agnostic HTTP router operating over injected stores and asset port."""

    def __init__(
        self,
        legacy_store: LegacyStateStore,
        v2_store: StateV2Store,
        asset_port: AssetPort,
        *,
        items_store: dict[str, Any] | None = None,
    ) -> None:
        self.legacy_store = legacy_store
        self.v2_store = v2_store
        self.asset_port = asset_port
        self.items_store = items_store if items_store is not None else {}

    def handle_get(self, path: str) -> tuple[int, dict[str, str], bytes]:
        req_path = urlparse(path).path
        if req_path == "/api/health":
            payload = {
                "ok": True,
                "items": len(self.items_store.get("items", [])),
                "app": "family_dashboard",
                "themes": list(SUPPORTED_THEMES),
                "stateApiVersions": [1, 2],
                "legacyStateAvailable": self.legacy_store.available,
            }
            return _json_response(200, json.dumps(payload, ensure_ascii=False).encode("utf-8"))

        if req_path == "/api/state":
            try:
                return _json_response(200, self.legacy_store.read_json_bytes())
            except StateV2Error as exc:
                return _json_error(exc.status, exc.code)

        if req_path == "/api/v2/state":
            try:
                return _json_response(200, self.v2_store.read_json_bytes())
            except StateV2Error as exc:
                return _json_error(exc.status, exc.code)

        rel_path = "index.html" if req_path == "/" else unquote(req_path).lstrip("/")
        asset = self.asset_port.read_asset(rel_path)
        if asset is None:
            return 404, {}, b""
        body, mime = asset
        return (
            200,
            {
                "Content-Type": mime,
                "Cache-Control": "no-cache",
                "Content-Length": str(len(body)),
            },
            body,
        )

    def handle_post_json(self, path: str, raw: bytes) -> tuple[int, dict[str, str], bytes]:
        req_path = urlparse(path).path
        if req_path not in ("/api/state", "/api/v2/state"):
            return 404, {}, b""
        try:
            payload = json_decode(raw.decode("utf-8"))
        except (ValueError, UnicodeError, RecursionError, OverflowError):
            return _json_error(400, "INVALID_STATE")

        if req_path == "/api/v2/state":
            try:
                result = self.v2_store.write(payload)
            except (ValueError, RecursionError, OverflowError):
                return _json_error(400, "INVALID_STATE")
            except StateV2Error as exc:
                return _json_error(exc.status, exc.code)
            return _json_response(200, json.dumps(result, ensure_ascii=False).encode("utf-8"))

        try:
            validated = self.legacy_store.update(payload)
        except (ValueError, RecursionError, OverflowError):
            return _json_error(400, "INVALID_STATE")
        except StateV2Error as exc:
            return _json_error(exc.status, exc.code)
        except OSError:
            return _json_error(500, "Unable to persist dashboard state")
        return _json_response(200, json.dumps(validated, ensure_ascii=False).encode("utf-8"))


# Keep decode_json imported at module scope for handle_post_json
from .json_store import decode_json as json_decode  # noqa: E402


def make_handler(
    web_dir: Path,
    store: dict[str, Any],
    state_file: Path | None = None,
    state_v2_file: Path | None = None,
):
    """Create a request handler serving static PWA files and dashboard state endpoints."""
    legacy_store = LegacyStateStore(state_file=state_file, backing_store=store)
    v2_store = StateV2Store(state_v2_file)
    asset_port = FilesystemAssetPort(web_dir, MIME_TYPES)
    router = DashboardRouter(legacy_store, v2_store, asset_port, items_store=store)

    class Handler(BaseHTTPRequestHandler):
        def _write_response(self, status: int, headers: dict[str, str], body: bytes) -> None:
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            if body:
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

        def do_GET(self) -> None:
            status, headers, body = router.handle_get(self.path)
            self._write_response(status, headers, body)

        def do_POST(self) -> None:
            req_path = urlparse(self.path).path
            if req_path not in ("/api/state", "/api/v2/state"):
                self._write_response(404, {}, b"")
                return
            try:
                raw = self._read_body()
            except StateV2Error as exc:
                status, headers, body = _json_error(exc.status, exc.code)
                self._write_response(status, headers, body)
                return
            if raw is None:
                return
            status, headers, body = router.handle_post_json(self.path, raw)
            self._write_response(status, headers, body)

        def _reject_upload(self, status: int, code: str) -> None:
            # Windows may reset the connection before the client receives the
            # error if we close a socket with unread request bytes.
            s, headers, body = _json_error(status, code)
            self._write_response(s, headers, body)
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
    return DashboardHTTPServer(
        (host, port),
        make_handler(web_dir, backing_store, state_file=state_file, state_v2_file=state_v2_file),
    )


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
    parser.add_argument(
        "--state-v2-file",
        default=None,
        help="Optional v2 mirror path (default: .local/dashboard_state_v2.json)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    project_root = Path(__file__).resolve().parents[2]
    web_dir = project_root / "web"
    state_file = Path(args.state_file).expanduser() if args.state_file else default_state_file(project_root)
    state_v2_file = Path(args.state_v2_file).expanduser() if args.state_v2_file else default_state_v2_file(project_root)
    server = start_server(
        web_dir, host=args.host, port=args.port, state_file=state_file, state_v2_file=state_v2_file
    )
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
