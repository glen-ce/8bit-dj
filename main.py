"""
FastAPI Backend for the 8-Bit Jukebox MVP.
Coordinates SQLite persistence, WebSockets telemetry, YouTube Music search,
the EBU R128 Audio Pre-fetcher, and the Gemini 2.5 Flash 8-Bit Scene Engine.
"""

import asyncio
import io
import json
import logging
import os
import re
import shutil
import socket
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

import qrcode
import subprocess
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import ai_scene_generator
import audio_engine
import database
import fighter_engine
import wifi_manager

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("jukebox.main")

BASE_DIR = Path(__file__).parent
HOST_PIN = os.getenv("HOST_PIN", "1234").strip()
PORT = int(os.getenv("PORT", "8000"))

_tunnel_url: Optional[str] = None
_tunnel_provider: str = "none"
_tunnel_proc: Optional[asyncio.subprocess.Process] = None
_ytdlp_version_cache: Optional[str] = None


def _read_ytdlp_version() -> str:
    global _ytdlp_version_cache
    if _ytdlp_version_cache:
        return _ytdlp_version_cache
    try:
        res = subprocess.run(
            [sys.executable, "-m", "yt_dlp", "--version"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        ver = (res.stdout or "").strip()
        if ver:
            _ytdlp_version_cache = ver
            return ver
    except Exception:
        pass
    return "unknown"


def get_system_health() -> Dict[str, Any]:
    """Collects lightweight Raspberry Pi / host vitals for the Host Admin Console."""
    cpu_temp_c: Optional[float] = None
    try:
        tz = Path("/sys/class/thermal/thermal_zone0/temp")
        if tz.exists():
            cpu_temp_c = round(int(tz.read_text().strip()) / 1000.0, 1)
    except Exception:
        pass

    mem_used_pct: Optional[int] = None
    try:
        mi = Path("/proc/meminfo")
        if mi.exists():
            vals: Dict[str, int] = {}
            for line in mi.read_text().splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[0] in ("MemTotal:", "MemAvailable:"):
                    vals[parts[0]] = int(parts[1])
            if vals.get("MemTotal:", 0) > 0:
                used = vals["MemTotal:"] - vals.get("MemAvailable:", 0)
                mem_used_pct = int(round((used / vals["MemTotal:"]) * 100))
    except Exception:
        pass

    load_1m: Optional[float] = None
    try:
        load_1m = round(os.getloadavg()[0], 2)
    except Exception:
        pass

    return {
        "is_linux": sys.platform.startswith("linux"),
        "lan_ip": get_lan_ip(),
        "cpu_temp_c": cpu_temp_c,
        "mem_used_pct": mem_used_pct,
        "load_1m": load_1m,
        "tunnel_provider": _tunnel_provider,
        "tunnel_url": _tunnel_url or "",
        "ytdlp_version": _read_ytdlp_version(),
    }


def is_local_device_request(client_host: Optional[str], headers: Any) -> bool:
    """
    Returns True only when accessed directly on the local device (e.g. Raspberry Pi kiosk
    at http://localhost:8000 or http://127.0.0.1:8000), and False when accessed remotely
    over LAN IP (192.168.x.x) or the public SSH reverse tunnel (*.lhr.life).
    """
    if client_host not in ("127.0.0.1", "::1", "localhost"):
        return False
    if headers.get("x-forwarded-for") or headers.get("x-forwarded-host"):
        return False
    host_hdr = (headers.get("host") or "").split(":")[0].strip().lower()
    return host_hdr in ("localhost", "127.0.0.1", "::1")


def get_system_volume() -> int:
    raw = database.get_setting("system_volume", "50")
    try:
        return max(0, min(100, int(raw)))
    except ValueError:
        return 50


def apply_os_system_volume(vol_pct: int) -> None:
    """
    Applies `vol_pct` (0-100) to the OS audio mixer:
    - On Raspberry Pi (PipeWire / WirePlumber): updates WirePlumber saved route volume AND
      sets live `@DEFAULT_AUDIO_SINK@` volume via `wpctl` (plus `pactl` / `amixer` if present).
    - On macOS: sets output volume via `osascript`.
    """
    vol_pct = max(0, min(100, int(vol_pct)))
    vol_float = round(vol_pct / 100.0, 2)
    cubic_vol = round((vol_pct / 100.0) ** 3, 6)
    is_muted = vol_pct == 0

    try:
        if sys.platform.startswith("linux"):
            # 1. Update WirePlumber persisted HDMI route volume so hotplugged HDMI TVs also use vol_pct
            wp_dir = Path.home() / ".local" / "state" / "wireplumber"
            default_routes = wp_dir / "default-routes"
            if default_routes.exists():
                try:
                    content = default_routes.read_text(encoding="utf-8")
                    content = re.sub(
                        r'"channelVolumes":\[[^\]]+\]',
                        f'"channelVolumes":[{cubic_vol}, {cubic_vol}]',
                        content,
                    )
                    content = re.sub(
                        r'"mute":(true|false)',
                        f'"mute":{"true" if is_muted else "false"}',
                        content,
                    )
                    default_routes.write_text(content, encoding="utf-8")
                except Exception as exc:
                    logger.debug(f"WirePlumber default-routes update warning: {exc}")

            # 2. Apply live PipeWire volume via wpctl across user runtime session(s)
            wpctl_bin = shutil.which("wpctl")
            if wpctl_bin:
                uid = os.getuid()
                runtime_dirs = [f"/run/user/{uid}", "/run/user/1000"]
                for rdir in dict.fromkeys(runtime_dirs):
                    if Path(rdir).exists():
                        env = dict(os.environ, XDG_RUNTIME_DIR=rdir)
                        subprocess.run(
                            [wpctl_bin, "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if is_muted else "0"],
                            env=env,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=3,
                        )
                        subprocess.run(
                            [wpctl_bin, "set-volume", "@DEFAULT_AUDIO_SINK@", f"{vol_float:.2f}"],
                            env=env,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=3,
                        )

            pactl_bin = shutil.which("pactl")
            if pactl_bin:
                uid = os.getuid()
                env = dict(os.environ, XDG_RUNTIME_DIR=f"/run/user/{uid}")
                subprocess.run(
                    [pactl_bin, "set-sink-volume", "@DEFAULT_SINK@", f"{vol_pct}%"],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3,
                )
        elif sys.platform == "darwin":
            osascript_bin = shutil.which("osascript")
            if osascript_bin:
                subprocess.run(
                    [osascript_bin, "-e", f"set volume output volume {vol_pct}"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3,
                )
    except Exception as exc:
        logger.warning(f"System volume apply warning: {exc}")


def set_system_volume(vol_pct: int) -> int:
    clamped = max(0, min(100, int(vol_pct)))
    database.set_setting("system_volume", str(clamped))
    apply_os_system_volume(clamped)
    return clamped


def manage_kiosk_window(mode: str = "minimize") -> bool:
    """
    Controls the Raspberry Pi Wayland (labwc) Chromium kiosk window via `wlrctl`:
    - `mode == 'minimize'`: unfullscreens and minimizes Chromium so the Pi desktop & Wi-Fi bar are visible.
    - `mode == 'fullscreen'`: focuses and restores Chromium to fullscreen.
    """
    wlrctl_bin = shutil.which("wlrctl")
    if not wlrctl_bin:
        return False
    uid = os.getuid()
    runtime_dirs = [f"/run/user/{uid}", "/run/user/1000"]
    selectors = [
        "app_id:chromium",
        "app_id:chromium-browser",
        "app_id:Chromium",
        "app_id:Chromium-browser",
        "state:fullscreen",
    ]
    ok = False
    for rdir in dict.fromkeys(runtime_dirs):
        if Path(rdir).exists():
            env = dict(os.environ, XDG_RUNTIME_DIR=rdir, WAYLAND_DISPLAY="wayland-0")
            for sel in selectors:
                try:
                    if mode == "minimize":
                        subprocess.run(
                            [wlrctl_bin, "toplevel", "unfullscreen", sel],
                            env=env,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=2,
                        )
                        res = subprocess.run(
                            [wlrctl_bin, "toplevel", "minimize", sel],
                            env=env,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=2,
                        )
                        if res.returncode == 0:
                            ok = True
                            break
                    elif mode == "fullscreen":
                        subprocess.run(
                            [wlrctl_bin, "toplevel", "focus", sel],
                            env=env,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=2,
                        )
                        res = subprocess.run(
                            [wlrctl_bin, "toplevel", "fullscreen", sel],
                            env=env,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=2,
                        )
                        if res.returncode == 0:
                            ok = True
                            break
                except Exception as exc:
                    logger.debug(f"wlrctl ({mode}, {sel}) warning: {exc}")
    return ok


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def get_public_mobile_url(request: Optional[Request] = None) -> str:
    env_url = os.getenv("PUBLIC_URL", "").strip()
    if env_url:
        return env_url
    if _tunnel_url:
        return f"{_tunnel_url}/mobile"
    lan_ip = get_lan_ip()
    if request and request.headers.get("host"):
        host_header = request.headers["host"]
        if not host_header.startswith("localhost") and not host_header.startswith("127.0.0.1"):
            scheme = request.url.scheme or "http"
            return f"{scheme}://{host_header}/mobile"
    return f"http://{lan_ip}:{PORT}/mobile"


async def _run_tunnel_process(
    provider: str,
    cmd: List[str],
    url_pattern: re.Pattern,
) -> float:
    """Runs a tunnel subprocess until it exits, updating `_tunnel_url` when matched. Returns uptime seconds."""
    global _tunnel_url, _tunnel_provider, _tunnel_proc
    started = time.time()
    logger.info(f"[Tunnel] Starting outbound HTTPS tunnel via {provider}...")
    _tunnel_proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    assert _tunnel_proc.stdout is not None
    got_url = False

    while True:
        try:
            timeout = 22.0 if not got_url else None
            line_bytes = await asyncio.wait_for(_tunnel_proc.stdout.readline(), timeout=timeout)
        except asyncio.TimeoutError:
            logger.warning(f"[Tunnel] {provider} timed out waiting for public URL; switching provider...")
            try:
                _tunnel_proc.terminate()
            except Exception:
                pass
            break
        if not line_bytes:
            break
        line = line_bytes.decode("utf-8", errors="ignore")
        match = url_pattern.search(line)
        if match:
            new_url = match.group(0)
            got_url = True
            if _tunnel_url != new_url or _tunnel_provider != provider:
                _tunnel_url = new_url
                _tunnel_provider = provider
                logger.info(f"[Tunnel] PUBLIC HTTPS URL ACTIVE ({provider}): {_tunnel_url}/mobile")
                await broadcast_state()

    try:
        await asyncio.wait_for(_tunnel_proc.wait(), timeout=3.0)
    except Exception:
        try:
            _tunnel_proc.kill()
        except Exception:
            pass
    return time.time() - started


async def start_public_tunnel() -> None:
    """
    Launches a free outbound HTTPS reverse tunnel with automatic failover:
    - Primary: `localhost.run` over SSH (fast & zero-install)
    - Failover: `cloudflared` quick tunnel (`*.trycloudflare.com`) whenever `localhost.run`
      fails, drops quickly, or times out.
    """
    global _tunnel_url, _tunnel_provider
    ssh_bin = shutil.which("ssh")
    cf_bin = shutil.which("cloudflared")
    if not ssh_bin and not cf_bin:
        logger.info("Neither ssh nor cloudflared found; using LAN IP for QR code.")
        return

    providers: List[tuple[str, List[str], re.Pattern]] = []
    if cf_bin:
        providers.append((
            "cloudflared",
            [
                cf_bin, "tunnel",
                "--url", f"http://127.0.0.1:{PORT}",
                "--no-autoupdate",
            ],
            re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com"),
        ))
    if ssh_bin:
        providers.append((
            "localhost.run",
            [
                ssh_bin, "-T",
                "-o", "StrictHostKeyChecking=no",
                "-o", "ConnectTimeout=12",
                "-o", "ServerAliveInterval=30",
                "-o", "ExitOnForwardFailure=yes",
                "-R", f"80:127.0.0.1:{PORT}",
                "nokey@localhost.run",
                "--", "--output", "json",
            ],
            re.compile(r"https://[a-zA-Z0-9-]+\.lhr\.life"),
        ))

    idx = 0
    while True:
        provider, cmd, pattern = providers[idx % len(providers)]
        try:
            uptime = await _run_tunnel_process(provider, cmd, pattern)
            # If the provider dropped in under 25s, fail over to the alternate provider
            if uptime < 25.0 and len(providers) > 1:
                idx = (idx + 1) % len(providers)
                logger.info(f"[Tunnel] Failing over to {providers[idx][0]}...")
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning(f"[Tunnel] {provider} error: {exc}")
            if len(providers) > 1:
                idx = (idx + 1) % len(providers)
        await asyncio.sleep(3)


class ConnectionManager:
    def __init__(self) -> None:
        # websocket -> {"role": "mobile"|"bigscreen"|"host", "client_id": str}
        self.active: Dict[WebSocket, Dict[str, str]] = {}

    async def connect(self, ws: WebSocket, role: str, client_id: str) -> None:
        await ws.accept()
        self.active[ws] = {"role": role, "client_id": client_id}

    def disconnect(self, ws: WebSocket) -> None:
        self.active.pop(ws, None)

    def get_telemetry(self) -> Dict[str, int]:
        mobile_ids = set()
        bigscreens = 0
        hosts = 0
        for meta in self.active.values():
            role = meta.get("role", "mobile")
            if role == "bigscreen":
                bigscreens += 1
            elif role == "host":
                hosts += 1
            else:
                mobile_ids.add(meta.get("client_id", ""))
        return {
            "total_connections": len(self.active),
            "active_djs": len(mobile_ids),
            "bigscreens": bigscreens,
            "hosts": hosts,
        }

    async def broadcast_json(self, payload: Dict[str, Any]) -> None:
        dead: List[WebSocket] = []
        for ws in list(self.active.keys()):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


    async def send_to_role(self, role: str, payload: Dict[str, Any]) -> None:
        dead: List[WebSocket] = []
        for ws, meta in list(self.active.items()):
            if meta.get("role") != role:
                continue
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    async def send_to_clients(self, client_ids: List[str], payload: Dict[str, Any]) -> None:
        id_set = set(client_ids)
        dead: List[WebSocket] = []
        for ws, meta in list(self.active.items()):
            if meta.get("client_id") not in id_set:
                continue
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


ws_manager = ConnectionManager()
prefetch_engine: Optional[audio_engine.AudioPrefetchEngine] = None
arena_manager = fighter_engine.ArenaManager()


def enrich_track_with_scene_and_audio(track: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not track:
        return None
    item = dict(track)
    vid = item["video_id"]
    cached_audio = audio_engine.get_cached_audio_path(vid)
    item["audio_ready"] = cached_audio is not None
    item["audio_url"] = f"/api/audio/{vid}"
    scene = database.get_cached_scene(vid)
    if not scene:
        scene = ai_scene_generator.build_fallback_scene(vid, item["title"], item["artist"])
    item["scene"] = scene
    return item


def build_full_state(client_id: Optional[str] = None, include_host: bool = False) -> Dict[str, Any]:
    now_playing = database.get_now_playing()
    if not now_playing:
        now_playing = database.pop_next_track_to_play()

    enriched_now = enrich_track_with_scene_and_audio(now_playing)
    queue = [enrich_track_with_scene_and_audio(t) for t in database.get_active_queue()]
    next_seed = enrich_track_with_scene_and_audio(database.get_designated_next_seed())

    # Determine the immediate next track for dual-deck preloading on bigscreen
    next_up_track = queue[0] if queue else next_seed

    pending_list = database.get_pending_approvals()

    state: Dict[str, Any] = {
        "type": "state_sync",
        "server_time": time.time(),
        "public_url": get_public_mobile_url(),
        "wifi_status": wifi_manager.get_wifi_status(),
        "system_volume": get_system_volume(),
        "party_mode": database.get_party_mode(),
        "karaoke_mode": database.get_karaoke_mode(),
        "arena_enabled": database.get_arena_enabled(),
        "arena": arena_manager.get_public_state(),
        "now_playing": enriched_now,
        "next_up_track": next_up_track,
        "queue": queue,
        "pending_approvals_count": len(pending_list),
        "leaderboard": database.get_leaderboard(limit=8),
        "seed_pool": database.get_seed_pool(),
        "telemetry": ws_manager.get_telemetry(),
    }

    if client_id:
        state["user"] = database.ensure_user(client_id)
        state["voted_queue_ids"] = database.get_client_voted_ids(client_id)
        state["user_votes"] = database.get_client_votes_map(client_id)

    if include_host:
        state["pending_approvals"] = pending_list
        state["system_health"] = get_system_health()

    return state


async def broadcast_state() -> None:
    base_state = build_full_state(include_host=True)
    dead: List[WebSocket] = []
    for ws, meta in list(ws_manager.active.items()):
        try:
            cid = meta.get("client_id")
            role = meta.get("role", "mobile")
            payload = dict(base_state)
            if role != "host":
                payload.pop("pending_approvals", None)
            if cid and role == "mobile":
                payload["user"] = database.ensure_user(cid)
                payload["voted_queue_ids"] = database.get_client_voted_ids(cid)
                payload["user_votes"] = database.get_client_votes_map(cid)
            await ws.send_json(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        ws_manager.disconnect(ws)


async def arena_watchdog_loop() -> None:
    while True:
        try:
            await asyncio.sleep(5)
            if arena_manager.check_timeouts():
                await broadcast_state()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.debug(f"[Arena Watchdog] warning: {exc}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global prefetch_engine, _tunnel_proc
    database.init_db()
    # Initialize default system volume to 50% on startup so audio never starts too loud
    await asyncio.to_thread(set_system_volume, 50)
    # Ensure a track is ready in Now Playing on boot
    now = database.get_now_playing()
    if not now:
        database.pop_next_track_to_play()

    prefetch_engine = audio_engine.AudioPrefetchEngine(on_state_change=broadcast_state)
    await prefetch_engine.start()
    tunnel_task = asyncio.create_task(start_public_tunnel())
    wifi_task = asyncio.create_task(wifi_manager.wifi_watchdog_loop(on_state_change=broadcast_state))
    arena_task = asyncio.create_task(arena_watchdog_loop())
    yield
    arena_task.cancel()
    wifi_task.cancel()
    tunnel_task.cancel()
    if _tunnel_proc and _tunnel_proc.returncode is None:
        try:
            _tunnel_proc.terminate()
        except Exception:
            pass
    if prefetch_engine:
        await prefetch_engine.stop()


app = FastAPI(title="8-Bit Jukebox MVP", lifespan=lifespan)

STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# --- Request Models ---
class RegisterUserRequest(BaseModel):
    client_id: str
    reroll: bool = False
    username: Optional[str] = None


class QueueTrackRequest(BaseModel):
    client_id: str
    video_id: str
    title: str
    artist: str
    duration: int = 210
    thumbnail: str = ""
    mode: str = "fast_track"  # "fast_track" or "open_search"


class VoteRequest(BaseModel):
    client_id: str
    queue_id: int
    direction: int = 1  # +1 for upvote, -1 for downvote


class HostPinVerifyRequest(BaseModel):
    pin: Optional[str] = ""


class HostActionRequest(BaseModel):
    pin: Optional[str] = ""
    action: str  # "veto_skip", "toggle_pause", "seek_ff", "seek_rw", "restart_track", "approve", "reject", "load_playlist"
    queue_id: Optional[int] = None
    playlist_id: Optional[str] = None
    seconds: Optional[int] = 15


class WifiConnectRequest(BaseModel):
    ssid: str
    password: str = ""
    pin: Optional[str] = None


class WifiHotspotActionRequest(BaseModel):
    pin: Optional[str] = ""
    enable: bool = True


class FighterSaveRequest(BaseModel):
    client_id: str
    fighter_name: str
    head_mode: str = "manual"
    config: Dict[str, Any] = {}
    photo_head_b64: Optional[str] = None


class FighterPhotoRequest(BaseModel):
    client_id: str
    image_data: str
    user_cropped: bool = False
    remove_bg: bool = True


class ArenaClientRequest(BaseModel):
    client_id: str
    bot_count: int = 1
    stage: Optional[str] = None


class ArenaBotRequest(BaseModel):
    action: str = "add"  # "add" or "remove"
    source_client_id: Optional[str] = None


class FighterAdoptRequest(BaseModel):
    client_id: str
    source_client_id: str


class ArenaStageRequest(BaseModel):
    stage: str


def verify_host_pin(pin: Optional[str], request: Optional[Request] = None) -> None:
    if request is not None:
        client_host = request.client.host if request.client else None
        if is_local_device_request(client_host, request.headers):
            return
    if not pin or pin.strip() != HOST_PIN:
        raise HTTPException(status_code=403, detail="INVALID HOST PIN! ACCESS DENIED.")


# --- Captive Portal Middleware & Routes (Hotel-Style Wi-Fi Pop-Up) ---
CAPTIVE_PORTAL_PATHS = {
    "/hotspot-detect.html",
    "/library/test/success.html",
    "/generate_204",
    "/gen_204",
    "/ncsi.txt",
    "/connecttest.txt",
    "/redirect",
    "/canonical.html",
    "/success.txt",
}


@app.middleware("http")
async def captive_portal_intercept_middleware(request: Request, call_next):
    path = request.url.path
    host_hdr = (request.headers.get("host") or "").split(":")[0].lower()

    # 1. Explicit OS captive portal probe paths -> redirect to our 8-Bit Wi-Fi Setup page
    if path in CAPTIVE_PORTAL_PATHS:
        return RedirectResponse(url=f"http://{wifi_manager.HOTSPOT_IP}:{PORT}/wifi-setup", status_code=302)

    # 2. Any wildcard DNS domain intercepted while phone is on 8BIT-JUKEBOX-SETUP hotspot
    is_local_or_tunnel = (
        not host_hdr
        or host_hdr in ("localhost", "127.0.0.1", wifi_manager.HOTSPOT_IP)
        or host_hdr.startswith("192.168.")
        or host_hdr.startswith("10.")
        or host_hdr.startswith("172.")
        or host_hdr.endswith(".local")
        or host_hdr.endswith(".lhr.life")
        or host_hdr.endswith(".trycloudflare.com")
    )
    if not is_local_or_tunnel and not path.startswith("/api/") and not path.startswith("/static/"):
        # Only hijack unknown domains when the Pi is actually running its offline setup hotspot!
        st = await asyncio.to_thread(wifi_manager.get_wifi_status)
        if st.get("hotspot_active"):
            return RedirectResponse(url=f"http://{wifi_manager.HOTSPOT_IP}:{PORT}/wifi-setup", status_code=302)

    response = await call_next(request)
    if path.startswith("/static/") or path in ("/", "/mobile", "/mobile.html", "/bigscreen", "/bigscreen.html", "/host", "/host.html", "/wifi-setup", "/wifi_setup.html"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


# --- Frontend HTML Routes ---
@app.get("/", response_class=HTMLResponse)
@app.get("/mobile", response_class=HTMLResponse)
@app.get("/mobile.html", response_class=HTMLResponse)
async def serve_mobile(request: Request) -> Response:
    # If the Pi is currently in Wi-Fi Setup Hotspot mode and the user visits "/", show Wi-Fi Setup
    if request.url.path == "/":
        st = wifi_manager.get_wifi_status()
        if st.get("hotspot_active"):
            return FileResponse(BASE_DIR / "wifi_setup.html")
    return FileResponse(BASE_DIR / "mobile.html")


@app.get("/wifi-setup", response_class=HTMLResponse)
@app.get("/wifi_setup.html", response_class=HTMLResponse)
async def serve_wifi_setup() -> FileResponse:
    return FileResponse(BASE_DIR / "wifi_setup.html")


# --- Wi-Fi & Hotspot API ---
@app.get("/api/wifi/networks")
async def api_wifi_networks(rescan: int = Query(default=0)) -> Dict[str, Any]:
    status = await asyncio.to_thread(wifi_manager.get_wifi_status)
    networks = await asyncio.to_thread(wifi_manager.scan_wifi_networks, bool(rescan))
    return {"ok": True, "status": status, "networks": networks}


@app.post("/api/wifi/connect")
async def api_wifi_connect(req: WifiConnectRequest, request: Request) -> Dict[str, Any]:
    global _tunnel_url, _tunnel_proc
    st = await asyncio.to_thread(wifi_manager.get_wifi_status)
    # Require Host PIN only when not in captive-portal hotspot mode and not on local device
    if not st.get("hotspot_active"):
        verify_host_pin(req.pin, request)

    res = await asyncio.to_thread(wifi_manager.connect_to_wifi, req.ssid, req.password)
    if res.get("ok"):
        # Restart public HTTPS tunnel so it binds immediately over the new Wi-Fi connection
        _tunnel_url = None
        if _tunnel_proc and _tunnel_proc.returncode is None:
            try:
                _tunnel_proc.terminate()
            except Exception:
                pass
    await broadcast_state()
    return res


@app.post("/api/wifi/hotspot")
async def api_wifi_hotspot(req: WifiHotspotActionRequest, request: Request) -> Dict[str, Any]:
    verify_host_pin(req.pin, request)
    if req.enable:
        res = await asyncio.to_thread(wifi_manager.start_setup_hotspot)
    else:
        res = await asyncio.to_thread(wifi_manager.stop_setup_hotspot)
    await broadcast_state()
    return res


@app.get("/bigscreen", response_class=HTMLResponse)
@app.get("/bigscreen.html", response_class=HTMLResponse)
async def serve_bigscreen() -> FileResponse:
    return FileResponse(BASE_DIR / "bigscreen.html")


@app.get("/host", response_class=HTMLResponse)
@app.get("/host.html", response_class=HTMLResponse)
async def serve_host() -> FileResponse:
    return FileResponse(BASE_DIR / "host.html")


# --- QR Code Endpoint ---
@app.get("/api/qrcode")
async def generate_qrcode(request: Request, url: Optional[str] = None) -> Response:
    target_url = url or get_public_mobile_url(request)
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(target_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#00f5d4", back_color="#090518")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png")


# --- State & User API ---
@app.get("/api/state")
async def api_get_state(
    request: Request,
    client_id: Optional[str] = Query(default=None),
    x_host_pin: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    client_host = request.client.host if request.client else None
    is_local = is_local_device_request(client_host, request.headers)
    include_host = is_local or bool(x_host_pin and x_host_pin.strip() == HOST_PIN)
    state = build_full_state(client_id=client_id, include_host=include_host)
    state["public_url"] = get_public_mobile_url(request)
    return state


@app.post("/api/user")
async def api_user(req: RegisterUserRequest) -> Dict[str, Any]:
    if req.username and req.username.strip():
        user = database.set_username(req.client_id, req.username.strip())
        arena_manager.refresh_fighter_in_seats(req.client_id)
        await broadcast_state()
    elif req.reroll:
        user = database.reroll_username(req.client_id)
        arena_manager.refresh_fighter_in_seats(req.client_id)
        await broadcast_state()
    else:
        user = database.ensure_user(req.client_id)
    return {"ok": True, "user": user}


# --- Search & Queue API ---
@app.get("/api/search")
async def api_search(
    q: str = Query(..., min_length=1),
    karaoke: Optional[int] = Query(default=None),
) -> Dict[str, Any]:
    use_karaoke = bool(karaoke) if karaoke is not None else database.get_karaoke_mode()
    results = await asyncio.to_thread(audio_engine.search_ytmusic, q, 12, use_karaoke)
    return {"ok": True, "karaoke": use_karaoke, "results": results}


@app.get("/api/karaoke/resolve")
async def api_karaoke_resolve(
    video_id: str = Query(...),
    title: str = Query(default=""),
    artist: str = Query(default=""),
    exclude: str = Query(default=""),
) -> Dict[str, Any]:
    exclude_list = [x.strip() for x in exclude.split(",") if x.strip()]
    resolved_id = await asyncio.to_thread(
        audio_engine.resolve_karaoke_video_id,
        video_id,
        title,
        artist,
        exclude_list,
    )
    return {"ok": True, "video_id": video_id, "karaoke_video_id": resolved_id}


@app.post("/api/request")
async def api_request_track(req: QueueTrackRequest) -> Dict[str, Any]:
    # In Free-For-All mode (default for private parties), all requests go straight to the live queue.
    # In Host Approval mode (for public venues/pubs), Open Search songs require Host approval.
    party_mode = database.get_party_mode()
    seed_ids = {t["video_id"] for t in database.get_seed_pool()}
    if party_mode == "free_for_all" or req.mode == "fast_track" or req.video_id in seed_ids:
        target_status = "queued"
    else:
        target_status = "pending_approval"

    res = database.add_to_queue(
        video_id=req.video_id,
        title=req.title,
        artist=req.artist,
        duration=req.duration,
        thumbnail=req.thumbnail,
        client_id=req.client_id,
        status=target_status,
        is_seed=False,
    )

    if prefetch_engine:
        prefetch_engine.trigger_Pass()

    # Check if this track is in Top 3 of queue and trigger async scene generation right away (when not in Karaoke Mode)
    if not database.get_karaoke_mode():
        active_q = database.get_active_queue()
        top3_ids = {t["video_id"] for t in active_q[:3]}
        if req.video_id in top3_ids:
            asyncio.create_task(
                ai_scene_generator.ensure_scene_for_track(req.video_id, req.title, req.artist)
            )

    await broadcast_state()
    return {
        "ok": True,
        "already_queued": res["already_queued"],
        "status": target_status,
        "party_mode": party_mode,
        "item": res["item"],
    }


@app.post("/api/vote")
async def api_vote(req: VoteRequest) -> Dict[str, Any]:
    direction = -1 if int(req.direction) < 0 else 1
    res = database.cast_vote(req.queue_id, req.client_id, direction=direction)
    if not res["ok"]:
        raise HTTPException(status_code=400, detail=res["reason"])

    if prefetch_engine:
        prefetch_engine.trigger_Pass()

    await broadcast_state()
    return res


# --- Smash Arena & Fighter Creator API ---
@app.get("/api/fighter")
async def api_get_fighter(client_id: str = Query(...)) -> Dict[str, Any]:
    fighter = fighter_engine.ensure_fighter_for_client(client_id)
    return {
        "ok": True,
        "fighter": fighter,
        "presets": {
            "body_styles": fighter_engine.BODY_STYLES,
            "hair_styles": fighter_engine.HAIR_STYLES,
            "weapons": fighter_engine.WEAPONS,
            "special_moves": fighter_engine.SPECIAL_MOVES,
            "skin_palette": fighter_engine.SKIN_PALETTE,
            "hair_palette": fighter_engine.HAIR_PALETTE,
            "primary_palette": fighter_engine.PRIMARY_PALETTE,
            "accent_palette": fighter_engine.ACCENT_PALETTE,
        },
    }


@app.post("/api/fighter")
async def api_save_fighter(req: FighterSaveRequest) -> Dict[str, Any]:
    database.ensure_user(req.client_id)
    clean_cfg = fighter_engine.sanitize_fighter_config(req.config, req.client_id)
    saved = database.upsert_fighter(
        client_id=req.client_id,
        fighter_name=req.fighter_name,
        head_mode=req.head_mode,
        config=clean_cfg,
        photo_head_b64=req.photo_head_b64,
    )
    arena_manager.refresh_fighter_in_seats(req.client_id)
    await broadcast_state()
    return {"ok": True, "fighter": saved}


@app.get("/api/fighters/roster")
async def api_fighters_roster() -> Dict[str, Any]:
    return {"ok": True, "fighters": database.list_saved_fighters(limit=24)}


@app.post("/api/fighter/adopt")
async def api_fighter_adopt(req: FighterAdoptRequest) -> Dict[str, Any]:
    source = database.get_fighter(req.source_client_id)
    if not source:
        raise HTTPException(status_code=404, detail="Saved fighter not found")
    database.ensure_user(req.client_id)
    clean_cfg = fighter_engine.sanitize_fighter_config(source.get("config") or {}, req.client_id)
    saved = database.upsert_fighter(
        client_id=req.client_id,
        fighter_name=source.get("fighter_name", "FIGHTER"),
        head_mode=source.get("head_mode", "manual"),
        config=clean_cfg,
        photo_head_b64=source.get("photo_head_b64", ""),
    )
    arena_manager.refresh_fighter_in_seats(req.client_id)
    await broadcast_state()
    return {"ok": True, "fighter": saved}


@app.post("/api/fighter/from-photo")
async def api_fighter_from_photo(req: FighterPhotoRequest) -> Dict[str, Any]:
    existing = fighter_engine.ensure_fighter_for_client(req.client_id)
    try:
        res = await asyncio.to_thread(
            fighter_engine.generate_fighter_from_photo_sync,
            req.image_data,
            existing.get("fighter_name", "FIGHTER"),
            req.user_cropped,
            req.remove_bg,
        )
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Photo processing failed: {exc}")


@app.get("/api/arena/state")
async def api_arena_state() -> Dict[str, Any]:
    return {"ok": True, "arena": arena_manager.get_public_state()}


@app.post("/api/arena/join")
async def api_arena_join(req: ArenaClientRequest) -> Dict[str, Any]:
    if database.get_karaoke_mode():
        database.set_karaoke_mode(False)
    res = arena_manager.join(req.client_id)
    await broadcast_state()
    return res


@app.post("/api/arena/solo")
async def api_arena_solo(req: ArenaClientRequest) -> Dict[str, Any]:
    if database.get_karaoke_mode():
        database.set_karaoke_mode(False)
    res = arena_manager.solo_vs_cpu(req.client_id, bot_count=req.bot_count, stage=req.stage)
    await broadcast_state()
    return res


@app.post("/api/arena/leave")
async def api_arena_leave(req: ArenaClientRequest) -> Dict[str, Any]:
    res = arena_manager.leave(req.client_id)
    await broadcast_state()
    return res


@app.post("/api/arena/bot")
async def api_arena_bot(req: ArenaBotRequest) -> Dict[str, Any]:
    res = (
        arena_manager.remove_bot()
        if req.action == "remove"
        else arena_manager.add_bot(source_client_id=req.source_client_id)
    )
    await broadcast_state()
    return res


@app.post("/api/arena/stage")
async def api_arena_stage(req: ArenaStageRequest) -> Dict[str, Any]:
    res = arena_manager.set_stage(req.stage)
    await broadcast_state()
    return res


@app.post("/api/arena/start")
async def api_arena_start(req: ArenaClientRequest) -> Dict[str, Any]:
    if database.get_karaoke_mode():
        database.set_karaoke_mode(False)
    res = arena_manager.start_match(req.client_id)
    await broadcast_state()
    return res


@app.post("/api/arena/rematch")
async def api_arena_rematch(req: ArenaClientRequest) -> Dict[str, Any]:
    if database.get_karaoke_mode():
        database.set_karaoke_mode(False)
    res = arena_manager.rematch(req.client_id)
    await broadcast_state()
    return res


# --- Audio Streaming & Deck Advancement ---
@app.get("/api/audio/{video_id}")
async def serve_normalized_audio(video_id: str) -> FileResponse:
    """
    Serves the EBU R128 loudness-normalized MP3 from `/tmp/audio_cache/`.
    If not yet cached, triggers immediate synchronous normalization so the deck never 404s.
    """
    await asyncio.to_thread(apply_os_system_volume, get_system_volume())
    cached = audio_engine.get_cached_audio_path(video_id)
    if not cached and prefetch_engine:
        cached = await prefetch_engine.ensure_track_buffered(video_id, wait_if_inflight=True)
    if not cached or not cached.exists():
        raise HTTPException(status_code=404, detail="Normalized audio not available")

    media_type = "audio/wav" if cached.suffix == ".wav" else "audio/mpeg"
    return FileResponse(
        path=cached,
        media_type=media_type,
        headers={
            "Accept-Ranges": "bytes",
            "Cache-Control": "no-cache",
        },
    )


@app.post("/api/advance")
async def api_advance_track() -> Dict[str, Any]:
    """
    Called by `bigscreen.html` when the 6-second crossfade to the next deck starts
    (or when a track finishes), advancing the SQLite queue and waking the pre-fetcher.
    """
    next_track = database.pop_next_track_to_play()
    if prefetch_engine:
        prefetch_engine.trigger_Pass()
    await broadcast_state()
    return {
        "ok": True,
        "now_playing": enrich_track_with_scene_and_audio(next_track),
    }


# --- Host PIN & Admin Routes ---
@app.post("/api/host/verify")
async def api_host_verify(req: HostPinVerifyRequest, request: Request) -> Dict[str, Any]:
    verify_host_pin(req.pin, request)
    return {"ok": True, "state": build_full_state(include_host=True)}


@app.get("/api/host/search_playlists")
async def api_host_search_playlists(
    request: Request,
    q: str = Query(default=""),
    provider: str = Query(default="ytmusic"),
    pin: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    verify_host_pin(pin, request)
    if provider.lower() == "spotify" or "open.spotify.com" in q or q.strip().startswith("spotify:"):
        results = await asyncio.to_thread(audio_engine.search_playlists_spotify, q, 8)
    else:
        if not q.strip():
            return {"ok": True, "results": []}
        results = await asyncio.to_thread(audio_engine.search_playlists_ytmusic, q, 8)
    return {"ok": True, "results": results}


@app.post("/api/host/action")
async def api_host_action(req: HostActionRequest, request: Request) -> Dict[str, Any]:
    verify_host_pin(req.pin, request)

    if req.action == "veto_skip":
        next_track = database.pop_next_track_to_play()
        if prefetch_engine:
            prefetch_engine.trigger_Pass()
        await ws_manager.broadcast_json(
            {
                "type": "host_veto_crossfade",
                "now_playing": enrich_track_with_scene_and_audio(next_track),
            }
        )
        await broadcast_state()
        return {"ok": True, "message": "VETO TRIGGERED! 6s CROSSFADE INITIATED."}

    elif req.action in ("toggle_pause", "seek_ff", "seek_rw", "restart_track"):
        delta = req.seconds or 15
        await ws_manager.broadcast_json(
            {
                "type": "host_transport_control",
                "control": req.action,
                "seconds": delta,
            }
        )
        labels = {
            "toggle_pause": "PLAY / PAUSE TOGGLED ON BIG SCREEN!",
            "seek_ff": f"FAST-FORWARDED +{delta}s!",
            "seek_rw": f"REWOUND -{delta}s!",
            "restart_track": "TRACK RESTARTED FROM 00:00!",
        }
        return {"ok": True, "message": labels.get(req.action, "TRANSPORT COMMAND SENT")}

    elif req.action == "approve" and req.queue_id is not None:
        item = database.approve_request(req.queue_id)
        if not item:
            raise HTTPException(status_code=404, detail="Request not found")
        if prefetch_engine:
            prefetch_engine.trigger_Pass()
        await broadcast_state()
        return {"ok": True, "item": item}

    elif req.action == "approve_all":
        count = database.approve_all_pending_requests()
        if prefetch_engine:
            prefetch_engine.trigger_Pass()
        await broadcast_state()
        return {"ok": True, "count": count, "message": f"APPROVED ALL {count} PENDING TRACKS!"}

    elif req.action.startswith("set_party_mode:"):
        raw_mode = req.action.split(":", 1)[1].strip()
        new_mode = database.set_party_mode(raw_mode)
        if prefetch_engine:
            prefetch_engine.trigger_Pass()
        await broadcast_state()
        label = (
            "FREE-FOR-ALL (PRIVATE PARTY — INSTANT QUEUE)"
            if new_mode == "free_for_all"
            else "HOST APPROVAL (PUBLIC / PUB MODERATED)"
        )
        return {"ok": True, "party_mode": new_mode, "message": f"PARTY MODE SET TO: {label}"}

    elif req.action == "toggle_karaoke_mode" or req.action.startswith("set_karaoke_mode:"):
        if req.action == "toggle_karaoke_mode":
            enabled = not database.get_karaoke_mode()
        else:
            raw_k = req.action.split(":", 1)[1].strip().lower()
            enabled = raw_k in ("1", "true", "on", "yes")
        new_k = database.set_karaoke_mode(enabled)
        if new_k and arena_manager.status != "idle":
            arena_manager.reset()
        if prefetch_engine:
            prefetch_engine.trigger_Pass()
        await broadcast_state()
        msg = (
            "KARAOKE MODE ENABLED! PLAYING YOUTUBE LYRIC VIDEOS ON BIG SCREEN (NO DOWNLOADING)."
            if new_k
            else "KARAOKE MODE OFF! RESTORED 8-BIT SPRITE STAGES & DUAL-DECK AUDIO."
        )
        return {"ok": True, "karaoke_mode": new_k, "message": msg}

    elif req.action == "toggle_arena_enabled" or req.action.startswith("set_arena_enabled:"):
        if req.action == "toggle_arena_enabled":
            enabled = not database.get_arena_enabled()
        else:
            raw_a = req.action.split(":", 1)[1].strip().lower()
            enabled = raw_a in ("1", "true", "on", "yes")
        new_a = database.set_arena_enabled(enabled)
        if not new_a and arena_manager.status != "idle":
            arena_manager.reset()
        await broadcast_state()
        msg = (
            "SMASH ARENA ENABLED! GUESTS CAN JOIN FROM [BRAWL] ON THEIR PHONES."
            if new_a
            else "SMASH ARENA LOCKED BY HOST. RETURNED TO MUSIC VISUALIZER."
        )
        return {"ok": True, "arena_enabled": new_a, "message": msg}

    elif req.action == "reset_arena":
        arena_manager.reset()
        await broadcast_state()
        return {"ok": True, "message": "SMASH ARENA RESET! RETURNED TO 8-BIT MUSIC VISUALIZER."}

    elif req.action == "update_ytdlp":
        global _ytdlp_version_cache
        try:
            res = await asyncio.to_thread(
                subprocess.run,
                [sys.executable, "-m", "pip", "install", "-q", "--upgrade", "yt-dlp"],
                capture_output=True,
                text=True,
                timeout=120,
            )
            _ytdlp_version_cache = None
            new_ver = await asyncio.to_thread(_read_ytdlp_version)
            await broadcast_state()
            if res.returncode == 0:
                return {"ok": True, "version": new_ver, "message": f"YT-DLP UPDATED TO {new_ver}!"}
            err_tail = (res.stderr or res.stdout or "").strip()[:140]
            return {"ok": False, "message": f"YT-DLP UPDATE FAILED: {err_tail}"}
        except Exception as exc:
            return {"ok": False, "message": f"YT-DLP UPDATE ERROR: {exc}"}

    elif req.action in ("reboot_pi", "shutdown_pi"):
        if not sys.platform.startswith("linux"):
            return {"ok": False, "message": "SAFE REBOOT / SHUTDOWN IS ONLY SUPPORTED ON THE RASPBERRY PI."}
        cmd = "sleep 2 && sudo -n reboot" if req.action == "reboot_pi" else "sleep 2 && sudo -n shutdown -h now"
        subprocess.Popen(["bash", "-c", cmd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        msg = (
            "REBOOTING RASPBERRY PI SAFELY... BACK ONLINE IN ~30 SECONDS!"
            if req.action == "reboot_pi"
            else "SHUTTING DOWN RASPBERRY PI SAFELY! WAIT 15S FOR GREEN LED TO STOP BEFORE UNPLUGGING."
        )
        return {"ok": True, "message": msg}

    elif req.action == "reject" and req.queue_id is not None:
        ok = database.reject_or_remove_track(req.queue_id)
        if prefetch_engine:
            prefetch_engine.trigger_Pass()
        await broadcast_state()
        return {"ok": ok}

    elif req.action == "promote_top" and req.queue_id is not None:
        ok = database.promote_track_to_top(req.queue_id)
        if prefetch_engine:
            prefetch_engine.trigger_Pass()
        await broadcast_state()
        return {"ok": ok, "message": "TRACK PROMOTED TO #1 UP NEXT!"}

    elif req.action.startswith("set_viz_mode:"):
        viz_mode = req.action.split(":", 1)[1].strip()
        await ws_manager.broadcast_json(
            {
                "type": "host_transport_control",
                "control": "set_viz_mode",
                "viz_mode": viz_mode,
            }
        )
        return {"ok": True, "message": f"BIG SCREEN VISUALIZER SET TO: {viz_mode.upper()}"}

    elif req.action.startswith("set_volume:"):
        try:
            vol_pct = int(req.action.split(":", 1)[1].strip())
        except ValueError:
            vol_pct = 50
        vol_pct = await asyncio.to_thread(set_system_volume, vol_pct)
        await ws_manager.broadcast_json(
            {
                "type": "host_transport_control",
                "control": "set_volume",
                "volume_pct": vol_pct,
            }
        )
        return {"ok": True, "volume_pct": vol_pct, "message": f"SYSTEM VOLUME SET TO: {vol_pct}%"}

    elif req.action == "clear_scene_cache":
        cleared = database.clear_all_cached_scenes()
        if prefetch_engine:
            prefetch_engine.trigger_Pass()
        await broadcast_state()
        return {"ok": True, "message": f"CLEARED {cleared} CACHED AI SCENES! REGENERATING..."}

    elif req.action == "minimize_kiosk":
        await asyncio.to_thread(manage_kiosk_window, "minimize")
        await ws_manager.broadcast_json(
            {
                "type": "host_transport_control",
                "control": "exit_fullscreen",
            }
        )
        return {"ok": True, "message": "KIOSK MINIMIZED TO RASPBERRY PI DESKTOP!"}

    elif req.action == "fullscreen_kiosk":
        await asyncio.to_thread(manage_kiosk_window, "fullscreen")
        return {"ok": True, "message": "RESTORED BIG SCREEN TO FULLSCREEN!"}

    elif req.action == "load_playlist" and req.playlist_id:
        try:
            tracks = await asyncio.to_thread(
                audio_engine.load_playlist_from_ytmusic, req.playlist_id
            )
            if not tracks:
                raise HTTPException(status_code=400, detail="No tracks found in playlist.")
            count = database.replace_seed_pool(tracks, req.playlist_id)
            if prefetch_engine:
                prefetch_engine.trigger_Pass()
            await broadcast_state()
            return {"ok": True, "count": count, "message": f"LOADED {count} TRACKS INTO SEED POOL!"}
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Playlist load failed: {exc}")

    raise HTTPException(status_code=400, detail=f"Unknown host action: {req.action}")


# --- WebSocket Endpoint ---
@app.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    role: str = Query(default="mobile"),
    client_id: str = Query(default="anon"),
    pin: Optional[str] = Query(default=None),
) -> None:
    ws_client_host = websocket.client.host if websocket.client else None
    is_local_ws = is_local_device_request(ws_client_host, websocket.headers)
    if role == "host" and not is_local_ws and (not pin or pin.strip() != HOST_PIN):
        await websocket.close(code=1008, reason="Invalid Host PIN")
        return

    await ws_manager.connect(websocket, role=role, client_id=client_id)
    try:
        # Send immediate state sync upon connect
        await websocket.send_json(
            build_full_state(
                client_id=client_id if role == "mobile" else None,
                include_host=(role == "host"),
            )
        )
        # Notify all clients of updated connection telemetry
        await broadcast_state()

        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except Exception:
                continue

            mtype = msg.get("type")

            if mtype == "ping" or mtype == "sync":
                await websocket.send_json(
                    build_full_state(
                        client_id=client_id if role == "mobile" else None,
                        include_host=(role == "host"),
                    )
                )

            elif mtype == "vote":
                qid = int(msg.get("queue_id", 0))
                vdir = -1 if int(msg.get("direction", 1)) < 0 else 1
                res = database.cast_vote(qid, client_id, direction=vdir)
                if res["ok"]:
                    if prefetch_engine:
                        prefetch_engine.trigger_Pass()
                    await broadcast_state()
                else:
                    await websocket.send_json({"type": "error", "message": res["reason"]})

            elif mtype == "reroll_name":
                user = database.reroll_username(client_id)
                arena_manager.refresh_fighter_in_seats(client_id)
                await websocket.send_json({"type": "user_updated", "user": user})
                await broadcast_state()

            elif mtype == "fighter_input" and role == "mobile":
                # Zero-DB low-latency relay directly to the Big Screen arena engine
                if arena_manager.status == "playing":
                    await ws_manager.send_to_role(
                        "bigscreen",
                        {
                            "type": "fighter_input",
                            "client_id": client_id,
                            "input": msg.get("input") or {},
                        },
                    )

            elif mtype == "fighter_taunt" and role == "mobile":
                if arena_manager.status == "playing":
                    raw_text = str(msg.get("text") or "").strip()[:18]
                    await ws_manager.send_to_role(
                        "bigscreen",
                        {
                            "type": "fighter_taunt",
                            "client_id": client_id,
                            "text": raw_text,
                        },
                    )

            elif mtype == "arena_hud" and role == "bigscreen":
                # Lightweight live HUD snapshot (stocks, %, rumble cues) pushed to active mobile fighters
                targets = arena_manager.active_human_client_ids()
                if targets:
                    await ws_manager.send_to_clients(targets, msg)

            elif mtype == "arena_match_end" and role == "bigscreen":
                finished = arena_manager.finish_match(
                    match_id=int(msg.get("match_id", 0)),
                    winner_client_id=msg.get("winner_client_id"),
                    rankings=msg.get("rankings") or [],
                )
                if finished:
                    await broadcast_state()

            elif mtype == "host_command":
                cmd_pin = str(msg.get("pin", "")).strip()
                if not is_local_ws and cmd_pin != HOST_PIN:
                    await websocket.send_json({"type": "error", "message": "INVALID HOST PIN!"})
                    continue

                action = msg.get("action")
                if action == "veto_skip":
                    next_track = database.pop_next_track_to_play()
                    if prefetch_engine:
                        prefetch_engine.trigger_Pass()
                    await ws_manager.broadcast_json(
                        {
                            "type": "host_veto_crossfade",
                            "now_playing": enrich_track_with_scene_and_audio(next_track),
                        }
                    )
                    await broadcast_state()
                elif action == "approve":
                    database.approve_request(int(msg.get("queue_id", 0)))
                    if prefetch_engine:
                        prefetch_engine.trigger_Pass()
                    await broadcast_state()
                elif action == "reject":
                    database.reject_or_remove_track(int(msg.get("queue_id", 0)))
                    if prefetch_engine:
                        prefetch_engine.trigger_Pass()
                    await broadcast_state()

    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug(f"WebSocket closed ({client_id}): {exc}")
    finally:
        ws_manager.disconnect(websocket)
        await broadcast_state()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=PORT, reload=False)
