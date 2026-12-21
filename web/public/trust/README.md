# Local Trust List Assets

GhostLens verifies C2PA Content Credentials strictly **offline**. It never fetches trust lists, remote manifests, or OCSP responses from the internet at runtime.

## Vendored Official Trust Lists

| File | Source Path | Certs | Size (bytes) | SHA-256 |
|---|---|---:|---:|---|
| `C2PA-TRUST-LIST.pem` | `trust-list/C2PA-TRUST-LIST.pem` | 34 | 42338 | `62673a9e68e30f953eda65b4171e980ee111e1f12385989b1230fdfe787bfae8` |
| `C2PA-TSA-TRUST-LIST.pem` | `trust-list/C2PA-TSA-TRUST-LIST.pem` | 24 | 31060 | `eca8347ee71e31d226e00c85b15aca356116fefe6c26ed8c0ee1f954115b1990` |

## Provenance, License & Attribution

- **Source repository:** `https://github.com/c2pa-org/conformance-public` (C2PA Conformance Program Public Repository, Coalition for Content Provenance and Authenticity)
- **Immutable git revision:** `4b9e12b7b9c80d9c855b1c02d9ea60a07f17b22a` (commit timestamp: `2026-12-20T17:42:27Z`)
- **Fetched date:** `2026-12-21`
- **License:** Creative Commons Attribution 4.0 International (**CC BY 4.0**) — `https://creativecommons.org/licenses/by/4.0/`
- **Attribution:** C2PA Trust List and C2PA TSA Trust List © Coalition for Content Provenance and Authenticity (C2PA), redistributed verbatim without modification from `c2pa-org/conformance-public` at commit `4b9e12b7b9c80d9c855b1c02d9ea60a07f17b22a` under CC BY 4.0.
- **Modifications:** None (verbatim byte-for-byte copies). At runtime, GhostLens extracts only well-formed PEM certificate blocks (`-----BEGIN CERTIFICATE-----` ... `-----END CERTIFICATE-----`).

## Runtime Locations & Rules

- **Repo & web build:** `web/public/trust/` (served same-origin at `./trust/C2PA-TRUST-LIST.pem` and `./trust/C2PA-TSA-TRUST-LIST.pem`).
- **Desktop package:** `dist/GhostLens/trust/` (Python checks `web/public/trust/`, `dist/GhostLens/trust/`, and `<module>/trust/` in order).
- Do **not** configure external URLs or runtime downloads.
- If a caller explicitly passes empty/custom trust anchors, GhostLens does **not** mix in the default trust lists.
- Maintain attribution, immutable commit SHA, SHA-256 hashes, and refresh dates when updating vendored trust lists.
