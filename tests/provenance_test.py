"""Tests for desktop/provenance.py and fixture generator for web parity checks.

Private keys are kept strictly in memory and never written to disk.
Generated fixture files are placed under .work/provenance_fixtures/.
"""

from __future__ import annotations

import datetime
import io
import json
import os
import struct
import sys
import unittest
import zlib
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.x509.oid import NameOID
from PIL import Image, PngImagePlugin, TiffImagePlugin
import c2pa

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from desktop import provenance  # noqa: E402

FIXTURE_DIR = REPO_ROOT / ".work" / "provenance_fixtures"
SENSITIVE_STRINGS = (
    "Alice",
    "Secret",
    "Test Org",
    "secret_photo",
    "<script>",
    "alert(1)",
    "prompt",
    "com.vendor.custom_action",
    "127.0.0.1",
    "never-fetch",
    "37.7749",
    "alice@example.com",
    "Macintosh",
    "SERIAL123",
    "Byline",
    "Caption",
    "Copyright",
    "secret_keyword",
    "ENTITY",
    "DOCTYPE",
)


def _make_ca_and_leaf(
    cn: str = "GhostLens Test Root CA",
) -> tuple[str, str, ec.EllipticCurvePrivateKey]:
    now = datetime.datetime.now(datetime.timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    ca_ski = x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key())
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(True, False, False, False, False, True, True, False, False),
            critical=True,
        )
        .add_extension(ca_ski, critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(ca_ski),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )

    leaf_key = ec.generate_private_key(ec.SECP256R1())
    leaf_cert = (
        x509.CertificateBuilder()
        .subject_name(
            x509.Name(
                [
                    x509.NameAttribute(NameOID.COMMON_NAME, "Alice Secret Name"),
                    x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Test Org"),
                    x509.NameAttribute(NameOID.EMAIL_ADDRESS, "alice@example.com"),
                ]
            )
        )
        .issuer_name(ca_name)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(True, False, False, False, False, False, False, False, False),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([x509.ObjectIdentifier("1.3.6.1.5.5.7.3.4")]),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key()),
            critical=False,
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(ca_ski),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    ca_pem = ca_cert.public_bytes(serialization.Encoding.PEM).decode("ascii")
    chain_pem = (
        leaf_cert.public_bytes(serialization.Encoding.PEM).decode("ascii") + ca_pem
    )
    return ca_pem, chain_pem, leaf_key


def _sign_png(
    png_bytes: bytes,
    manifest: dict,
    chain_pem: str,
    leaf_key: ec.EllipticCurvePrivateKey,
    *,
    remote_url: str | None = None,
) -> bytes:
    def _cb(data: bytes) -> bytes:
        der = leaf_key.sign(data, ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)
        return r.to_bytes(32, "big") + s.to_bytes(32, "big")

    signer = c2pa.Signer.from_callback(_cb, c2pa.C2paSigningAlg.ES256, chain_pem, None)
    builder = c2pa.Builder(manifest)
    try:
        if remote_url:
            builder.set_no_embed()
            builder.set_remote_url(remote_url)
        dest = io.BytesIO()
        builder.sign(signer, "image/png", io.BytesIO(png_bytes), dest)
        return dest.getvalue()
    finally:
        builder.close()
        signer.close()


def _tamper_pixels(data: bytes) -> bytes:
    pos = 8
    out = bytearray(data[:8])
    flipped = False
    while pos < len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        ctype = data[pos + 4 : pos + 8]
        cdata = bytearray(data[pos + 8 : pos + 8 + length])
        if ctype == b"IDAT" and len(cdata) > 20 and not flipped:
            # Change a real color byte, then re-encode a valid image stream.
            pixels = bytearray(zlib.decompress(cdata))
            pixels[15] ^= 1
            cdata = bytearray(zlib.compress(pixels))
            length = len(cdata)
            flipped = True
        crc = zlib.crc32(ctype + bytes(cdata)) & 0xFFFFFFFF
        out += struct.pack(">I", length) + ctype + bytes(cdata) + struct.pack(">I", crc)
        pos += 12 + length
    assert flipped, "Expected to flip a byte in IDAT chunk"
    return bytes(out)


