"""Placeholder dashboard renderer.

For now every device gets a centered clock + its name. The render-time bucket
is rounded down to the variant's `render_bucket_sec`, so back-to-back
check-ins within one bucket produce byte-identical BMPs (and therefore the
same ETag). That's what makes `If-None-Match -> 304` actually skip the
~192 KB / ~960 KB transfer per docs/terminal/server-protocol.md Â§5.5.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from datetime import datetime, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import Image, ImageDraw, ImageFont

from backend.models.terminal import TerminalDevice, TerminalSettings
from backend.services.dashboard_snippet import get_current_snippet_dict
from backend.services.eink import last_heard
from backend.services.eink.ha_client import fetch_and_shape, unavailable_ha_shape
from backend.services.eink.pillow import render_eink_image
from backend.services.eink.pillow.palette import registered_palette_designs
from backend.services.eink.pillow.registry import (
    registered_designs_by_content,
    registered_profiles_by_content_design,
)
from backend.services.terminal.bmp import (
    encode_bw,
    encode_gray16,
    encode_spectra6,
)
from backend.services.terminal.catalog import (
    DESIGNS,
    validate_catalog_design_implementations,
)
from backend.services.terminal.variants import Variant

logger = logging.getLogger(__name__)


_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]


def _load_font(size: int) -> ImageFont.ImageFont:
    for path in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size=size)
        except (OSError, IOError):
            continue
    logger.warning("No TrueType font found; falling back to PIL default")
    return ImageFont.load_default()


def _bucketed_now(variant: Variant) -> datetime:
    now = datetime.now(timezone.utc)
    bucket = max(variant.render_bucket_sec, 1)
    epoch = int(now.timestamp())
    floored = (epoch // bucket) * bucket
    return datetime.fromtimestamp(floored, tz=timezone.utc)


def _resolve_zone(tz_name: Optional[str]) -> ZoneInfo:
    """Best-effort IANA tz lookup. Falls back to UTC on unknown/empty values
    so a misconfigured setting can never 500 the device check-in."""
    if not tz_name:
        return ZoneInfo("UTC")
    try:
        return ZoneInfo(tz_name.strip())
    except (ZoneInfoNotFoundError, ValueError):
        logger.warning("Unknown terminal timezone %r; falling back to UTC", tz_name)
        return ZoneInfo("UTC")


def _draw_centered(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.ImageFont,
    fill,
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    x = xy[0] - w // 2 - bbox[0]
    y = xy[1] - h // 2 - bbox[1]
    draw.text((x, y), text, font=font, fill=fill)


def _render_canvas(
    variant: Variant,
    *,
    device_name: str,
    rendered_at: datetime,
    accent_rgb: tuple[int, int, int],
    tz_name: Optional[str] = None,
) -> Image.Image:
    """Render the placeholder dashboard at the variant's native resolution."""
    width, height = variant.width, variant.height
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)

    # Cheap layout: huge HH:MM in the middle, smaller date above, device name and
    # variant footer below. Sizes scale with panel height so the 13.3" panel
    # gets bigger glyphs.
    big_size = max(80, height // 4)
    medium_size = max(28, height // 14)
    small_size = max(18, height // 24)

    big_font = _load_font(big_size)
    medium_font = _load_font(medium_size)
    small_font = _load_font(small_size)

    local_now = rendered_at.astimezone(_resolve_zone(tz_name))
    time_text = local_now.strftime("%H:%M")
    date_text = local_now.strftime("%A, %B %-d %Y")
    footer_text = f"{device_name or 'unnamed'}  ·  {variant.image_format}"

    cx = width // 2
    cy = height // 2

    _draw_centered(draw, (cx, cy - big_size // 2 - medium_size), date_text, medium_font, (0, 0, 0))
    _draw_centered(draw, (cx, cy), time_text, big_font, accent_rgb)
    _draw_centered(draw, (cx, height - small_size * 2), footer_text, small_font, (0, 0, 0))

    # Top/bottom borders for a bit of e-ink-friendly visual structure.
    border = max(2, height // 240)
    draw.rectangle([(0, 0), (width - 1, border - 1)], fill=accent_rgb)
    draw.rectangle([(0, height - border), (width - 1, height - 1)], fill=accent_rgb)

    return img


def render_bmp(
    variant: Variant,
    *,
    device_name: str = "",
    tz_name: Optional[str] = None,
) -> tuple[bytes, str]:
    """Render the placeholder dashboard for `variant`.

    `tz_name` is an IANA timezone name used to localize the displayed time
    (defaults to UTC if missing/unknown). It also feeds into the ETag via the
    rendered pixel bytes, so back-to-back check-ins from devices in different
    timezones don't collide on the cache.

    Returns (bmp_bytes, etag). The ETag is sha1 over the BMP body so it's
    stable while the bucketed render input is stable.
    """
    canvas = render_clock_image(
        variant,
        device_name=device_name,
        tz_name=tz_name,
    )

    if variant.image_format == "bmp1-bw-800x480":
        body = encode_bw(canvas)
    elif variant.image_format == "bmp4-gray16-800x480":
        body = encode_gray16(canvas)
    elif variant.image_format == "bmp4-spectra6-800x480":
        body = encode_spectra6(canvas, width=800, height=480)
    elif variant.image_format == "bmp4-spectra6-1200x1600":
        body = encode_spectra6(canvas, width=1200, height=1600)
    else:
        raise ValueError(f"unsupported variant {variant.image_format}")

    etag = '"img-' + hashlib.sha1(body).hexdigest()[:16] + '"'
    return body, etag


def render_clock_image(
    variant: Variant,
    *,
    device_name: str = "",
    tz_name: Optional[str] = None,
) -> Image.Image:
    """Render the clock at any catalog/profile geometry without encoding it."""
    rendered_at = _bucketed_now(variant)
    # Browser RGB profiles and Spectra-6 can use the established red accent;
    # BW and Gray panel encoders receive black.
    accent = (
        (255, 0, 0)
        if variant.image_format.startswith(("bmp4-spectra6", "rgb-web"))
        else (0, 0, 0)
    )
    return _render_canvas(
        variant,
        device_name=device_name,
        rendered_at=rendered_at,
        accent_rgb=accent,
        tz_name=tz_name,
    )


# ── Portrait "Day Ahead" renderer (Editorial) ──────────────────────────


# A device check-in hits schedule.json then image.bmp seconds apart, and
# both render the canonical frame. Assembling the DayShape touches the DB +
# Home Assistant, so cache the encoded body briefly per (code, variant) to
# avoid doing that work twice for the same poll. TTL is far below the hourly
# cadence so real data changes still surface promptly.
_DAY_CACHE: "dict[tuple[str, str, str], tuple[bytes, str, float]]" = {}
_DAY_CACHE_TTL = 30.0


def _day_cache_get(key: tuple[str, str, str]) -> Optional[tuple[bytes, str]]:
    entry = _DAY_CACHE.get(key)
    if not entry:
        return None
    body, etag, expires_at = entry
    if expires_at < time.time():
        _DAY_CACHE.pop(key, None)
        return None
    return body, etag


def _day_cache_put(key: tuple[str, str, str], body: bytes, etag: str) -> None:
    if len(_DAY_CACHE) > 64:
        _DAY_CACHE.clear()
    _DAY_CACHE[key] = (body, etag, time.time() + _DAY_CACHE_TTL)


async def render_day_ahead_bmp(
    variant: Variant,
    *,
    device: Optional[TerminalDevice],
    settings: TerminalSettings,
    palette_override: Optional[str] = None,
) -> tuple[bytes, str]:
    """Assemble DayShape and encode its exact registered panel layout."""
    from backend.services.eink.day_client import assemble_day_shape
    from backend.services.eink.pillow.day_ahead import render_day_ahead_image

    palette = (palette_override or _palette_for_variant(variant)).strip().lower()
    if palette not in {"six", "bw"}:
        raise ValueError(f"unsupported Day Ahead palette {palette!r}")
    cache_key = (
        settings.code or str(settings.user_id),
        variant.key,
        palette,
    )
    cached = _day_cache_get(cache_key)
    if cached is not None:
        return cached

    day = await assemble_day_shape(settings)
    tz_name = (settings.timezone or "UTC").strip() or "UTC"
    profile_key = (
        "portrait_9_16"
        if (variant.width, variant.height) == (1200, 1600)
        else "landscape_16_9"
    )

    img = await asyncio.to_thread(
        render_day_ahead_image,
        "editorial",
        palette,
        day,
        tz_name=tz_name,
        profile_key=profile_key,
    )
    if img.size != (variant.width, variant.height):
        raise ValueError(
            "No exact Day Ahead renderer for "
            f"{variant.width}x{variant.height} ({variant.key})"
        )

    # Dither OFF -- same rationale as the HA dashboard: the design is built
    # from flat palette colours + drawn dot-grid halftones, and FS dither
    # would shred the TRMNL pixel-font glyphs.
    if variant.image_format == "bmp1-bw-800x480":
        body = encode_bw(img, dither=False)
    elif variant.image_format == "bmp4-spectra6-800x480":
        body = encode_spectra6(img, width=800, height=480, dither=False)
    elif variant.image_format == "bmp4-spectra6-1200x1600":
        body = encode_spectra6(img, width=1200, height=1600, dither=False)
    elif variant.image_format == "bmp4-gray16-800x480":
        body = encode_gray16(img)
    else:
        raise ValueError(f"unsupported variant for day_ahead: {variant.image_format}")

    etag = '"img-' + hashlib.sha1(body).hexdigest()[:16] + '"'
    _day_cache_put(cache_key, body, etag)
    return body, etag


# ── E-ink dashboard renderer (Editorial / Swiss + HA) ──────────────────


_VALID_DESIGNS = set(DESIGNS)

validate_catalog_design_implementations(
    design_implementations=registered_designs_by_content(),
    profile_implementations=registered_profiles_by_content_design(),
    palette_designs=registered_palette_designs(),
)


def _resolve_design(device: Optional[TerminalDevice]) -> str:
    if not device:
        return "editorial"
    cfg = device.content_config or {}
    design = str(cfg.get("design") or "editorial").strip().lower()
    if design not in _VALID_DESIGNS:
        raise ValueError(f"No catalog design registered for {design!r}")
    return design


def _palette_for_variant(variant: Variant) -> str:
    """Map the wire variant to a design palette.

    BW panel -> the design's `bw` palette (everything collapses to ink).
    Anything else (Spectra-6 6-color, Gray16) -> the `six` palette.
    """
    if variant.key == "bw":
        return "bw"
    return "six"


async def render_dashboard_bmp(
    variant: Variant,
    *,
    device: Optional[TerminalDevice],
    settings: TerminalSettings,
    design_override: Optional[str] = None,
) -> tuple[bytes, str]:
    """Render the e-ink dashboard for `device` and encode it as a panel BMP.

    On any failure fetching HA, falls back to a shape marked unavailable so
    the panel receives a valid frame that says the house data is missing,
    instead of stalling on the previous one.
    """
    design = (design_override or _resolve_design(device)).strip().lower()
    if design not in _VALID_DESIGNS:
        raise ValueError(f"No catalog design registered for {design!r}")
    front_page = design == "front_page"

    ha_shape: Optional[dict[str, Any]]
    try:
        # Only the front page asks what the machines were doing before now.
        ha_shape = await (fetch_and_shape(settings, machine_history=True) if front_page
                          else fetch_and_shape(settings))
    except Exception:
        logger.exception("HA fetch unexpectedly raised; rendering without house data")
        ha_shape = None
    if front_page and ha_shape is not None:
        await last_heard.remember(settings.user_id, ha_shape["fetchedAt"])
    if ha_shape is None:
        ha_shape = unavailable_ha_shape()
        if front_page:
            ha_shape["lastHeard"] = await last_heard.recall(settings.user_id)
    palette = _palette_for_variant(variant)
    tz_name = (settings.timezone or "UTC").strip() or "UTC"

    # Attach the current-hour AI snippet (if the cron worker has produced
    # one for this local hour); the editorial renderer's calm-state hero
    # reads ha_shape["dashboardSnippet"] and falls back to a deterministic
    # curated quote when the key is missing. A DB hiccup here must never
    # break a render, so we swallow exceptions.
    try:
        snippet = await get_current_snippet_dict(tz_name)
    except Exception:
        logger.exception("Failed to read dashboard snippet; falling back to curated pool")
        snippet = None
    if snippet is not None:
        ha_shape["dashboardSnippet"] = snippet

    # Pillow renderer is CPU-bound; keep the event loop free while it paints.
    img = await asyncio.to_thread(
        render_eink_image, design, palette, ha_shape, tz_name=tz_name
    )
    if img.size != (variant.width, variant.height):
        img = img.resize((variant.width, variant.height), Image.NEAREST)

    # Dithering is OFF for the dashboard. The Pillow renderer already paints
    # every rule at 1-px integer positions and uses pixel fonts at their
    # native bitmap sizes, so only the larger serif/sans display type has
    # AA-grey edges that the quantizer has to snap. Floyd-Steinberg WRECKS
    # the pixel fonts because it shuffles individual on/off pixels of the
    # glyphs (flips the middle stem of an "M" into a neighboring column,
    # turning it into an "N"). Snap-to-nearest gives a slightly chunkier
    # serif edge but preserves every pixel-font glyph byte-exactly.
    if variant.image_format == "bmp1-bw-800x480":
        body = encode_bw(img, dither=False)
    elif variant.image_format == "bmp4-spectra6-800x480":
        body = encode_spectra6(img, width=800, height=480, dither=False)
    elif variant.image_format == "bmp4-spectra6-1200x1600":
        body = encode_spectra6(img, width=1200, height=1600, dither=False)
    elif variant.image_format == "bmp4-gray16-800x480":
        body = encode_gray16(img)
    else:
        raise ValueError(f"unsupported variant for dashboard: {variant.image_format}")

    etag = '"img-' + hashlib.sha1(body).hexdigest()[:16] + '"'
    return body, etag
