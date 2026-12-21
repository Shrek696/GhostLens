"""Offline C2PA provenance inspection for GhostLens desktop/Python.

Guarantees:
- No network requests (verify.remote_manifest_fetch = False, verify.ocsp_fetch = False).
- Local PEM trust anchors only (never URLs). When no local trust list is loaded,
  valid signatures are reported honestly as ``untrusted``.
- Strict allowlist for action codes and purely technical metadata (no personal
  names, issuer/subject text, titles, GPS, paths, URLs, prompts, or markup).
- Optional unsigned EXIF/IPTC/XMP technical metadata extracted locally via
  Pillow with strict privacy allowlists (never alters C2PA state or ai flag).
"""

from __future__ import annotations

import json
import math
import mimetypes
import os
import re
import warnings
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Mapping, Optional

import c2pa
from PIL import Image, IptcImagePlugin

EvidenceState = str  # 'trusted' | 'untrusted' | 'invalid' | 'incomplete' | 'missing' | 'unsupported'

_REPO_ROOT = Path(__file__).resolve().parent.parent
_TRUST_DIR_CANDIDATES = (
    _REPO_ROOT / "web" / "public" / "trust",
    _REPO_ROOT / "dist" / "GhostLens" / "trust",
    Path(__file__).resolve().parent / "trust",
)


def _find_default_trust_path(filename: str) -> Path:
    for directory in _TRUST_DIR_CANDIDATES:
        candidate = directory / filename
        if candidate.is_file():
            return candidate
    return _TRUST_DIR_CANDIDATES[0] / filename


DEFAULT_TRUST_LIST_PATH = _find_default_trust_path("C2PA-TRUST-LIST.pem")

DEFAULT_TSA_TRUST_LIST_PATH = _find_default_trust_path("C2PA-TSA-TRUST-LIST.pem")

STANDARD_C2PA_ACTIONS = frozenset(
    {
        "c2pa.color_adjustments",
        "c2pa.converted",
        "c2pa.copied",
        "c2pa.created",
        "c2pa.cropped",
        "c2pa.deleted",
        "c2pa.drawing",
        "c2pa.edited",
        "c2pa.edited.metadata",
        "c2pa.filtered",
        "c2pa.managed",
        "c2pa.opened",
        "c2pa.orientation",
        "c2pa.placed",
        "c2pa.published",
        "c2pa.redacted",
        "c2pa.removed_background",
        "c2pa.repackaged",
        "c2pa.resized",
        "c2pa.transcoded",
        "c2pa.unknown",
        "c2pa.watermarked",
        "c2pa.watermarked.bound",
        "c2pa.watermarked.unbound",
    }
)

ALLOWLISTED_DIGITAL_SOURCE_TYPES = frozenset(
    {
        "algorithmicallyEnhanced",
        "algorithmicMedia",
        "composite",
        "compositeCapture",
        "compositeSynthetic",
        "compositeWithTrainedAlgorithmicMedia",
        "computationalCapture",
        "dataDrivenMedia",
        "digitalCapture",
        "digitalCreation",
        "empty",
        "humanEdits",
        "negativeFilm",
        "positiveFilm",
        "print",
        "screenCapture",
        "trainedAlgorithmicData",
        "trainedAlgorithmicMedia",
        "virtualRecording",
    }
)

AI_DIGITAL_SOURCE_TYPES = frozenset(
    {
        "algorithmicMedia",
        "compositeWithTrainedAlgorithmicMedia",
        "trainedAlgorithmicData",
        "trainedAlgorithmicMedia",
    }
)

ALLOWLISTED_SIG_ALGS = frozenset(
    {
        "es256",
        "es384",
        "es512",
        "ps256",
        "ps384",
        "ps512",
        "ed25519",
        "rs256",
        "rs384",
        "rs512",
    }
)

_EXTENSION_TO_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".gif": "image/gif",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".jxl": "image/jxl",
    ".svg": "image/svg+xml",
    ".dng": "image/dng",
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".avi": "video/x-msvideo",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".flac": "audio/flac",
    ".pdf": "application/pdf",
    ".c2pa": "application/c2pa",
}

_MIME_RE = re.compile(r"^[a-z0-9.+-]+/[a-z0-9.+-]+$")
_SEMVER_RE = re.compile(r"^\d+\.\d+(?:\.\d+)?$")
_ISO_UTC_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})$"
)
_CODE_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_PEM_CERT_BLOCK_RE = re.compile(
    r"-----BEGIN CERTIFICATE-----[\r\n]+[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----"
)

_INCOMPLETE_FAILURE_CODES = frozenset(
    {
        "remoteManifest.fetchFailed",
        "ingredient.manifest.missing",
        "claimSignature.missing",
        "assertion.hashedURI.missing",
    }
)

_MAX_XMP_BYTES = 262_144