def _build_jpeg_with_metadata(
    exif_bytes: bytes,
    xmp_bytes: bytes | None = None,
    iptc_records: list[tuple[int, int, bytes]] | None = None,
) -> bytes:
    buf = io.BytesIO()
    Image.frombytes("RGB", (32, 32), os.urandom(32 * 32 * 3)).save(
        buf, format="JPEG", quality=85, exif=exif_bytes
    )
    raw = buf.getvalue()
    assert raw.startswith(b"\xff\xd8")
    segments = bytearray()
    if xmp_bytes is not None:
        xmp_payload = b"http://ns.adobe.com/xap/1.0/\x00" + xmp_bytes
        segments += b"\xff\xe1" + struct.pack(">H", len(xmp_payload) + 2) + xmp_payload
    if iptc_records:
        bim_data = bytearray()
        for rec, tag, val in iptc_records:
            bim_data += bytes([0x1C, rec, tag]) + struct.pack(">H", len(val)) + val
        if len(bim_data) % 2 == 1:
            bim_data += b"\x00"
        ps_payload = (
            b"Photoshop 3.0\x008BIM"
            + struct.pack(">H", 0x0404)
            + b"\x00\x00"
            + struct.pack(">I", len(bim_data))
            + bytes(bim_data)
        )
        segments += b"\xff\xed" + struct.pack(">H", len(ps_payload) + 2) + ps_payload
    # Insert APP1 XMP / APP13 IPTC right after SOI
    return raw[:2] + bytes(segments) + raw[2:]


def _make_meta_fixtures(target_dir: Path) -> dict[str, Path]:
    # 1. Valid technical EXIF + IPTC + XMP mixed with sensitive/private tags.
    exif = Image.Exif()
    exif[0x010F] = "NIKON CORPORATION"
    exif[0x0110] = "Canon EOS R5"
    exif[0x0112] = 6
    exif[0x0131] = "Adobe Photoshop 25.12 (Macintosh) Alice Secret"
    exif[0x013B] = "Alice Secret Artist"
    exif[0x8298] = "Copyright Alice 2026"
    sub = exif.get_ifd(0x8769)
    sub[0x829A] = TiffImagePlugin.IFDRational(1, 250)
    sub[0x829D] = TiffImagePlugin.IFDRational(28, 10)
    sub[0x8822] = 3
    sub[0x8827] = 400
    sub[0x9003] = "2025:03:15 14:30:22"
    sub[0x9207] = 5
    sub[0x9209] = 16
    sub[0x920A] = TiffImagePlugin.IFDRational(50, 1)
    sub[0xA001] = 1
    sub[0xA402] = 1
    sub[0xA403] = 0
    sub[0xA405] = 50
    sub[0xA406] = 0
    sub[0xA431] = "SERIAL123"
    sub[0xA433] = "Canon"
    sub[0x9286] = b"ASCII\x00\x00\x00secret prompt <script>alert(1)</script>"
    gps = exif.get_ifd(0x8825)
    gps[1] = "N"
    gps[2] = (37, 46, 29)

    xmp = (
        '<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about="" '
        'xmlns:xmp="http://ns.adobe.com/xap/1.0/" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/" '
        'xmp:CreatorTool="GIMP 2.10.38 (Alice build)" '
        'Iptc4xmpExt:DigitalSourceType="http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia">'
        '<dc:title><rdf:Alt><rdf:li xml:lang="x-default">Alice secret_photo</rdf:li></rdf:Alt></dc:title>'
        "</rdf:Description>"
        "</rdf:RDF></x:xmpmeta>"
        '<?xpacket end="w"?>'
    ).encode("utf-8")

    iptc_records = [
        (2, 55, b"20250315"),
        (2, 65, b"Adobe Lightroom Classic 13.2 Alice"),
        (2, 80, b"Alice Byline"),
        (2, 120, b"Secret Caption prompt"),
        (2, 25, b"secret_keyword"),
    ]
    meta_jpeg = _build_jpeg_with_metadata(
        exif.tobytes(), xmp_bytes=xmp, iptc_records=iptc_records
    )

    # 2. Adversarial metadata: non-allowlisted strings, injection, XXE-like DOCTYPE.
    adv_exif = Image.Exif()
    adv_exif[0x010F] = "Alice Custom Camera"
    adv_exif[0x0110] = "iPhone 16 Pro (Alice)"
    adv_exif[0x0131] = "SecretTool/9.9 <script>alert(1)</script>"
    adv_xmp = (
        '<!DOCTYPE foo [<!ENTITY xxe "Alice Secret">]>'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description xmlns:xmp="http://ns.adobe.com/xap/1.0/" '
        'xmp:CreatorTool="C:\\Users\\Alice\\app.exe"/>'
        "</rdf:RDF></x:xmpmeta>"
    ).encode("utf-8")
    adv_jpeg = _build_jpeg_with_metadata(adv_exif.tobytes(), xmp_bytes=adv_xmp)

    # 3. PNG with XMP chunk only.
    png_buf = io.BytesIO()
    png_info = PngImagePlugin.PngInfo()
    png_info.add_itxt("XML:com.adobe.xmp", xmp.decode("utf-8"))
    Image.frombytes("RGB", (32, 32), os.urandom(32 * 32 * 3)).save(
        png_buf, format="PNG", pnginfo=png_info
    )

    out = {
        "meta_jpeg": target_dir / "meta_exif_iptc_xmp.jpg",
        "adv_jpeg": target_dir / "meta_adversarial.jpg",
        "meta_png": target_dir / "meta_xmp.png",
    }
    out["meta_jpeg"].write_bytes(meta_jpeg)
    out["adv_jpeg"].write_bytes(adv_jpeg)
    out["meta_png"].write_bytes(png_buf.getvalue())
    return out


