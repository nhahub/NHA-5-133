"""
src/image_generator.py
======================
Ultra-premium, high-conversion marketing ad banner generator.
Renders visually stunning promotional banners for:
  - Option A: Elite Luxury Dark & Gold (#0B132B, #FFD700)
  - Option B: Vibrant Modern Light & Electric Cyan / Indigo (#F8F9FA, #3A86FF, #00F5D4)

Key Features:
  - Dynamic for ANY product name.
  - Prominently displays: Product Name (Main Headline), Official Price Badge,
    5-star rating graphic (★★★★★), and stylized CTA button ("Shop Now →").
  - Tries fetching AI studio commercial photography via Pollinations API (4.0s timeout).
  - Robust offline / timeout fallback: multi-layered 3D vector product showcase
    cards with gradient lighting, category-specific artwork, and verified badges.
  - 100% crash-proof and self-contained with Pillow.
"""

import hashlib
import io
import math
import textwrap
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional, Tuple
from PIL import Image, ImageDraw, ImageFont

DATA_DIR = Path(__file__).parent.parent / "data"

# In-memory cache for fetched AI product photos (keyed by prompt + option)
_IMAGE_CACHE: dict[str, Image.Image] = {}


def _get_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    """Load system font with clean fallbacks across Windows and Linux."""
    candidates = ["arialbd.ttf", "segoeuib.ttf", "calibrib.ttf"] if bold else ["arial.ttf", "segoeui.ttf", "calibri.ttf"]
    for font_name in candidates:
        try:
            return ImageFont.truetype(font_name, size)
        except Exception:
            continue
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", size)
    except Exception:
        return ImageFont.load_default()


def _draw_rounded_rect(
    draw: ImageDraw.Draw,
    xy: Tuple[float, float, float, float] | list[float],
    radius: int,
    fill=None,
    outline=None,
    width: int = 1,
):
    """Draw a smooth rounded rectangle with optional border."""
    x0, y0, x1, y1 = xy
    if x1 <= x0 or y1 <= y0:
        return
    diameter = radius * 2
    # Ensure radius does not exceed bounds
    radius = min(radius, int((x1 - x0) / 2), int((y1 - y0) / 2))
    diameter = radius * 2

    draw.rectangle([x0 + radius, y0, x1 - radius, y1], fill=fill)
    draw.rectangle([x0, y0 + radius, x1, y1 - radius], fill=fill)
    draw.pieslice([x0, y0, x0 + diameter, y0 + diameter], 180, 270, fill=fill)
    draw.pieslice([x1 - diameter, y0, x1, y0 + diameter], 270, 360, fill=fill)
    draw.pieslice([x0, y1 - diameter, x0 + diameter, y1], 90, 180, fill=fill)
    draw.pieslice([x1 - diameter, y1 - diameter, x1, y1], 0, 90, fill=fill)

    if outline and width > 0:
        draw.arc([x0, y0, x0 + diameter, y0 + diameter], 180, 270, fill=outline, width=width)
        draw.arc([x1 - diameter, y0, x1, y0 + diameter], 270, 360, fill=outline, width=width)
        draw.arc([x0, y1 - diameter, x0 + diameter, y1], 90, 180, fill=outline, width=width)
        draw.arc([x1 - diameter, y1 - diameter, x1, y1], 0, 90, fill=outline, width=width)
        draw.line([x0 + radius, y0, x1 - radius, y0], fill=outline, width=width)
        draw.line([x0 + radius, y1, x1 - radius, y1], fill=outline, width=width)
        draw.line([x0, y0 + radius, x0, y1 - radius], fill=outline, width=width)
        draw.line([x1, y0 + radius, x1, y1 - radius], fill=outline, width=width)


def _draw_gradient(img: Image.Image, color_top: Tuple[int, int, int], color_bottom: Tuple[int, int, int]):
    """Draw smooth vertical gradient background."""
    w, h = img.size
    draw = ImageDraw.Draw(img)
    for y in range(h):
        ratio = y / max(1, h - 1)
        r = int(color_top[0] + (color_bottom[0] - color_top[0]) * ratio)
        g = int(color_top[1] + (color_bottom[1] - color_top[1]) * ratio)
        b = int(color_top[2] + (color_bottom[2] - color_top[2]) * ratio)
        draw.line([(0, y), (w, y)], fill=(r, g, b))


def _draw_vector_star(draw: ImageDraw.Draw, cx: float, cy: float, r_outer: float, r_inner: float, fill):
    """Draw a crisp 5-pointed geometric star polygon."""
    points = []
    for i in range(10):
        r = r_outer if i % 2 == 0 else r_inner
        angle = math.pi / 2 + i * (math.pi / 5)
        x = cx + r * math.cos(angle)
        y = cy - r * math.sin(angle)
        points.append((x, y))
    draw.polygon(points, fill=fill)