_ALLOWLISTED_MAKES: dict[str, str] = {
    "apple": "Apple",
    "canon": "Canon",
    "canon inc": "Canon",
    "canon inc.": "Canon",
    "nikon": "Nikon",
    "nikon corporation": "Nikon",
    "sony": "Sony",
    "sony corporation": "Sony",
    "fujifilm": "Fujifilm",
    "fuji photo film": "Fujifilm",
    "fuji photo film co., ltd.": "Fujifilm",
    "panasonic": "Panasonic",
    "panasonic corporation": "Panasonic",
    "olympus": "Olympus",
    "olympus corporation": "Olympus",
    "olympus imaging corp.": "Olympus",
    "olympus imaging corp": "Olympus",
    "om digital solutions": "OM Digital Solutions",
    "leica": "Leica",
    "leica camera ag": "Leica",
    "pentax": "Pentax",
    "ricoh": "Ricoh",
    "ricoh imaging": "Ricoh",
    "ricoh imaging company, ltd.": "Ricoh",
    "sigma": "Sigma",
    "hasselblad": "Hasselblad",
    "phase one": "Phase One",
    "gopro": "GoPro",
    "dji": "DJI",
    "samsung": "Samsung",
    "samsung electronics": "Samsung",
    "google": "Google",
    "xiaomi": "Xiaomi",
    "oneplus": "OnePlus",
    "huawei": "Huawei",
    "motorola": "Motorola",
    "nothing": "Nothing",
    "nokia": "Nokia",
    "lg": "LG",
    "lg electronics": "LG",
    "blackmagic design": "Blackmagic Design",
    "arri": "ARRI",
    "red": "RED",
    "red digital cinema": "RED",
    "kodak": "Kodak",
    "eastman kodak": "Kodak",
    "eastman kodak company": "Kodak",
    "epson": "Epson",
    "casio": "Casio",
    "zeiss": "Zeiss",
    "carl zeiss": "Zeiss",
    "tamron": "Tamron",
    "samyang": "Samyang",
    "tokina": "Tokina",
    "viltrox": "Viltrox",
    "voigtlander": "Voigtlander",
    "polaroid": "Polaroid",
    "insta360": "Insta360",
}

_CAMERA_MODEL_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"^(?:canon\s+)?(eos(?:\s+[a-z0-9]+){1,3}|powershot\s+[a-z0-9]+(?:\s+mark\s+[ivx0-9]+)?)$",
            re.I,
        ),
        "Canon",
    ),
    (
        re.compile(
            r"^(?:nikon\s+)?(z\s*[0-9]+(?:\s*(?:fc|f|ii|iii))?|d[0-9]{1,4}[a-z]?|coolpix\s+[a-z0-9]+)$",
            re.I,
        ),
        "Nikon",
    ),
    (
        re.compile(
            r"^(?:sony\s+)?(ilce-[a-z0-9]+|ilme-[a-z0-9]+|dsc-[a-z0-9]+|zv-[a-z0-9]+)$",
            re.I,
        ),
        "Sony",
    ),
    (
        re.compile(
            r"^(?:fujifilm\s+)?(x-[a-z0-9]+(?:\s+(?:ii|iii|iv|v))?|gfx\s*[0-9]+[a-z0-9]*(?:\s+ii)?)$",
            re.I,
        ),
        "Fujifilm",
    ),
    (
        re.compile(
            r"^(?:panasonic\s+)?((?:dc|dmc)-[a-z0-9]+|lumix\s+[a-z0-9]+)$", re.I
        ),
        "Panasonic",
    ),
    (
        re.compile(
            r"^(?:olympus\s+|om\s+digital\s+solutions\s+)?(om-[0-9]+(?:\s+mark\s+[ivx]+)?|e-m[0-9]+(?:\s+mark\s+[ivx]+)?|e-p[0-9]+|tg-[0-9]+)$",
            re.I,
        ),
        "",
    ),
    (
        re.compile(
            r"^(?:leica\s+)?(m[0-9]+(?:\s+[a-z])?|q[0-9]+(?:\s+[a-z])?|sl[0-9]+(?:-s)?)$",
            re.I,
        ),
        "Leica",
    ),
    (
        re.compile(
            r"^(iphone\s+[0-9]{1,2}(?:\s+(?:pro(?:\s+max)?|plus|mini|se|e|air))?)$",
            re.I,
        ),
        "",
    ),
    (
        re.compile(
            r"^(pixel\s+[0-9]{1,2}(?:\s+(?:pro(?:\s+(?:xl|fold))?|a|fold))?)$", re.I
        ),
        "",
    ),
    (
        re.compile(
            r"^(galaxy\s+[a-z][0-9]{1,2}(?:\s+(?:ultra|plus|fe|fold|flip|\+|5g))?)$",
            re.I,
        ),
        "",
    ),
    (re.compile(r"^(sm-[a-z0-9]{4,8})$", re.I), ""),
    (re.compile(r"^(hero[0-9]{1,2}(?:\s+black)?)$", re.I), "GoPro"),
    (
        re.compile(
            r"^(?:dji\s+)?((?:mavic|mini|air|avata|osmo)\s+[0-9][a-z0-9]*(?:\s+(?:pro|cine|plus|se))?)$",
            re.I,
        ),
        "DJI",
    ),
    (
        re.compile(r"^(?:hasselblad\s+)?(x[12]d(?:\s+ii)?(?:\s+100c)?)$", re.I),
        "Hasselblad",
    ),
)

# Ordered longest-first so e.g. "Adobe Photoshop Lightroom Classic" matches before "Adobe Photoshop".
_ALLOWLISTED_SOFTWARE: tuple[tuple[str, bool], ...] = (
    ("Adobe Photoshop Lightroom Classic", False),
    ("Adobe Photoshop Lightroom", False),
    ("Adobe Lightroom Classic", False),
    ("Adobe Lightroom", False),
    ("Adobe Camera Raw", False),
    ("Adobe Premiere Pro", False),
    ("Adobe After Effects", False),
    ("Adobe Illustrator", False),
    ("Adobe Photoshop", False),
    ("Adobe Firefly", False),
    ("Apple Photos", False),
    ("Google Photos", False),
    ("Capture One", False),
    ("RawTherapee", False),
    ("Affinity Photo", False),
    ("DxO PhotoLab", False),
    ("Luminar Neo", False),
    ("ON1 Photo RAW", False),
    ("DaVinci Resolve", False),
    ("Stable Diffusion", False),
    ("AUTOMATIC1111", False),
    ("ImageMagick", False),
    ("Darktable", False),
    ("Snapseed", False),
    ("ExifTool", False),
    ("Midjourney", False),
    ("ComfyUI", False),
    ("Blender", False),
    ("FFmpeg", False),
    ("Pillow", False),
    ("DALL-E", False),
    ("Canva", False),
    ("Figma", False),
    ("Krita", False),
    ("GIMP", False),
    ("iPadOS", True),
    ("Android", True),
    ("Windows", True),
    ("macOS", True),
    ("iOS", True),
)

