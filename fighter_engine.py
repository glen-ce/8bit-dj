"""
8-Bit Smash Arena Engine:
- Fighter character schemas, manual customization presets, and CPU bot roster.
- Photo-to-Character generator:
  1. Pixelated Selfie Head (24x24 quantized retro PNG via Pillow — 100% offline-safe)
  2. AI 8-Bit Avatar (Gemini 2.5 Flash multimodal -> 16x16 pixel head matrix, palette,
     style & retro fighter nickname, with deterministic color-sampled fallback if offline).
- Real-time 1–4 Player Smash Arena Lobby & Match State Manager.
"""

import base64
import hashlib
import io
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageEnhance, ImageOps
from pydantic import BaseModel, Field

import database

logger = logging.getLogger("jukebox.arena")

try:
    from google import genai
    from google.genai import types
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False


BODY_STYLES = ["brawler", "ninja", "mecha", "wizard"]
HAIR_STYLES = ["bald", "short", "spiky", "mohawk", "bob", "afro", "cap", "helmet", "bandana", "crown"]
WEAPONS = ["gloves", "katana", "laser", "hammer", "mic", "none"]
SPECIAL_MOVES = [
    {"id": "fireball", "label": "PIXEL FIREBALL", "desc": "Hurls a blazing 8-bit energy orb"},
    {"id": "uppercut_dash", "label": "SHORYU UPPER", "desc": "Rising fiery uppercut & recovery boost"},
    {"id": "ground_slam", "label": "8-BIT METEOR", "desc": "Fast dive slam with shockwave blast"},
    {"id": "sonic_wave", "label": "BASS SHOCKWAVE", "desc": "Radial neon pulse that launches foes"},
]
VALID_SPECIAL_IDS = {s["id"] for s in SPECIAL_MOVES}

STAGES = [
    {"id": "battlefield", "label": "NEON BATTLEFIELD", "desc": "Main deck + 3 floating platforms"},
    {"id": "final_synth", "label": "FINAL SYNTH", "desc": "Pure flat stage — no platforms"},
    {"id": "rooftop", "label": "ARCADE ROOFTOP", "desc": "Side ledges + beat-synced moving deck"},
]
VALID_STAGE_IDS = {s["id"] for s in STAGES}

SLOT_COLORS = ["#00f5d4", "#ff2a85", "#facc15", "#a855f7"]
TAUNT_LINES = ["MY JAM!", "TOO SLOW!", "GET REKT!", "EZ CLAP!", "BASS DROP!", "NO WAY!", "LET'S GO!", "NEXT TRACK!"]

SKIN_PALETTE = ["#ffdfc4", "#f0c8a0", "#d9a066", "#a86b3c", "#6f4224", "#84cc16", "#38bdf8"]
HAIR_PALETTE = ["#1f2937", "#78350f", "#facc15", "#ef4444", "#ff2a85", "#00f5d4", "#a855f7", "#f8fafc"]
PRIMARY_PALETTE = ["#ff2a85", "#00f5d4", "#3b82f6", "#ef4444", "#22c55e", "#f97316", "#a855f7", "#eab308"]
ACCENT_PALETTE = ["#facc15", "#ffffff", "#00f5d4", "#ff2a85", "#38bdf8", "#fb7185", "#4ade80", "#c084fc"]


