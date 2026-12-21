# Content Credentials (C2PA) in GhostLens

GhostLens verifies C2PA Content Credentials **locally and offline** on both web (`web/provenance.ts`) and desktop (`desktop/provenance.py`).

## Libraries

- **Python / Desktop:** official `c2pa-python` (`0.39.2`, wrapping `c2pa-rs` `0.92.9`) + `Pillow` (`13.0.0`) for header-only unsigned EXIF/IPTC/XMP extraction.
- **Browser / Web:** official `@contentauth/c2pa-web` (`0.17.5`, WASM runtime loaded locally via Vite asset URL; no CDN) + `exifr` (`7.1.3`) for bounded unsigned EXIF/IPTC/XMP extraction.

## Shared Evidence Contract

Both `inspect(file: File, options?: InspectOptions): Promise<Evidence>` and `inspect(path: str, ...) -> dict` return the identical shape:

```json
{
  "state": "trusted | untrusted | invalid | incomplete | missing | unsupported",
  "ai": true,
  "actions": ["c2pa.created"],
  "metadata": {
    "verification_mode": "offline",
    "trust_list": "local_pem"
  }
}
```

### State Meanings (Honest Offline Semantics)

| State | Meaning |
|---|---|
| `trusted` | Embedded manifest is cryptographically valid **and** chains to a locally loaded PEM trust anchor (`C2PA-TRUST-LIST.pem`). |
| `untrusted` | Embedded manifest is structurally and cryptographically valid, **but** no local trust list is loaded or the signer does not chain to the local trust list. |
| `invalid` | Manifest failed integrity/signature/hash verification (e.g., `assertion.dataHash.mismatch`, revoked cert, corrupt manifest, malformed container). |
| `incomplete` | Asset references a remote manifest (not fetched offline) or required manifest/ingredient data is missing. |
| `missing` | Supported container format parsed cleanly with no C2PA manifest present. |
| `unsupported` | File container/MIME type is not supported by the C2PA reader (e.g., plain text, WebM). |

## Offline & No-Network Guarantees

Both implementations explicitly pass an isolated context with:

- `verify.remote_manifest_fetch = false` (remote manifests are never fetched and return `incomplete`)
- `verify.ocsp_fetch = false` (live revocation checks are never performed; status is recorded honestly as `skipped_offline` or `offline_unchecked`)
- `verify.verify_after_reading = true`
- `verify.verify_trust = true`
- `trust.anchors[]` tagged with `trust_kind: "manifest"` and `trust_kind: "tsa"` (matching `c2pa-rs` 0.91+/0.92+ settings schema)
- Local PEM certificate blocks only (never `https://` URLs)

No external URLs, thumbnails, icons, ingredient links, or verification portals are dereferenced or rendered.

## Vendored Official Trust Lists

The official C2PA Conformance Program trust lists are vendored locally for offline verification and loaded by default on both web and Python:

- **Source:** `https://github.com/c2pa-org/conformance-public` (Coalition for Content Provenance and Authenticity)
- **Immutable git revision:** `4b9e12b7b9c80d9c855b1c02d9ea60a07f17b22a` (commit timestamp: `2026-12-20T17:42:27Z`)
- **Fetched date:** `2026-12-21`
- **License:** Creative Commons Attribution 4.0 International (**CC BY 4.0**), `https://creativecommons.org/licenses/by/4.0/` — redistribution permitted with attribution.
- **Modifications:** None (verbatim copies). At runtime only `-----BEGIN CERTIFICATE-----` ... `-----END CERTIFICATE-----` blocks are extracted.

| File | Certs | Size (bytes) | SHA-256 |
|---|---:|---:|---|
| `C2PA-TRUST-LIST.pem` | 34 | 42338 | `62673a9e68e30f953eda65b4171e980ee111e1f12385989b1230fdfe787bfae8` |
| `C2PA-TSA-TRUST-LIST.pem` | 24 | 31060 | `eca8347ee71e31d226e00c85b15aca356116fefe6c26ed8c0ee1f954115b1990` |

### Loading Locations & Caller Isolation