_SOFTWARE_PATTERNS: tuple[tuple[re.Pattern[str], str, bool], ...] = tuple(
    (
        re.compile(
            r"^"
            + re.escape(name)
            + r"(?:[\s/_-]*v?(\d+(?:\.\d+){0,3}))?(?=$|[\s,;()\[\]/])",
            re.I,
        ),
        name,
        require_version,
    )
    for name, require_version in _ALLOWLISTED_SOFTWARE
)

_EXPOSURE_PROGRAM_MAP = {
    0: "not_defined",
    1: "manual",
    2: "normal_program",
    3: "aperture_priority",
    4: "shutter_priority",
    5: "creative_program",
    6: "action_program",
    7: "portrait_mode",
    8: "landscape_mode",
}
_METERING_MODE_MAP = {
    0: "unknown",
    1: "average",
    2: "center_weighted_average",
    3: "spot",
    4: "multi_spot",
    5: "pattern",
    6: "partial",
    255: "other",
}
_WHITE_BALANCE_MAP = {0: "auto", 1: "manual"}
_EXPOSURE_MODE_MAP = {0: "auto", 1: "manual", 2: "auto_bracket"}
_SCENE_CAPTURE_MAP = {0: "standard", 1: "landscape", 2: "portrait", 3: "night_scene"}
_COLOR_SPACE_MAP = {1: "srgb", 2: "adobe_rgb", 65535: "uncalibrated"}

_EXIF_DT_RE = re.compile(
    r"^(\d{4})[:\-](\d{2})[:\-](\d{2})[T ](\d{2}):(\d{2}):(\d{2})(Z|[+-]\d{2}:\d{2})?$"
)
_IPTC_DATE_RE = re.compile(r"^(\d{4})-?(\d{2})-?(\d{2})$")
_WS_RE = re.compile(r"\s+")
_MODEL_TOKEN_UPPER = frozenset(
    {
        "EOS",
        "ILCE",
        "ILME",
        "DSC",
        "ZV",
        "GFX",
        "DC",
        "DMC",
        "OM",
        "SM",
        "II",
        "III",
        "IV",
        "V",
        "SE",
        "XL",
        "FE",
        "5G",
        "FC",
    }
)
_MODEL_TOKEN_CANONICAL = {
    "iphone": "iPhone",
    "pixel": "Pixel",
    "galaxy": "Galaxy",
    "powershot": "PowerShot",
    "coolpix": "COOLPIX",
    "lumix": "LUMIX",
    "mark": "Mark",
    "pro": "Pro",
    "max": "Max",
    "plus": "Plus",
    "mini": "Mini",
    "air": "Air",
    "ultra": "Ultra",
    "fold": "Fold",
    "flip": "Flip",
    "black": "Black",
    "cine": "Cine",
    "hero": "HERO",
    "mavic": "Mavic",
    "avata": "Avata",
    "osmo": "Osmo",
}
_PILLOW_IMAGE_MIMES = frozenset(
    {
        "image/jpeg",
        "image/png",
        "image/webp",
        "image/tiff",
        "image/gif",
        "image/avif",
        "image/heic",
        "image/heif",
    }
)


def _extract_pem_certs(text: str) -> str:
    """Return only well-formed PEM certificate blocks, discarding any trailing/non-PEM content."""
    blocks = _PEM_CERT_BLOCK_RE.findall(text or "")
    return "\n".join(block.strip() for block in blocks)


def _load_local_pem(path: Optional[Path]) -> str:
    if path is None:
        return ""
    try:
        if path.is_file():
            return _extract_pem_certs(path.read_text(encoding="utf-8", errors="ignore"))
    except OSError:
        return ""
    return ""


def _resolve_trust_pems(
    trust_anchors_pem: Optional[str],
    trust_anchors_path: Optional[str | os.PathLike[str]],
    tsa_trust_anchors_pem: Optional[str],
) -> tuple[str, str]:
    using_default_anchors = trust_anchors_pem is None and trust_anchors_path is None
    if trust_anchors_pem is not None:
        anchors = _extract_pem_certs(trust_anchors_pem)
    elif trust_anchors_path is not None:
        anchors = _load_local_pem(Path(trust_anchors_path))
    else:
        env_path = os.environ.get("GHOSTLENS_TRUST_LIST_PATH")
        if env_path:
            anchors = _load_local_pem(Path(env_path))
        else:
            anchors = _load_local_pem(_find_default_trust_path("C2PA-TRUST-LIST.pem"))

    if tsa_trust_anchors_pem is not None:
        tsa = _extract_pem_certs(tsa_trust_anchors_pem)
    elif using_default_anchors:
        env_tsa = os.environ.get("GHOSTLENS_TSA_TRUST_LIST_PATH")
        if env_tsa:
            tsa = _load_local_pem(Path(env_tsa))
        else:
            tsa = _load_local_pem(_find_default_trust_path("C2PA-TSA-TRUST-LIST.pem"))
    else:
        tsa = ""

    return anchors, tsa


def _guess_mime(file_path: Path) -> str:
    ext = file_path.suffix.lower()
    if ext in _EXTENSION_TO_MIME:
        return _EXTENSION_TO_MIME[ext]
    guessed, _ = mimetypes.guess_type(file_path.name)
    if guessed and _MIME_RE.match(guessed.lower()):
        return guessed.lower()
    return "application/octet-stream"