def generate_fixtures(target_dir: Path = FIXTURE_DIR) -> dict[str, Path]:
    target_dir.mkdir(parents=True, exist_ok=True)
    ca_pem, chain_pem, leaf_key = _make_ca_and_leaf("GhostLens Test Root CA")
    other_ca_pem, _, _ = _make_ca_and_leaf("GhostLens Unrelated CA")

    buf = io.BytesIO()
    Image.frombytes("RGB", (32, 32), os.urandom(32 * 32 * 3)).save(buf, format="PNG")
    base_png = buf.getvalue()

    ai_manifest = {
        "title": "C:\\Users\\Alice\\secret_photo.png",
        "claim_generator": "SecretTool/1.2.3",
        "claim_generator_info": [{"name": "Alice Secret Tool", "version": "1.2.3"}],
        "assertions": [
            {
                "label": "c2pa.actions.v2",
                "data": {
                    "actions": [
                        {
                            "action": "c2pa.created",
                            "digitalSourceType": "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia",
                            "parameters": {
                                "prompt": "secret user prompt <script>alert(1)</script>",
                                "gps": "37.7749,-122.4194",
                            },
                        },
                        {"action": "c2pa.edited"},
                        {"action": "com.vendor.custom_action"},
                    ]
                },
            }
        ],
    }

    camera_manifest = {
        "title": "DSC_0001_secret.png",
        "assertions": [
            {
                "label": "c2pa.actions.v2",
                "data": {
                    "actions": [
                        {
                            "action": "c2pa.created",
                            "digitalSourceType": "http://cv.iptc.org/newscodes/digitalsourcetype/digitalCapture",
                        },
                        {"action": "c2pa.color_adjustments"},
                    ]
                },
            }
        ],
    }

    signed_ai = _sign_png(base_png, ai_manifest, chain_pem, leaf_key)
    signed_camera = _sign_png(base_png, camera_manifest, chain_pem, leaf_key)
    tampered = _tamper_pixels(signed_ai)
    corrupted = bytearray(signed_ai)
    corrupted[-10] ^= 0xFF
    remote = _sign_png(
        base_png,
        ai_manifest,
        chain_pem,
        leaf_key,
        remote_url="http://127.0.0.1:9/never-fetch.c2pa",
    )

    files = {
        "ca_pem": target_dir / "test_ca.pem",
        "other_ca_pem": target_dir / "other_ca.pem",
        "signed_ai": target_dir / "signed_ai.png",
        "signed_camera": target_dir / "signed_camera.png",
        "tampered": target_dir / "tampered.png",
        "corrupted": target_dir / "corrupted.png",
        "remote": target_dir / "remote.png",
        "unsigned": target_dir / "unsigned.png",
        "unsupported_txt": target_dir / "note.txt",
        "unsupported_webm": target_dir / "clip.webm",
    }
    files["ca_pem"].write_text(ca_pem, encoding="ascii")
    files["other_ca_pem"].write_text(other_ca_pem, encoding="ascii")
    files["signed_ai"].write_bytes(signed_ai)
    files["signed_camera"].write_bytes(signed_camera)
    files["tampered"].write_bytes(tampered)
    files["corrupted"].write_bytes(bytes(corrupted))
    files["remote"].write_bytes(remote)
    files["unsigned"].write_bytes(base_png)
    files["unsupported_txt"].write_text("plain text fixture", encoding="utf-8")
    files["unsupported_webm"].write_bytes(b"\x1a\x45\xdf\xa3" + b"\x00" * 32)
    files.update(_make_meta_fixtures(target_dir))
    return files


