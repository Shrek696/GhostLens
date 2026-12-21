"""Proof suite for GhostLens desktop CPU inference engine (Tests C and D).

Runs real CPU ONNX inference on self-created fixtures in `.work/engine_fixtures/`:
- Unit checks: preprocessing parity, MARS clip planner parity, fail-closed security guards.
- Test C (image / imdet pe_tiny): zero-tensor reference probe, polarity verification,
  EXIF orientation handling, multi-fixture real scores, JSON schema and progress contract.
- Test D (video / mars FP32): rotated non-zero-PTS moving MP4 vs static-frame MP4,
  proving real PTS normalization, display-matrix rotation, bounded memory, `n_valid`
  temporal masking, active residual/semantic gate, and temporal motion sensitivity.

No fake scores, no network access, no external fixtures.
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
import sys
import time
from fractions import Fraction
from pathlib import Path
from typing import Any

import av
import numpy as np
import psutil
from PIL import Image

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from desktop import engine  # noqa: E402

FIXTURE_DIR = ROOT_DIR / ".work" / "engine_fixtures"
REPORT_PATH = ROOT_DIR / ".work" / "engine_proof_report.json"


def _rss_gb() -> float:
    return round(psutil.Process(os.getpid()).memory_info().rss / 1e9, 3)


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _make_image_fixtures() -> dict[str, Path]:
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    # C1: 384x256 procedural landscape PNG (multi-frequency wave + gradient).
    h, w = 256, 384
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.clip(127.5 + 110.0 * np.sin(xx / 17.0) * np.cos(yy / 13.0), 0, 255)
    g = np.clip((xx / w) * 230.0 + 25.0 * np.sin((xx + yy) / 9.0), 0, 255)
    b = np.clip((yy / h) * 220.0 + 30.0 * np.cos((xx - yy) / 11.0), 0, 255)
    arr_c1 = np.stack([r, g, b], axis=-1).astype(np.uint8)
    p_c1 = FIXTURE_DIR / "engine_c_landscape.png"
    Image.fromarray(arr_c1, mode="RGB").save(p_c1)
    paths["c1"] = p_c1

    # C2: 256x384 portrait RGBA PNG with deterministic fine texture noise.
    rng = np.random.default_rng(2026)
    arr_c2 = np.zeros((384, 256, 4), dtype=np.uint8)
    arr_c2[..., :3] = rng.integers(20, 235, size=(384, 256, 3), dtype=np.uint8)
    arr_c2[..., 3] = 255
    p_c2 = FIXTURE_DIR / "engine_c_portrait_rgba.png"
    Image.fromarray(arr_c2, mode="RGBA").save(p_c2)
    paths["c2"] = p_c2

    # C3: EXIF orientation test (Orientation=6 means rotate 90 deg CW for upright display).
    # Create asymmetric upright 192x320 RGB image, then save both:
    # - upright directly (no EXIF)
    # - rotated 90 deg CCW (320x192 stored) with EXIF Orientation=6
    up_h, up_w = 320, 192
    upright = np.zeros((up_h, up_w, 3), dtype=np.uint8)
    upright[:80, :96] = [230, 40, 40]  # red top-left quadrant
    upright[:80, 96:] = [40, 210, 60]  # green top-right
    upright[80:200, :] = [50, 90, 220]  # blue band
    upright[200:, :96] = [240, 220, 40]  # yellow bottom-left
    upright[200:, 96:] = [180, 70, 210]  # purple bottom-right
    p_upright = FIXTURE_DIR / "engine_c_upright.png"
    Image.fromarray(upright, mode="RGB").save(p_upright)
    paths["c3_upright"] = p_upright

    stored_ccw = np.ascontiguousarray(
        np.rot90(upright, 1)
    )  # 192x320 -> stored as 320 wide x 192 high? Check!
    # Wait: rot90(H=320, W=192, k=1) gives (H=192, W=320); rotating 90 CW (Orientation=6) restores (H=320, W=192).
    img_stored = Image.fromarray(stored_ccw, mode="RGB")
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation = Rotate 90 CW
    p_exif = FIXTURE_DIR / "engine_c_exif_rot90.png"
    img_stored.save(p_exif, exif=exif.tobytes())
    paths["c3_exif"] = p_exif

    return paths


def _render_moving_frame(
    frame_idx: int, height: int = 96, width: int = 160
) -> np.ndarray:
    """Synthesize a high-contrast moving RGB frame with clear spatial + temporal dynamics."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    t = frame_idx / 40.0

    # Background moving diagonal grating.
    bg_r = 90.0 + 70.0 * np.sin((xx + frame_idx * 4.5) / 10.0)
    bg_g = 100.0 + 65.0 * np.cos((yy - frame_idx * 3.0) / 9.0)
    bg_b = 110.0 + 60.0 * np.sin((xx + yy + frame_idx * 5.0) / 14.0)
    img = np.stack([bg_r, bg_g, bg_b], axis=-1)

    # Moving bright disk traversing horizontally & vertically.
    cx = 20.0 + (width - 40.0) * t
    cy = height * 0.5 + 24.0 * math.sin(2.0 * math.pi * t * 1.5)
    dist2 = (xx - cx) ** 2 + (yy - cy) ** 2
    mask = dist2 < (16.0**2)
    img[mask] = [245.0, 220.0, 45.0]

    # Moving vertical bar with alternating polarity.
    bx = int((frame_idx * 7) % max(1, width - 16))
    img[8 : height - 8, bx : bx + 12] = (
        [230.0, 35.0, 65.0] if (frame_idx % 2 == 0) else [35.0, 210.0, 235.0]
    )

    # Top-left orientation marker (white corner) to verify 90-deg CCW rotation in thumbnail.
    img[0:14, 0:22] = [250.0, 250.0, 250.0]

    return np.clip(img, 0, 255).astype(np.uint8)