def _make_evidence(
    state: EvidenceState,
    ai: bool = False,
    actions: Optional[list[str]] = None,
    metadata: Optional[dict[str, str]] = None,
) -> dict[str, Any]:
    return {
        "state": state,
        "ai": bool(ai),
        "actions": list(actions) if actions else [],
        "metadata": dict(metadata) if metadata else {},
    }


def _build_offline_context(anchors_pem: str, tsa_pem: str) -> c2pa.Context:
    verify_cfg: dict[str, Any] = {
        "verify_after_reading": True,
        "verify_trust": True,
        "remote_manifest_fetch": False,
        "ocsp_fetch": False,
    }
    config: dict[str, Any] = {"verify": verify_cfg}
    anchors_list: list[dict[str, str]] = []
    if anchors_pem:
        anchors_list.append(
            {
                "trust_anchors": anchors_pem,
                "trust_uri": "manifest_system_anchors",
                "trust_kind": "manifest",
            }
        )
    if tsa_pem:
        anchors_list.append(
            {
                "trust_anchors": tsa_pem,
                "trust_uri": "tsa_system_anchors",
                "trust_kind": "tsa",
            }
        )
        verify_cfg["verify_timestamp_trust"] = True
    else:
        verify_cfg["verify_timestamp_trust"] = False
    if anchors_list:
        config["trust"] = {"anchors": anchors_list}

    settings = c2pa.Settings.from_dict(config)
    return c2pa.Context(settings=settings)


def _normalize_dst(raw: Any) -> Optional[str]:
    if not isinstance(raw, str):
        return None
    token = raw.strip().rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    if token in ALLOWLISTED_DIGITAL_SOURCE_TYPES:
        return token
    return None


def _clean_text_token(raw: Any, max_len: int = 128) -> Optional[str]:
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8", errors="ignore")
        except Exception:
            return None
    if not isinstance(raw, str):
        return None
    cleaned = raw.replace("\x00", "").strip()
    if not cleaned or len(cleaned) > max_len:
        return None
    return _WS_RE.sub(" ", cleaned)


def _normalize_make(raw: Any) -> Optional[str]:
    cleaned = _clean_text_token(raw, 80)
    if not cleaned:
        return None
    return _ALLOWLISTED_MAKES.get(cleaned.lower())


def _canonicalize_model_tokens(model_part: str) -> str:
    tokens: list[str] = []
    for tok in model_part.split():
        low = tok.lower()
        if low in _MODEL_TOKEN_CANONICAL:
            tokens.append(_MODEL_TOKEN_CANONICAL[low])
        elif tok.upper() in _MODEL_TOKEN_UPPER:
            tokens.append(tok.upper())
        else:
            tokens.append(tok.upper())
    return " ".join(tokens)


def _normalize_model(raw: Any) -> Optional[str]:
    cleaned = _clean_text_token(raw, 48)
    if not cleaned:
        return None
    for pattern, prefix in _CAMERA_MODEL_PATTERNS:
        m = pattern.match(cleaned)
        if m:
            body = _canonicalize_model_tokens(m.group(1))
            return f"{prefix} {body}" if prefix else body
    return None


def _normalize_software(raw: Any) -> Optional[str]:
    cleaned = _clean_text_token(raw, 160)
    if not cleaned:
        return None
    for pattern, canonical, require_version in _SOFTWARE_PATTERNS:
        m = pattern.match(cleaned)
        if m:
            version = m.group(1)
            if require_version and not version:
                continue
            return f"{canonical} {version}" if version else canonical
    return None


def _to_int(raw: Any) -> Optional[int]:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (list, tuple)):
        if not raw:
            return None
        raw = raw[0]
        if isinstance(raw, bool):
            return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float) and math.isfinite(raw) and raw.is_integer():
        return int(raw)
    return None


def _to_float(raw: Any) -> Optional[float]:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (list, tuple)):
        if not raw:
            return None
        raw = raw[0]
        if isinstance(raw, bool):
            return None
    try:
        val = float(raw)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return val if math.isfinite(val) else None


def _format_exposure_time(raw: Any) -> Optional[str]:
    val = _to_float(raw)
    if val is None or val <= 0 or val > 3600:
        return None
    if val < 1.0:
        denom = round(1.0 / val)
        if denom >= 2 and abs(val - (1.0 / denom)) / val <= 0.05:
            return f"1/{denom}s"
    return f"{round(val, 3):g}s"


def _format_f_number(raw: Any) -> Optional[str]:
    val = _to_float(raw)
    if val is None or val < 0.5 or val > 128:
        return None
    return f"f/{round(val, 2):g}"


def _format_focal_length(raw: Any) -> Optional[str]:
    val = _to_float(raw)
    if val is None or val < 0.1 or val > 5000:
        return None
    return f"{round(val, 2):g}mm"


def _normalize_exif_datetime(raw: Any) -> Optional[str]:
    cleaned = _clean_text_token(raw, 32)
    if not cleaned:
        return None
    m = _EXIF_DT_RE.match(cleaned)
    if not m:
        return None
    year, month, day, hour, minute, second, tz = m.groups()
    if not (1 <= int(month) <= 12 and 1 <= int(day) <= 31):
        return None
    if not (0 <= int(hour) <= 23 and 0 <= int(minute) <= 59 and 0 <= int(second) <= 59):
        return None
    return f"{year}-{month}-{day}T{hour}:{minute}:{second}{tz or ''}"


def _normalize_iptc_date(raw: Any) -> Optional[str]:
    cleaned = _clean_text_token(raw, 16)
    if not cleaned:
        return None
    m = _IPTC_DATE_RE.match(cleaned)
    if not m:
        return None
    year, month, day = m.groups()
    if not (1 <= int(month) <= 12 and 1 <= int(day) <= 31):
        return None
    return f"{year}-{month}-{day}"