# Preset 16x16 pixel heads for bots & fallback avatars
# Palette indices: 0=transparent, 1=outline(#0b0718), 2=skin, 3=hair, 4=white/eyes, 5=accent
DEFAULT_HEAD_MATRICES: Dict[str, List[List[int]]] = {
    "robot": [
        [0,0,0,0,0,0,0,5,5,0,0,0,0,0,0,0],
        [0,0,0,0,0,0,0,1,1,0,0,0,0,0,0,0],
        [0,0,0,1,1,1,1,1,1,1,1,1,1,0,0,0],
        [0,0,1,3,3,3,3,3,3,3,3,3,3,1,0,0],
        [0,1,3,3,4,3,3,3,3,3,3,3,3,3,1,0],
        [0,1,3,1,1,1,1,1,1,1,1,1,1,3,1,0],
        [1,5,1,1,5,5,4,1,1,5,5,4,1,1,5,1],
        [1,5,1,1,5,5,5,1,1,5,5,5,1,1,5,1],
        [1,5,1,1,1,1,1,1,1,1,1,1,1,1,5,1],
        [0,1,3,3,3,3,3,3,3,3,3,3,3,3,1,0],
        [0,1,3,3,1,4,1,4,1,4,1,4,3,3,1,0],
        [0,1,3,3,1,1,1,1,1,1,1,1,3,3,1,0],
        [0,0,1,3,3,3,3,3,3,3,3,3,3,1,0,0],
        [0,0,0,1,1,1,1,1,1,1,1,1,1,0,0,0],
        [0,0,0,0,0,1,3,3,3,3,1,0,0,0,0,0],
        [0,0,0,0,0,0,1,1,1,1,0,0,0,0,0,0],
    ],
    "ninja": [
        [0,0,0,0,1,1,1,1,1,1,1,1,0,0,0,0],
        [0,0,0,1,3,3,3,3,3,3,3,3,1,0,0,0],
        [0,0,1,3,3,3,3,3,3,3,3,3,3,1,0,0],
        [0,1,5,5,5,5,5,5,5,5,5,5,5,5,1,0],
        [0,1,5,5,5,5,4,4,4,4,5,5,5,5,1,5],
        [0,1,3,3,3,3,3,3,3,3,3,3,3,3,1,5],
        [0,1,3,2,2,2,2,2,2,2,2,2,2,3,1,0],
        [0,1,3,2,4,1,2,2,2,2,1,4,2,3,1,0],
        [0,1,3,2,2,2,2,2,2,2,2,2,2,3,1,0],
        [0,1,3,3,3,3,3,3,3,3,3,3,3,3,1,0],
        [0,1,3,3,3,1,3,3,3,3,1,3,3,3,1,0],
        [0,0,1,3,3,3,3,3,3,3,3,3,3,1,0,0],
        [0,0,0,1,3,3,3,3,3,3,3,3,1,0,0,0],
        [0,0,0,0,1,1,1,1,1,1,1,1,0,0,0,0],
        [0,0,0,0,0,1,3,3,3,3,1,0,0,0,0,0],
        [0,0,0,0,0,0,1,1,1,1,0,0,0,0,0,0],
    ],
    "kong": [
        [0,0,0,0,0,1,1,1,1,1,1,0,0,0,0,0],
        [0,0,0,1,1,3,3,3,3,3,3,1,1,0,0,0],
        [0,0,1,3,3,3,3,3,3,3,3,3,3,1,0,0],
        [0,1,3,3,3,3,3,3,3,3,3,3,3,3,1,0],
        [1,2,1,3,2,2,2,3,3,2,2,2,3,1,2,1],
        [1,2,1,2,2,4,1,2,2,1,4,2,2,1,2,1],
        [0,1,1,2,2,2,2,2,2,2,2,2,2,1,1,0],
        [0,1,3,2,2,2,1,2,2,1,2,2,2,3,1,0],
        [0,1,3,2,2,2,2,2,2,2,2,2,2,3,1,0],
        [0,1,3,2,1,4,4,4,4,4,4,1,2,3,1,0],
        [0,1,3,2,2,1,1,1,1,1,1,2,2,3,1,0],
        [0,0,1,3,2,2,2,2,2,2,2,2,3,1,0,0],
        [0,0,0,1,3,3,3,3,3,3,3,3,1,0,0,0],
        [0,0,0,0,1,1,1,1,1,1,1,1,0,0,0,0],
        [0,0,0,0,0,1,5,5,5,5,1,0,0,0,0,0],
        [0,0,0,0,0,0,1,1,1,1,0,0,0,0,0,0],
    ],
    "knight": [
        [0,0,0,0,0,5,5,5,5,5,5,0,0,0,0,0],
        [0,0,0,0,5,5,5,5,5,5,0,0,0,0,0,0],
        [0,0,0,1,1,1,1,1,1,1,1,1,0,0,0,0],
        [0,0,1,3,3,4,3,3,3,3,3,3,1,0,0,0],
        [0,1,3,3,4,3,3,3,3,3,3,3,3,1,0,0],
        [0,1,3,3,3,3,3,3,3,3,3,3,3,1,0,0],
        [0,1,3,1,1,1,1,1,1,1,1,1,3,1,0,0],
        [0,1,3,1,5,5,1,5,5,1,5,5,3,1,0,0],
        [0,1,3,1,1,1,1,1,1,1,1,1,3,1,0,0],
        [0,1,3,3,3,1,3,1,3,1,3,3,3,1,0,0],
        [0,1,3,3,3,1,3,1,3,1,3,3,3,1,0,0],
        [0,0,1,3,3,3,3,3,3,3,3,3,1,0,0,0],
        [0,0,0,1,3,3,3,3,3,3,3,1,0,0,0,0],
        [0,0,0,0,1,1,1,1,1,1,1,0,0,0,0,0],
        [0,0,0,0,0,1,3,3,3,1,0,0,0,0,0,0],
        [0,0,0,0,0,0,1,1,1,0,0,0,0,0,0,0],
    ],
    "human": [
        [0,0,0,0,1,1,1,1,1,1,1,1,0,0,0,0],
        [0,0,0,1,3,3,3,3,3,3,3,3,1,0,0,0],
        [0,0,1,3,3,3,3,3,3,3,3,3,3,1,0,0],
        [0,1,3,3,3,3,3,3,3,3,3,3,3,3,1,0],
        [0,1,3,3,2,2,2,2,2,2,2,2,3,3,1,0],
        [0,1,3,2,2,2,2,2,2,2,2,2,2,3,1,0],
        [0,1,2,2,4,1,2,2,2,2,1,4,2,2,1,0],
        [0,1,2,2,4,1,2,2,2,2,1,4,2,2,1,0],
        [0,1,2,2,2,2,2,2,2,2,2,2,2,2,1,0],
        [0,0,1,2,2,2,2,1,1,2,2,2,2,1,0,0],
        [0,0,1,2,2,5,5,5,5,5,5,2,2,1,0,0],
        [0,0,0,1,2,2,2,2,2,2,2,2,1,0,0,0],
        [0,0,0,0,1,2,2,2,2,2,2,1,0,0,0,0],
        [0,0,0,0,0,1,1,1,1,1,1,0,0,0,0,0],
        [0,0,0,0,0,0,1,2,2,1,0,0,0,0,0,0],
        [0,0,0,0,0,0,0,1,1,0,0,0,0,0,0,0],
    ],
}


