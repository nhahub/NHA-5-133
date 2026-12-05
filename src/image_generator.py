"""
src/image_generator.py
======================
Commercial promotional ad banner generator for Nexora.
Renders dual-format promotional banners (1200x628 landscape, 1080x1080 square):
  - Option A: Signature Dark & Gold (#0B132B, #D4AF37)
  - Option B: Modern Light & Indigo (#F8FAFC, #4F46E5)

Image Sourcing:
  - Uses Hugging Face Inference API (`stabilityai/stable-diffusion-3-medium-diffusers` with fallback
    to `stabilityai/stable-diffusion-3-medium-diffusers`) when `HF_TOKEN` is configured.
  - Clean offline / missing-token fallback: multi-layered geometric vector product
    showcase cards rendered 100% locally with Pillow (zero broken external image APIs).
"""

import io
import math
import os
import sys
import textwrap
from pathlib import Path
from typing import Optional, Tuple
from PIL import Image, ImageDraw, ImageFont

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except Exception:
    pass

try:
    import requests
except Exception:
    requests = None


DATA_DIR = Path(__file__).parent.parent / "data"

HF_PRIMARY_MODEL = "stabilityai/stable-diffusion-3-medium-diffusers"
HF_FALLBACK_MODEL = "stabilityai/stable-diffusion-3-medium-diffusers"
HF_MODELS = [HF_PRIMARY_MODEL, HF_FALLBACK_MODEL]

# In-memory cache for generated HF product photos (keyed by product_name + option)
_IMAGE_CACHE: dict[str, Image.Image] = {}


def _is_pytest_running() -> bool:
    return bool(os.environ.get("PYTEST_CURRENT_TEST")) or ("pytest" in sys.modules)


def get_hf_token() -> str:
    return os.environ.get("HF_TOKEN", "").strip()


def is_hf_available() -> bool:
    return bool(get_hf_token()) and not _is_pytest_running() and requests is not None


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


def _fetch_hf_product_photo(
    product_name: str,
    option_label: str,
    category: str = "",
) -> Optional[Image.Image]:
    """
    Generate a clean commercial product studio photo via Hugging Face Inference API:
      1. Primary: `stabilityai/stable-diffusion-3-medium-diffusers`
      2. Fallback: `stabilityai/stable-diffusion-3-medium-diffusers`
    Returns None immediately if HF_TOKEN is not set or during pytest,
    allowing the banner renderer to use the clean local vector showcase.
    """
    hf_token = get_hf_token()
    if not hf_token or _is_pytest_running() or requests is None:
        return None

    cache_key = f"{product_name.strip().lower()}::{option_label.upper()}"
    if cache_key in _IMAGE_CACHE:
        return _IMAGE_CACHE[cache_key].copy()

    clean_name = product_name.strip()
    cat_part = f" ({category.strip()})" if category and category.strip() else ""
    is_option_b = "B" in option_label.upper()

    if is_option_b:
        prompt = (
            f"Clean commercial studio product photography of {clean_name}{cat_part}, "
            "minimalist bright white studio background, soft architectural lighting, sharp focus, "
            "no text, no watermarks, e-commerce hero shot"
        )
    else:
        prompt = (
            f"Editorial luxury commercial studio product photography of {clean_name}{cat_part}, "
            "deep matte slate background, subtle rim lighting, crisp industrial design details, "
            "no text, no watermarks, flagship hero shot"
        )

    headers = {
        "Authorization": f"Bearer {hf_token}",
        "Content-Type": "application/json",
        "Accept": "image/png",
    }

    for model_id in HF_MODELS:
        api_url = f"https://router.huggingface.co/hf-inference/models/{model_id}"
        payload: dict = {"inputs": prompt}
        if "FLUX" in model_id:
            payload["parameters"] = {"num_inference_steps": 4, "guidance_scale": 0.0}

        try:
            resp = requests.post(api_url, headers=headers, json=payload, timeout=35)
            if resp.status_code == 200 and resp.content:
                fetched = Image.open(io.BytesIO(resp.content)).convert("RGBA")
                _IMAGE_CACHE[cache_key] = fetched
                return fetched.copy()
        except Exception as exc:
            print(f"[ImageGenerator] Hugging Face ({model_id}) notice: {exc}")

    return None