def _extract_xmp_bytes_from_image(img: Image.Image) -> Optional[bytes]:
    for key in ("XML:com.adobe.xmp", "xmp"):
        val = img.info.get(key)
        if isinstance(val, bytes) and 0 < len(val) <= _MAX_XMP_BYTES:
            return val
        if isinstance(val, str):
            raw = val.encode("utf-8", errors="ignore")
            if 0 < len(raw) <= _MAX_XMP_BYTES:
                return raw
    applist = getattr(img, "applist", None)
    if isinstance(applist, list):
        header = b"http://ns.adobe.com/xap/1.0/\x00"
        for marker, payload in applist:
            if marker == "APP1" and isinstance(payload, (bytes, bytearray)):
                if payload.startswith(header):
                    xmp_data = bytes(payload[len(header) :])
                    if 0 < len(xmp_data) <= _MAX_XMP_BYTES:
                        return xmp_data
    return None


def _parse_xmp_allowlisted(
    xmp_bytes: bytes,
) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """Return (exif_fallbacks, xmp_fields, iptc_fields) from a bounded XMP packet."""
    exif_fb: dict[str, str] = {}
    xmp_out: dict[str, str] = {}
    iptc_out: dict[str, str] = {}
    if not xmp_bytes or len(xmp_bytes) > _MAX_XMP_BYTES:
        return exif_fb, xmp_out, iptc_out
    text = xmp_bytes.decode("utf-8", errors="ignore").strip().lstrip("\ufeff")
    upper = text.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        return exif_fb, xmp_out, iptc_out

    start = text.find("<x:xmpmeta")
    if start == -1:
        start = text.find("<rdf:RDF")
    if start == -1:
        return exif_fb, xmp_out, iptc_out
    end_marker = "</x:xmpmeta>"
    end = text.find(end_marker, start)
    if end != -1:
        snippet = text[start : end + len(end_marker)]
    else:
        end_rdf = text.find("</rdf:RDF>", start)
        if end_rdf == -1:
            return exif_fb, xmp_out, iptc_out
        snippet = text[start : end_rdf + len("</rdf:RDF>")]

    try:
        root = ET.fromstring(snippet)
    except ET.ParseError:
        return exif_fb, xmp_out, iptc_out

    def _local_and_ns(tag: str) -> tuple[str, str]:
        if tag.startswith("{") and "}" in tag:
            ns, local = tag[1:].split("}", 1)
            return ns, local
        return "", tag

    def _handle_kv(ns: str, local: str, val: str) -> None:
        if ns == "http://ns.adobe.com/xap/1.0/" and local == "CreatorTool":
            norm = _normalize_software(val)
            if norm and "xmp_creator_tool" not in xmp_out:
                xmp_out["xmp_creator_tool"] = norm
        elif (
            ns == "http://iptc.org/std/Iptc4xmpExt/2008-02-29/"
            and local == "DigitalSourceType"
        ):
            dst = _normalize_dst(val)
            if dst and "iptc_digital_source_type" not in iptc_out:
                iptc_out["iptc_digital_source_type"] = dst
        elif ns == "http://ns.adobe.com/tiff/1.0/":
            if local == "Make":
                mk = _normalize_make(val)
                if mk and "exif_make" not in exif_fb:
                    exif_fb["exif_make"] = mk
            elif local == "Model":
                md = _normalize_model(val)
                if md and "exif_model" not in exif_fb:
                    exif_fb["exif_model"] = md
            elif local == "Software":
                sw = _normalize_software(val)
                if sw and "exif_software" not in exif_fb:
                    exif_fb["exif_software"] = sw
        elif (
            ns in ("http://cipa.jp/exif/1.0/", "http://ns.adobe.com/exif/1.0/aux/")
            and local == "LensMake"
        ):
            lm = _normalize_make(val)
            if lm and "exif_lens_make" not in exif_fb:
                exif_fb["exif_lens_make"] = lm

    for elem in root.iter():
        for attr_name, attr_val in elem.attrib.items():
            ns, local = _local_and_ns(attr_name)
            _handle_kv(ns, local, attr_val)
        ns, local = _local_and_ns(elem.tag)
        if elem.text and elem.text.strip():
            _handle_kv(ns, local, elem.text)
        if (
            ns == "http://iptc.org/std/Iptc4xmpExt/2008-02-29/"
            and local == "DigitalSourceType"
        ):
            for child in elem.iter():
                if child.text and child.text.strip():
                    _handle_kv(ns, local, child.text)

    return exif_fb, xmp_out, iptc_out