CPU_BOTS: List[Dict[str, Any]] = [
    {
        "client_id": "cpu_bot_1",
        "fighter_name": "MEGA_BOT",
        "head_mode": "ai_avatar",
        "photo_head_b64": "",
        "config": {
            "body_style": "mecha",
            "hair_style": "helmet",
            "weapon": "laser",
            "special_move": "fireball",
            "skin_color": "#94a3b8",
            "hair_color": "#38bdf8",
            "primary_color": "#0284c7",
            "accent_color": "#facc15",
            "ai_head_matrix": DEFAULT_HEAD_MATRICES["robot"],
        },
    },
    {
        "client_id": "cpu_bot_2",
        "fighter_name": "PIXEL_NINJA",
        "head_mode": "ai_avatar",
        "photo_head_b64": "",
        "config": {
            "body_style": "ninja",
            "hair_style": "bandana",
            "weapon": "katana",
            "special_move": "uppercut_dash",
            "skin_color": "#f0c8a0",
            "hair_color": "#1e1b4b",
            "primary_color": "#ec4899",
            "accent_color": "#00f5d4",
            "ai_head_matrix": DEFAULT_HEAD_MATRICES["ninja"],
        },
    },
    {
        "client_id": "cpu_bot_3",
        "fighter_name": "CYBER_KONG",
        "head_mode": "ai_avatar",
        "photo_head_b64": "",
        "config": {
            "body_style": "brawler",
            "hair_style": "afro",
            "weapon": "hammer",
            "special_move": "ground_slam",
            "skin_color": "#d9a066",
            "hair_color": "#78350f",
            "primary_color": "#f97316",
            "accent_color": "#facc15",
            "ai_head_matrix": DEFAULT_HEAD_MATRICES["kong"],
        },
    },
    {
        "client_id": "cpu_bot_4",
        "fighter_name": "LASER_KNIGHT",
        "head_mode": "ai_avatar",
        "photo_head_b64": "",
        "config": {
            "body_style": "wizard",
            "hair_style": "crown",
            "weapon": "mic",
            "special_move": "sonic_wave",
            "skin_color": "#ffdfc4",
            "hair_color": "#a855f7",
            "primary_color": "#7c3aed",
            "accent_color": "#00f5d4",
            "ai_head_matrix": DEFAULT_HEAD_MATRICES["knight"],
        },
    },
]


class PhotoFighterSchema(BaseModel):
    fighter_name: str = Field(
        description="Fun, punchy 8-bit arcade fighter nickname inspired by the person's look/vibe (max 14 chars, uppercase letters/numbers/underscores)"
    )
    head_box: List[int] = Field(
        description=(
            "Tight bounding box around ONLY the person's head (top of head/hair to bottom of chin, ear to ear — "
            "excluding shoulders and wall background) as [ymin, xmin, ymax, xmax] normalized 0 to 1000. "
            "Example: [120, 260, 620, 740]."
        )
    )
    skin_color: str = Field(description="Hex skin tone sampled from the face in the photo, e.g. '#f0c8a0'")
    hair_color: str = Field(description="Hex hair or hat color sampled from the photo, e.g. '#3b2416'")
    primary_color: str = Field(description="Hex shirt/jacket/outfit primary color from the photo (vibrant retro tone)")
    accent_color: str = Field(description="Contrasting bright neon hex accent color, e.g. '#00f5d4' or '#facc15'")
    body_style: str = Field(description="One of: 'brawler', 'ninja', 'mecha', 'wizard'")
    hair_style: str = Field(description="Closest match from: 'bald', 'short', 'spiky', 'mohawk', 'bob', 'afro', 'cap', 'helmet', 'bandana', 'crown'")
    has_glasses: bool = Field(description="True if the person is wearing glasses or sunglasses")
    has_beard: bool = Field(description="True if the person has a noticeable beard or mustache")
    weapon: str = Field(description="One of: 'gloves', 'katana', 'laser', 'hammer', 'mic', 'none'")
    special_move: str = Field(description="One of: 'fireball', 'uppercut_dash', 'ground_slam', 'sonic_wave'")