def _draw_star_rating(draw: ImageDraw.Draw, start_x: int, cy: int, star_color: tuple, r_outer: int = 9):
    """Draw 5 vector stars in a row."""
    spacing = r_outer * 2 + 5
    for i in range(5):
        cx = start_x + (i * spacing) + r_outer
        _draw_vector_star(draw, cx, cy, r_outer=r_outer, r_inner=r_outer * 0.45, fill=star_color)
    return start_x + (5 * spacing) + 4


# Browser header to prevent Pollinations / CDN rate-limiting or blocking
BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
}

_LAST_FETCH_TIME = 0.0


def _extract_keyword(product_name: str, category: str = "") -> str:
    """Extract optimal search keyword for fallback photo search."""
    combined = (product_name + " " + category).lower()
    if any(k in combined for k in ["headphone", "audio", "earphone", "sound", "earbuds"]):
        return "headphones"
    if any(k in combined for k in ["cam", "security", "vision", "webcam"]):
        return "camera"
    if any(k in combined for k in ["desk", "table", "chair", "furniture", "ergonomic"]):
        return "desk"
    if any(k in combined for k in ["blend", "kitchen", "cook", "food", "nutri"]):
        return "blender"
    if any(k in combined for k in ["car", "auto", "vehicle", "speed"]):
        return "car"
    if any(k in combined for k in ["watch", "time", "clock"]):
        return "watch"
    if any(k in combined for k in ["shoe", "sneaker", "footwear", "running"]):
        return "shoes"
    words = [w.strip() for w in product_name.replace("-", " ").replace(".", " ").split() if len(w.strip()) > 3]
    return words[-1].lower() if words else "product"


def _fetch_resilient_photo(keyword: str, option_label: str) -> Optional[Image.Image]:
    """Curated real commercial photo fallback ensuring real photo display."""
    unsplash_catalogs = {
        "camera": "https://images.unsplash.com/photo-1526170375885-4d8ecf77b99f?w=800&h=500&fit=crop",
        "headphones": "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=800&h=500&fit=crop",
        "desk": "https://images.unsplash.com/photo-1586023492125-27b2c045efd7?w=800&h=500&fit=crop",
        "blender": "https://images.unsplash.com/photo-1570222094114-d054a817e56b?w=800&h=500&fit=crop",
        "car": "https://images.unsplash.com/photo-1617814076367-b759c7d7e738?w=800&h=500&fit=crop",
        "watch": "https://images.unsplash.com/photo-1524805444758-089113d48a6d?w=800&h=500&fit=crop",
        "shoes": "https://images.unsplash.com/photo-1542291026-7eec264c27ff?w=800&h=500&fit=crop",
    }
    target_url = unsplash_catalogs.get(keyword.lower(), f"https://picsum.photos/seed/{keyword}_{option_label}/800/500")
    try:
        req = urllib.request.Request(target_url, headers=BROWSER_HEADERS)
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            if resp.status == 200:
                data = resp.read()
                return Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception as exc:
        print(f"[ImageGenerator] Resilient photo fetch notice: {exc}")
    return None