def _extract_unsigned_metadata(file_path: Path, mime: str) -> dict[str, str]:
    """Extract allowlisted, unsigned EXIF/IPTC/XMP technical metadata via Pillow."""
    if mime not in _PILLOW_IMAGE_MIMES:
        return {}

    out: dict[str, str] = {}
    exif_fields: dict[str, str] = {}
    iptc_fields: dict[str, str] = {}
    xmp_fields: dict[str, str] = {}

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(file_path) as img:
                # 1. Binary EXIF (IFD0 + Exif sub-IFD only; never GPS/MakerNote/UserComment/Artist/Serial).
                exif = img.getexif()
                if exif:
                    mk = _normalize_make(exif.get(0x010F))
                    if mk:
                        exif_fields["exif_make"] = mk
                    md = _normalize_model(exif.get(0x0110))
                    if md:
                        exif_fields["exif_model"] = md
                    orient = _to_int(exif.get(0x0112))
                    if orient is not None and 1 <= orient <= 8:
                        exif_fields["exif_orientation"] = str(orient)
                    sw = _normalize_software(exif.get(0x0131))
                    if sw:
                        exif_fields["exif_software"] = sw

                    sub = exif.get_ifd(0x8769)
                    if sub:
                        et = _format_exposure_time(sub.get(0x829A))
                        if et:
                            exif_fields["exif_exposure_time"] = et
                        fn = _format_f_number(sub.get(0x829D))
                        if fn:
                            exif_fields["exif_f_number"] = fn
                        ep = _to_int(sub.get(0x8822))
                        if ep in _EXPOSURE_PROGRAM_MAP:
                            exif_fields["exif_exposure_program"] = (
                                _EXPOSURE_PROGRAM_MAP[ep]
                            )
                        iso = _to_int(sub.get(0x8827))
                        if iso is None or iso == 65535:
                            iso = _to_int(sub.get(0x8832))
                        if iso is not None and 1 <= iso <= 10_000_000:
                            exif_fields["exif_iso"] = str(iso)
                        dto = _normalize_exif_datetime(sub.get(0x9003))
                        if dto:
                            exif_fields["exif_datetime_original"] = dto
                        mm = _to_int(sub.get(0x9207))
                        if mm in _METERING_MODE_MAP:
                            exif_fields["exif_metering_mode"] = _METERING_MODE_MAP[mm]
                        fl_bit = _to_int(sub.get(0x9209))
                        if fl_bit is not None and 0 <= fl_bit <= 255:
                            exif_fields["exif_flash"] = (
                                "fired" if (fl_bit & 1) == 1 else "did_not_fire"
                            )
                        foc = _format_focal_length(sub.get(0x920A))
                        if foc:
                            exif_fields["exif_focal_length"] = foc
                        cs = _to_int(sub.get(0xA001))
                        if cs in _COLOR_SPACE_MAP:
                            exif_fields["exif_color_space"] = _COLOR_SPACE_MAP[cs]
                        em = _to_int(sub.get(0xA402))
                        if em in _EXPOSURE_MODE_MAP:
                            exif_fields["exif_exposure_mode"] = _EXPOSURE_MODE_MAP[em]
                        wb = _to_int(sub.get(0xA403))
                        if wb in _WHITE_BALANCE_MAP:
                            exif_fields["exif_white_balance"] = _WHITE_BALANCE_MAP[wb]
                        f35 = _to_int(sub.get(0xA405))
                        if f35 is not None and 1 <= f35 <= 10_000:
                            exif_fields["exif_focal_length_35mm"] = f"{f35}mm"
                        sc = _to_int(sub.get(0xA406))
                        if sc in _SCENE_CAPTURE_MAP:
                            exif_fields["exif_scene_capture_type"] = _SCENE_CAPTURE_MAP[
                                sc
                            ]
                        lm = _normalize_make(sub.get(0xA433))
                        if lm:
                            exif_fields["exif_lens_make"] = lm

                # 2. IPTC IIM (technical date & allowlisted originating program only).
                try:
                    iptc = IptcImagePlugin.getiptcinfo(img)
                except Exception:
                    iptc = None
                if isinstance(iptc, Mapping):
                    dc = _normalize_iptc_date(iptc.get((2, 55)))
                    if dc:
                        iptc_fields["iptc_date_created"] = dc
                    prog = _normalize_software(iptc.get((2, 65)))
                    if prog:
                        iptc_fields["iptc_originating_program"] = prog

                # 3. XMP (bounded, entity-safe XML; CreatorTool, Iptc4xmpExt:DigitalSourceType, tiff fallbacks).
                xmp_bytes = _extract_xmp_bytes_from_image(img)
                if xmp_bytes:
                    exif_fb, xmp_parsed, iptc_parsed = _parse_xmp_allowlisted(xmp_bytes)
                    for k, v in exif_fb.items():
                        exif_fields.setdefault(k, v)
                    xmp_fields.update(xmp_parsed)
                    for k, v in iptc_parsed.items():
                        iptc_fields.setdefault(k, v)
    except Exception:
        return {}

    families: list[str] = []
    if exif_fields:
        families.append("exif")
        out.update(exif_fields)
    if iptc_fields:
        families.append("iptc")
        out.update(iptc_fields)
    if xmp_fields:
        families.append("xmp")
        out.update(xmp_fields)
    if families:
        out["unsigned_metadata"] = ",".join(families)
    return out


def _collect_codes(entries: Any) -> list[str]:
    codes: list[str] = []
    if not isinstance(entries, list):
        return codes
    for item in entries:
        if not isinstance(item, Mapping):
            continue
        code = item.get("code")
        if isinstance(code, str) and len(code) <= 80 and _CODE_RE.match(code):
            codes.append(code)
    return codes


def _extract_actions_and_dst(
    active_manifest: Mapping[str, Any],
) -> tuple[list[str], list[str], bool]:
    assertions = active_manifest.get("assertions")
    actions_out: list[str] = []
    seen_actions: set[str] = set()
    dst_out: list[str] = []
    seen_dst: set[str] = set()
    is_ai = False

    if not isinstance(assertions, list):
        return actions_out, dst_out, is_ai

    for assertion in assertions:
        if not isinstance(assertion, Mapping):
            continue
        label = assertion.get("label")
        if not isinstance(label, str):
            continue
        if not (label == "c2pa.actions" or label.startswith("c2pa.actions.")):
            continue
        data = assertion.get("data")
        if not isinstance(data, Mapping):
            continue
        raw_actions = data.get("actions")
        if not isinstance(raw_actions, list):
            continue
        for entry in raw_actions:
            if not isinstance(entry, Mapping):
                continue
            action_code = entry.get("action")
            if (
                isinstance(action_code, str)
                and action_code in STANDARD_C2PA_ACTIONS
                and action_code not in seen_actions
            ):
                seen_actions.add(action_code)
                actions_out.append(action_code)

            dst = _normalize_dst(entry.get("digitalSourceType"))
            if dst:
                if dst not in seen_dst:
                    seen_dst.add(dst)
                    dst_out.append(dst)
                if dst in AI_DIGITAL_SOURCE_TYPES:
                    is_ai = True

    return actions_out, dst_out, is_ai


