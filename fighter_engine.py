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

from PIL import Image, ImageDraw, ImageOps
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
HAIR_STYLES = ["spiky", "mohawk", "bob", "afro", "cap", "helmet", "bandana", "crown"]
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
    skin_color: str = Field(description="Hex skin tone sampled from the face in the photo, e.g. '#f0c8a0'")
    hair_color: str = Field(description="Hex hair or hat color sampled from the photo, e.g. '#3b2416'")
    primary_color: str = Field(description="Hex shirt/jacket/outfit primary color from the photo (vibrant retro tone)")
    accent_color: str = Field(description="Contrasting bright neon hex accent color, e.g. '#00f5d4' or '#facc15'")
    body_style: str = Field(description="One of: 'brawler', 'ninja', 'mecha', 'wizard'")
    hair_style: str = Field(description="One of: 'spiky', 'mohawk', 'bob', 'afro', 'cap', 'helmet', 'bandana', 'crown'")
    weapon: str = Field(description="One of: 'gloves', 'katana', 'laser', 'hammer', 'mic', 'none'")
    special_move: str = Field(description="One of: 'fireball', 'uppercut_dash', 'ground_slam', 'sonic_wave'")
    head_rows_ascii: List[str] = Field(
        description=(
            "Exactly 16 strings, each exactly 16 characters long, depicting a recognizable 8-bit pixel portrait "
            "of the person's head/face/hair/glasses/beard from the photo. Use ONLY characters: "
            "'.' (transparent), '1' (dark outline/pupils), '2' (skin_color), '3' (hair_color/beard/hat), "
            "'4' (white eyes/glasses shine/teeth), '5' (accent_color/glasses frame/mouth/bandana)."
        )
    )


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
    """Returns persisted fighter for `client_id`, creating a fun deterministic default if none exists."""
    existing = database.get_fighter(client_id)
    if existing:
        existing["config"] = sanitize_fighter_config(existing.get("config") or {}, client_id)
        return existing

    user = database.ensure_user(client_id)
    fname = re.sub(r"[^A-Za-z0-9_ -]", "", user.get("username", "FIGHTER"))[:14].upper() or "FIGHTER"
    cfg = sanitize_fighter_config({}, client_id)
    return database.upsert_fighter(
        client_id=client_id,
        fighter_name=fname,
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


def build_pixelated_selfie_head(img_rgb: Image.Image) -> str:
    """
    Converts a square portrait photo into a crisp 24x24 16-color NBA-Jam-style
    pixel-art head PNG with transparent rounded corners and a 1px dark retro outline.
    100% offline-safe via Pillow.
    """
    sq = ImageOps.fit(img_rgb, (24, 24), method=Image.Resampling.BILINEAR)
    # Quantize to 16 crisp retro colors without dithering
    pal = sq.quantize(colors=16, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    rgba = pal.convert("RGBA")

    # Rounded retro head mask + crisp 1px dark outline
    mask = Image.new("L", (24, 24), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle([1, 1, 22, 22], radius=6, fill=255)

    out = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(out)
    odraw.rounded_rectangle([0, 0, 23, 23], radius=7, fill=(10, 6, 24, 255))
    out.paste(rgba, (0, 0), mask)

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
) -> Dict[str, Any]:
    """
    Produces BOTH:
    - `photo_head_b64`: Instant 24x24 pixelated selfie head (always succeeds offline)
    - `ai_config` + `suggested_name` + `ai_source`: Gemini 2.5 Flash 8-bit avatar
      (or deterministic color-sampled fallback if offline/no API key).
    """
    img_rgb = _decode_image_data_url(image_data)
    photo_head_b64 = build_pixelated_selfie_head(img_rgb)

    # Sample reasonable fallback colors directly from the photo
    sampled_skin = _sample_region_hex(img_rgb, (0.32, 0.36, 0.68, 0.68), "#f0c8a0")
    sampled_hair = _sample_region_hex(img_rgb, (0.25, 0.05, 0.75, 0.25), "#2d1f18")
    sampled_primary = _sample_region_hex(img_rgb, (0.2, 0.78, 0.8, 0.98), "#ff2a85")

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
    if HAS_GENAI and api_key:
        try:
            # Resize to compact 320x320 JPEG for fast Gemini multimodal inference
            thumb = ImageOps.fit(img_rgb, (320, 320), method=Image.Resampling.BILINEAR)
            jbuf = io.BytesIO()
            thumb.save(jbuf, format="JPEG", quality=82)
            jpeg_bytes = jbuf.getvalue()

            client = genai.Client(api_key=api_key)
            prompt = (
                "Turn the person (or object/pet) in this photo into a fun, flattering 8-bit retro arcade "
                "Super Smash Bros fighter! Sample their skin/hair/hat/shirt colors accurately, pick a fun "
                "matching arcade fighter nickname, choose matching body_style/hair_style/weapon/special_move, "
                "and draw a clean, recognizable 16x16 pixel-art portrait of their head (including distinctive "
                "hair, glasses, beard, hat, or smile) in `head_rows_ascii`."
            )

            last_exc: Optional[Exception] = None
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
                            temperature=0.65,
                        ),
                    )
                    parsed = PhotoFighterSchema.model_validate_json(resp.text)
                    ai_matrix = _parse_head_ascii(parsed.head_rows_ascii)
                    ai_cfg = sanitize_fighter_config(
                        {
                            "body_style": parsed.body_style,
                            "hair_style": parsed.hair_style,
                            "weapon": parsed.weapon,
                            "special_move": parsed.special_move,
                            "skin_color": parsed.skin_color,
                            "hair_color": parsed.hair_color,
                            "primary_color": parsed.primary_color,
                            "accent_color": parsed.accent_color,
                            "ai_head_matrix": ai_matrix,
                        },
                        parsed.fighter_name,
                    )
                    clean_nick = re.sub(r"[^A-Za-z0-9_ -]", "", parsed.fighter_name).strip()[:14].upper()
                    return {
                        "ok": True,
                        "photo_head_b64": photo_head_b64,
                        "suggested_name": clean_nick or fallback_name,
                        "ai_config": ai_cfg,
                        "ai_source": model_name,
                    }
                except Exception as exc:
                    last_exc = exc
                    logger.warning(f"[Fighter Photo AI] {model_name} warning: {exc}")
            if last_exc:
                logger.warning(f"[Fighter Photo AI] Falling back to offline pixelation: {last_exc}")
        except Exception as exc:
            logger.warning(f"[Fighter Photo AI] Setup error: {exc}")

    return {
        "ok": True,
        "photo_head_b64": photo_head_b64,
        "suggested_name": fallback_name,
        "ai_config": fallback_cfg,
        "ai_source": "offline_pixel",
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