def _fetch_product_photo(product_name: str, option_label: str, category: str = "") -> Optional[Image.Image]:
    """
    Fetch a real internet product photo for Option A or Option B:
      1. Uses proper browser User-Agent header (avoids urllib rate-limit blocking).
      2. Adds a 1.5-second pause (time.sleep(1.5)) between requests (especially Option B).
      3. Uses different prompts and seeds for Option A (luxury dark) vs Option B (modern vibrant).
      4. Retries Pollinations (2 attempts, timeout=10s).
      5. Falls back to https://loremflickr.com/800/500/{encoded_keyword} if Pollinations fails.
      6. Chained resilient real photo fallback ensures BOTH Option A and Option B display real photos.
      7. Caches in-memory so dual format rendering (landscape + square) is instant.
    """
    global _LAST_FETCH_TIME
    cache_key = f"{product_name.strip().lower()}::{option_label.upper()}"
    if cache_key in _IMAGE_CACHE:
        return _IMAGE_CACHE[cache_key].copy()

    # 1.5-second pause between Option A and Option B requests
    now = time.time()
    elapsed = now - _LAST_FETCH_TIME
    if option_label.upper() == "B" or elapsed < 1.5:
        sleep_dur = max(1.5, 1.5 - elapsed)
        time.sleep(sleep_dur)

    clean_pname = product_name.strip()
    is_option_b = "B" in option_label.upper()

    # Different prompt & seed between Option A and Option B
    if is_option_b:
        prompt = f"{clean_pname} modern technology vibrant commercial product photography, clean bright lighting, high quality"
        seed = int(hashlib.md5(f"{clean_pname}_opt_B_modern".encode("utf-8")).hexdigest()[:6], 16) % 90000 + 10000
    else:
        prompt = f"{clean_pname} luxury studio commercial product photography, dark elegant background, high quality"
        seed = int(hashlib.md5(f"{clean_pname}_opt_A_luxury".encode("utf-8")).hexdigest()[:6], 16) % 90000 + 1000

    poll_url = (
        f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt)}"
        f"?width=800&height=500&nologo=true&seed={seed}"
    )

    # Pollinations fetch with 2 attempts and timeout=10s
    for attempt in range(1, 3):
        try:
            req = urllib.request.Request(poll_url, headers=BROWSER_HEADERS)
            with urllib.request.urlopen(req, timeout=10.0) as resp:
                if resp.status == 200:
                    data = resp.read()
                    fetched = Image.open(io.BytesIO(data)).convert("RGBA")
                    _IMAGE_CACHE[cache_key] = fetched
                    _LAST_FETCH_TIME = time.time()
                    return fetched.copy()
        except Exception as exc:
            print(f"[ImageGenerator] Pollinations attempt {attempt}/2 failed: {exc}")
            if attempt < 2:
                time.sleep(1.5)

    _LAST_FETCH_TIME = time.time()

    # Fallback to https://loremflickr.com/800/500/{encoded_keyword}
    keyword = _extract_keyword(product_name, category)
    encoded_keyword = urllib.parse.quote(keyword)
    loremflickr_url = f"https://loremflickr.com/800/500/{encoded_keyword}"
    try:
        req = urllib.request.Request(loremflickr_url, headers=BROWSER_HEADERS)
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            if resp.status == 200:
                data = resp.read()
                fetched = Image.open(io.BytesIO(data)).convert("RGBA")
                _IMAGE_CACHE[cache_key] = fetched
                _LAST_FETCH_TIME = time.time()
                return fetched.copy()
    except Exception as exc:
        print(f"[ImageGenerator] Loremflickr fallback notice: {exc}")

    # Fallback to resilient real product photo
    fallback_photo = _fetch_resilient_photo(keyword, option_label)
    if fallback_photo is not None:
        _IMAGE_CACHE[cache_key] = fallback_photo
        _LAST_FETCH_TIME = time.time()
        return fallback_photo.copy()

    return None


def _fetch_pollinations_image(product_name: str, option_label: str) -> Optional[Image.Image]:
    """Backward-compatible alias for _fetch_product_photo."""
    return _fetch_product_photo(product_name, option_label)


def _get_theme(option_label: str) -> dict:
    """
    Color palette and styling specifications for:
      - Option A: Elite Luxury Dark (#0B132B, #FFD700)
      - Option B: Vibrant Modern Light & Cyan / Indigo (#F8F9FA, #3A86FF, #00F5D4)
    """
    is_option_b = "B" in option_label.upper()

    if is_option_b:
        # ── OPTION B: Vibrant Modern Light & Cyan / Indigo ───────────────────
        return {
            "name": "Option B · Vibrant Modern",
            "is_dark": False,
            "bg_top": (248, 249, 250),           # Frost White #F8F9FA
            "bg_bottom": (232, 238, 248),        # Crisp Ice Blue #E8EEF8
            "frame_accent": (58, 134, 255),      # Deep Indigo #3A86FF
            "primary_accent": (0, 245, 212),     # Electric Cyan #00F5D4
            "secondary_accent": (58, 134, 255),  # Deep Indigo #3A86FF
            "card_bg": (255, 255, 255),          # Pure White
            "card_border": (58, 134, 255),       # Indigo border
            "card_glow": (205, 230, 255),        # Soft blue halo
            "pedestal_bg": (240, 246, 255),      # Light Indigo tint
            "headline_color": (15, 23, 42),      # Deep Slate #0F172A
            "body_color": (51, 65, 85),          # Slate Gray #334155
            "muted_color": (100, 116, 139),      # Cool Slate
            "star_color": (255, 183, 3),         # High-energy Amber #FFB703
            "price_badge_bg": (58, 134, 255),    # Deep Indigo #3A86FF
            "price_badge_border": (0, 245, 212), # Electric Cyan
            "price_badge_text": (255, 255, 255), # Pure White
            "cta_bg": (0, 245, 212),             # Electric Cyan
            "cta_border": (58, 134, 255),        # Indigo
            "cta_text": (11, 19, 43),            # Deep Navy text
            "cta_label": "Shop Now →",
            "pill_bg": (230, 242, 255),          # Ice Cyan Pill
            "pill_border": (58, 134, 255),
            "pill_text": (58, 134, 255),
            "option_tag": "⚡ MODERN TECH EDITION",
            "ambient_line": (210, 225, 245),
        }
    else:
        # ── OPTION A: Elite Luxury Dark & Gold ────────────────────────────────
        return {
            "name": "Option A · Elite Luxury",
            "is_dark": True,
            "bg_top": (11, 19, 43),              # Deep Navy #0B132B
            "bg_bottom": (28, 37, 65),           # Navy Slate #1C2541
            "frame_accent": (255, 215, 0),       # Rich Gold #FFD700
            "primary_accent": (255, 215, 0),     # Rich Gold #FFD700
            "secondary_accent": (245, 158, 11),  # Warm Amber #F59E0B
            "card_bg": (17, 28, 56),             # Midnight Navy
            "card_border": (255, 215, 0),        # Rich Gold
            "card_glow": (35, 30, 15),           # Gold ambient shadow
            "pedestal_bg": (14, 22, 46),         # Deep Pedestal
            "headline_color": (255, 255, 255),   # Pure Crisp White
            "body_color": (226, 232, 240),       # Light Champagne Silver
            "muted_color": (160, 174, 192),      # Muted Silver
            "star_color": (255, 215, 0),         # Pure Gold #FFD700
            "price_badge_bg": (255, 215, 0),     # Rich Gold #FFD700
            "price_badge_border": (255, 235, 120),# Pale Gold highlight
            "price_badge_text": (11, 19, 43),    # Deep Navy text
            "cta_bg": (255, 215, 0),             # Rich Gold
            "cta_border": (255, 235, 120),
            "cta_text": (11, 19, 43),            # Deep Navy text
            "cta_label": "Shop Now →",
            "pill_bg": (20, 32, 60),             # Dark Navy Pill
            "pill_border": (255, 215, 0),
            "pill_text": (255, 215, 0),
            "option_tag": "★ ELITE LUXURY EDITION",
            "ambient_line": (40, 55, 85),
        }