def _classify_state(
    raw_validation_state: Optional[str],
    failure_codes: list[str],
    success_codes: list[str],
    has_trust_anchors: bool,
    is_embedded: bool,
    has_remote_url: bool,
) -> EvidenceState:
    if not is_embedded and has_remote_url:
        return "incomplete"

    normalized = (raw_validation_state or "").strip().lower()
    if normalized == "invalid":
        return "invalid"

    hard_failures = [
        c
        for c in failure_codes
        if c not in _INCOMPLETE_FAILURE_CODES
        and c != "signingCredential.untrusted"
        and c != "timeStamp.untrusted"
    ]
    if hard_failures:
        return "invalid"

    if any(c in _INCOMPLETE_FAILURE_CODES for c in failure_codes):
        return "incomplete"

    if "signingCredential.untrusted" in failure_codes:
        return "untrusted"

    if not has_trust_anchors:
        return "untrusted"

    if normalized == "trusted" and "signingCredential.trusted" in success_codes:
        return "trusted"

    if normalized == "valid":
        return "untrusted"

    return "incomplete"


def _evaluate_store(
    store: Mapping[str, Any],
    *,
    mime: str,
    has_trust_anchors: bool,
    is_embedded: bool,
    has_remote_url: bool,
    raw_validation_state: Optional[str] = None,
) -> dict[str, Any]:
    metadata: dict[str, str] = {
        "verification_mode": "offline",
        "trust_list": "local_pem" if has_trust_anchors else "none",
    }
    if _MIME_RE.match(mime):
        metadata["format"] = mime

    active_id = store.get("active_manifest")
    manifests = store.get("manifests")
    if not isinstance(active_id, str) or not isinstance(manifests, Mapping):
        if has_remote_url:
            metadata["remote_manifest"] = "not_fetched_offline"
            return _make_evidence("incomplete", False, [], metadata)
        return _make_evidence("missing", False, [], metadata)

    active = manifests.get(active_id)
    if not isinstance(active, Mapping):
        return _make_evidence(
            "invalid", False, [], {**metadata, "error_code": "active_manifest_missing"}
        )

    metadata["manifest_count"] = str(len(manifests))

    assertions = active.get("assertions")
    metadata["assertion_count"] = (
        str(len(assertions)) if isinstance(assertions, list) else "0"
    )

    ingredients = active.get("ingredients")
    metadata["ingredient_count"] = (
        str(len(ingredients)) if isinstance(ingredients, list) else "0"
    )

    claim_version = active.get("claim_version")
    if isinstance(claim_version, int) and not isinstance(claim_version, bool):
        metadata["claim_version"] = str(claim_version)

    sig_info = active.get("signature_info")
    if isinstance(sig_info, Mapping):
        alg = sig_info.get("alg")
        if isinstance(alg, str) and alg.strip().lower() in ALLOWLISTED_SIG_ALGS:
            metadata["signature_alg"] = alg.strip().lower()
        signed_at = sig_info.get("time")
        if isinstance(signed_at, str) and _ISO_UTC_RE.match(signed_at.strip()):
            metadata["signed_at"] = signed_at.strip()

    gen_info = active.get("claim_generator_info")
    if isinstance(gen_info, list) and gen_info and isinstance(gen_info[0], Mapping):
        rs_ver = gen_info[0].get("org.contentauth.c2pa_rs")
        if isinstance(rs_ver, str) and _SEMVER_RE.match(rs_ver.strip()):
            metadata["c2pa_rs_version"] = rs_ver.strip()

    validation_results = store.get("validation_results")
    failure_codes: list[str] = []
    info_codes: list[str] = []
    success_codes: list[str] = []
    if isinstance(validation_results, Mapping):
        spec_ver = validation_results.get("specVersion")
        if isinstance(spec_ver, str) and _SEMVER_RE.match(spec_ver.strip()):
            metadata["spec_version"] = spec_ver.strip()
        active_vr = validation_results.get("activeManifest")
        if isinstance(active_vr, Mapping):
            failure_codes = _collect_codes(active_vr.get("failure"))
            info_codes = _collect_codes(active_vr.get("informational"))
            success_codes = _collect_codes(active_vr.get("success"))

    # Legacy fallback for validation_status array when validation_results is absent.
    if not failure_codes and not success_codes:
        val_status = store.get("validation_status")
        failure_codes = _collect_codes(val_status)

    if "signingCredential.revoked" in failure_codes:
        metadata["ocsp_status"] = "revoked"
    elif "signingCredential.ocsp.skipped" in info_codes:
        metadata["ocsp_status"] = "skipped_offline"
    else:
        metadata["ocsp_status"] = "offline_unchecked"

    if has_remote_url and not is_embedded:
        metadata["remote_manifest"] = "not_fetched_offline"

    state_val = raw_validation_state
    if not isinstance(state_val, str):
        raw_state = store.get("validation_state")
        state_val = raw_state if isinstance(raw_state, str) else None
    if state_val and state_val.strip().lower() in {"trusted", "valid", "invalid"}:
        metadata["validation_state"] = state_val.strip().lower()

    if failure_codes:
        dedup_failures = list(dict.fromkeys(failure_codes))[:8]
        metadata["failure_codes"] = ",".join(dedup_failures)

    actions, dst_tokens, is_ai = _extract_actions_and_dst(active)
    if dst_tokens:
        metadata["digital_source_type"] = ",".join(sorted(dst_tokens))

    state = _classify_state(
        raw_validation_state=state_val,
        failure_codes=failure_codes,
        success_codes=success_codes,
        has_trust_anchors=has_trust_anchors,
        is_embedded=is_embedded,
        has_remote_url=has_remote_url,
    )
    return _make_evidence(state, is_ai, actions, metadata)


