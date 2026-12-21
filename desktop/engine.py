"""GhostLens desktop CPU inference engine.

Implements real local CPU ONNX inference for:
- Images: Deckard618/imdet (pe_tiny, models/image.onnx)
- Videos: vector-institute/mars (FP32, models/mars.onnx)

Key invariants:
- No network I/O during media decoding or inference (PyAV opens Python file handles).
- Bounded memory: video decoding streams sequentially and holds at most one clip
  (<= 64 resized 336x336 float32 frames) and one thumbnail frame in memory per run.
- Real PTS timestamps (seconds relative to stream start) and display-matrix rotation.
- Exact upstream preprocessing, label polarity, and MARS temporal `n_valid` masking.
- Fails closed on missing/corrupt models, invalid files, or non-finite outputs.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import stat
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import av
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

ROOT_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT_DIR / "models"
MODELS_MANIFEST_PATH = ROOT_DIR / "shared" / "models.json"

IMAGE_MODEL_PATH = MODELS_DIR / "image.onnx"
MARS_MODEL_PATH = MODELS_DIR / "mars.onnx"

ENGINE_NAME = "Desktop CPU / ORT"

# Safety bounds aligned with GhostLens contract.
MAX_IMAGE_PIXELS = 40_000_000
MAX_IMAGE_SIDE = 16_384
MAX_VIDEO_PIXELS = 33_177_600  # up to 8K
MAX_VIDEO_DURATION_S = 14_400.0  # 4 hours
MAX_DEEP_CLIPS = 8
THUMB_MAX_SIDE = 320
THUMB_JPEG_QUALITY = 80

# Container formats explicitly blocked to avoid playlists / external references.
BLOCKED_CONTAINER_FORMATS = frozenset(
    {
        "hls",
        "applehttp",
        "dash",
        "concat",
        "sdp",
        "rtp",
        "rtsp",
        "http",
        "https",
        "ftp",
        "rtmp",
        "mms",
        "mmsh",
        "mmst",
        "subfile",
        "crypto",
    }
)

# Enforce decompression bomb guard once at module load (thread-safe).
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS

_SESSION_LOCK = threading.Lock()
_SESSIONS: dict[str, ort.InferenceSession] = {}
_MANIFEST_CACHE: dict[str, Any] | None = None


@dataclass(frozen=True)
class ClipPlan:
    """One planned MARS clip over source frame indices."""

    clip_index: int
    valid_indices: tuple[int, ...]
    wanted_set: frozenset[int]
    last_valid_index: int


@dataclass(frozen=True)
class MarsClipOutput:
    """Raw outputs from one MARS clip forward pass."""

    fake_prob: float
    logits: tuple[float, float]
    frame_contrib: np.ndarray
    gate: tuple[float, float]  # (residual_weight, semantic_weight)


def _load_manifest() -> dict[str, Any]:
    global _MANIFEST_CACHE
    if _MANIFEST_CACHE is None:
        if MODELS_MANIFEST_PATH.is_file():
            _MANIFEST_CACHE = json.loads(
                MODELS_MANIFEST_PATH.read_text(encoding="utf-8")
            )
        else:
            _MANIFEST_CACHE = {}
    return _MANIFEST_CACHE


def _verify_model_file(model_key: str, model_path: Path) -> None:
    """Verify model exists, is a regular file, and matches shared/models.json SHA-256."""
    if not model_path.is_file():
        raise FileNotFoundError(f"Model file not found: {model_path}")
    st = model_path.stat()
    if not stat.S_ISREG(st.st_mode) or st.st_size <= 0:
        raise ValueError(f"Invalid model file: {model_path}")

    manifest = _load_manifest()
    entry = manifest.get(model_key)
    if not entry or not entry.get("sha256") or not entry.get("size"):
        raise ValueError("Incomplete model registry")

    expected_size = entry.get("size")
    expected_sha256 = entry.get("sha256")
    if expected_size is not None and st.st_size != int(expected_size):
        raise ValueError(
            f"Model '{model_key}' size mismatch: got {st.st_size}, expected {expected_size}"
        )
    if expected_sha256:
        h = hashlib.sha256()
        with open(model_path, "rb") as fh:
            while True:
                chunk = fh.read(4 * 1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
        actual_sha = h.hexdigest().lower()
        if actual_sha != str(expected_sha256).lower():
            raise ValueError(
                f"Model '{model_key}' SHA-256 mismatch: got {actual_sha}, expected {expected_sha256}"
            )


def _make_session_options() -> ort.SessionOptions:
    so = ort.SessionOptions()
    env_threads = os.environ.get("GHOSTLENS_THREADS")
    if env_threads and env_threads.isdigit() and int(env_threads) > 0:
        threads = int(env_threads)
    else:
        threads = min(5, max(1, (os.cpu_count() or 4) - 1))
    so.enable_cpu_mem_arena = False
    so.enable_mem_pattern = False
    so.intra_op_num_threads = threads
    so.inter_op_num_threads = 1
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.log_severity_level = 3
    return so


def _get_session(model_key: str, model_path: Path) -> ort.InferenceSession:
    cache_key = f"{model_key}:{model_path.resolve()}"
    with _SESSION_LOCK:
        sess = _SESSIONS.get(cache_key)
        if sess is not None:
            return sess
        _verify_model_file(model_key, model_path)
        sess = ort.InferenceSession(
            str(model_path),
            sess_options=_make_session_options(),
            providers=["CPUExecutionProvider"],
        )
        _SESSIONS[cache_key] = sess
        return sess


def release_sessions() -> None:
    """Release cached ONNX Runtime sessions to free memory."""
    with _SESSION_LOCK:
        _SESSIONS.clear()


def _validate_local_file(path: str) -> Path:
    """Reject URLs, non-regular files, and missing paths before any decoder touches them."""
    if not isinstance(path, (str, os.PathLike)):
        raise TypeError("path must be a string or PathLike")
    raw = os.fspath(path)
    if not raw or "\x00" in raw:
        raise ValueError("Invalid file path")

    # Reject URL schemes (allowing single-letter Windows drive letters like C:\...).
    parsed = urlparse(raw)
    if parsed.scheme and len(parsed.scheme) > 1:
        raise ValueError(f"Network or URI paths are not permitted: {parsed.scheme}://")

    local_path = Path(raw).resolve(strict=True)
    st = local_path.stat()
    if not stat.S_ISREG(st.st_mode):
        raise ValueError(f"Path is not a regular file: {local_path}")
    if st.st_size <= 0:
        raise ValueError(f"File is empty: {local_path}")
    return local_path


def _emit_progress(
    progress: Callable[[int, int], Any] | None, done: int, total: int
) -> None:
    if progress is None:
        return
    t = max(1, int(total))
    d = max(0, min(int(done), t))
    progress(d, t)


def preprocess_imdet(image: Image.Image, size: int = 256) -> np.ndarray:
    """Match Deckard618/imdet pe_tiny torchvision pipeline exactly.

    Pipeline: RGB -> Resize(shorter_side=256, BILINEAR) -> CenterCrop(256) -> ToTensor [0, 1].
    Returns contiguous float32 array of shape (1, 3, size, size).
    """
    rgb = image.convert("RGB")
    w, h = rgb.size
    if w <= 0 or h <= 0:
        raise ValueError("Invalid image dimensions")

    if w <= h:
        if w != size:
            new_w = size
            new_h = max(size, int(size * h / w))
            rgb = rgb.resize((new_w, new_h), Image.Resampling.BILINEAR)
    else:
        if h != size:
            new_h = size
            new_w = max(size, int(size * w / h))
            rgb = rgb.resize((new_w, new_h), Image.Resampling.BILINEAR)

    rw, rh = rgb.size
    left = int(round((rw - size) / 2.0))
    top = int(round((rh - size) / 2.0))
    cropped = rgb.crop((left, top, left + size, top + size))

    arr = np.asarray(cropped, dtype=np.float32) / 255.0
    if arr.shape != (size, size, 3):
        raise ValueError(f"Unexpected preprocessed image shape: {arr.shape}")
    return np.ascontiguousarray(arr.transpose(2, 0, 1)[None, ...], dtype=np.float32)


def run_imdet_tensor(
    x: np.ndarray, model_path: Path = IMAGE_MODEL_PATH
) -> tuple[float, tuple[float, float]]:
    """Run models/image.onnx on (1, 3, 256, 256) float32 RGB in [0, 1].

    Returns (fake_prob, (logit_fake, logit_real)).
    Upstream Deckard618/imdet pe_tiny labels are ['fake', 'real'] -> index 0 is fake.
    """
    if x.dtype != np.float32 or x.shape != (1, 3, 256, 256):
        raise ValueError(
            f"Expected (1, 3, 256, 256) float32 tensor, got {x.shape} {x.dtype}"
        )

    session = _get_session("image", model_path)
    input_name = session.get_inputs()[0].name
    output_name = session.get_outputs()[0].name
    raw_logits = session.run([output_name], {input_name: x})[0]
    logits = np.asarray(raw_logits, dtype=np.float64).reshape(-1)
    if logits.shape != (2,) or not np.all(np.isfinite(logits)):
        raise RuntimeError(f"Invalid or non-finite imdet logits: {logits}")

    # Stable softmax: index 0 = fake, index 1 = real.
    shifted = logits - float(np.max(logits))
    exp_vals = np.exp(shifted)
    fake_prob = float(exp_vals[0] / np.sum(exp_vals))
    if not math.isfinite(fake_prob) or not (0.0 <= fake_prob <= 1.0):
        raise RuntimeError(f"Non-finite imdet probability: {fake_prob}")
    return fake_prob, (float(logits[0]), float(logits[1]))


def preprocess_mars_frame(rgb: np.ndarray, image_size: int = 336) -> np.ndarray:
    """Match vector-institute/mars ONNX reference preprocessing exactly.

    Converts (H, W, 3) uint8 RGB -> (3, S, S) float32 in [-1, 1] using per-channel
    float32 bicubic resize with antialiasing, clipped to [0, 1], then (x - 0.5) / 0.5.
    """
    if rgb.ndim != 3 or rgb.shape[2] != 3:
        raise ValueError(f"Expected (H, W, 3) RGB frame, got {rgb.shape}")
    x = rgb.astype(np.float32) / 255.0
    if x.shape[:2] != (image_size, image_size):
        channels = [
            Image.fromarray(np.ascontiguousarray(x[..., c])).resize(
                (image_size, image_size), Image.Resampling.BICUBIC
            )
            for c in range(3)
        ]
        x = np.clip(
            np.stack([np.asarray(c, dtype=np.float32) for c in channels], axis=-1),
            0.0,
            1.0,
        )
    return np.ascontiguousarray(((x - 0.5) / 0.5).transpose(2, 0, 1), dtype=np.float32)


def get_mars_spec(model_path: Path = MARS_MODEL_PATH) -> tuple[int, int, int]:
    """Read (n_frames, frame_stride, image_size) from models/mars.onnx metadata."""
    session = _get_session("mars", model_path)
    meta = session.get_modelmeta().custom_metadata_map
    n_frames = int(meta.get("n_frames", "64"))
    frame_stride = int(meta.get("frame_stride", "2"))
    image_size = int(meta.get("image_size", "336"))

    # Cross-check against actual graph input shape.
    frames_input = next(
        (inp for inp in session.get_inputs() if inp.name == "frames"), None
    )
    if frames_input is None:
        raise RuntimeError("mars.onnx missing required 'frames' input")
    shape = frames_input.shape
    if (
        len(shape) != 5
        or shape[1] != n_frames
        or shape[2] != 3
        or shape[3] != image_size
        or shape[4] != image_size
    ):
        raise RuntimeError(
            f"mars.onnx input shape {shape} disagrees with metadata ({n_frames}, 3, {image_size}, {image_size})"
        )
    return n_frames, frame_stride, image_size


def plan_video_clips(
    n_source_frames: int,
    n_frames: int = 64,
    frame_stride: int = 2,
    deep: bool = False,
    max_deep_clips: int = MAX_DEEP_CLIPS,
) -> list[ClipPlan]:
    """Plan MARS clips matching VectorInstitute/mars `sampling.py`.

    Step 1: kept = range(0, n_source_frames, frame_stride) (0, 2, 4, ...).
    Step 2: slice kept into consecutive non-overlapping clips of length n_frames (64).
    Step 3: select representative middle clip when deep=False, or up to max_deep_clips
            evenly spaced full consecutive clips when deep=True.
    """
    if n_source_frames <= 0 or n_frames <= 0 or frame_stride <= 0:
        return []
    kept = list(range(0, n_source_frames, frame_stride))
    if not kept:
        return []

    all_plans: list[ClipPlan] = []
    for clip_idx, start in enumerate(range(0, len(kept), n_frames)):
        window = tuple(kept[start : start + n_frames])
        if not window:
            break
        all_plans.append(
            ClipPlan(
                clip_index=clip_idx,
                valid_indices=window,
                wanted_set=frozenset(window),
                last_valid_index=window[-1],
            )
        )

    if not all_plans:
        return []

    if not deep:
        return [all_plans[len(all_plans) // 2]]

    if len(all_plans) <= max_deep_clips:
        return all_plans

    # Evenly spaced full clips across the video, preserving temporal continuity inside each clip.
    chosen_indices = sorted(
        {
            int(round(i * (len(all_plans) - 1) / (max_deep_clips - 1)))
            for i in range(max_deep_clips)
        }
    )
    return [all_plans[i] for i in chosen_indices]


def run_mars_clip(
    clip_frames: np.ndarray,
    n_valid: int,
    model_path: Path = MARS_MODEL_PATH,
) -> MarsClipOutput:
    """Run one MARS clip of shape (1, 64, 3, 336, 336) with exact n_valid in [1, 64]."""
    session = _get_session("mars", model_path)
    meta = session.get_modelmeta().custom_metadata_map
    expected_t = int(meta.get("n_frames", "64"))
    expected_s = int(meta.get("image_size", "336"))

    if clip_frames.dtype != np.float32 or clip_frames.shape != (
        1,
        expected_t,
        3,
        expected_s,
        expected_s,
    ):
        raise ValueError(
            f"Expected (1, {expected_t}, 3, {expected_s}, {expected_s}) float32 clip, got {clip_frames.shape} {clip_frames.dtype}"
        )
    if not (1 <= int(n_valid) <= expected_t):
        raise ValueError(f"n_valid must be in [1, {expected_t}], got {n_valid}")

    n_valid_arr = np.array([int(n_valid)], dtype=np.int64)
    fake_prob_arr, logits_arr, frame_contrib_arr, gate_arr = session.run(
        ["fake_prob", "logits", "frame_contrib", "gate"],
        {"frames": clip_frames, "n_valid": n_valid_arr},
    )

    fake_prob = float(np.asarray(fake_prob_arr, dtype=np.float64).reshape(-1)[0])
    logits = np.asarray(logits_arr, dtype=np.float64).reshape(-1)
    frame_contrib = np.asarray(frame_contrib_arr, dtype=np.float32).reshape(expected_t)
    gate = np.asarray(gate_arr, dtype=np.float64).reshape(-1)

    if not math.isfinite(fake_prob) or not (0.0 <= fake_prob <= 1.0):
        raise RuntimeError(f"Non-finite or out-of-range MARS fake_prob: {fake_prob}")
    if logits.shape != (2,) or not np.all(np.isfinite(logits)):
        raise RuntimeError(f"Invalid MARS logits: {logits}")
    if (
        gate.shape != (2,)
        or not np.all(np.isfinite(gate))
        or abs(gate.sum() - 1) > 1e-4
        or min(gate) <= 0
    ):
        raise RuntimeError(f"Invalid MARS gate: {gate}")
    if abs(float(np.exp(logits[1] - np.logaddexp(*logits))) - fake_prob) > 1e-4:
        raise RuntimeError("Unexpected MARS probability")
    if not np.all(np.isfinite(frame_contrib)):
        raise RuntimeError("Non-finite MARS frame_contrib")

    # Verify temporal validity mask zeroed padded frame contributions.
    if n_valid < expected_t:
        pad_max = float(np.max(np.abs(frame_contrib[n_valid:])))
        if pad_max > 1e-4:
            raise RuntimeError(
                f"MARS temporal validity mask breach: padded frame_contrib max abs = {pad_max}"
            )

    return MarsClipOutput(
        fake_prob=fake_prob,
        logits=(float(logits[0]), float(logits[1])),
        frame_contrib=frame_contrib,
        gate=(float(gate[0]), float(gate[1])),
    )


def _encode_thumb_data_url(rgb: np.ndarray) -> str:
    """Encode a single RGB frame as a clean, metadata-free JPEG data URL."""
    img = Image.fromarray(rgb)
    img.thumbnail((THUMB_MAX_SIDE, THUMB_MAX_SIDE), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=THUMB_JPEG_QUALITY, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def _check_safe_container(container: av.container.InputContainer) -> None:
    fmt_names = {
        part.strip().lower()
        for part in (container.format.name or "").split(",")
        if part.strip()
    }
    if not fmt_names or (fmt_names & BLOCKED_CONTAINER_FORMATS):
        raise ValueError(
            f"Blocked or unsupported video container format: {container.format.name}"
        )


def _legacy_stream_rotation_ccw(stream: av.video.stream.VideoStream) -> int:
    """Fallback for legacy containers exposing clockwise 'rotate' stream metadata."""
    raw = stream.metadata.get("rotate") if getattr(stream, "metadata", None) else None
    if raw is None:
        return 0
    try:
        cw = int(round(float(raw)))
    except (TypeError, ValueError):
        return 0
    # Legacy QuickTime/MP4 rotate tag is clockwise; convert to CCW degrees.
    return (-cw) % 360


def _frame_rot90_k(frame: av.VideoFrame, fallback_ccw_deg: int) -> int:
    """Return np.rot90 k (number of 90-degree CCW turns) for upright display."""
    rot_ccw = getattr(frame, "rotation", 0) or 0
    if rot_ccw == 0 and fallback_ccw_deg != 0:
        rot_ccw = fallback_ccw_deg
    return int(round(float(rot_ccw) / 90.0)) % 4


def _frame_pts_seconds(
    frame: av.VideoFrame, frame_idx: int, fallback_fps: float
) -> float:
    """Extract real frame presentation timestamp in seconds."""
    tb = frame.time_base
    if frame.pts is not None and tb is not None:
        return float(frame.pts * tb)
    best = getattr(frame, "best_effort_timestamp", None)
    if best is not None and tb is not None:
        return float(best * tb)
    if frame.time is not None and math.isfinite(float(frame.time)):
        return float(frame.time)
    return float(frame_idx) / max(fallback_fps, 1e-3)


def _probe_video(local_path: Path) -> tuple[int, float, float]:
    """Demux-only fast pass (no pixel decoding, no network) to count video packets and metadata.

    Returns (n_packets, container_duration_s, avg_fps).
    """
    with open(local_path, "rb") as fh:
        with av.open(
            fh,
            mode="r",
            options={
                "protocol_whitelist": "",
                "format_whitelist": "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi",
            },
        ) as container:
            _check_safe_container(container)
            if not container.streams.video:
                raise ValueError("No video stream found")
            stream = container.streams.video[0]
            if stream.width <= 0 or stream.height <= 0:
                raise ValueError(
                    f"Invalid video dimensions: {stream.width}x{stream.height}"
                )
            if stream.width * stream.height > MAX_VIDEO_PIXELS:
                raise ValueError(
                    f"Video resolution exceeds limit: {stream.width}x{stream.height}"
                )

            duration_s = 0.0
            if stream.duration is not None and stream.time_base is not None:
                duration_s = float(stream.duration * stream.time_base)
            elif container.duration is not None:
                duration_s = float(container.duration) / float(av.time_base)

            if duration_s > MAX_VIDEO_DURATION_S:
                raise ValueError(
                    f"Video duration {duration_s:.1f}s exceeds limit {MAX_VIDEO_DURATION_S:.0f}s"
                )

            avg_fps = 24.0
            if stream.average_rate is not None and float(stream.average_rate) > 0:
                avg_fps = float(stream.average_rate)

            n_packets = 0
            for pkt in container.demux(stream):
                if (
                    (pkt.dts is None and pkt.pts is None)
                    or pkt.size <= 0
                    or getattr(pkt, "is_corrupt", False)
                ):
                    continue
                n_packets += 1
                if n_packets > 2_000_000:
                    raise ValueError("Frame budget exceeded")

    if n_packets <= 0:
        raise ValueError("Video stream contains no decodable packets")
    return n_packets, max(0.0, duration_s), avg_fps


def _analyze_image(
    local_path: Path, progress: Callable[[int, int], Any] | None
) -> dict[str, Any]:
    _emit_progress(progress, 0, 1)

    with open(local_path, "rb") as fh:
        with Image.open(fh) as raw_img:
            raw_w, raw_h = raw_img.size
            if raw_w <= 0 or raw_h <= 0:
                raise ValueError("Invalid image dimensions")
            if (
                raw_w * raw_h > MAX_IMAGE_PIXELS
                or max(raw_w, raw_h) > MAX_IMAGE_SIDE
                or max(raw_w, raw_h) > min(raw_w, raw_h) * 128
            ):
                raise ValueError(f"Image dimensions exceed limit: {raw_w}x{raw_h}")
            if getattr(raw_img, "is_animated", False):
                raise ValueError("Animated image")
            img = ImageOps.exif_transpose(raw_img)
            if "A" in img.getbands() or "transparency" in img.info:
                rgba = img.convert("RGBA")
                matte = Image.new("RGB", img.size, "white")
                matte.paste(rgba, mask=rgba.getchannel("A"))
                img = matte
            if raw_img.info.get("icc_profile"):
                from PIL import ImageCms

                profile = ImageCms.ImageCmsProfile(
                    io.BytesIO(raw_img.info["icc_profile"])
                )
                img = ImageCms.profileToProfile(
                    img, profile, ImageCms.createProfile("sRGB"), outputMode="RGB"
                )
            width, height = int(img.width), int(img.height)
            tensor = preprocess_imdet(img, size=256)

    score, _logits = run_imdet_tensor(tensor)
    _emit_progress(progress, 1, 1)

    return {
        "score": float(score),
        "method": "imdet",
        "engine": ENGINE_NAME,
        "width": width,
        "height": height,
        "duration": 0.0,
        "clips": [],
    }


def _finalize_mars_clip(
    clip_tensors: list[np.ndarray],
    clip_times: list[float],
    thumb_rgb: np.ndarray | None,
    n_frames: int,
) -> dict[str, Any]:
    """Pad trailing frames by repeating last valid frame, run MARS once, and free buffers."""
    n_valid = len(clip_tensors)
    if (
        n_valid <= 0
        or thumb_rgb is None
        or any(b < a for a, b in zip(clip_times, clip_times[1:]))
    ):
        raise ValueError("Cannot finalize an empty video clip")

    padded = list(clip_tensors)
    if n_valid < n_frames:
        padded.extend([clip_tensors[-1]] * (n_frames - n_valid))

    batch = np.stack(padded, axis=0)[None, ...].astype(np.float32, copy=False)
    del padded

    out = run_mars_clip(batch, n_valid=n_valid)
    del batch

    thumb_url = _encode_thumb_data_url(thumb_rgb)
    return {
        "start": float(clip_times[0]),
        "end": float(clip_times[-1]),
        "score": float(out.fake_prob),
        "thumb": thumb_url,
        "times": [float(t) for t in clip_times],
    }


def _analyze_video(
    local_path: Path,
    deep: bool,
    progress: Callable[[int, int], Any] | None,
) -> dict[str, Any]:
    n_packets, container_duration, avg_fps = _probe_video(local_path)
    n_frames, frame_stride, image_size = get_mars_spec()

    selected_clips = plan_video_clips(
        n_source_frames=n_packets,
        n_frames=n_frames,
        frame_stride=frame_stride,
        deep=deep,
        max_deep_clips=MAX_DEEP_CLIPS,
    )
    if not selected_clips:
        raise ValueError("No valid clips could be planned from video")

    if len(selected_clips) == 1 and len(selected_clips[0].valid_indices) < 2:
        raise ValueError("Too few frames")
    total_planned = len(selected_clips)
    _emit_progress(progress, 0, total_planned)

    clips_out: list[dict[str, Any]] = []
    display_w = 0
    display_h = 0
    base_pts: float | None = None
    last_t_rel = 0.0
    frame_step = 1.0 / max(avg_fps, 1.0)

    active_ptr = 0
    clip_tensors: list[np.ndarray] = []
    clip_times: list[float] = []
    thumb_rgb: np.ndarray | None = None

    total_decoded = 0
    with open(local_path, "rb") as fh:
        with av.open(
            fh,
            mode="r",
            options={
                "protocol_whitelist": "",
                "format_whitelist": "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi",
            },
        ) as container:
            _check_safe_container(container)
            stream = container.streams.video[0]
            codec = stream.codec_context.name
            stream.thread_type = "AUTO"
            legacy_rot = _legacy_stream_rotation_ccw(stream)

            for frame_idx, frame in enumerate(container.decode(video=0)):
                total_decoded = frame_idx + 1
                pts_s = _frame_pts_seconds(frame, frame_idx, avg_fps)
                rot_k = _frame_rot90_k(frame, legacy_rot)

                if base_pts is None:
                    base_pts = pts_s
                    if rot_k % 2 == 1:
                        display_w, display_h = int(frame.height), int(frame.width)
                    else:
                        display_w, display_h = int(frame.width), int(frame.height)

                t_rel = max(0.0, pts_s - base_pts)
                if t_rel > last_t_rel:
                    last_t_rel = t_rel

                if active_ptr >= len(selected_clips):
                    # All selected clips are already scored. Stop early if container duration is known.
                    if container_duration > 0.0:
                        break
                    continue

                plan = selected_clips[active_ptr]
                if frame_idx in plan.wanted_set and len(clip_tensors) < n_frames:
                    rgb = frame.to_ndarray(format="rgb24")
                    if rot_k != 0:
                        rgb = np.ascontiguousarray(np.rot90(rgb, rot_k))
                    if display_w == 0 or display_h == 0:
                        display_h, display_w = int(rgb.shape[0]), int(rgb.shape[1])

                    clip_tensors.append(
                        preprocess_mars_frame(rgb, image_size=image_size)
                    )
                    clip_times.append(round(t_rel, 6))

                    mid_slot = len(plan.valid_indices) // 2
                    if thumb_rgb is None or (len(clip_tensors) - 1) == mid_slot:
                        thumb_rgb = rgb

                if frame_idx >= plan.last_valid_index and clip_tensors:
                    clip_result = _finalize_mars_clip(
                        clip_tensors, clip_times, thumb_rgb, n_frames
                    )
                    clips_out.append(clip_result)
                    clip_tensors.clear()
                    clip_times.clear()
                    thumb_rgb = None
                    active_ptr += 1
                    _emit_progress(progress, len(clips_out), total_planned)

                    if active_ptr >= len(selected_clips) and container_duration > 0.0:
                        break

    # Finalize partial trailing clip if stream ended earlier than packet count predicted.
    if clip_tensors:
        clip_result = _finalize_mars_clip(clip_tensors, clip_times, thumb_rgb, n_frames)
        clips_out.append(clip_result)
        clip_tensors.clear()
        clip_times.clear()
        thumb_rgb = None
        _emit_progress(progress, len(clips_out), total_planned)

    if not clips_out:
        # Rare fallback: packet count exceeded actual decoded frames and skipped past EOF.
        if total_decoded > 0 and total_decoded < n_packets:
            fallback_plans = plan_video_clips(
                n_source_frames=total_decoded,
                n_frames=n_frames,
                frame_stride=frame_stride,
                deep=deep,
                max_deep_clips=MAX_DEEP_CLIPS,
            )
            if fallback_plans:
                with open(local_path, "rb") as fh:
                    with av.open(
                        fh,
                        mode="r",
                        options={
                            "protocol_whitelist": "",
                            "format_whitelist": "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi",
                        },
                    ) as container:
                        _check_safe_container(container)
                        stream = container.streams.video[0]
                        stream.thread_type = "AUTO"
                        legacy_rot = _legacy_stream_rotation_ccw(stream)
                        f_ptr = 0
                        f_base: float | None = None
                        for frame_idx, frame in enumerate(container.decode(video=0)):
                            pts_s = _frame_pts_seconds(frame, frame_idx, avg_fps)
                            rot_k = _frame_rot90_k(frame, legacy_rot)
                            if f_base is None:
                                f_base = pts_s
                            t_rel = max(0.0, pts_s - f_base)
                            if f_ptr >= len(fallback_plans):
                                break
                            plan = fallback_plans[f_ptr]
                            if (
                                frame_idx in plan.wanted_set
                                and len(clip_tensors) < n_frames
                            ):
                                rgb = frame.to_ndarray(format="rgb24")
                                if rot_k != 0:
                                    rgb = np.ascontiguousarray(np.rot90(rgb, rot_k))
                                clip_tensors.append(
                                    preprocess_mars_frame(rgb, image_size=image_size)
                                )
                                clip_times.append(round(t_rel, 6))
                                if (
                                    thumb_rgb is None
                                    or (len(clip_tensors) - 1)
                                    == len(plan.valid_indices) // 2
                                ):
                                    thumb_rgb = rgb
                            if frame_idx >= plan.last_valid_index and clip_tensors:
                                clips_out.append(
                                    _finalize_mars_clip(
                                        clip_tensors, clip_times, thumb_rgb, n_frames
                                    )
                                )
                                clip_tensors.clear()
                                clip_times.clear()
                                thumb_rgb = None
                                f_ptr += 1
                                _emit_progress(
                                    progress, len(clips_out), len(fallback_plans)
                                )
                        if clip_tensors:
                            clips_out.append(
                                _finalize_mars_clip(
                                    clip_tensors, clip_times, thumb_rgb, n_frames
                                )
                            )
                            clip_tensors.clear()
                            clip_times.clear()
                            thumb_rgb = None
    if not clips_out or len(clips_out) != total_planned:
        raise ValueError("Missing selected clips")
    for clip, plan in zip(clips_out, selected_clips):
        if len(clip["times"]) != len(plan.valid_indices):
            raise ValueError("Incomplete clip")
    if len(clips_out) == 1 and len(clips_out[0]["times"]) < 2:
        raise ValueError("Too few frames")

    # Mean P(manipulated) over clips, matching upstream MARS specification.
    video_score = float(np.mean([c["score"] for c in clips_out]))
    est_duration = max(
        container_duration,
        last_t_rel + frame_step if last_t_rel > 0.0 else container_duration,
    )
    if est_duration < clips_out[-1]["end"]:
        est_duration = clips_out[-1]["end"]

    return {
        "score": video_score,
        "method": "mars",
        "engine": ENGINE_NAME,
        "width": int(display_w),
        "height": int(display_h),
        "duration": round(float(est_duration), 6),
        "codec": codec,
        "clips": clips_out,
    }


def analyze(
    path: str,
    kind: str,
    deep: bool = False,
    progress: Callable[[int, int], Any] | None = None,
) -> dict[str, Any]:
    """Analyze a local image or video file on CPU with GhostLens ONNX models.

    Parameters
    ----------
    path : str
        Local filesystem path to an image or video file (no URLs/network).
    kind : str
        'image' (uses models/image.onnx, Deckard618/imdet pe_tiny) or
        'video' (uses models/mars.onnx, vector-institute/mars FP32).
    deep : bool
        For videos: False runs one representative 64-frame stride-2 clip on CPU;
        True runs consecutive stride-2 clips across the video (up to MAX_DEEP_CLIPS).
    progress : callable | None
        Optional callback invoked as progress(done: int, total: int).

    Returns
    -------
    dict
        JSON-serializable dictionary:
        {score, method, engine, width, height, duration, clips:[{start, end, score, thumb, times}]}
        where all time values are in seconds relative to stream start.
    """
    local_path = _validate_local_file(path)
    norm_kind = (kind or "").strip().lower()
    if norm_kind == "image":
        return _analyze_image(local_path, progress)
    if norm_kind == "video":
        return _analyze_video(local_path, bool(deep), progress)
    raise ValueError(f"Unsupported kind '{kind}'; expected 'image' or 'video'")