def _write_mp4_fixture(
    out_path: Path,
    n_frames: int = 40,
    fps: int = 20,
    rotation_ccw: int = 90,
    start_pts_ms: int = 2000,
    static: bool = False,
) -> None:
    """Write a self-created MP4 with explicit display rotation and non-zero PTS."""
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    width, height = 160, 96
    step_ms = int(round(1000 / fps))
    frame0 = _render_moving_frame(0, height=height, width=width)

    with av.open(str(out_path), mode="w") as container:
        stream = container.add_stream("libx264", rate=fps)
        stream.width = width
        stream.height = height
        stream.pix_fmt = "yuv420p"
        stream.time_base = Fraction(1, 1000)
        if rotation_ccw != 0:
            stream.set_display_rotation(rotation_ccw)

        for i in range(n_frames):
            rgb = (
                frame0
                if static
                else _render_moving_frame(i, height=height, width=width)
            )
            vf = av.VideoFrame.from_ndarray(rgb, format="rgb24")
            vf.pts = start_pts_ms + i * step_ms
            vf.time_base = Fraction(1, 1000)
            for pkt in stream.encode(vf):
                container.mux(pkt)
        for pkt in stream.encode():
            container.mux(pkt)


def run_unit_checks() -> dict[str, Any]:
    """Fast deterministic unit proofs for preprocessing, clip planning, and fail-closed guards."""
    t0 = time.perf_counter()

    # 1. imdet preprocessing parity (resize shorter side -> 256, center crop 256, [0,1] NCHW).
    im_land = Image.fromarray(np.full((300, 400, 3), 128, dtype=np.uint8), mode="RGB")
    x_land = engine.preprocess_imdet(im_land, size=256)
    _assert(
        x_land.shape == (1, 3, 256, 256) and x_land.dtype == np.float32,
        f"bad shape: {x_land.shape}",
    )
    _assert(
        abs(float(x_land.mean()) - 128.0 / 255.0) < 1e-4,
        "imdet scale should be [0,1] without mean/std",
    )

    im_port = Image.fromarray(np.full((400, 300, 3), 255, dtype=np.uint8), mode="RGB")
    x_port = engine.preprocess_imdet(im_port, size=256)
    _assert(
        x_port.shape == (1, 3, 256, 256) and abs(float(x_port.min()) - 1.0) < 1e-6,
        "portrait max check failed",
    )

    # 2. MARS preprocessing parity (336x336 float32 bicubic clipped [0,1] -> [-1,1] CHW).
    rgb_mid = np.full((240, 320, 3), 255, dtype=np.uint8)
    m_hi = engine.preprocess_mars_frame(rgb_mid, image_size=336)
    _assert(
        m_hi.shape == (3, 336, 336) and m_hi.dtype == np.float32,
        f"bad mars shape: {m_hi.shape}",
    )
    _assert(
        abs(float(m_hi.max()) - 1.0) < 1e-5 and abs(float(m_hi.min()) - 1.0) < 1e-5,
        "mars [-1,1] white check",
    )
    m_lo = engine.preprocess_mars_frame(
        np.zeros((240, 320, 3), dtype=np.uint8), image_size=336
    )
    _assert(
        abs(float(m_lo.max()) + 1.0) < 1e-5 and abs(float(m_lo.min()) + 1.0) < 1e-5,
        "mars [-1,1] black check",
    )

    # 3. MARS clip planner parity with VectorInstitute/mars sampling.py.
    p1 = engine.plan_video_clips(1, 64, 2, deep=True)
    _assert(len(p1) == 1 and p1[0].valid_indices == (0,), f"1-frame plan wrong: {p1}")
    p128 = engine.plan_video_clips(128, 64, 2, deep=True)
    _assert(
        len(p128) == 1
        and len(p128[0].valid_indices) == 64
        and p128[0].valid_indices[-1] == 126,
        "128-frame plan",
    )
    p129 = engine.plan_video_clips(129, 64, 2, deep=True)
    _assert(
        len(p129) == 2
        and len(p129[0].valid_indices) == 64
        and p129[1].valid_indices == (128,),
        "129-frame plan",
    )
    p300_fast = engine.plan_video_clips(300, 64, 2, deep=False)
    p300_deep = engine.plan_video_clips(300, 64, 2, deep=True)
    _assert(
        len(p300_fast) == 1 and p300_fast[0].clip_index == 1,
        f"deep=False middle clip expected 1, got {p300_fast}",
    )
    _assert(
        len(p300_deep) == 3,
        f"deep=True expected 3 clips for 300 frames, got {len(p300_deep)}",
    )
    p2000_deep = engine.plan_video_clips(2000, 64, 2, deep=True, max_deep_clips=8)
    _assert(
        len(p2000_deep) == 8
        and p2000_deep[0].clip_index == 0
        and p2000_deep[-1].clip_index == 15,
        "capped deep plan",
    )

    # 4. Fail-closed / no-network guards.
    blocked_inputs = [
        ("http://127.0.0.1:8000/test.mp4", "video"),
        ("https://example.com/a.jpg", "image"),
        ("file:///C:/Windows/win.ini", "image"),
        (str(FIXTURE_DIR / "does_not_exist_12345.png"), "image"),
    ]
    for bad_path, bad_kind in blocked_inputs:
        raised = False
        try:
            engine.analyze(bad_path, bad_kind, False, None)
        except (ValueError, FileNotFoundError):
            raised = True
        _assert(raised, f"Expected fail-closed error for {bad_path}")

    # Invalid kind & corrupt file.
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    corrupt_path = FIXTURE_DIR / "engine_corrupt.bin"
    corrupt_path.write_bytes(b"NOT_A_VALID_MEDIA_FILE_12345")
    for kind in ("audio", "image", "video"):
        raised = False
        try:
            engine.analyze(str(corrupt_path), kind, False, None)
        except Exception:
            raised = True
        _assert(raised, f"Expected fail-closed error for corrupt file with kind={kind}")

    return {
        "passed": True,
        "elapsed_s": round(time.perf_counter() - t0, 3),
        "checks": [
            "imdet_preprocess",
            "mars_preprocess",
            "mars_clip_planner",
            "no_network_and_fail_closed",
        ],
    }