def _sanitize_hex(val: Any, fallback: str) -> str:
    s = str(val or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", s):
        return s.lower()
    return fallback


def _parse_head_ascii(rows: List[str]) -> List[List[int]]:
    char_map = {".": 0, "0": 0, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5}
    matrix: List[List[int]] = []
    for r in range(16):
        row_str = rows[r] if r < len(rows) else "." * 16
        row_vals: List[int] = []
        for c in range(16):
            ch = row_str[c] if c < len(row_str) else "."
            row_vals.append(char_map.get(ch, 0))
        matrix.append(row_vals)
    # Verify non-empty
    filled = sum(1 for row in matrix for v in row if v > 0)
    if filled < 24:
        return DEFAULT_HEAD_MATRICES["human"]
    return matrix


def sanitize_fighter_config(raw: Dict[str, Any], seed_key: str = "default") -> Dict[str, Any]:
    h = int(hashlib.md5(seed_key.encode("utf-8")).hexdigest(), 16)
    body_style = str(raw.get("body_style") or "").lower()
    if body_style not in BODY_STYLES:
        body_style = BODY_STYLES[h % len(BODY_STYLES)]

    hair_style = str(raw.get("hair_style") or "").lower()
    if hair_style not in HAIR_STYLES:
        hair_style = HAIR_STYLES[(h >> 3) % len(HAIR_STYLES)]

    weapon = str(raw.get("weapon") or "").lower()
    if weapon not in WEAPONS:
        weapon = WEAPONS[(h >> 6) % len(WEAPONS)]

    special_move = str(raw.get("special_move") or "").lower()
    if special_move not in VALID_SPECIAL_IDS:
        special_move = SPECIAL_MOVES[(h >> 9) % len(SPECIAL_MOVES)]["id"]

    cfg: Dict[str, Any] = {
        "body_style": body_style,
        "hair_style": hair_style,
        "has_glasses": bool(raw.get("has_glasses", False)),
        "has_beard": bool(raw.get("has_beard", False)),
        "weapon": weapon,
        "special_move": special_move,
        "skin_color": _sanitize_hex(raw.get("skin_color"), SKIN_PALETTE[h % 5]),
        "hair_color": _sanitize_hex(raw.get("hair_color"), HAIR_PALETTE[(h >> 4) % len(HAIR_PALETTE)]),
        "primary_color": _sanitize_hex(raw.get("primary_color"), PRIMARY_PALETTE[(h >> 8) % len(PRIMARY_PALETTE)]),
        "accent_color": _sanitize_hex(raw.get("accent_color"), ACCENT_PALETTE[(h >> 12) % len(ACCENT_PALETTE)]),
    }

    ai_mat = raw.get("ai_head_matrix")
    if isinstance(ai_mat, list) and len(ai_mat) == 16 and all(isinstance(r, list) and len(r) == 16 for r in ai_mat):
        cfg["ai_head_matrix"] = [[int(v) if isinstance(v, int) and 0 <= v <= 5 else 0 for v in row] for row in ai_mat]
    else:
        cfg["ai_head_matrix"] = DEFAULT_HEAD_MATRICES["human"]

    return cfg


def ensure_fighter_for_client(client_id: str) -> Dict[str, Any]:
    """Returns persisted fighter for `client_id`, always synced with the player's DJ tag."""
    user = database.ensure_user(client_id)
    dj_name = (user.get("username") or "FIGHTER").strip()[:20] or "FIGHTER"
    existing = database.get_fighter(client_id)
    if existing:
        existing["config"] = sanitize_fighter_config(existing.get("config") or {}, client_id)
        if existing.get("fighter_name") != dj_name:
            existing = database.upsert_fighter(
                client_id=client_id,
                fighter_name=dj_name,
                head_mode=existing.get("head_mode", "manual"),
                config=existing["config"],
            )
        return existing

    cfg = sanitize_fighter_config({}, client_id)
    return database.upsert_fighter(
        client_id=client_id,
        fighter_name=dj_name,
        head_mode="manual",
        config=cfg,
        photo_head_b64="",
    )


def _rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def _sample_region_hex(img_rgb: Image.Image, box_frac: Tuple[float, float, float, float], fallback: str) -> str:
    w, h = img_rgb.size
    x0 = max(0, int(w * box_frac[0]))
    y0 = max(0, int(h * box_frac[1]))
    x1 = min(w, max(x0 + 1, int(w * box_frac[2])))
    y1 = min(h, max(y0 + 1, int(h * box_frac[3])))
    crop = img_rgb.crop((x0, y0, x1, y1)).resize((4, 4), Image.Resampling.BILINEAR)
    pixels = list(crop.getdata())
    if not pixels:
        return fallback
    r = sum(p[0] for p in pixels) // len(pixels)
    g = sum(p[1] for p in pixels) // len(pixels)
    b = sum(p[2] for p in pixels) // len(pixels)
    return _rgb_to_hex((r, g, b))


def _crop_to_head_box(img_rgb: Image.Image, head_box: Optional[List[int]]) -> Image.Image:
    """Crops `img_rgb` tightly to a square around Gemini's normalized [ymin, xmin, ymax, xmax] head box."""
    if not head_box or len(head_box) != 4:
        return img_rgb
    try:
        ymin, xmin, ymax, xmax = [max(0, min(1000, int(v))) for v in head_box]
    except Exception:
        return img_rgb
    if ymax <= ymin + 60 or xmax <= xmin + 60:
        return img_rgb

    w, h = img_rgb.size
    x0 = (xmin / 1000.0) * w
    y0 = (ymin / 1000.0) * h
    x1 = (xmax / 1000.0) * w
    y1 = (ymax / 1000.0) * h

    bw = x1 - x0
    bh = y1 - y0
    side = max(bw, bh) * 1.16  # slight 8% breathing room per side so hair/chin aren't clipped
    cx = (x0 + x1) / 2.0
    cy = (y0 + y1) / 2.0

    left = max(0, int(round(cx - side / 2.0)))
    top = max(0, int(round(cy - side / 2.0)))
    right = min(w, int(round(cx + side / 2.0)))
    bottom = min(h, int(round(cy + side / 2.0)))
    if (right - left) < 24 or (bottom - top) < 24:
        return img_rgb
    return img_rgb.crop((left, top, right, bottom))


def build_pixelated_selfie_head(img_rgb: Image.Image, remove_bg: bool = True) -> str:
    """
    Converts a portrait photo into a crisp, high-contrast 48x48 NBA-Jam-style
    pixel-art head cutout PNG with:
    - Contrast, saturation & sharpness boost so facial features pop on TV
    - Edge-connected background flood-fill removal (strips uniform walls/backgrounds cleanly)
    - Soft chin/head oval framing so shoulders don't stick out as blocky corners
    - Crisp 2px dark retro cutout outline following the exact head silhouette
    100% offline-safe via Pillow.
    """
    SIZE = 48
    sq = ImageOps.fit(img_rgb, (SIZE, SIZE), method=Image.Resampling.LANCZOS)

    # Punch up contrast, color & crispness so faces don't look washed out when pixelated
    sq = ImageEnhance.Contrast(sq).enhance(1.22)
    sq = ImageEnhance.Color(sq).enhance(1.24)
    sq = ImageEnhance.Sharpness(sq).enhance(1.40)

    # Quantize to 40 crisp retro colors (plenty for recognizable faces while staying retro)
    pal = sq.quantize(colors=40, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    rgb = pal.convert("RGB")
    px = rgb.load()

    # Build alpha mask: start with an anatomical head oval (keeps chin/ears, trims shoulder corners)
    alpha = [[False] * SIZE for _ in range(SIZE)]
    cx = (SIZE - 1) / 2.0
    cy = (SIZE - 1) / 2.0
    rx = SIZE * 0.44
    ry = SIZE * 0.47
    for y in range(SIZE):
        for x in range(SIZE):
            nx = (x - cx) / rx
            ny = (y - cy) / ry
            if (nx * nx + ny * ny) <= 1.0:
                alpha[y][x] = True

    if remove_bg:
        # Sample background colors from corners & upper edges
        border_samples: List[Tuple[int, int, int]] = []
        for x in range(SIZE):
            border_samples.append(px[x, 0])
            border_samples.append(px[x, 1])
        for y in range(0, int(SIZE * 0.78)):
            border_samples.append(px[0, y])
            border_samples.append(px[SIZE - 1, y])
        for x in list(range(0, 8)) + list(range(SIZE - 8, SIZE)):
            border_samples.append(px[x, SIZE - 1])

        def _color_dist(a: Tuple[int, int, int], b: Tuple[int, int, int]) -> float:
            dr = a[0] - b[0]
            dg = a[1] - b[1]
            db = a[2] - b[2]
            return (dr * dr + dg * dg + db * db) ** 0.5

        # Find dominant border seed colors (cluster up to 3 border colors)
        seeds: List[Tuple[int, int, int]] = []
        for col in border_samples:
            if not any(_color_dist(col, s) < 28 for s in seeds):
                seeds.append(col)
                if len(seeds) >= 4:
                    break

        # BFS flood-fill from image border through pixels matching border background colors,
        # while protecting the inner face core (so glasses/pale forehead never get erased)
        visited = [[False] * SIZE for _ in range(SIZE)]
        bg_mask = [[False] * SIZE for _ in range(SIZE)]
        queue: List[Tuple[int, int]] = []
        for x in range(SIZE):
            queue.append((x, 0))
            queue.append((x, SIZE - 1))
        for y in range(1, SIZE - 1):
            queue.append((0, y))
            queue.append((SIZE - 1, y))

        for qx, qy in queue:
            visited[qy][qx] = True

        head_idx = 0
        while head_idx < len(queue):
            x, y = queue[head_idx]
            head_idx += 1

            # Never flood-erase the central face core
            fnx = (x - cx) / (SIZE * 0.23)
            fny = (y - (cy + 1.5)) / (SIZE * 0.25)
            if (fnx * fnx + fny * fny) <= 1.0:
                continue

            cur_col = px[x, y]
            # Check similarity to border seeds (tolerance 42 catches shaded grey/white walls cleanly)
            if any(_color_dist(cur_col, s) <= 42 for s in seeds):
                bg_mask[y][x] = True
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx_i, ny_i = x + dx, y + dy
                    if 0 <= nx_i < SIZE and 0 <= ny_i < SIZE and not visited[ny_i][nx_i]:
                        if _color_dist(px[nx_i, ny_i], cur_col) <= 34 or any(_color_dist(px[nx_i, ny_i], s) <= 38 for s in seeds):
                            visited[ny_i][nx_i] = True
                            queue.append((nx_i, ny_i))

        # Apply bg_mask only if it leaves a solid head (>28% of canvas pixels kept)
        kept = sum(1 for y in range(SIZE) for x in range(SIZE) if alpha[y][x] and not bg_mask[y][x])
        if kept > int(SIZE * SIZE * 0.24):
            for y in range(SIZE):
                for x in range(SIZE):
                    if bg_mask[y][x]:
                        alpha[y][x] = False

    # Compose final RGBA with crisp 1-2px dark retro outline hugging the head silhouette
    out = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    opx = out.load()

    # Pass 1: Silhouette outline (dark arcade border around every opaque head pixel)
    for y in range(SIZE):
        for x in range(SIZE):
            if alpha[y][x]:
                continue
            near = False
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nx_i, ny_i = x + dx, y + dy
                    if 0 <= nx_i < SIZE and 0 <= ny_i < SIZE and alpha[ny_i][nx_i]:
                        near = True
                        break
                if near:
                    break
            if near:
                opx[x, y] = (11, 7, 24, 255)

    # Pass 2: Head pixels
    for y in range(SIZE):
        for x in range(SIZE):
            if alpha[y][x]:
                r, g, b = px[x, y]
                opx[x, y] = (r, g, b, 255)

    # Trim tightly to non-transparent bounding box & center back onto 48x48 so the head fills the frame!
    bbox = out.getbbox()
    if bbox:
        cropped_head = out.crop(bbox)
        cw, ch = cropped_head.size
        scale = min((SIZE - 2) / max(1, cw), (SIZE - 2) / max(1, ch))
        nw = max(1, int(round(cw * scale)))
        nh = max(1, int(round(ch * scale)))
        resized = cropped_head.resize((nw, nh), Image.Resampling.NEAREST)
        centered = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        centered.paste(resized, ((SIZE - nw) // 2, (SIZE - nh) // 2), resized)
        out = centered

    buf = io.BytesIO()
    out.save(buf, format="PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _decode_image_data_url(image_data: str) -> Image.Image:
    raw_str = (image_data or "").strip()
    if "," in raw_str and raw_str.lower().startswith("data:"):
        raw_str = raw_str.split(",", 1)[1]
    raw_bytes = base64.b64decode(raw_str)
    if len(raw_bytes) > 6 * 1024 * 1024:
        raise ValueError("Image too large (max 6 MB)")
    img = Image.open(io.BytesIO(raw_bytes))
    img = ImageOps.exif_transpose(img)
    return img.convert("RGB")


def generate_fighter_from_photo_sync(
    image_data: str,
    fallback_name: str = "FIGHTER",
    user_cropped: bool = False,
    remove_bg: bool = True,
) -> Dict[str, Any]:
    """
    Produces BOTH:
    - `photo_head_b64`: Crisp 48x48 NBA-Jam head cutout (auto-cropped via Gemini `head_box`
      unless user already manually zoomed/cropped, plus background wall removal!)
    - `ai_config` + `suggested_name` + `ai_source`: Gemini 2.5 Flash extracted facial traits
      (glasses, beard, hair style, skin/hair/outfit palette, fighter nickname, special move)
      with offline color-sampled fallback.
    """
    img_rgb = _decode_image_data_url(image_data)

    # Sample reasonable fallback colors directly from the photo
    sampled_skin = _sample_region_hex(img_rgb, (0.34, 0.36, 0.66, 0.66), "#f0c8a0")
    sampled_hair = _sample_region_hex(img_rgb, (0.28, 0.08, 0.72, 0.24), "#2d1f18")
    sampled_primary = _sample_region_hex(img_rgb, (0.2, 0.80, 0.8, 0.98), "#ff2a85")

    fallback_cfg = sanitize_fighter_config(
        {
            "skin_color": sampled_skin,
            "hair_color": sampled_hair,
            "primary_color": sampled_primary,
            "accent_color": "#00f5d4",
            "ai_head_matrix": DEFAULT_HEAD_MATRICES["human"],
        },
        fallback_name,
    )

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    head_crop_img = img_rgb
    ai_cfg = fallback_cfg
    suggested_name = fallback_name
    ai_source = "offline_pixel"

    if HAS_GENAI and api_key:
        try:
            thumb = ImageOps.fit(img_rgb, (384, 384), method=Image.Resampling.BILINEAR)
            jbuf = io.BytesIO()
            thumb.save(jbuf, format="JPEG", quality=85)
            jpeg_bytes = jbuf.getvalue()

            client = genai.Client(api_key=api_key)
            prompt = (
                "Analyze the person in this photo to turn them into an 8-bit retro Super Smash Bros fighter! "
                "1) Return `head_box` as [ymin, xmin, ymax, xmax] (0-1000) tightly framing ONLY their head "
                "(top of head/hair down to bottom of chin, ear to ear — exclude shoulders and background wall). "
                "2) Accurately detect their skin_color, hair_color, hair_style (use 'bald' if bald/shaved, 'short' if short hair), "
                "has_glasses, has_beard, primary_color (vibrant outfit color — avoid dull grey), accent_color, "
                "body_style, weapon, special_move, and a fun retro arcade fighter_name."
            )

            for model_name in ("gemini-2.5-flash", "gemini-2.5-flash-lite"):
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=[
                            types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg"),
                            prompt,
                        ],
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            response_schema=PhotoFighterSchema,
                            temperature=0.4,
                        ),
                    )
                    parsed = PhotoFighterSchema.model_validate_json(resp.text)
                    if not user_cropped and parsed.head_box:
                        head_crop_img = _crop_to_head_box(img_rgb, parsed.head_box)

                    ai_cfg = sanitize_fighter_config(
                        {
                            "body_style": parsed.body_style,
                            "hair_style": parsed.hair_style,
                            "has_glasses": parsed.has_glasses,
                            "has_beard": parsed.has_beard,
                            "weapon": parsed.weapon,
                            "special_move": parsed.special_move,
                            "skin_color": parsed.skin_color,
                            "hair_color": parsed.hair_color,
                            "primary_color": parsed.primary_color,
                            "accent_color": parsed.accent_color,
                        },
                        parsed.fighter_name,
                    )
                    clean_nick = re.sub(r"[^A-Za-z0-9_ -]", "", parsed.fighter_name).strip()[:14].upper()
                    suggested_name = clean_nick or fallback_name
                    ai_source = model_name
                    break
                except Exception as exc:
                    logger.warning(f"[Fighter Photo AI] {model_name} warning: {exc}")
        except Exception as exc:
            logger.warning(f"[Fighter Photo AI] Setup error: {exc}")

    photo_head_b64 = build_pixelated_selfie_head(head_crop_img, remove_bg=remove_bg)
    return {
        "ok": True,
        "photo_head_b64": photo_head_b64,
        "suggested_name": suggested_name,
        "ai_config": ai_cfg,
        "ai_source": ai_source,
    }


class ArenaManager:
    """
    Manages the 1-4 Player Smash Arena lobby, match lifecycle, and results podium.
    Actual 30 FPS physics simulation runs smoothly in Big Screen JS; this manager
    coordinates seats, stage selection, timeouts, and DB stats persistence.
    """

    def __init__(self) -> None:
        self.status: str = "idle"  # "idle" | "lobby" | "playing" | "results"
        self.match_id: int = 0
        self.stage: str = "battlefield"
        self.stocks: int = 3
        self.seats: List[Dict[str, Any]] = []  # max 4 entries
        self.results: Optional[Dict[str, Any]] = None
        self.updated_at: float = time.time()
        self.started_at: float = 0.0
        self.results_at: float = 0.0

    def _touch(self) -> None:
        self.updated_at = time.time()

    def _reindex_seats(self) -> None:
        for idx, seat in enumerate(self.seats):
            seat["slot"] = idx
            seat["slot_color"] = SLOT_COLORS[idx % len(SLOT_COLORS)]

    def _human_seats(self) -> List[Dict[str, Any]]:
        return [s for s in self.seats if not s.get("is_bot")]

    def active_human_client_ids(self) -> List[str]:
        return [s["client_id"] for s in self.seats if not s.get("is_bot")]

    def _make_human_seat(self, client_id: str) -> Dict[str, Any]:
        fighter = ensure_fighter_for_client(client_id)
        return {
            "slot": 0,
            "slot_color": SLOT_COLORS[0],
            "client_id": client_id,
            "is_bot": False,
            "fighter_name": fighter["fighter_name"],
            "head_mode": fighter["head_mode"],
            "config": fighter["config"],
            "photo_head_b64": fighter.get("photo_head_b64", ""),
        }

    def _make_bot_seat(self, source_client_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        used_ids = {s["client_id"] for s in self.seats}

        # Optional: clone a saved party fighter (including their selfie head!) as a CPU bot opponent
        if source_client_id:
            saved = database.get_fighter(source_client_id)
            if saved:
                bot_id = f"cpu_bot_clone_{source_client_id[:12]}"
                suffix = 1
                while bot_id in used_ids:
                    suffix += 1
                    bot_id = f"cpu_bot_clone_{source_client_id[:10]}_{suffix}"
                cfg = sanitize_fighter_config(saved.get("config") or {}, source_client_id)
                return {
                    "slot": 0,
                    "slot_color": SLOT_COLORS[0],
                    "client_id": bot_id,
                    "is_bot": True,
                    "fighter_name": f"{saved['fighter_name'][:10]}",
                    "head_mode": saved.get("head_mode", "manual"),
                    "config": cfg,
                    "photo_head_b64": saved.get("photo_head_b64", ""),
                }

        for bot in CPU_BOTS:
            if bot["client_id"] not in used_ids:
                return {
                    "slot": 0,
                    "slot_color": SLOT_COLORS[0],
                    "client_id": bot["client_id"],
                    "is_bot": True,
                    "fighter_name": bot["fighter_name"],
                    "head_mode": bot["head_mode"],
                    "config": dict(bot["config"]),
                    "photo_head_b64": "",
                }
        return None

    def refresh_fighter_in_seats(self, client_id: str) -> None:
        """If a player updates their fighter while in lobby, live-update their seat."""
        for i, seat in enumerate(self.seats):
            if seat["client_id"] == client_id and not seat.get("is_bot"):
                updated = self._make_human_seat(client_id)
                updated["slot"] = seat["slot"]
                updated["slot_color"] = seat["slot_color"]
                self.seats[i] = updated
                self._touch()
                break

    def join(self, client_id: str) -> Dict[str, Any]:
        if not database.get_arena_enabled():
            return {"ok": False, "message": "SMASH ARENA IS CURRENTLY LOCKED BY THE HOST."}

        if self.status == "playing":
            if any(s["client_id"] == client_id for s in self.seats):
                return {"ok": True, "message": "ALREADY IN THE MATCH!", "arena": self.get_public_state()}
            return {"ok": False, "message": "MATCH IN PROGRESS! WAIT FOR NEXT ROUND."}

        if self.status in ("idle", "results"):
            self.status = "lobby"
            self.seats = []
            self.results = None

        # Already seated? Refresh their fighter profile
        for s in self.seats:
            if s["client_id"] == client_id:
                self.refresh_fighter_in_seats(client_id)
                return {"ok": True, "message": "READY IN ARENA LOBBY!", "arena": self.get_public_state()}

        if len(self.seats) >= 4:
            # Replace a CPU bot if one is occupying a slot
            bot_idx = next((i for i, s in enumerate(self.seats) if s.get("is_bot")), None)
            if bot_idx is None:
                return {"ok": False, "message": "ARENA IS FULL (4/4 PLAYERS)!"}
            self.seats.pop(bot_idx)

        self.seats.append(self._make_human_seat(client_id))
        self._reindex_seats()
        self._touch()
        return {"ok": True, "message": "JOINED SMASH ARENA LOBBY!", "arena": self.get_public_state()}

    def solo_vs_cpu(self, client_id: str, bot_count: int = 1, stage: Optional[str] = None) -> Dict[str, Any]:
        if not database.get_arena_enabled():
            return {"ok": False, "message": "SMASH ARENA IS CURRENTLY LOCKED BY THE HOST."}
        if self.status == "playing":
            return {"ok": False, "message": "A MATCH IS ALREADY RUNNING ON THE TV!"}

        self.status = "lobby"
        self.results = None
        self.seats = [self._make_human_seat(client_id)]
        if stage and stage in VALID_STAGE_IDS:
            self.stage = stage
        count = max(1, min(3, int(bot_count)))
        for _ in range(count):
            bot = self._make_bot_seat()
            if bot:
                self.seats.append(bot)
        self._reindex_seats()
        return self.start_match(client_id)

    def leave(self, client_id: str) -> Dict[str, Any]:
        idx = next((i for i, s in enumerate(self.seats) if s["client_id"] == client_id), None)
        if idx is None:
            return {"ok": True, "arena": self.get_public_state()}

        if self.status == "playing":
            # Replace leaving player with a CPU bot if other humans remain, else end match
            remaining_humans = [s for s in self.seats if not s.get("is_bot") and s["client_id"] != client_id]
            if not remaining_humans:
                self.reset()
                return {"ok": True, "message": "MATCH ENDED.", "arena": self.get_public_state()}
            bot = self._make_bot_seat()
            if bot:
                bot["fighter_name"] = f"CPU_{self.seats[idx]['fighter_name'][:8]}"
                self.seats[idx] = bot
                self._reindex_seats()
            else:
                self.seats.pop(idx)
                self._reindex_seats()
            self._touch()
            return {"ok": True, "message": "LEFT MATCH (CPU TOOK OVER).", "arena": self.get_public_state()}

        self.seats.pop(idx)
        self._reindex_seats()
        if not self._human_seats():
            self.reset()
        else:
            self._touch()
        return {"ok": True, "message": "LEFT ARENA LOBBY.", "arena": self.get_public_state()}

    def add_bot(self, source_client_id: Optional[str] = None) -> Dict[str, Any]:
        if self.status != "lobby":
            return {"ok": False, "message": "JOIN THE LOBBY FIRST TO ADD A CPU BOT."}
        if len(self.seats) >= 4:
            return {"ok": False, "message": "ARENA FULL (MAX 4 FIGHTERS)."}
        bot = self._make_bot_seat(source_client_id=source_client_id)
        if not bot:
            return {"ok": False, "message": "NO MORE CPU BOTS AVAILABLE."}
        self.seats.append(bot)
        self._reindex_seats()
        self._touch()
        return {"ok": True, "message": f"ADDED {bot['fighter_name']} (CPU)!", "arena": self.get_public_state()}

    def remove_bot(self) -> Dict[str, Any]:
        if self.status != "lobby":
            return {"ok": False, "message": "NOT IN LOBBY."}
        bot_idx = next((i for i in range(len(self.seats) - 1, -1, -1) if self.seats[i].get("is_bot")), None)
        if bot_idx is None:
            return {"ok": False, "message": "NO CPU BOTS IN LOBBY."}
        removed = self.seats.pop(bot_idx)
        self._reindex_seats()
        self._touch()
        return {"ok": True, "message": f"REMOVED {removed['fighter_name']}.", "arena": self.get_public_state()}

    def set_stage(self, stage_id: str) -> Dict[str, Any]:
        if stage_id not in VALID_STAGE_IDS:
            return {"ok": False, "message": "INVALID STAGE."}
        self.stage = stage_id
        self._touch()
        return {"ok": True, "arena": self.get_public_state()}

    def start_match(self, client_id: str) -> Dict[str, Any]:
        if not database.get_arena_enabled():
            return {"ok": False, "message": "SMASH ARENA IS LOCKED BY THE HOST."}
        if self.status == "playing":
            return {"ok": True, "message": "MATCH ALREADY STARTED!", "arena": self.get_public_state()}
        if not self._human_seats():
            self.join(client_id)

        # Auto-add 1 CPU opponent if only 1 fighter is in the lobby
        if len(self.seats) < 2:
            bot = self._make_bot_seat()
            if bot:
                self.seats.append(bot)
                self._reindex_seats()

        self.match_id += 1
        self.status = "playing"
        self.results = None
        self.started_at = time.time()
        self._touch()
        return {"ok": True, "message": "FIGHT STARTED! CHECK THE TV!", "arena": self.get_public_state()}

    def finish_match(self, match_id: int, winner_client_id: Optional[str], rankings: List[Dict[str, Any]]) -> bool:
        if self.status != "playing" or (match_id and match_id != self.match_id):
            return False

        database.record_arena_match_result(winner_client_id, rankings)
        self.status = "results"
        self.results = {
            "match_id": self.match_id,
            "winner_client_id": winner_client_id,
            "rankings": rankings,
            "finished_at": time.time(),
        }
        self.results_at = time.time()
        self._touch()
        return True

    def rematch(self, client_id: str) -> Dict[str, Any]:
        if self.status not in ("results", "lobby"):
            return self.join(client_id)
        if not any(s["client_id"] == client_id for s in self.seats):
            join_res = self.join(client_id)
            if not join_res.get("ok"):
                return join_res
        # Refresh human fighters in case anyone tweaked their look
        for s in list(self.seats):
            if not s.get("is_bot"):
                self.refresh_fighter_in_seats(s["client_id"])
        return self.start_match(client_id)

    def reset(self) -> None:
        self.status = "idle"
        self.seats = []
        self.results = None
        self.started_at = 0.0
        self.results_at = 0.0
        self._touch()

    def check_timeouts(self) -> bool:
        """Auto-returns stale lobbies/results/abandoned matches back to idle music visualizer."""
        now = time.time()
        if self.status == "lobby" and (now - self.updated_at) > 120.0:
            logger.info("[Arena] Lobby idle >120s -> returning to music visualizer.")
            self.reset()
            return True
        if self.status == "results" and (now - self.results_at) > 22.0:
            logger.info("[Arena] Results podium finished -> returning to music visualizer.")
            self.reset()
            return True
        if self.status == "playing" and (now - self.started_at) > 360.0:
            logger.info("[Arena] Match exceeded 6m safety timeout -> resetting.")
            self.reset()
            return True
        return False

    def get_public_state(self) -> Dict[str, Any]:
        return {
            "enabled": database.get_arena_enabled(),
            "status": self.status,
            "match_id": self.match_id,
            "stage": self.stage,
            "stocks": self.stocks,
            "seats": self.seats,
            "results": self.results,
            "stages": STAGES,
            "special_moves": SPECIAL_MOVES,
            "body_styles": BODY_STYLES,
            "hair_styles": HAIR_STYLES,
            "weapons": WEAPONS,
        }