def _classify_error(
    exc: BaseException, mime: str, has_trust_anchors: bool
) -> dict[str, Any]:
    metadata: dict[str, str] = {
        "verification_mode": "offline",
        "trust_list": "local_pem" if has_trust_anchors else "none",
    }
    if _MIME_RE.match(mime):
        metadata["format"] = mime

    msg = str(exc).lower()
    if isinstance(exc, c2pa.C2paError.NotSupported):
        metadata["error_code"] = "not_supported"
        return _make_evidence("unsupported", False, [], metadata)
    if isinstance(exc, c2pa.C2paError.ManifestNotFound):
        metadata["error_code"] = "manifest_not_found"
        return _make_evidence("missing", False, [], metadata)
    if (
        isinstance(exc, c2pa.C2paError.RemoteManifest)
        or "must fetch remote manifests" in msg
    ):
        metadata["remote_manifest"] = "not_fetched_offline"
        metadata["error_code"] = "remote_manifest_blocked"
        return _make_evidence("incomplete", False, [], metadata)
    if isinstance(
        exc,
        (
            c2pa.C2paError.Signature,
            c2pa.C2paError.Decoding,
            c2pa.C2paError.Manifest,
            c2pa.C2paError.Assertion,
            c2pa.C2paError.Json,
            c2pa.C2paError.Verify,
        ),
    ):
        metadata["error_code"] = "invalid_manifest"
        return _make_evidence("invalid", False, [], metadata)
    if "unsupported" in msg or "type is unsupported" in msg:
        metadata["error_code"] = "not_supported"
        return _make_evidence("unsupported", False, [], metadata)
    if "could not be parsed" in msg or "out of range" in msg or "corrupt" in msg:
        metadata["error_code"] = "parse_error"
        return _make_evidence("invalid", False, [], metadata)
    metadata["error_code"] = "read_error"
    return _make_evidence("invalid", False, [], metadata)


def inspect(
    path: str,
    *,
    trust_anchors_pem: Optional[str] = None,
    trust_anchors_path: Optional[str | os.PathLike[str]] = None,
    tsa_trust_anchors_pem: Optional[str] = None,
) -> dict[str, Any]:
    """Inspect a local media file for C2PA Content Credentials completely offline.

    Returns an Evidence dict:
      {
        "state": "trusted" | "untrusted" | "invalid" | "incomplete" | "missing" | "unsupported",
        "ai": bool,
        "actions": list[str],
        "metadata": dict[str, str],
      }
    """
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError("Media file does not exist")

    mime = _guess_mime(file_path)
    unsigned_meta = _extract_unsigned_metadata(file_path, mime)
    anchors_pem, tsa_pem = _resolve_trust_pems(
        trust_anchors_pem=trust_anchors_pem,
        trust_anchors_path=trust_anchors_path,
        tsa_trust_anchors_pem=tsa_trust_anchors_pem,
    )
    has_trust_anchors = bool(anchors_pem)
    supported_mimes = set(c2pa.Reader.get_supported_mime_types())
    ext = file_path.suffix.lower().lstrip(".")

    def _with_unsigned(ev: dict[str, Any]) -> dict[str, Any]:
        if unsigned_meta:
            merged = dict(ev["metadata"])
            for k, v in unsigned_meta.items():
                merged.setdefault(k, v)
            ev["metadata"] = merged
        return ev

    if mime not in supported_mimes and ext not in supported_mimes:
        return _with_unsigned(
            _make_evidence(
                "unsupported",
                False,
                [],
                {
                    "format": mime
                    if _MIME_RE.match(mime)
                    else "application/octet-stream",
                    "verification_mode": "offline",
                    "trust_list": "local_pem" if has_trust_anchors else "none",
                    "error_code": "not_supported",
                },
            )
        )

    context = _build_offline_context(anchors_pem, tsa_pem)
    try:
        with file_path.open("rb") as stream:
            with c2pa.Reader(mime, stream, context=context) as reader:
                raw_json = reader.json()
                is_embedded = bool(reader.is_embedded())
                has_remote_url = bool(reader.get_remote_url())
                raw_validation_state = reader.get_validation_state()
    except c2pa.C2paError as exc:
        return _with_unsigned(_classify_error(exc, mime, has_trust_anchors))
    except Exception as exc:
        return _with_unsigned(_classify_error(exc, mime, has_trust_anchors))

    try:
        store = json.loads(raw_json)
    except (TypeError, ValueError):
        return _with_unsigned(
            _make_evidence(
                "invalid",
                False,
                [],
                {
                    "format": mime
                    if _MIME_RE.match(mime)
                    else "application/octet-stream",
                    "verification_mode": "offline",
                    "trust_list": "local_pem" if has_trust_anchors else "none",
                    "error_code": "invalid_json",
                },
            )
        )

    if not isinstance(store, Mapping):
        return _with_unsigned(
            _make_evidence(
                "invalid",
                False,
                [],
                {
                    "format": mime
                    if _MIME_RE.match(mime)
                    else "application/octet-stream",
                    "verification_mode": "offline",
                    "trust_list": "local_pem" if has_trust_anchors else "none",
                    "error_code": "invalid_store",
                },
            )
        )

    return _with_unsigned(
        _evaluate_store(
            store,
            mime=mime,
            has_trust_anchors=has_trust_anchors,
            is_embedded=is_embedded,
            has_remote_url=has_remote_url,
            raw_validation_state=raw_validation_state,
        )
    )