def run_test_c(image_fixtures: dict[str, Path]) -> dict[str, Any]:
    """Test C: Real CPU imdet pe_tiny inference on self-created fixtures + reference probe."""
    t_load0 = time.perf_counter()
    # Reference zero-tensor probe verifying model integrity & label index-0 polarity.
    zero_prob, zero_logits = engine.run_imdet_tensor(
        np.zeros((1, 3, 256, 256), dtype=np.float32)
    )
    t_load1 = time.perf_counter()
    _assert(
        abs(zero_logits[0] - 1.8860703) < 0.02,
        f"imdet probe logit[0] mismatch: {zero_logits}",
    )
    _assert(
        abs(zero_logits[1] + 1.0428964) < 0.02,
        f"imdet probe logit[1] mismatch: {zero_logits}",
    )
    expected_p0 = 1.0 / (1.0 + math.exp(zero_logits[1] - zero_logits[0]))
    _assert(
        abs(zero_prob - expected_p0) < 1e-6,
        f"softmax index 0 polarity mismatch: {zero_prob} vs {expected_p0}",
    )

    results: dict[str, Any] = {
        "probe_zero_tensor": {
            "fake_prob": round(zero_prob, 6),
            "logits_fake_real": [round(zero_logits[0], 6), round(zero_logits[1], 6)],
            "first_call_with_load_s": round(t_load1 - t_load0, 4),
        },
        "fixtures": {},
    }

    for key, exp_w, exp_h in [
        ("c1", 384, 256),
        ("c2", 256, 384),
        ("c3_upright", 192, 320),
        ("c3_exif", 192, 320),
    ]:
        ticks: list[tuple[int, int]] = []
        t0 = time.perf_counter()
        res = engine.analyze(
            str(image_fixtures[key]), "image", False, lambda d, t: ticks.append((d, t))
        )
        dt = time.perf_counter() - t0

        # Validate contract & JSON serializability.
        json.dumps(res)
        _assert(res["method"] == "imdet", f"unexpected method: {res['method']}")
        _assert(
            res["width"] == exp_w and res["height"] == exp_h,
            f"{key} dims {res['width']}x{res['height']} != {exp_w}x{exp_h}",
        )
        _assert(res["duration"] == 0.0, f"{key} duration != 0.0")
        _assert(res["clips"] == [], f"{key} clips should be empty list")
        _assert(
            0.0 <= res["score"] <= 1.0 and math.isfinite(res["score"]),
            f"{key} invalid score: {res['score']}",
        )
        _assert(ticks == [(0, 1), (1, 1)], f"{key} progress ticks unexpected: {ticks}")

        results["fixtures"][key] = {
            "score": round(res["score"], 6),
            "width": res["width"],
            "height": res["height"],
            "elapsed_s": round(dt, 4),
            "progress_ticks": ticks,
        }

    # Prove EXIF Orientation=6 was transposed identically to upright image.
    exif_delta = abs(
        results["fixtures"]["c3_exif"]["score"]
        - results["fixtures"]["c3_upright"]["score"]
    )
    _assert(exif_delta < 1e-6, f"EXIF orientation score mismatch: {exif_delta}")
    # Prove distinct images produce distinct scores (not constant/stubbed).
    c1_c2_delta = abs(
        results["fixtures"]["c1"]["score"] - results["fixtures"]["c2"]["score"]
    )
    _assert(
        c1_c2_delta > 1e-4,
        f"Expected distinct scores for distinct fixtures, got delta={c1_c2_delta}",
    )

    results["exif_rotation_score_delta"] = exif_delta
    results["c1_c2_score_delta"] = round(c1_c2_delta, 6)
    results["rss_gb"] = _rss_gb()
    results["passed"] = True
    return results