def _fetch_product_photo(product_name: str, option_label: str, category: str = "") -> Optional[Image.Image]:
    """Alias for _fetch_hf_product_photo."""
    return _fetch_hf_product_photo(product_name, option_label, category)


def _fetch_pollinations_image(product_name: str, option_label: str) -> Optional[Image.Image]:
    """Backward-compatible alias routed to Hugging Face generator (Pollinations removed)."""
    return _fetch_hf_product_photo(product_name, option_label)


def _get_theme(option_label: str) -> dict:
    """
    Color palette and styling specifications for:
      - Option A: Signature Slate & Gold (#0F172A, #F59E0B)
      - Option B: Modern Crisp Light & Indigo (#F8FAFC, #4F46E5)
    """
    is_option_b = "B" in option_label.upper()

    if is_option_b:
        return {
            "name": "Option B - Modern Studio",
            "is_dark": False,
            "bg_top": (248, 250, 252),           # #F8FAFC
            "bg_bottom": (241, 245, 249),        # #F1F5F9
            "frame_accent": (79, 70, 229),       # Indigo #4F46E5
            "primary_accent": (79, 70, 229),     # Indigo #4F46E5
            "secondary_accent": (15, 23, 42),    # Deep Slate #0F172A
            "card_bg": (255, 255, 255),          # Pure White
            "card_border": (203, 213, 225),      # Crisp Border #CBD5E1
            "card_glow": (226, 232, 240),        # Subtle Shadow
            "pedestal_bg": (248, 250, 252),      # Light Pedestal
            "headline_color": (15, 23, 42),      # #0F172A
            "body_color": (51, 65, 85),          # #334155
            "muted_color": (100, 116, 139),      # #64748B
            "star_color": (217, 119, 6),         # Muted Amber #D97706
            "price_badge_bg": (15, 23, 42),      # Slate #0F172A
            "price_badge_border": (15, 23, 42),
            "price_badge_text": (255, 255, 255),
            "cta_bg": (79, 70, 229),             # Indigo #4F46E5
            "cta_border": (79, 70, 229),
            "cta_text": (255, 255, 255),
            "cta_label": "Shop Now",
            "pill_bg": (238, 242, 255),          # Indigo 50
            "pill_border": (199, 210, 254),
            "pill_text": (67, 56, 202),
            "option_tag": "MODERN EDITION",
            "ambient_line": (226, 232, 240),
        }
    else:
        return {
            "name": "Option A - Signature Studio",
            "is_dark": True,
            "bg_top": (15, 23, 42),              # Slate 900 #0F172A
            "bg_bottom": (30, 41, 59),           # Slate 800 #1E293B
            "frame_accent": (99, 102, 241),      # Indigo 500
            "primary_accent": (245, 158, 11),    # Amber Gold
            "secondary_accent": (129, 140, 248), # Soft Indigo
            "card_bg": (22, 33, 56),
            "card_border": (71, 85, 105),
            "card_glow": (12, 19, 36),
            "pedestal_bg": (17, 26, 46),
            "headline_color": (248, 250, 252),
            "body_color": (203, 213, 225),
            "muted_color": (148, 163, 184),
            "star_color": (245, 158, 11),
            "price_badge_bg": (248, 250, 252),
            "price_badge_border": (226, 232, 240),
            "price_badge_text": (15, 23, 42),
            "cta_bg": (79, 70, 229),
            "cta_border": (99, 102, 241),
            "cta_text": (255, 255, 255),
            "cta_label": "Shop Now",
            "pill_bg": (30, 41, 59),
            "pill_border": (71, 85, 105),
            "pill_text": (226, 232, 240),
            "option_tag": "SIGNATURE EDITION",
            "ambient_line": (51, 65, 85),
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
    Renders a clean, multi-layered vector product showcase card for offline fallback.
    """
    x0 = cx - w // 2
    y0 = cy - h // 2
    x1 = cx + w // 2
    y1 = cy + h // 2

    _draw_rounded_rect(draw, [x0 - 4, y0 - 4, x1 + 4, y1 + 4], radius=20, fill=theme["card_glow"])
    _draw_rounded_rect(
        draw,
        [x0, y0, x1, y1],
        radius=18,
        fill=theme["card_bg"],
        outline=theme["card_border"],
        width=2,
    )

    ped_pad_x = int(w * 0.08)
    ped_top = y0 + int(h * 0.12)
    ped_bot = y1 - int(h * 0.16)
    _draw_rounded_rect(
        draw,
        [x0 + ped_pad_x, ped_top, x1 - ped_pad_x, ped_bot],
        radius=12,
        fill=theme["pedestal_bg"],
        outline=theme["ambient_line"],
        width=1,
    )

    ring_r = min(w, h) // 4
    for offset in [0, -18, -36]:
        curr_r = ring_r + offset
        if curr_r > 10:
            draw.ellipse(
                [cx - curr_r, cy - curr_r, cx + curr_r, cy + curr_r],
                outline=theme["ambient_line"],
                width=1,
            )

    lower = (category + " " + product_name).lower()
    accent = theme["primary_accent"]
    accent2 = theme["secondary_accent"]

    if any(k in lower for k in ["cam", "security", "vision", "video"]):
        draw.rounded_rectangle([cx - 50, cy - 38, cx + 50, cy + 38], radius=10, fill=accent)
        draw.ellipse([cx - 28, cy - 28, cx + 28, cy + 28], fill=theme["card_bg"], outline=accent2, width=5)
        draw.ellipse([cx - 14, cy - 14, cx + 14, cy + 14], fill=accent)
        draw.ellipse([cx + 28, cy - 28, cx + 36, cy - 20], fill=(220, 38, 38))
    elif any(k in lower for k in ["headphone", "audio", "sound", "ear"]):
        draw.arc([cx - 52, cy - 56, cx + 52, cy + 32], start=180, end=0, fill=accent, width=9)
        draw.rounded_rectangle([cx - 60, cy - 6, cx - 40, cy + 44], radius=8, fill=accent)
        draw.rounded_rectangle([cx + 40, cy - 6, cx + 60, cy + 44], radius=8, fill=accent)
        draw.line([cx - 38, cy + 18, cx + 38, cy + 18], fill=accent2, width=2)
    elif any(k in lower for k in ["desk", "furniture", "ergonomic", "table", "chair"]):
        draw.rectangle([cx - 65, cy - 26, cx + 65, cy - 12], fill=accent)
        draw.rectangle([cx - 48, cy - 12, cx - 38, cy + 42], fill=accent2)
        draw.rectangle([cx + 38, cy - 12, cx + 48, cy + 42], fill=accent2)
        draw.rectangle([cx - 56, cy + 38, cx - 30, cy + 46], fill=accent)
        draw.rectangle([cx + 30, cy + 38, cx + 56, cy + 46], fill=accent)
    elif any(k in lower for k in ["blend", "kitchen", "cook", "food", "nutri"]):
        draw.polygon([(cx - 32, cy - 45), (cx + 32, cy - 45), (cx + 22, cy + 12), (cx - 22, cy + 12)], fill=accent)
        draw.rounded_rectangle([cx - 30, cy + 12, cx + 30, cy + 44], radius=6, fill=accent2)
        draw.ellipse([cx - 8, cy + 22, cx + 8, cy + 38], fill=theme["card_bg"])
    elif any(k in lower for k in ["car", "auto", "vehicle", "speed"]):
        draw.polygon([(cx - 65, cy + 16), (cx - 40, cy - 16), (cx + 32, cy - 16), (cx + 65, cy + 16)], fill=accent)
        draw.ellipse([cx - 48, cy + 10, cx - 24, cy + 34], fill=theme["card_bg"], outline=accent2, width=4)
        draw.ellipse([cx + 24, cy + 10, cx + 48, cy + 34], fill=theme["card_bg"], outline=accent2, width=4)
    elif any(k in lower for k in ["watch", "time", "clock"]):
        draw.rounded_rectangle([cx - 22, cy - 60, cx + 22, cy + 60], radius=5, fill=accent2)
        draw.ellipse([cx - 40, cy - 40, cx + 40, cy + 40], fill=theme["card_bg"], outline=accent, width=6)
        draw.line([cx, cy, cx, cy - 22], fill=accent, width=4)
        draw.line([cx, cy, cx + 16, cy], fill=accent, width=4)
    else:
        draw.regular_polygon((cx, cy, 48), 6, fill=accent)
        draw.regular_polygon((cx, cy, 32), 6, fill=theme["card_bg"])
        draw.regular_polygon((cx, cy, 16), 6, fill=accent2)

    spec_font = _get_font(12, bold=True)
    spec_label = f"{category.upper() if category else 'VERIFIED SPECIFICATION'}"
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
    Renders a commercial promotional ad banner (1200x628 or 1080x1080) as PNG bytes.
    Uses Hugging Face FLUX.1-schnell (with SDXL fallback) when HF_TOKEN is present,
    falling back seamlessly to the local vector product showcase card.
    """
    theme = _get_theme(option_label)
    img = Image.new("RGB", (width, height), theme["bg_top"])
    _draw_gradient(img, theme["bg_top"], theme["bg_bottom"])
    draw = ImageDraw.Draw(img)

    draw.ellipse([-100, -100, 300, 300], outline=theme["ambient_line"], width=1)
    draw.ellipse([width - 250, height - 250, width + 150, height + 150], outline=theme["ambient_line"], width=1)
    draw.line([0, height - 48, width, height - 48], fill=theme["ambient_line"], width=1)

    top_bar_h = max(6, height // 100)
    draw.rectangle([0, 0, width, top_bar_h], fill=theme["frame_accent"])

    photo_img = _fetch_hf_product_photo(product_name, option_label, category)
    is_landscape = width >= height * 1.3

    if is_landscape:
        left_pad = 65
        content_w = int(width * 0.51)
        right_panel_w = width - content_w - left_pad - 45
        right_panel_h = height - 110
        right_cx = content_w + left_pad + right_panel_w // 2
        right_cy = height // 2

        curr_y = top_bar_h + 36

        brand_font = _get_font(20, bold=True)
        draw.text((left_pad, curr_y), brand_name.upper(), fill=theme["primary_accent"], font=brand_font)

        pill_font = _get_font(12, bold=True)
        pill_txt = theme["option_tag"]
        p_bbox = draw.textbbox((0, 0), pill_txt, font=pill_font)
        p_w = p_bbox[2] - p_bbox[0] + 24
        p_h = 28
        pill_x = left_pad + 140
        _draw_rounded_rect(
            draw,
            [pill_x, curr_y - 3, pill_x + p_w, curr_y - 3 + p_h],
            radius=14,
            fill=theme["pill_bg"],
            outline=theme["pill_border"],
            width=1,
        )
        draw.text((pill_x + 12, curr_y + 4), pill_txt, fill=theme["pill_text"], font=pill_font)

        curr_y += 48

        pname_font_size = 40 if len(product_name) <= 24 else 32
        pname_font = _get_font(pname_font_size, bold=True)
        pname_lines = textwrap.wrap(product_name, width=max(16, int(content_w / (pname_font_size * 0.55))))
        for line in pname_lines[:2]:
            draw.text((left_pad, curr_y), line, fill=theme["headline_color"], font=pname_font)
            curr_y += pname_font_size + 6

        curr_y += 4

        sub_font = _get_font(16, bold=False)
        sub_text = headline if headline else tagline
        sub_lines = textwrap.wrap(sub_text, width=max(22, int(content_w / 9.5)))
        for line in sub_lines[:2]:
            draw.text((left_pad, curr_y), line, fill=theme["body_color"], font=sub_font)
            curr_y += 24

        curr_y += 18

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

        price_val = f"${product_price:,.2f}" if currency == "USD" else f"{currency} {product_price:,.2f}"
        badge_font = _get_font(26, bold=True)
        b_bbox = draw.textbbox((0, 0), price_val, font=badge_font)
        badge_w = b_bbox[2] - b_bbox[0] + 38
        badge_h = 54

        micro_font = _get_font(10, bold=True)
        draw.text((left_pad + 2, curr_y - 15), "OFFICIAL PRICE", fill=theme["primary_accent"], font=micro_font)

        _draw_rounded_rect(
            draw,
            [left_pad, curr_y, left_pad + badge_w, curr_y + badge_h],
            radius=12,
            fill=theme["price_badge_bg"],
            outline=theme["price_badge_border"],
            width=2,
        )
        draw.text((left_pad + 18, curr_y + 11), price_val, fill=theme["price_badge_text"], font=badge_font)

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

        disc_font = _get_font(11, bold=False)
        draw.text(
            (left_pad, height - 32),
            "Official Nexora Catalog Guarantee  |  Verified Authentic  |  Manufacturer Warranty",
            fill=theme["muted_color"],
            font=disc_font,
        )

        if photo_img:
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
                width=2,
            )

            seal_font = _get_font(11, bold=True)
            draw.rounded_rectangle([frame_x0 + 16, frame_y0 + 16, frame_x0 + 168, frame_y0 + 40], radius=8, fill=(15, 23, 42))
            draw.text((frame_x0 + 26, frame_y0 + 21), "VERIFIED CATALOG", fill=(248, 250, 252), font=seal_font)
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
                width=2,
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

        curr_y = top_bar_h + hero_h + 55

        brand_font = _get_font(22, bold=True)
        draw.text((pad, curr_y), brand_name.upper(), fill=theme["primary_accent"], font=brand_font)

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

        hl_font_size = 42 if len(product_name) <= 24 else 34
        hl_font = _get_font(hl_font_size, bold=True)
        hl_lines = textwrap.wrap(product_name, width=28)
        for line in hl_lines[:2]:
            draw.text((pad, curr_y), line, fill=theme["headline_color"], font=hl_font)
            curr_y += hl_font_size + 6

        curr_y += 8

        tag_font = _get_font(18, bold=False)
        tag_text = headline if headline else tagline
        tag_lines = textwrap.wrap(tag_text, width=46)
        for line in tag_lines[:2]:
            draw.text((pad, curr_y), line, fill=theme["body_color"], font=tag_font)
            curr_y += 28

        curr_y += 18

        stars_end_x = _draw_star_rating(draw, pad, curr_y + 10, theme["star_color"], r_outer=10)
        score_font = _get_font(16, bold=True)
        review_count = "2,450+" if option_label == "A" else "3,120+"
        draw.text((stars_end_x + 12, curr_y), f"5.0 | ({review_count} Verified Reviews)", fill=theme["muted_color"], font=score_font)

        curr_y += 42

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

        disc_font = _get_font(12, bold=False)
        draw.text(
            (pad, height - 36),
            "Official Nexora Product Guarantee  |  Authorized Pricing  |  Full Warranty Included",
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

# === NEXORA_HF_SPACE_FLUX ===
def _fetch_hf_product_photo(product_name: str, option_label: str, category: str = ''):
    if _is_pytest_running():
        return None
    hf_token = get_hf_token()
    if not hf_token or requests is None:
        return None
    cache_key = f'{product_name.strip().lower()}::{option_label.upper()}'
    if cache_key in _IMAGE_CACHE:
        return _IMAGE_CACHE[cache_key].copy()
    clean_name = product_name.strip()
    cat_part = f' ({category.strip()})' if category and category.strip() else ''
    if 'B' in option_label.upper():
        prompt = f'Clean commercial studio product photography of {clean_name}{cat_part}, minimalist bright white studio background, soft architectural lighting, sharp focus, no text, no watermarks, e-commerce hero shot'
    else:
        prompt = f'Editorial luxury commercial studio product photography of {clean_name}{cat_part}, deep matte slate background, subtle rim lighting, crisp industrial design details, no text, no watermarks, flagship hero shot'
    headers = {'Authorization': f'Bearer {hf_token}'}
    space_url = 'https://black-forest-labs-flux-1-schnell.hf.space'
    try:
        r1 = requests.post(f'{space_url}/gradio_api/call/infer', headers=headers, json={'data': [prompt, 0, True, 768, 768, 4]}, timeout=30)
        if r1.status_code != 200:
            print(f'[ImageGenerator] HF Space submit status {r1.status_code}', flush=True)
            return None
        eid = r1.json().get('event_id')
        if not eid:
            return None
        r2 = requests.get(f'{space_url}/gradio_api/call/infer/{eid}', headers=headers, timeout=90)
        if r2.status_code != 200:
            print(f'[ImageGenerator] HF Space poll status {r2.status_code}', flush=True)
            return None
        import re as _re, io as _io
        urls = _re.findall(r'https://[^\s\x22\x27]+/gradio_api/file=[^\s\x22\x27}]+', r2.text)
        if not urls:
            print('[ImageGenerator] HF Space returned no image URL', flush=True)
            return None
        img_resp = requests.get(urls[-1], headers=headers, timeout=30)
        if img_resp.status_code == 200 and img_resp.content:
            fetched = Image.open(_io.BytesIO(img_resp.content)).convert('RGBA')
            _IMAGE_CACHE[cache_key] = fetched
            return fetched.copy()
    except Exception as exc:
        print(f'[ImageGenerator] HF Space notice: {exc}', flush=True)
    return None