- **Web:** fetches same-origin `./trust/C2PA-TRUST-LIST.pem` and `./trust/C2PA-TSA-TRUST-LIST.pem` once (vendored in `web/public/trust/`, copied to `dist/GhostLens/trust/` on build).
- **Python / Desktop:** resolves `web/public/trust/`, then `dist/GhostLens/trust/` (for packaged desktop installs without `web/`), then `<module>/trust/`. Overridable via `GHOSTLENS_TRUST_LIST_PATH` / `GHOSTLENS_TSA_TRUST_LIST_PATH`.
- **Explicit override isolation:** when a caller passes `trust_anchors_pem` / `trust_anchors_path` (Python) or `trustAnchorsPem` (web) without explicit TSA anchors, the default trust lists are **not** mixed in. When a trust file is absent or overridden to empty, valid signatures report honestly as `state: "untrusted"` and `metadata.trust_list: "none"`.

## Privacy & Metadata Allowlist

### Signed C2PA Fields

C2PA manifests can contain personal names, emails, device identifiers, titles, file paths, GPS/EXIF coordinates, free-text descriptions, generative prompts, and arbitrary markup. GhostLens **drops all free-text and identity fields** and extracts only:

- **`actions`**: deduplicated codes strictly matched against the standard C2PA action registry (e.g., `c2pa.created`, `c2pa.edited`, `c2pa.color_adjustments`, `c2pa.transcoded`, `c2pa.watermarked`). Custom vendor actions are excluded.
- **`ai`**: `true` only when an active manifest action carries an IPTC AI/synthetic `digitalSourceType` (`trainedAlgorithmicMedia`, `compositeWithTrainedAlgorithmicMedia`, `trainedAlgorithmicData`, or `algorithmicMedia`).
- **`metadata`**: strictly allowlisted technical strings only (`format`, `verification_mode`, `trust_list`, `ocsp_status`, `remote_manifest`, `validation_state`, `spec_version`, `claim_version`, `signature_alg`, `signed_at`, `digital_source_type`, `manifest_count`, `assertion_count`, `ingredient_count`, `failure_codes`, `c2pa_rs_version`, `error_code`).

### Unsigned EXIF / IPTC / XMP Technical Metadata

Unsigned camera/software/technical metadata is extracted locally from image headers only (`exifr` with bounded 512 KB chunk reads on web; Pillow header-only parsing with `<!DOCTYPE`/`<!ENTITY` rejection and 256 KB XMP cap on Python).

- **Honesty invariant:** unsigned metadata is strictly prefixed (`exif_`, `iptc_`, `xmp_`) with `metadata.unsigned_metadata` listing contributing families (e.g., `exif,iptc,xmp`). It **never** changes `state` or `ai`.
- **No arbitrary or private strings:** GPS, artist/author/owner/byline, copyright/credit, serial numbers, unique IDs, comments, descriptions, titles, headlines, keywords, locations, `MakerNote`, `UserComment`, prompts, paths, URLs, emails, and markup are never emitted.
- **Canonicalized string allowlists:**
  - `exif_make`, `exif_lens_make`: exact canonical match against known camera/lens manufacturer aliases only.
  - `exif_model`: strictly anchored camera/phone model regex reconstructed from canonical tokens only.
  - `exif_software`, `iptc_originating_program`, `xmp_creator_tool`: canonical match against known imaging/editing/AI software names plus optional numeric version (`\d+(?:\.\d+){0,3}`); trailing OS/user/comment suffixes are dropped.
  - `iptc_digital_source_type`: strictly matched against the allowlisted IPTC `digitalSourceType` tokens (`Iptc4xmpExt:DigitalSourceType`).
- **Numeric / closed-enum technical fields:** `exif_orientation`, `exif_exposure_time`, `exif_f_number`, `exif_iso`, `exif_focal_length`, `exif_focal_length_35mm`, `exif_exposure_program`, `exif_metering_mode`, `exif_flash`, `exif_white_balance`, `exif_exposure_mode`, `exif_scene_capture_type`, `exif_color_space`, `exif_datetime_original`, `iptc_date_created`.

## Limitations

- **Offline revocation:** without live OCSP/CRL access, certificate revocation cannot be verified in real time unless revocation status is embedded inside the manifest. GhostLens discloses this via `metadata.ocsp_status`.
- **Missing credentials:** absence of Content Credentials (`missing`) does not imply media is authentic or AI-generated; social platforms and re-encoders routinely strip manifests.
- **Unsigned metadata:** EXIF/IPTC/XMP fields are unauthenticated and easily edited or stripped; treat them strictly as informational hints.
- **Trust list freshness:** vendored trust PEMs reflect commit `4b9e12b7b9c80d9c855b1c02d9ea60a07f17b22a` (`2026-12-20`). Newly issued roots added later will report `untrusted` until the vendored PEMs are audited and refreshed.