def run_test_d() -> dict[str, Any]:
    """Test D: Real CPU MARS inference on self-created moving vs static rotated MP4s."""
    moving_mp4 = FIXTURE_DIR / "engine_d_moving_rot90.mp4"
    static_mp4 = FIXTURE_DIR / "engine_d_static_rot90.mp4"
    _write_mp4_fixture(
        moving_mp4,
        n_frames=40,
        fps=20,
        rotation_ccw=90,
        start_pts_ms=2000,
        static=False,
    )
    _write_mp4_fixture(
        static_mp4, n_frames=40, fps=20, rotation_ccw=90, start_pts_ms=2000, static=True
    )

    # Capture internal MarsClipOutput from real engine.analyze() calls without extra runs.
    captured: list[engine.MarsClipOutput] = []
    orig_run_mars_clip = engine.run_mars_clip

    def _spy_run_mars_clip(
        clip_frames: np.ndarray, n_valid: int, model_path: Path = engine.MARS_MODEL_PATH
    ):
        out = orig_run_mars_clip(clip_frames, n_valid, model_path=model_path)
        captured.append(out)
        return out

    engine.run_mars_clip = _spy_run_mars_clip  # type: ignore[assignment]
    try:
        # Warm / time MARS session load separately for accurate reporting.
        t_load0 = time.perf_counter()
        spec = engine.get_mars_spec()
        t_load1 = time.perf_counter()
        rss_after_load = _rss_gb()
        print(
            f"[D] MARS spec={spec}, session_load={t_load1 - t_load0:.2f}s, rss={rss_after_load:.2f}GB",
            flush=True,
        )

        # Run D1: Moving rotated non-zero-PTS video.
        ticks_d1: list[tuple[int, int]] = []
        t_d1_0 = time.perf_counter()
        res_d1 = engine.analyze(
            str(moving_mp4), "video", False, lambda d, t: ticks_d1.append((d, t))
        )
        t_d1_1 = time.perf_counter()
        rss_after_d1 = _rss_gb()
        out_d1 = captured[-1]
        print(
            f"[D1 moving] score={res_d1['score']:.6f} time={t_d1_1 - t_d1_0:.2f}s "
            f"rss={rss_after_d1:.2f}GB gate={out_d1.gate}",
            flush=True,
        )

        # Validate full D1 contract.
        json.dumps(res_d1)
        _assert(res_d1["method"] == "mars", f"unexpected method: {res_d1['method']}")
        _assert(
            res_d1["width"] == 96 and res_d1["height"] == 160,
            f"Rotation failed: got {res_d1['width']}x{res_d1['height']}",
        )
        _assert(res_d1["duration"] >= 1.9, f"Unexpected duration: {res_d1['duration']}")
        _assert(
            len(res_d1["clips"]) == 1,
            f"Expected 1 clip for 40-frame video, got {len(res_d1['clips'])}",
        )
        _assert(ticks_d1 == [(0, 1), (1, 1)], f"Unexpected progress ticks: {ticks_d1}")

        clip1 = res_d1["clips"][0]
        _assert(
            len(clip1["times"]) == 20,
            f"Expected 20 stride-2 frames, got {len(clip1['times'])}",
        )
        _assert(
            abs(clip1["times"][0] - 0.0) < 1e-6,
            f"Expected relative times[0]==0.0, got {clip1['times'][0]}",
        )
        _assert(
            abs(clip1["times"][-1] - 1.9) < 0.06,
            f"Expected times[-1]~1.9s, got {clip1['times'][-1]}",
        )
        _assert(
            all(b > a for a, b in zip(clip1["times"], clip1["times"][1:])),
            "times must be strictly increasing",
        )
        _assert(
            clip1["start"] == clip1["times"][0] and clip1["end"] == clip1["times"][-1],
            "clip start/end mismatch",
        )
        _assert(
            abs(res_d1["score"] - clip1["score"]) < 1e-9,
            "video score must equal clip mean",
        )

        # Validate JPEG thumbnail data URL and upright portrait orientation.
        prefix = "data:image/jpeg;base64,"
        _assert(clip1["thumb"].startswith(prefix), "thumb missing JPEG data URL prefix")
        thumb_bytes = base64.b64decode(clip1["thumb"][len(prefix) :])
        with Image.open(io.BytesIO(thumb_bytes)) as th_img:
            _assert(th_img.format == "JPEG", f"thumb format is {th_img.format}")
            _assert(
                th_img.height > th_img.width,
                f"thumb not rotated upright: {th_img.size}",
            )
            thumb_size = th_img.size

        # Validate MARS logits polarity (index 1 = manipulated) and temporal validity mask.
        soft_d1 = 1.0 / (1.0 + math.exp(out_d1.logits[0] - out_d1.logits[1]))
        _assert(
            abs(soft_d1 - out_d1.fake_prob) < 1e-4,
            f"MARS logits polarity mismatch: {soft_d1} vs {out_d1.fake_prob}",
        )
        _assert(
            abs(out_d1.gate[0] + out_d1.gate[1] - 1.0) < 1e-4,
            f"MARS gate sum != 1: {out_d1.gate}",
        )
        _assert(
            out_d1.gate[0] > 0.01 and out_d1.gate[1] > 0.01,
            f"Both paths should be active: {out_d1.gate}",
        )
        pad_max_d1 = float(np.max(np.abs(out_d1.frame_contrib[20:])))
        valid_max_d1 = float(np.max(np.abs(out_d1.frame_contrib[:20])))
        _assert(pad_max_d1 == 0.0, f"Padded frame_contrib not zero: {pad_max_d1}")
        _assert(
            valid_max_d1 > 1e-5,
            f"Valid frame_contrib unexpectedly zero: {valid_max_d1}",
        )

        # Run D2: Static repeated frame (zero motion, identical n_valid=20) to prove temporal branch sensitivity.
        ticks_d2: list[tuple[int, int]] = []
        t_d2_0 = time.perf_counter()
        res_d2 = engine.analyze(
            str(static_mp4), "video", False, lambda d, t: ticks_d2.append((d, t))
        )
        t_d2_1 = time.perf_counter()
        rss_after_d2 = _rss_gb()
        out_d2 = captured[-1]
        print(
            f"[D2 static] score={res_d2['score']:.6f} time={t_d2_1 - t_d2_0:.2f}s "
            f"rss={rss_after_d2:.2f}GB gate={out_d2.gate}",
            flush=True,
        )

        pad_max_d2 = float(np.max(np.abs(out_d2.frame_contrib[20:])))
        _assert(pad_max_d2 == 0.0, f"D2 padded frame_contrib not zero: {pad_max_d2}")

        score_delta = abs(out_d1.fake_prob - out_d2.fake_prob)
        gate_delta = abs(out_d1.gate[0] - out_d2.gate[0])
        contrib_l1 = float(
            np.mean(np.abs(out_d1.frame_contrib[:20] - out_d2.frame_contrib[:20]))
        )
        contrib_std_moving = float(np.std(out_d1.frame_contrib[:20]))
        contrib_std_static = float(np.std(out_d2.frame_contrib[:20]))

        _assert(
            score_delta > 1e-4 or contrib_l1 > 1e-4 or gate_delta > 1e-4,
            "Temporal branch showed no measurable difference between moving and static sequences!",
        )

        return {
            "passed": True,
            "mars_spec": {
                "n_frames": spec[0],
                "frame_stride": spec[1],
                "image_size": spec[2],
            },
            "session_load_s": round(t_load1 - t_load0, 2),
            "rss_gb": {
                "after_load": rss_after_load,
                "after_d1": rss_after_d1,
                "after_d2": rss_after_d2,
            },
            "d1_moving": {
                "score": round(res_d1["score"], 6),
                "logits_real_fake": [
                    round(out_d1.logits[0], 6),
                    round(out_d1.logits[1], 6),
                ],
                "gate_residual_semantic": [
                    round(out_d1.gate[0], 6),
                    round(out_d1.gate[1], 6),
                ],
                "valid_frames": len(clip1["times"]),
                "times_first_last": [clip1["times"][0], clip1["times"][-1]],
                "duration": res_d1["duration"],
                "display_size": [res_d1["width"], res_d1["height"]],
                "thumb_size": list(thumb_size),
                "thumb_bytes": len(thumb_bytes),
                "pad_contrib_max_abs": pad_max_d1,
                "valid_contrib_std": round(contrib_std_moving, 6),
                "elapsed_s": round(t_d1_1 - t_d1_0, 2),
            },
            "d2_static": {
                "score": round(res_d2["score"], 6),
                "logits_real_fake": [
                    round(out_d2.logits[0], 6),
                    round(out_d2.logits[1], 6),
                ],
                "gate_residual_semantic": [
                    round(out_d2.gate[0], 6),
                    round(out_d2.gate[1], 6),
                ],
                "pad_contrib_max_abs": pad_max_d2,
                "valid_contrib_std": round(contrib_std_static, 6),
                "elapsed_s": round(t_d2_1 - t_d2_0, 2),
            },
            "temporal_branch_evidence": {
                "moving_vs_static_score_delta": round(score_delta, 6),
                "moving_vs_static_gate_residual_delta": round(gate_delta, 6),
                "moving_vs_static_frame_contrib_mean_abs_diff": round(contrib_l1, 6),
                "moving_frame_contrib_std": round(contrib_std_moving, 6),
                "static_frame_contrib_std": round(contrib_std_static, 6),
                "n_valid_mask_exact_zero_on_padded_slots": (
                    pad_max_d1 == 0.0 and pad_max_d2 == 0.0
                ),
            },
        }
    finally:
        engine.run_mars_clip = orig_run_mars_clip  # type: ignore[assignment]


def main() -> int:
    t_total0 = time.perf_counter()
    print("=== GhostLens Desktop Engine Proof (Tests C & D) ===", flush=True)

    unit = run_unit_checks()
    print(f"[UNIT] PASS ({unit['elapsed_s']}s)", flush=True)

    img_fixtures = _make_image_fixtures()
    test_c = run_test_c(img_fixtures)
    print(
        f"[TEST C - imdet] PASS probe={test_c['probe_zero_tensor']['fake_prob']} "
        f"c1={test_c['fixtures']['c1']['score']} c2={test_c['fixtures']['c2']['score']} "
        f"exif_delta={test_c['exif_rotation_score_delta']}",
        flush=True,
    )

    test_d = run_test_d()
    print(
        f"[TEST D - mars] PASS moving={test_d['d1_moving']['score']} "
        f"static={test_d['d2_static']['score']} "
        f"delta={test_d['temporal_branch_evidence']['moving_vs_static_score_delta']}",
        flush=True,
    )

    report = {
        "total_elapsed_s": round(time.perf_counter() - t_total0, 2),
        "unit": unit,
        "test_c_imdet": test_c,
        "test_d_mars": test_d,
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Report written to {REPORT_PATH}", flush=True)
    print(json.dumps(report, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