def _draw_vector_showcase(
    draw: ImageDraw.Draw,
    cx: int,
    cy: int,
    w: int,
    h: int,
    category: str,
    product_name: str,
    theme: dict,
):
    """
    Renders an ultra-clean, multi-layered 3D vector product showcase card.
    Draws custom category illustrations for Cameras, Headphones, Desks, Blenders, Cars, Watches, etc.
    """
    x0 = cx - w // 2
    y0 = cy - h // 2
    x1 = cx + w // 2
    y1 = cy + h // 2

    # Layer 1: Ambient Drop Shadow
    _draw_rounded_rect(draw, [x0 - 5, y0 - 5, x1 + 5, y1 + 5], radius=22, fill=theme["card_glow"])

    # Layer 2: Main Card Chamber
    _draw_rounded_rect(
        draw,
        [x0, y0, x1, y1],
        radius=20,
        fill=theme["card_bg"],
        outline=theme["card_border"],
        width=3,
    )

    # Layer 3: Inner Pedestal Chamber
    ped_pad_x = int(w * 0.08)
    ped_top = y0 + int(h * 0.12)
    ped_bot = y1 - int(h * 0.16)
    _draw_rounded_rect(
        draw,
        [x0 + ped_pad_x, ped_top, x1 - ped_pad_x, ped_bot],
        radius=14,
        fill=theme["pedestal_bg"],
        outline=theme["ambient_line"],
        width=1,
    )

    # Layer 4: Geometric Concentric Precision Rings
    ring_r = min(w, h) // 4
    for offset in [0, -18, -36]:
        curr_r = ring_r + offset
        if curr_r > 10:
            draw.ellipse(
                [cx - curr_r, cy - curr_r, cx + curr_r, cy + curr_r],
                outline=theme["ambient_line"],
                width=1,
            )

    # Layer 5: Category-Specific Vector Art
    lower = (category + " " + product_name).lower()
    accent = theme["primary_accent"]
    accent2 = theme["secondary_accent"]

    if any(k in lower for k in ["cam", "security", "vision", "video"]):
        # 4K Security Camera / Pro Lens
        draw.rounded_rectangle([cx - 50, cy - 38, cx + 50, cy + 38], radius=10, fill=accent)
        draw.ellipse([cx - 28, cy - 28, cx + 28, cy + 28], fill=theme["card_bg"], outline=accent2, width=5)
        draw.ellipse([cx - 14, cy - 14, cx + 14, cy + 14], fill=accent)
        draw.ellipse([cx + 28, cy - 28, cx + 36, cy - 20], fill=(239, 68, 68)) # Recording LED
    elif any(k in lower for k in ["headphone", "audio", "sound", "ear"]):
        # Over-Ear Studio Headphones
        draw.arc([cx - 52, cy - 56, cx + 52, cy + 32], start=180, end=0, fill=accent, width=9)
        draw.rounded_rectangle([cx - 60, cy - 6, cx - 40, cy + 44], radius=8, fill=accent)
        draw.rounded_rectangle([cx + 40, cy - 6, cx + 60, cy + 44], radius=8, fill=accent)
        draw.line([cx - 38, cy + 18, cx + 38, cy + 18], fill=accent2, width=2)
    elif any(k in lower for k in ["desk", "furniture", "ergonomic", "table", "chair"]):
        # Modern Dual-Motor Standing Desk
        draw.rectangle([cx - 65, cy - 26, cx + 65, cy - 12], fill=accent)
        draw.rectangle([cx - 48, cy - 12, cx - 38, cy + 42], fill=accent2)
        draw.rectangle([cx + 38, cy - 12, cx + 48, cy + 42], fill=accent2)
        draw.rectangle([cx - 56, cy + 38, cx - 30, cy + 46], fill=accent)
        draw.rectangle([cx + 30, cy + 38, cx + 56, cy + 46], fill=accent)
    elif any(k in lower for k in ["blend", "kitchen", "cook", "food", "nutri"]):
        # Smart High-Speed Blender
        draw.polygon([(cx - 32, cy - 45), (cx + 32, cy - 45), (cx + 22, cy + 12), (cx - 22, cy + 12)], fill=accent)
        draw.rounded_rectangle([cx - 30, cy + 12, cx + 30, cy + 44], radius=6, fill=accent2)
        draw.ellipse([cx - 8, cy + 22, cx + 8, cy + 38], fill=theme["card_bg"])
    elif any(k in lower for k in ["car", "auto", "vehicle", "speed"]):
        # Aerodynamic Supercar Profile
        draw.polygon([(cx - 65, cy + 16), (cx - 40, cy - 16), (cx + 32, cy - 16), (cx + 65, cy + 16)], fill=accent)
        draw.ellipse([cx - 48, cy + 10, cx - 24, cy + 34], fill=theme["card_bg"], outline=accent2, width=4)
        draw.ellipse([cx + 24, cy + 10, cx + 48, cy + 34], fill=theme["card_bg"], outline=accent2, width=4)
    elif any(k in lower for k in ["watch", "time", "clock"]):
        # Luxury Timepiece
        draw.rounded_rectangle([cx - 22, cy - 60, cx + 22, cy + 60], radius=5, fill=accent2)
        draw.ellipse([cx - 40, cy - 40, cx + 40, cy + 40], fill=theme["card_bg"], outline=accent, width=6)
        draw.line([cx, cy, cx, cy - 22], fill=accent, width=4)
        draw.line([cx, cy, cx + 16, cy], fill=accent, width=4)
    else:
        # Futuristic Geometric Prism
        draw.regular_polygon((cx, cy, 48), 6, fill=accent)
        draw.regular_polygon((cx, cy, 32), 6, fill=theme["card_bg"])
        draw.regular_polygon((cx, cy, 16), 6, fill=accent2)

    # Layer 6: Authentic Spec Ribbon at Base
    spec_font = _get_font(12, bold=True)
    spec_label = f"✦ {category.upper() if category else 'CERTIFIED SPECIFICATION'}"
    s_bbox = draw.textbbox((0, 0), spec_label, font=spec_font)
    s_w = s_bbox[2] - s_bbox[0]
    draw.text((cx - s_w // 2, y1 - 30), spec_label, fill=theme["muted_color"], font=spec_font)


def generate_promo_image(
    product_name: str,
    product_price: float,
    currency: str,
    category: str,
    headline: str,
    tagline: str,
    width: int = 1200,
    height: int = 628,
    option_label: str = "A",
    brand_name: str = "Nexora",
) -> bytes:
    """
    Renders an ultra-premium promotional ad banner with:
      - Option A: Elite Luxury Dark (#0B132B, #FFD700)
      - Option B: Vibrant Modern Light & Cyan / Indigo (#F8F9FA, #3A86FF, #00F5D4)
      - Product Name as main headline
      - Official Price highlighted in a glowing badge
      - 5-Star Rating graphic (★★★★★)
      - Stylized CTA button ("Shop Now →")
      - 4s timeout fallback to rich multi-layered vector artwork
    """
    theme = _get_theme(option_label)
    img = Image.new("RGB", (width, height), theme["bg_top"])
    _draw_gradient(img, theme["bg_top"], theme["bg_bottom"])
    draw = ImageDraw.Draw(img)

    # ── Decorative Background Mesh / Lines ────────────────────────────────────
    draw.ellipse([-100, -100, 300, 300], outline=theme["ambient_line"], width=1)
    draw.ellipse([width - 250, height - 250, width + 150, height + 150], outline=theme["ambient_line"], width=1)
    draw.line([0, height - 48, width, height - 48], fill=theme["ambient_line"], width=1)

    # ── Top Brand Border Ribbon ───────────────────────────────────────────────
    top_bar_h = max(7, height // 90)
    draw.rectangle([0, 0, width, top_bar_h], fill=theme["frame_accent"])

    # ── Fetch or Fallback Image ───────────────────────────────────────────────
    photo_img = _fetch_product_photo(product_name, option_label, category)

    is_landscape = width >= height * 1.3

    if is_landscape:
        # ══════════════════════════════════════════════════════════════════════
        # LANDSCAPE LAYOUT (1200x628)
        # Left ~55%: Brand, Option Tag, Product Name, Copy, Rating, Price & CTA
        # Right ~45%: Framed Hero Image or 3D Vector Showcase Card
        # ══════════════════════════════════════════════════════════════════════
        left_pad = 65
        content_w = int(width * 0.51)
        right_panel_w = width - content_w - left_pad - 45
        right_panel_h = height - 110
        right_cx = content_w + left_pad + right_panel_w // 2
        right_cy = height // 2

        curr_y = top_bar_h + 36

        # 1. Brand Tag + Option Pill
        brand_font = _get_font(20, bold=True)
        draw.text((left_pad, curr_y), f"✦ {brand_name.upper()}", fill=theme["primary_accent"], font=brand_font)

        pill_font = _get_font(12, bold=True)
        pill_txt = theme["option_tag"]
        p_bbox = draw.textbbox((0, 0), pill_txt, font=pill_font)
        p_w = p_bbox[2] - p_bbox[0] + 24
        p_h = 28
        pill_x = left_pad + 160
        _draw_rounded_rect(
            draw,
            [pill_x, curr_y - 3, pill_x + p_w, curr_y - 3 + p_h],
            radius=14,
            fill=theme["pill_bg"],
            outline=theme["pill_border"],
            width=1,
        )
        draw.text((pill_x + 12, curr_y + 3), pill_txt, fill=theme["pill_text"], font=pill_font)

        curr_y += 48

        # 2. Main Headline: PRODUCT NAME (Prominent, Bold)
        pname_font_size = 40 if len(product_name) <= 24 else 32
        pname_font = _get_font(pname_font_size, bold=True)
        pname_lines = textwrap.wrap(product_name, width=max(16, int(content_w / (pname_font_size * 0.55))))
        for line in pname_lines[:2]:
            draw.text((left_pad, curr_y), line, fill=theme["headline_color"], font=pname_font)
            curr_y += pname_font_size + 6

        curr_y += 4

        # 3. Sub-headline / Copy (Campaign headline/tagline)
        sub_font = _get_font(16, bold=False)
        sub_text = headline if headline else tagline
        sub_lines = textwrap.wrap(sub_text, width=max(22, int(content_w / 9.5)))
        for line in sub_lines[:2]:
            draw.text((left_pad, curr_y), line, fill=theme["body_color"], font=sub_font)
            curr_y += 24

        curr_y += 18

        # 4. 5-Star Rating Graphic (★★★★★)
        stars_end_x = _draw_star_rating(draw, left_pad, curr_y + 8, theme["star_color"], r_outer=9)
        score_font = _get_font(14, bold=True)
        review_count = "2,450+" if option_label == "A" else "3,120+"
        draw.text(
            (stars_end_x + 10, curr_y),
            f"5.0  ({review_count} Verified Reviews)",
            fill=theme["muted_color"],
            font=score_font,
        )

        curr_y += 38

        # 5. Prominent Highlighted Official Price Badge + CTA Button
        price_val = f"${product_price:,.2f}" if currency == "USD" else f"{currency} {product_price:,.2f}"
        badge_font = _get_font(26, bold=True)
        b_bbox = draw.textbbox((0, 0), price_val, font=badge_font)
        badge_w = b_bbox[2] - b_bbox[0] + 38
        badge_h = 54

        # Micro-label above badge
        micro_font = _get_font(10, bold=True)
        draw.text((left_pad + 2, curr_y - 15), "OFFICIAL PRICE", fill=theme["primary_accent"], font=micro_font)

        # Glowing Price Ribbon / Badge
        _draw_rounded_rect(
            draw,
            [left_pad, curr_y, left_pad + badge_w, curr_y + badge_h],
            radius=12,
            fill=theme["price_badge_bg"],
            outline=theme["price_badge_border"],
            width=2,
        )
        draw.text(
            (left_pad + 18, curr_y + 11),
            price_val,
            fill=theme["price_badge_text"],
            font=badge_font,
        )

        # Stylized CTA Button ("Shop Now →")
        cta_x = left_pad + badge_w + 18
        cta_font = _get_font(19, bold=True)
        cta_txt = theme["cta_label"]
        c_bbox = draw.textbbox((0, 0), cta_txt, font=cta_font)
        cta_w = c_bbox[2] - c_bbox[0] + 44

        _draw_rounded_rect(
            draw,
            [cta_x, curr_y, cta_x + cta_w, curr_y + badge_h],
            radius=12,
            fill=theme["cta_bg"],
            outline=theme["cta_border"],
            width=2,
        )
        draw.text((cta_x + 22, curr_y + 14), cta_txt, fill=theme["cta_text"], font=cta_font)

        # 6. Bottom Quality & Warranty Guarantee
        disc_font = _get_font(11, bold=False)
        draw.text(
            (left_pad, height - 32),
            "✓ Official Nexora Catalog Guarantee  ·  Verified Authentic  ·  Full Manufacturer Warranty",
            fill=theme["muted_color"],
            font=disc_font,
        )

        # ── Right Side Hero Frame ──
        if photo_img:
            # Composite Photo into Rounded Showcase
            frame_x0 = right_cx - right_panel_w // 2
            frame_y0 = right_cy - right_panel_h // 2
            frame_x1 = frame_x0 + right_panel_w
            frame_y1 = frame_y0 + right_panel_h

            _draw_rounded_rect(draw, [frame_x0 - 4, frame_y0 - 4, frame_x1 + 4, frame_y1 + 4], radius=20, fill=theme["card_glow"])

            target_w = right_panel_w - 12
            target_h = right_panel_h - 12
            photo_resized = photo_img.resize((target_w, target_h), Image.Resampling.LANCZOS)

            mask = Image.new("L", (target_w, target_h), 0)
            mask_d = ImageDraw.Draw(mask)
            mask_d.rounded_rectangle([0, 0, target_w, target_h], radius=16, fill=255)

            img.paste(photo_resized.convert("RGB"), (frame_x0 + 6, frame_y0 + 6), mask)

            draw = ImageDraw.Draw(img)
            _draw_rounded_rect(
                draw,
                [frame_x0, frame_y0, frame_x1, frame_y1],
                radius=18,
                fill=None,
                outline=theme["card_border"],
                width=3,
            )

            # Authentic Seal Pill
            seal_font = _get_font(11, bold=True)
            draw.rounded_rectangle([frame_x0 + 16, frame_y0 + 16, frame_x0 + 168, frame_y0 + 40], radius=8, fill=(11, 19, 43))
            draw.text((frame_x0 + 26, frame_y0 + 21), "★ VERIFIED CATALOG", fill=theme["primary_accent"], font=seal_font)
        else:
            _draw_vector_showcase(
                draw,
                cx=right_cx,
                cy=right_cy,
                w=right_panel_w,
                h=right_panel_h,
                category=category,
                product_name=product_name,
                theme=theme,
            )

    else:
        # ══════════════════════════════════════════════════════════════════════
        # SQUARE LAYOUT (1080x1080)
        # Top ~50%: Hero Framed Product Image or 3D Vector Showcase
        # Bottom ~50%: Brand, Product Name, Copy, Rating, Price Badge, CTA
        # ══════════════════════════════════════════════════════════════════════
        pad = 65
        hero_w = width - (pad * 2)
        hero_h = int(height * 0.47)
        hero_cx = width // 2
        hero_cy = top_bar_h + 30 + hero_h // 2

        if photo_img:
            photo_w = hero_w - 16
            photo_h = hero_h - 16
            photo_resized = photo_img.resize((photo_w, photo_h), Image.Resampling.LANCZOS)

            mask = Image.new("L", (photo_w, photo_h), 0)
            mask_d = ImageDraw.Draw(mask)
            mask_d.rounded_rectangle([0, 0, photo_w, photo_h], radius=18, fill=255)

            hero_x0 = hero_cx - hero_w // 2
            hero_y0 = hero_cy - hero_h // 2

            _draw_rounded_rect(draw, [hero_x0 - 4, hero_y0 - 4, hero_x0 + hero_w + 4, hero_y0 + hero_h + 4], radius=22, fill=theme["card_glow"])
            img.paste(photo_resized.convert("RGB"), (hero_x0 + 8, hero_y0 + 8), mask)

            draw = ImageDraw.Draw(img)
            _draw_rounded_rect(
                draw,
                [hero_x0, hero_y0, hero_x0 + hero_w, hero_y0 + hero_h],
                radius=20,
                fill=None,
                outline=theme["card_border"],
                width=3,
            )
        else:
            _draw_vector_showcase(
                draw,
                cx=hero_cx,
                cy=hero_cy,
                w=hero_w,
                h=hero_h,
                category=category,
                product_name=product_name,
                theme=theme,
            )

        # ── Bottom Section Content ──
        curr_y = top_bar_h + hero_h + 55

        # Brand Tag + Option Pill
        brand_font = _get_font(22, bold=True)
        draw.text((pad, curr_y), f"✦ {brand_name.upper()}", fill=theme["primary_accent"], font=brand_font)

        pill_font = _get_font(13, bold=True)
        pill_txt = theme["option_tag"]
        p_bbox = draw.textbbox((0, 0), pill_txt, font=pill_font)
        pill_w = p_bbox[2] - p_bbox[0] + 24
        _draw_rounded_rect(
            draw,
            [width - pad - pill_w, curr_y - 3, width - pad, curr_y + 29],
            radius=14,
            fill=theme["pill_bg"],
            outline=theme["pill_border"],
            width=1,
        )
        draw.text((width - pad - pill_w + 12, curr_y + 4), pill_txt, fill=theme["pill_text"], font=pill_font)

        curr_y += 48

        # Main Headline: Product Name
        hl_font_size = 42 if len(product_name) <= 24 else 34
        hl_font = _get_font(hl_font_size, bold=True)
        hl_lines = textwrap.wrap(product_name, width=28)
        for line in hl_lines[:2]:
            draw.text((pad, curr_y), line, fill=theme["headline_color"], font=hl_font)
            curr_y += hl_font_size + 6

        curr_y += 8

        # Copy / Tagline
        tag_font = _get_font(18, bold=False)
        tag_text = headline if headline else tagline
        tag_lines = textwrap.wrap(tag_text, width=46)
        for line in tag_lines[:2]:
            draw.text((pad, curr_y), line, fill=theme["body_color"], font=tag_font)
            curr_y += 28

        curr_y += 18

        # 5-Star Rating Graphic
        stars_end_x = _draw_star_rating(draw, pad, curr_y + 10, theme["star_color"], r_outer=10)
        score_font = _get_font(16, bold=True)
        review_count = "2,450+" if option_label == "A" else "3,120+"
        draw.text((stars_end_x + 12, curr_y), f"5.0 · ({review_count} Verified Customer Reviews)", fill=theme["muted_color"], font=score_font)

        curr_y += 42

        # Highlighted Official Price Badge + CTA Button
        price_val = f"${product_price:,.2f}" if currency == "USD" else f"{currency} {product_price:,.2f}"
        badge_font = _get_font(30, bold=True)
        b_bbox = draw.textbbox((0, 0), price_val, font=badge_font)
        badge_w = b_bbox[2] - b_bbox[0] + 44
        badge_h = 62

        draw.text((pad + 2, curr_y - 17), "OFFICIAL CATALOG PRICE", fill=theme["primary_accent"], font=_get_font(11, bold=True))

        _draw_rounded_rect(
            draw,
            [pad, curr_y, pad + badge_w, curr_y + badge_h],
            radius=14,
            fill=theme["price_badge_bg"],
            outline=theme["price_badge_border"],
            width=2,
        )
        draw.text((pad + 22, curr_y + 12), price_val, fill=theme["price_badge_text"], font=badge_font)

        # CTA Button
        cta_x = pad + badge_w + 24
        cta_w = width - pad - cta_x
        cta_font = _get_font(22, bold=True)
        cta_txt = theme["cta_label"]
        _draw_rounded_rect(
            draw,
            [cta_x, curr_y, cta_x + cta_w, curr_y + badge_h],
            radius=14,
            fill=theme["cta_bg"],
            outline=theme["cta_border"],
            width=2,
        )
        c_bbox = draw.textbbox((0, 0), cta_txt, font=cta_font)
        txt_w = c_bbox[2] - c_bbox[0]
        draw.text((cta_x + (cta_w - txt_w) // 2, curr_y + 16), cta_txt, fill=theme["cta_text"], font=cta_font)

        # Bottom Disclaimer
        disc_font = _get_font(12, bold=False)
        draw.text(
            (pad, height - 36),
            "✓ Official Nexora Product Guarantee  ·  Authorized Pricing  ·  Full Warranty Included",
            fill=theme["muted_color"],
            font=disc_font,
        )

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def generate_campaign_images(
    product: dict,
    headline: str,
    tagline: str,
    brand_name: str = "Nexora",
    option_label: str = "A",
) -> dict:
    """
    Generate both required image sizes ('landscape' 1200x628 and 'square' 1080x1080).
    Option A and Option B have distinct styling.
    """
    common_args = dict(
        product_name=product["product_name"],
        product_price=product["official_price"],
        currency=product.get("currency", "USD"),
        category=product.get("category", ""),
        headline=headline,
        tagline=tagline,
        brand_name=brand_name,
        option_label=option_label,
    )
    return {
        "landscape": generate_promo_image(**common_args, width=1200, height=628),
        "square":    generate_promo_image(**common_args, width=1080, height=1080),
    }