def _assert_evidence_contract(tc: unittest.TestCase, ev: dict) -> None:
    tc.assertEqual(set(ev.keys()), {"state", "ai", "actions", "metadata"})
    tc.assertIn(
        ev["state"],
        {"trusted", "untrusted", "invalid", "incomplete", "missing", "unsupported"},
    )
    tc.assertIsInstance(ev["ai"], bool)
    tc.assertIsInstance(ev["actions"], list)
    for act in ev["actions"]:
        tc.assertIsInstance(act, str)
        tc.assertIn(act, provenance.STANDARD_C2PA_ACTIONS)
    tc.assertIsInstance(ev["metadata"], dict)
    for k, v in ev["metadata"].items():
        tc.assertIsInstance(k, str)
        tc.assertIsInstance(v, str)
        tc.assertNotIn("<", v)
        tc.assertNotIn(">", v)

    serialized = json.dumps(ev)
    for forbidden in SENSITIVE_STRINGS:
        tc.assertNotIn(forbidden, serialized, f"Leaked forbidden token: {forbidden}")


class ProvenanceTests(unittest.TestCase):
    files: dict[str, Path]
    ca_pem: str
    other_ca_pem: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.files = generate_fixtures(FIXTURE_DIR)
        cls.ca_pem = cls.files["ca_pem"].read_text(encoding="ascii")
        cls.other_ca_pem = cls.files["other_ca_pem"].read_text(encoding="ascii")

    def test_signed_ai_untrusted_without_trust_list(self) -> None:
        ev = provenance.inspect(str(self.files["signed_ai"]), trust_anchors_pem="")
        _assert_evidence_contract(self, ev)
        self.assertEqual(ev["state"], "untrusted")
        self.assertTrue(ev["ai"])
        self.assertEqual(ev["actions"], ["c2pa.created", "c2pa.edited"])
        self.assertEqual(ev["metadata"]["trust_list"], "none")
        self.assertEqual(ev["metadata"]["verification_mode"], "offline")
        self.assertEqual(ev["metadata"]["ocsp_status"], "skipped_offline")
        self.assertEqual(
            ev["metadata"]["digital_source_type"], "trainedAlgorithmicMedia"
        )
        self.assertEqual(ev["metadata"]["signature_alg"], "es256")

    def test_signed_ai_trusted_with_local_ca(self) -> None:
        ev = provenance.inspect(
            str(self.files["signed_ai"]), trust_anchors_pem=self.ca_pem
        )
        _assert_evidence_contract(self, ev)
        self.assertEqual(ev["state"], "trusted")
        self.assertTrue(ev["ai"])
        self.assertEqual(ev["actions"], ["c2pa.created", "c2pa.edited"])
        self.assertEqual(ev["metadata"]["trust_list"], "local_pem")

    def test_signed_ai_untrusted_with_wrong_ca(self) -> None:
        ev = provenance.inspect(
            str(self.files["signed_ai"]), trust_anchors_pem=self.other_ca_pem
        )
        _assert_evidence_contract(self, ev)
        self.assertEqual(ev["state"], "untrusted")
        self.assertTrue(ev["ai"])

    def test_signed_ai_rejects_url_in_trust_anchors_pem(self) -> None:
        ev = provenance.inspect(
            str(self.files["signed_ai"]),
            trust_anchors_pem="https://example.com/should-never-be-fetched.pem",
        )
        _assert_evidence_contract(self, ev)
        self.assertEqual(ev["state"], "untrusted")
        self.assertEqual(ev["metadata"]["trust_list"], "none")

    def test_signed_camera_not_ai(self) -> None:
        ev = provenance.inspect(
            str(self.files["signed_camera"]), trust_anchors_pem=self.ca_pem
        )
        _assert_evidence_contract(self, ev)
        self.assertEqual(ev["state"], "trusted")
        self.assertFalse(ev["ai"])
        self.assertEqual(ev["actions"], ["c2pa.created", "c2pa.color_adjustments"])
        self.assertEqual(ev["metadata"]["digital_source_type"], "digitalCapture")

    def test_tampered_is_invalid(self) -> None:
        ev = provenance.inspect(
            str(self.files["tampered"]), trust_anchors_pem=self.ca_pem
        )
        _assert_evidence_contract(self, ev)
        self.assertEqual(ev["state"], "invalid")
        self.assertIn(
            "assertion.dataHash.mismatch", ev["metadata"].get("failure_codes", "")
        )

    def test_corrupted_is_invalid(self) -> None:
        ev = provenance.inspect(
            str(self.files["corrupted"]), trust_anchors_pem=self.ca_pem
        )
        _assert_evidence_contract(self, ev)
        self.assertEqual(ev["state"], "invalid")

    def test_remote_manifest_is_incomplete_without_fetch(self) -> None:
        ev = provenance.inspect(
            str(self.files["remote"]), trust_anchors_pem=self.ca_pem
        )
        _assert_evidence_contract(self, ev)
        self.assertEqual(ev["state"], "incomplete")
        self.assertEqual(ev["metadata"].get("remote_manifest"), "not_fetched_offline")

    def test_unsigned_is_missing(self) -> None:
        ev = provenance.inspect(
            str(self.files["unsigned"]), trust_anchors_pem=self.ca_pem
        )
        _assert_evidence_contract(self, ev)
        self.assertEqual(ev["state"], "missing")

    def test_unsupported_formats(self) -> None:
        for key in ("unsupported_txt", "unsupported_webm"):
            ev = provenance.inspect(str(self.files[key]), trust_anchors_pem=self.ca_pem)
            _assert_evidence_contract(self, ev)
            self.assertEqual(ev["state"], "unsupported")

    def test_missing_file_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            provenance.inspect(str(FIXTURE_DIR / "does_not_exist.png"))

    def test_vendored_trust_lists_loaded_by_default_and_match_dist(self) -> None:
        web_trust = REPO_ROOT / "web" / "public" / "trust"
        dist_trust = REPO_ROOT / "dist" / "GhostLens" / "trust"
        for name, expected_count in (
            ("C2PA-TRUST-LIST.pem", 34),
            ("C2PA-TSA-TRUST-LIST.pem", 24),
        ):
            wp = web_trust / name
            dp = dist_trust / name
            self.assertTrue(wp.is_file(), f"Missing {wp}")
            self.assertTrue(dp.is_file(), f"Missing {dp}")
            self.assertEqual(
                wp.read_bytes(),
                dp.read_bytes(),
                f"{name} mismatch between web and dist",
            )
            extracted = provenance._load_local_pem(wp)
            self.assertEqual(
                extracted.count("-----BEGIN CERTIFICATE-----"), expected_count
            )

        # Default call (no trust args) loads vendored official PEMs locally.
        ev = provenance.inspect(str(self.files["signed_ai"]))
        _assert_evidence_contract(self, ev)
        self.assertEqual(ev["state"], "untrusted")
        self.assertEqual(ev["metadata"]["trust_list"], "local_pem")
        # Also verify explicit path to dist/GhostLens/trust works identically.
        ev_dist = provenance.inspect(
            str(self.files["signed_ai"]),
            trust_anchors_path=dist_trust / "C2PA-TRUST-LIST.pem",
        )
        _assert_evidence_contract(self, ev_dist)
        self.assertEqual(ev_dist["state"], "untrusted")
        self.assertEqual(ev_dist["metadata"]["trust_list"], "local_pem")

    def test_unsigned_exif_iptc_xmp_allowlist_and_privacy(self) -> None:
        ev = provenance.inspect(str(self.files["meta_jpeg"]), trust_anchors_pem="")
        _assert_evidence_contract(self, ev)
        self.assertEqual(ev["state"], "missing")
        self.assertFalse(ev["ai"])  # unsigned XMP must NEVER flip ai flag
        md = ev["metadata"]
        self.assertEqual(md["unsigned_metadata"], "exif,iptc,xmp")
        self.assertEqual(md["exif_make"], "Nikon")
        self.assertEqual(md["exif_model"], "Canon EOS R5")
        self.assertEqual(md["exif_orientation"], "6")
        self.assertEqual(md["exif_software"], "Adobe Photoshop 25.12")
        self.assertEqual(md["exif_exposure_time"], "1/250s")
        self.assertEqual(md["exif_f_number"], "f/2.8")
        self.assertEqual(md["exif_exposure_program"], "aperture_priority")
        self.assertEqual(md["exif_iso"], "400")
        self.assertEqual(md["exif_datetime_original"], "2025-03-15T14:30:22")
        self.assertEqual(md["exif_metering_mode"], "pattern")
        self.assertEqual(md["exif_flash"], "did_not_fire")
        self.assertEqual(md["exif_focal_length"], "50mm")
        self.assertEqual(md["exif_color_space"], "srgb")
        self.assertEqual(md["exif_exposure_mode"], "manual")
        self.assertEqual(md["exif_white_balance"], "auto")
        self.assertEqual(md["exif_focal_length_35mm"], "50mm")
        self.assertEqual(md["exif_scene_capture_type"], "standard")
        self.assertEqual(md["exif_lens_make"], "Canon")
        self.assertEqual(md["iptc_date_created"], "2025-03-15")
        self.assertEqual(md["iptc_originating_program"], "Adobe Lightroom Classic 13.2")
        self.assertEqual(md["iptc_digital_source_type"], "trainedAlgorithmicMedia")
        self.assertEqual(md["xmp_creator_tool"], "GIMP 2.10.38")

    def test_adversarial_unsigned_metadata_dropped(self) -> None:
        ev = provenance.inspect(str(self.files["adv_jpeg"]), trust_anchors_pem="")
        _assert_evidence_contract(self, ev)
        self.assertEqual(ev["state"], "missing")
        self.assertFalse(ev["ai"])
        md = ev["metadata"]
        for forbidden_key in (
            "exif_make",
            "exif_model",
            "exif_software",
            "xmp_creator_tool",
            "iptc_digital_source_type",
            "unsigned_metadata",
        ):
            self.assertNotIn(forbidden_key, md)

    def test_png_xmp_metadata_safe_without_flipping_ai(self) -> None:
        ev = provenance.inspect(str(self.files["meta_png"]), trust_anchors_pem="")
        _assert_evidence_contract(self, ev)
        self.assertEqual(ev["state"], "missing")
        self.assertFalse(ev["ai"])
        self.assertEqual(
            ev["metadata"]["iptc_digital_source_type"], "trainedAlgorithmicMedia"
        )
        self.assertEqual(ev["metadata"]["xmp_creator_tool"], "GIMP 2.10.38")

    def test_default_export_signature_writes_baseline(self) -> None:
        # Default call with only path: str works cleanly and writes baseline for browser parity test.
        baseline = {
            "signed_ai_default_trust": provenance.inspect(str(self.files["signed_ai"])),
            "signed_ai_no_trust": provenance.inspect(
                str(self.files["signed_ai"]), trust_anchors_pem=""
            ),
            "signed_ai_trusted": provenance.inspect(
                str(self.files["signed_ai"]), trust_anchors_pem=self.ca_pem
            ),
            "signed_ai_wrong_ca": provenance.inspect(
                str(self.files["signed_ai"]), trust_anchors_pem=self.other_ca_pem
            ),
            "signed_camera_trusted": provenance.inspect(
                str(self.files["signed_camera"]), trust_anchors_pem=self.ca_pem
            ),
            "tampered": provenance.inspect(
                str(self.files["tampered"]), trust_anchors_pem=self.ca_pem
            ),
            "corrupted": provenance.inspect(
                str(self.files["corrupted"]), trust_anchors_pem=self.ca_pem
            ),
            "remote": provenance.inspect(
                str(self.files["remote"]), trust_anchors_pem=self.ca_pem
            ),
            "unsigned": provenance.inspect(
                str(self.files["unsigned"]), trust_anchors_pem=self.ca_pem
            ),
            "unsupported_txt": provenance.inspect(
                str(self.files["unsupported_txt"]), trust_anchors_pem=self.ca_pem
            ),
            "unsupported_webm": provenance.inspect(
                str(self.files["unsupported_webm"]), trust_anchors_pem=self.ca_pem
            ),
            "meta_jpeg": provenance.inspect(
                str(self.files["meta_jpeg"]), trust_anchors_pem=""
            ),
            "adv_jpeg": provenance.inspect(
                str(self.files["adv_jpeg"]), trust_anchors_pem=""
            ),
        }
        # Confirm single-arg inspect(path) returns valid Evidence dict
        single_arg = provenance.inspect(str(self.files["unsigned"]))
        _assert_evidence_contract(self, single_arg)
        self.assertEqual(single_arg["state"], "missing")
        (FIXTURE_DIR / "python_baseline.json").write_text(
            json.dumps(baseline, indent=2), encoding="utf-8"
        )


if __name__ == "__main__":
    unittest.main()
