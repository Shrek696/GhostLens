/**
 * Offline C2PA provenance inspection for GhostLens web/browser.
 *
 * Guarantees:
 * - Uses official @contentauth/c2pa-web WASM runtime bundled locally (no CDN).
 * - No network requests for manifests or revocation:
 *   verify.remoteManifestFetch = false, verify.ocspFetch = false.
 * - Local PEM certificate blocks only (never URLs) passed to Context.
 *   When no local trust list is present, valid signatures report honestly as 'untrusted'.
 * - Strict allowlist for standard C2PA action codes and purely technical metadata
 *   (no names, issuer/subject text, titles, GPS, paths, URLs, prompts, or markup).
 * - Optional unsigned EXIF/IPTC/XMP technical metadata extracted locally via
 *   exifr with strict privacy allowlists (never alters C2PA state or ai flag).
 */

import { Context, Reader, createC2pa, type C2pa } from '@contentauth/c2pa-web'
import wasmSrc from '@contentauth/c2pa-web/resources/c2pa.wasm?url'
import { parse as parseExif } from 'exifr'

export type ProvenanceState =
  'trusted' | 'untrusted' | 'invalid' | 'incomplete' | 'missing' | 'unsupported'

export interface Evidence {
  state: ProvenanceState
  ai: boolean
  actions: string[]
  metadata: Record<string, string>
}

export interface InspectOptions {
  /** Local PEM certificate string(s) only. Non-PEM values / URLs are ignored. */
  trustAnchorsPem?: string
  /** Optional local TSA PEM certificate string(s) only. */
  tsaTrustAnchorsPem?: string
  /** Whether to try loading same-origin `./trust/C2PA-TRUST-LIST.pem` once (default true). */
  loadLocalTrustList?: boolean
}

const STANDARD_C2PA_ACTIONS = new Set<string>([
  'c2pa.color_adjustments',
  'c2pa.converted',
  'c2pa.copied',
  'c2pa.created',
  'c2pa.cropped',
  'c2pa.deleted',
  'c2pa.drawing',
  'c2pa.edited',
  'c2pa.edited.metadata',
  'c2pa.filtered',
  'c2pa.managed',
  'c2pa.opened',
  'c2pa.orientation',
  'c2pa.placed',
  'c2pa.published',
  'c2pa.redacted',
  'c2pa.removed_background',
  'c2pa.repackaged',
  'c2pa.resized',
  'c2pa.transcoded',
  'c2pa.unknown',
  'c2pa.watermarked',
  'c2pa.watermarked.bound',
  'c2pa.watermarked.unbound',
])

const ALLOWLISTED_DIGITAL_SOURCE_TYPES = new Set<string>([
  'algorithmicallyEnhanced',
  'algorithmicMedia',
  'composite',
  'compositeCapture',
  'compositeSynthetic',
  'compositeWithTrainedAlgorithmicMedia',
  'computationalCapture',
  'dataDrivenMedia',
  'digitalCapture',
  'digitalCreation',
  'empty',
  'humanEdits',
  'negativeFilm',
  'positiveFilm',
  'print',
  'screenCapture',
  'trainedAlgorithmicData',
  'trainedAlgorithmicMedia',
  'virtualRecording',
])

const AI_DIGITAL_SOURCE_TYPES = new Set<string>([
  'algorithmicMedia',
  'compositeWithTrainedAlgorithmicMedia',
  'trainedAlgorithmicData',
  'trainedAlgorithmicMedia',
])

const ALLOWLISTED_SIG_ALGS = new Set<string>([
  'es256',
  'es384',
  'es512',
  'ps256',
  'ps384',
  'ps512',
  'ed25519',
  'rs256',
  'rs384',
  'rs512',
])

const EXTENSION_TO_MIME: Record<string, string> = {
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  webp: 'image/webp',
  avif: 'image/avif',
  heic: 'image/heic',
  heif: 'image/heif',
  gif: 'image/gif',
  tif: 'image/tiff',
  tiff: 'image/tiff',
  jxl: 'image/jxl',
  svg: 'image/svg+xml',
  dng: 'image/dng',
  mp4: 'video/mp4',
  m4v: 'video/mp4',
  mov: 'video/quicktime',
  avi: 'video/x-msvideo',
  m4a: 'audio/mp4',
  mp3: 'audio/mpeg',
  wav: 'audio/wav',
  flac: 'audio/flac',
  pdf: 'application/pdf',
  c2pa: 'application/c2pa',
}

const SUPPORTED_MIMES = new Set<string>([
  'image/jpeg',
  'image/png',
  'image/webp',
  'image/avif',
  'image/heic',
  'image/heif',
  'image/gif',
  'image/tiff',
  'image/jxl',
  'image/svg+xml',
  'image/dng',
  'image/x-adobe-dng',
  'image/x-webp',
  'image/x-sony-arw',
  'image/x-nikon-nef',
  'video/mp4',
  'video/x-m4v',
  'video/quicktime',
  'video/avi',
  'video/msvideo',
  'video/x-msvideo',
  'audio/mp4',
  'audio/mpeg',
  'audio/mpeg3',
  'audio/mp3',
  'audio/x-mp3',
  'audio/wav',
  'audio/wave',
  'audio/x-wav',
  'audio/vnd.wave',
  'audio/flac',
  'application/mp4',
  'application/pdf',
  'application/c2pa',
  'application/x-c2pa-manifest-store',
  'application/svg+xml',
])

const INCOMPLETE_FAILURE_CODES = new Set<string>([
  'remoteManifest.fetchFailed',
  'ingredient.manifest.missing',
  'claimSignature.missing',
  'assertion.hashedURI.missing',
])

const ALLOWLISTED_MAKES: Record<string, string> = {
  apple: 'Apple',
  canon: 'Canon',
  'canon inc': 'Canon',
  'canon inc.': 'Canon',
  nikon: 'Nikon',
  'nikon corporation': 'Nikon',
  sony: 'Sony',
  'sony corporation': 'Sony',
  fujifilm: 'Fujifilm',
  'fuji photo film': 'Fujifilm',
  'fuji photo film co., ltd.': 'Fujifilm',
  panasonic: 'Panasonic',
  'panasonic corporation': 'Panasonic',
  olympus: 'Olympus',
  'olympus corporation': 'Olympus',
  'olympus imaging corp.': 'Olympus',
  'olympus imaging corp': 'Olympus',
  'om digital solutions': 'OM Digital Solutions',
  leica: 'Leica',
  'leica camera ag': 'Leica',
  pentax: 'Pentax',
  ricoh: 'Ricoh',
  'ricoh imaging': 'Ricoh',
  'ricoh imaging company, ltd.': 'Ricoh',
  sigma: 'Sigma',
  hasselblad: 'Hasselblad',
  'phase one': 'Phase One',
  gopro: 'GoPro',
  dji: 'DJI',
  samsung: 'Samsung',
  'samsung electronics': 'Samsung',
  google: 'Google',
  xiaomi: 'Xiaomi',
  oneplus: 'OnePlus',
  huawei: 'Huawei',
  motorola: 'Motorola',
  nothing: 'Nothing',
  nokia: 'Nokia',
  lg: 'LG',
  'lg electronics': 'LG',
  'blackmagic design': 'Blackmagic Design',
  arri: 'ARRI',
  red: 'RED',
  'red digital cinema': 'RED',
  kodak: 'Kodak',
  'eastman kodak': 'Kodak',
  'eastman kodak company': 'Kodak',
  epson: 'Epson',
  casio: 'Casio',
  zeiss: 'Zeiss',
  'carl zeiss': 'Zeiss',
  tamron: 'Tamron',
  samyang: 'Samyang',
  tokina: 'Tokina',
  viltrox: 'Viltrox',
  voigtlander: 'Voigtlander',
  polaroid: 'Polaroid',
  insta360: 'Insta360',
}

const CAMERA_MODEL_PATTERNS: Array<[RegExp, string]> = [
  [/^(?:canon\s+)?(eos(?:\s+[a-z0-9]+){1,3}|powershot\s+[a-z0-9]+(?:\s+mark\s+[ivx0-9]+)?)$/i, 'Canon'],
  [
    /^(?:nikon\s+)?(z\s*[0-9]+(?:\s*(?:fc|f|ii|iii))?|d[0-9]{1,4}[a-z]?|coolpix\s+[a-z0-9]+)$/i,
    'Nikon',
  ],
  [/^(?:sony\s+)?(ilce-[a-z0-9]+|ilme-[a-z0-9]+|dsc-[a-z0-9]+|zv-[a-z0-9]+)$/i, 'Sony'],
  [
    /^(?:fujifilm\s+)?(x-[a-z0-9]+(?:\s+(?:ii|iii|iv|v))?|gfx\s*[0-9]+[a-z0-9]*(?:\s+ii)?)$/i,
    'Fujifilm',
  ],
  [/^(?:panasonic\s+)?((?:dc|dmc)-[a-z0-9]+|lumix\s+[a-z0-9]+)$/i, 'Panasonic'],
  [
    /^(?:olympus\s+|om\s+digital\s+solutions\s+)?(om-[0-9]+(?:\s+mark\s+[ivx]+)?|e-m[0-9]+(?:\s+mark\s+[ivx]+)?|e-p[0-9]+|tg-[0-9]+)$/i,
    '',
  ],
  [/^(?:leica\s+)?(m[0-9]+(?:\s+[a-z])?|q[0-9]+(?:\s+[a-z])?|sl[0-9]+(?:-s)?)$/i, 'Leica'],
  [/^(iphone\s+[0-9]{1,2}(?:\s+(?:pro(?:\s+max)?|plus|mini|se|e|air))?)$/i, ''],
  [/^(pixel\s+[0-9]{1,2}(?:\s+(?:pro(?:\s+(?:xl|fold))?|a|fold))?)$/i, ''],
  [/^(galaxy\s+[a-z][0-9]{1,2}(?:\s+(?:ultra|plus|fe|fold|flip|\+|5g))?)$/i, ''],
  [/^(sm-[a-z0-9]{4,8})$/i, ''],
  [/^(hero[0-9]{1,2}(?:\s+black)?)$/i, 'GoPro'],
  [/^(?:dji\s+)?((?:mavic|mini|air|avata|osmo)\s+[0-9][a-z0-9]*(?:\s+(?:pro|cine|plus|se))?)$/i, 'DJI'],
  [/^(?:hasselblad\s+)?(x[12]d(?:\s+ii)?(?:\s+100c)?)$/i, 'Hasselblad'],
]

const ALLOWLISTED_SOFTWARE: Array<[string, boolean]> = [
  ['Adobe Photoshop Lightroom Classic', false],
  ['Adobe Photoshop Lightroom', false],
  ['Adobe Lightroom Classic', false],
  ['Adobe Lightroom', false],
  ['Adobe Camera Raw', false],
  ['Adobe Premiere Pro', false],
  ['Adobe After Effects', false],
  ['Adobe Illustrator', false],
  ['Adobe Photoshop', false],
  ['Adobe Firefly', false],
  ['Apple Photos', false],
  ['Google Photos', false],
  ['Capture One', false],
  ['RawTherapee', false],
  ['Affinity Photo', false],
  ['DxO PhotoLab', false],
  ['Luminar Neo', false],
  ['ON1 Photo RAW', false],
  ['DaVinci Resolve', false],
  ['Stable Diffusion', false],
  ['AUTOMATIC1111', false],
  ['ImageMagick', false],
  ['Darktable', false],
  ['Snapseed', false],
  ['ExifTool', false],
  ['Midjourney', false],
  ['ComfyUI', false],
  ['Blender', false],
  ['FFmpeg', false],
  ['Pillow', false],
  ['DALL-E', false],
  ['Canva', false],
  ['Figma', false],
  ['Krita', false],
  ['GIMP', false],
  ['iPadOS', true],
  ['Android', true],
  ['Windows', true],
  ['macOS', true],
  ['iOS', true],
]

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

const SOFTWARE_PATTERNS: Array<[RegExp, string, boolean]> = ALLOWLISTED_SOFTWARE.map(
  ([name, requireVersion]) => [
    new RegExp(
      `^${escapeRegExp(name)}(?:[\\s/_-]*v?(\\d+(?:\\.\\d+){0,3}))?(?=$|[\\s,;()\\[\\]/])`,
      'i',
    ),
    name,
    requireVersion,
  ],
)

const EXPOSURE_PROGRAM_MAP: Record<number, string> = {
  0: 'not_defined',
  1: 'manual',
  2: 'normal_program',
  3: 'aperture_priority',
  4: 'shutter_priority',
  5: 'creative_program',
  6: 'action_program',
  7: 'portrait_mode',
  8: 'landscape_mode',
}

const METERING_MODE_MAP: Record<number, string> = {
  0: 'unknown',
  1: 'average',
  2: 'center_weighted_average',
  3: 'spot',
  4: 'multi_spot',
  5: 'pattern',
  6: 'partial',
  255: 'other',
}

const WHITE_BALANCE_MAP: Record<number, string> = { 0: 'auto', 1: 'manual' }
const EXPOSURE_MODE_MAP: Record<number, string> = { 0: 'auto', 1: 'manual', 2: 'auto_bracket' }
const SCENE_CAPTURE_MAP: Record<number, string> = {
  0: 'standard',
  1: 'landscape',
  2: 'portrait',
  3: 'night_scene',
}
const COLOR_SPACE_MAP: Record<number, string> = {
  1: 'srgb',
  2: 'adobe_rgb',
  65535: 'uncalibrated',
}

const EXIF_DT_RE = /^(\d{4})[:\-](\d{2})[:\-](\d{2})[T ](\d{2}):(\d{2}):(\d{2})(Z|[+-]\d{2}:\d{2})?$/
const IPTC_DATE_RE = /^(\d{4})-?(\d{2})-?(\d{2})$/
const MODEL_TOKEN_UPPER = new Set([
  'EOS',
  'ILCE',
  'ILME',
  'DSC',
  'ZV',
  'GFX',
  'DC',
  'DMC',
  'OM',
  'SM',
  'II',
  'III',
  'IV',
  'V',
  'SE',
  'XL',
  'FE',
  '5G',
  'FC',
])
const MODEL_TOKEN_CANONICAL: Record<string, string> = {
  iphone: 'iPhone',
  pixel: 'Pixel',
  galaxy: 'Galaxy',
  powershot: 'PowerShot',
  coolpix: 'COOLPIX',
  lumix: 'LUMIX',
  mark: 'Mark',
  pro: 'Pro',
  max: 'Max',
  plus: 'Plus',
  mini: 'Mini',
  air: 'Air',
  ultra: 'Ultra',
  fold: 'Fold',
  flip: 'Flip',
  black: 'Black',
  cine: 'Cine',
  hero: 'HERO',
  mavic: 'Mavic',
  avata: 'Avata',
  osmo: 'Osmo',
}
const EXIFR_IMAGE_MIMES = new Set<string>([
  'image/jpeg',
  'image/png',
  'image/webp',
  'image/tiff',
  'image/gif',
  'image/avif',
  'image/heic',
  'image/heif',
])

const MIME_RE = /^[a-z0-9.+-]+\/[a-z0-9.+-]+$/
const SEMVER_RE = /^\d+\.\d+(?:\.\d+)?$/
const ISO_UTC_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})$/
const CODE_RE = /^[A-Za-z0-9._-]+$/
const PEM_CERT_BLOCK_RE =
  /-----BEGIN CERTIFICATE-----[\r\n]+[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----/g

let c2paPromise: Promise<C2pa> | null = null
let localTrustPromise: Promise<string> | null = null
let localTsaTrustPromise: Promise<string> | null = null

function getC2pa(): Promise<C2pa> {
  if (!c2paPromise) {
    c2paPromise = createC2pa({ wasmSrc }).catch((err) => {
      c2paPromise = null
      throw err
    })
  }
  return c2paPromise
}

export function disposeProvenance(): void {
  const current = c2paPromise
  c2paPromise = null
  if (current) {
    void current.then((instance) => instance.dispose()).catch(() => {})
  }
}

function extractPemCerts(text: string | undefined | null): string {
  if (!text) return ''
  const matches = text.match(PEM_CERT_BLOCK_RE)
  if (!matches || matches.length === 0) return ''
  return matches.map((block) => block.trim()).join('\n')
}

async function fetchSameOriginPem(relativePath: string): Promise<string> {
  if (typeof window === 'undefined' || typeof fetch === 'undefined') {
    return ''
  }
  try {
    const resolved = new URL(relativePath, window.location.href)
    if (resolved.origin !== window.location.origin) {
      return ''
    }
    if (resolved.protocol !== 'http:' && resolved.protocol !== 'https:') {
      return ''
    }
    const resp = await fetch(resolved.href, {
      cache: 'no-store',
      credentials: 'same-origin',
      redirect: 'error',
    })
    if (!resp.ok) return ''
    const ct = (resp.headers.get('content-type') || '').toLowerCase()
    if (ct.includes('text/html') || ct.includes('application/json')) {
      return ''
    }
    const text = await resp.text()
    return extractPemCerts(text)
  } catch {
    return ''
  }
}

async function resolveLocalTrust(options?: InspectOptions): Promise<{
  anchorsPem: string
  tsaPem: string
}> {
  const hasExplicitAnchors = Boolean(options && 'trustAnchorsPem' in options)
  let anchorsPem = ''
  if (hasExplicitAnchors) {
    anchorsPem = extractPemCerts(options?.trustAnchorsPem)
  } else if (options?.loadLocalTrustList !== false) {
    if (!localTrustPromise) {
      localTrustPromise = fetchSameOriginPem('./trust/C2PA-TRUST-LIST.pem')
    }
    anchorsPem = await localTrustPromise
  }

  let tsaPem = ''
  if (options && 'tsaTrustAnchorsPem' in options) {
    tsaPem = extractPemCerts(options.tsaTrustAnchorsPem)
  } else if (!hasExplicitAnchors && options?.loadLocalTrustList !== false) {
    if (!localTsaTrustPromise) {
      localTsaTrustPromise = fetchSameOriginPem('./trust/C2PA-TSA-TRUST-LIST.pem')
    }
    tsaPem = await localTsaTrustPromise
  }

  return { anchorsPem, tsaPem }
}

function guessMime(file: File): string {
  const rawType = (file.type || '').trim().toLowerCase().split(';')[0].trim()
  if (rawType && SUPPORTED_MIMES.has(rawType)) {
    return rawType
  }
  const name = file.name || ''
  const dot = name.lastIndexOf('.')
  if (dot >= 0 && dot < name.length - 1) {
    const ext = name.slice(dot + 1).toLowerCase()
    if (EXTENSION_TO_MIME[ext]) {
      return EXTENSION_TO_MIME[ext]
    }
  }
  if (rawType && MIME_RE.test(rawType)) {
    return rawType
  }
  return 'application/octet-stream'
}

function makeEvidence(
  state: ProvenanceState,
  ai = false,
  actions: string[] = [],
  metadata: Record<string, string> = {},
): Evidence {
  return { state, ai: Boolean(ai), actions: [...actions], metadata: { ...metadata } }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function normalizeDst(raw: unknown): string | null {
  if (typeof raw !== 'string') return null
  const trimmed = raw.trim()
  const afterSlash = trimmed.includes('/') ? trimmed.slice(trimmed.lastIndexOf('/') + 1) : trimmed
  const token = afterSlash.includes(':')
    ? afterSlash.slice(afterSlash.lastIndexOf(':') + 1)
    : afterSlash
  return ALLOWLISTED_DIGITAL_SOURCE_TYPES.has(token) ? token : null
}

function cleanTextToken(raw: unknown, maxLen = 128): string | null {
  if (typeof raw !== 'string') return null
  const cleaned = raw.replace(/\0/g, '').trim()
  if (!cleaned || cleaned.length > maxLen) return null
  return cleaned.replace(/\s+/g, ' ')
}

function normalizeMake(raw: unknown): string | null {
  const cleaned = cleanTextToken(raw, 80)
  if (!cleaned) return null
  return ALLOWLISTED_MAKES[cleaned.toLowerCase()] ?? null
}

function canonicalizeModelTokens(modelPart: string): string {
  return modelPart
    .split(' ')
    .map((tok) => {
      const low = tok.toLowerCase()
      if (low in MODEL_TOKEN_CANONICAL) return MODEL_TOKEN_CANONICAL[low]
      if (MODEL_TOKEN_UPPER.has(tok.toUpperCase())) return tok.toUpperCase()
      return tok.toUpperCase()
    })
    .join(' ')
}

function normalizeModel(raw: unknown): string | null {
  const cleaned = cleanTextToken(raw, 48)
  if (!cleaned) return null
  for (const [pattern, prefix] of CAMERA_MODEL_PATTERNS) {
    const m = pattern.exec(cleaned)
    if (m) {
      const body = canonicalizeModelTokens(m[1])
      return prefix ? `${prefix} ${body}` : body
    }
  }
  return null
}

function normalizeSoftware(raw: unknown): string | null {
  const cleaned = cleanTextToken(raw, 160)
  if (!cleaned) return null
  for (const [pattern, canonical, requireVersion] of SOFTWARE_PATTERNS) {
    const m = pattern.exec(cleaned)
    if (m) {
      const version = m[1]
      if (requireVersion && !version) continue
      return version ? `${canonical} ${version}` : canonical
    }
  }
  return null
}

function toInt(raw: unknown): number | null {
  if (Array.isArray(raw)) {
    if (raw.length === 0) return null
    raw = raw[0]
  }
  if (typeof raw === 'number' && Number.isFinite(raw) && Number.isInteger(raw)) {
    return raw
  }
  return null
}

function toFiniteNumber(raw: unknown): number | null {
  if (Array.isArray(raw)) {
    if (raw.length === 0) return null
    raw = raw[0]
  }
  if (typeof raw === 'number' && Number.isFinite(raw)) {
    return raw
  }
  return null
}

function formatExposureTime(raw: unknown): string | null {
  const val = toFiniteNumber(raw)
  if (val === null || val <= 0 || val > 3600) return null
  if (val < 1.0) {
    const denom = Math.round(1.0 / val)
    if (denom >= 2 && Math.abs(val - 1.0 / denom) / val <= 0.05) {
      return `1/${denom}s`
    }
  }
  return `${Number(val.toPrecision(3))}s`
}

function formatFNumber(raw: unknown): string | null {
  const val = toFiniteNumber(raw)
  if (val === null || val < 0.5 || val > 128) return null
  return `f/${Number(val.toFixed(2))}`
}

function formatFocalLength(raw: unknown): string | null {
  const val = toFiniteNumber(raw)
  if (val === null || val < 0.1 || val > 5000) return null
  return `${Number(val.toFixed(2))}mm`
}

function normalizeExifDatetime(raw: unknown): string | null {
  const cleaned = cleanTextToken(raw, 32)
  if (!cleaned) return null
  const m = EXIF_DT_RE.exec(cleaned)
  if (!m) return null
  const [, year, month, day, hour, minute, second, tz] = m
  const mo = Number(month)
  const da = Number(day)
  const ho = Number(hour)
  const mi = Number(minute)
  const se = Number(second)
  if (mo < 1 || mo > 12 || da < 1 || da > 31) return null
  if (ho < 0 || ho > 23 || mi < 0 || mi > 59 || se < 0 || se > 59) return null
  return `${year}-${month}-${day}T${hour}:${minute}:${second}${tz ?? ''}`
}

function normalizeIptcDate(raw: unknown): string | null {
  const cleaned = cleanTextToken(raw, 16)
  if (!cleaned) return null
  const m = IPTC_DATE_RE.exec(cleaned)
  if (!m) return null
  const [, year, month, day] = m
  const mo = Number(month)
  const da = Number(day)
  if (mo < 1 || mo > 12 || da < 1 || da > 31) return null
  return `${year}-${month}-${day}`
}

function firstStringCandidate(raw: unknown): string | null {
  if (typeof raw === 'string') return raw
  if (Array.isArray(raw)) {
    for (const item of raw) {
      if (typeof item === 'string') return item
    }
  }
  return null
}

async function extractUnsignedMetadata(file: File, mime: string): Promise<Record<string, string>> {
  if (!EXIFR_IMAGE_MIMES.has(mime)) {
    return {}
  }
  const out: Record<string, string> = {}
  const exifFields: Record<string, string> = {}
  const iptcFields: Record<string, string> = {}
  const xmpFields: Record<string, string> = {}

  try {
    const parsed = await parseExif(file, {
      tiff: true,
      ifd0: {
        pick: ['Make', 'Model', 'Orientation', 'Software'],
      },
      ifd1: false,
      exif: {
        pick: [
          'ExposureTime',
          'FNumber',
          'ExposureProgram',
          'ISO',
          'ISOSpeedRatings',
          'PhotographicSensitivity',
          'DateTimeOriginal',
          'MeteringMode',
          'Flash',
          'FocalLength',
          'ColorSpace',
          'ExposureMode',
          'WhiteBalance',
          'FocalLengthIn35mmFormat',
          'FocalLengthIn35mmFilm',
          'SceneCaptureType',
          'LensMake',
        ],
      },
      gps: false,
      interop: false,
      makerNote: false,
      userComment: false,
      iptc: {
        pick: ['DateCreated', 'OriginatingProgram'],
      },
      xmp: {
        parse: true,
        multiSegment: false,
      },
      icc: false,
      jfif: false,
      ihdr: false,
      sanitize: true,
      mergeOutput: false,
      translateKeys: true,
      translateValues: false,
      reviveValues: false,
      firstChunkSize: 65536,
      chunkSize: 65536,
      chunkLimit: 8,
    })

    if (!isRecord(parsed)) return {}

    if (isRecord(parsed.ifd0)) {
      const mk = normalizeMake(parsed.ifd0.Make)
      if (mk) exifFields.exif_make = mk
      const md = normalizeModel(parsed.ifd0.Model)
      if (md) exifFields.exif_model = md
      const orient = toInt(parsed.ifd0.Orientation)
      if (orient !== null && orient >= 1 && orient <= 8) {
        exifFields.exif_orientation = String(orient)
      }
      const sw = normalizeSoftware(parsed.ifd0.Software)
      if (sw) exifFields.exif_software = sw
    }

    if (isRecord(parsed.exif)) {
      const et = formatExposureTime(parsed.exif.ExposureTime)
      if (et) exifFields.exif_exposure_time = et
      const fn = formatFNumber(parsed.exif.FNumber)
      if (fn) exifFields.exif_f_number = fn
      const ep = toInt(parsed.exif.ExposureProgram)
      if (ep !== null && ep in EXPOSURE_PROGRAM_MAP) {
        exifFields.exif_exposure_program = EXPOSURE_PROGRAM_MAP[ep]
      }
      const iso =
        toInt(parsed.exif.ISO) ??
        toInt(parsed.exif.ISOSpeedRatings) ??
        toInt(parsed.exif.PhotographicSensitivity)
      if (iso !== null && iso >= 1 && iso <= 10_000_000) {
        exifFields.exif_iso = String(iso)
      }
      const dto = normalizeExifDatetime(parsed.exif.DateTimeOriginal)
      if (dto) exifFields.exif_datetime_original = dto
      const mm = toInt(parsed.exif.MeteringMode)
      if (mm !== null && mm in METERING_MODE_MAP) {
        exifFields.exif_metering_mode = METERING_MODE_MAP[mm]
      }
      const flBit = toInt(parsed.exif.Flash)
      if (flBit !== null && flBit >= 0 && flBit <= 255) {
        exifFields.exif_flash = (flBit & 1) === 1 ? 'fired' : 'did_not_fire'
      }
      const foc = formatFocalLength(parsed.exif.FocalLength)
      if (foc) exifFields.exif_focal_length = foc
      const cs = toInt(parsed.exif.ColorSpace)
      if (cs !== null && cs in COLOR_SPACE_MAP) {
        exifFields.exif_color_space = COLOR_SPACE_MAP[cs]
      }
      const em = toInt(parsed.exif.ExposureMode)
      if (em !== null && em in EXPOSURE_MODE_MAP) {
        exifFields.exif_exposure_mode = EXPOSURE_MODE_MAP[em]
      }
      const wb = toInt(parsed.exif.WhiteBalance)
      if (wb !== null && wb in WHITE_BALANCE_MAP) {
        exifFields.exif_white_balance = WHITE_BALANCE_MAP[wb]
      }
      const f35 = toInt(parsed.exif.FocalLengthIn35mmFormat) ?? toInt(parsed.exif.FocalLengthIn35mmFilm)
      if (f35 !== null && f35 >= 1 && f35 <= 10_000) {
        exifFields.exif_focal_length_35mm = `${f35}mm`
      }
      const sc = toInt(parsed.exif.SceneCaptureType)
      if (sc !== null && sc in SCENE_CAPTURE_MAP) {
        exifFields.exif_scene_capture_type = SCENE_CAPTURE_MAP[sc]
      }
      const lm = normalizeMake(parsed.exif.LensMake)
      if (lm) exifFields.exif_lens_make = lm
    }

    if (isRecord(parsed.aux) && !exifFields.exif_lens_make) {
      const lm = normalizeMake(parsed.aux.LensMake)
      if (lm) exifFields.exif_lens_make = lm
    }
    if (isRecord(parsed.exifEX) && !exifFields.exif_lens_make) {
      const lm = normalizeMake(parsed.exifEX.LensMake)
      if (lm) exifFields.exif_lens_make = lm
    }

    if (isRecord(parsed.iptc)) {
      const dc = normalizeIptcDate(parsed.iptc.DateCreated)
      if (dc) iptcFields.iptc_date_created = dc
      const prog = normalizeSoftware(parsed.iptc.OriginatingProgram)
      if (prog) iptcFields.iptc_originating_program = prog
    }

    if (isRecord(parsed.Iptc4xmpExt)) {
      const dstRaw = firstStringCandidate(parsed.Iptc4xmpExt.DigitalSourceType)
      const dst = normalizeDst(dstRaw)
      if (dst) iptcFields.iptc_digital_source_type = dst
    }

    if (isRecord(parsed.xmp)) {
      const ct = normalizeSoftware(parsed.xmp.CreatorTool)
      if (ct) xmpFields.xmp_creator_tool = ct
    }
  } catch {
    return {}
  }

  const families: string[] = []
  if (Object.keys(exifFields).length > 0) {
    families.push('exif')
    Object.assign(out, exifFields)
  }
  if (Object.keys(iptcFields).length > 0) {
    families.push('iptc')
    Object.assign(out, iptcFields)
  }
  if (Object.keys(xmpFields).length > 0) {
    families.push('xmp')
    Object.assign(out, xmpFields)
  }
  if (families.length > 0) {
    out.unsigned_metadata = families.join(',')
  }
  return out
}

function collectCodes(entries: unknown): string[] {
  if (!Array.isArray(entries)) return []
  const out: string[] = []
  for (const item of entries) {
    if (!isRecord(item)) continue
    const code = item.code
    if (typeof code === 'string' && code.length <= 80 && CODE_RE.test(code)) {
      out.push(code)
    }
  }
  return out
}

function extractActionsAndDst(activeManifest: Record<string, unknown>): {
  actions: string[]
  dstTokens: string[]
  ai: boolean
} {
  const assertions = activeManifest.assertions
  const actions: string[] = []
  const seenActions = new Set<string>()
  const dstTokens: string[] = []
  const seenDst = new Set<string>()
  let ai = false

  if (!Array.isArray(assertions)) {
    return { actions, dstTokens, ai }
  }

  for (const assertion of assertions) {
    if (!isRecord(assertion)) continue
    const label = assertion.label
    if (typeof label !== 'string') continue
    if (!(label === 'c2pa.actions' || label.startsWith('c2pa.actions.'))) continue
    const data = assertion.data
    if (!isRecord(data)) continue
    const rawActions = data.actions
    if (!Array.isArray(rawActions)) continue

    for (const entry of rawActions) {
      if (!isRecord(entry)) continue
      const actionCode = entry.action
      if (
        typeof actionCode === 'string' &&
        STANDARD_C2PA_ACTIONS.has(actionCode) &&
        !seenActions.has(actionCode)
      ) {
        seenActions.add(actionCode)
        actions.push(actionCode)
      }
      const dst = normalizeDst(entry.digitalSourceType)
      if (dst) {
        if (!seenDst.has(dst)) {
          seenDst.add(dst)
          dstTokens.push(dst)
        }
        if (AI_DIGITAL_SOURCE_TYPES.has(dst)) {
          ai = true
        }
      }
    }
  }

  return { actions, dstTokens, ai }
}

function classifyState(
  rawValidationState: string | null,
  failureCodes: string[],
  successCodes: string[],
  hasTrustAnchors: boolean,
): ProvenanceState {
  const normalized = (rawValidationState || '').trim().toLowerCase()
  if (normalized === 'invalid') {
    return 'invalid'
  }

  const hardFailures = failureCodes.filter(
    (c) =>
      !INCOMPLETE_FAILURE_CODES.has(c) &&
      c !== 'signingCredential.untrusted' &&
      c !== 'timeStamp.untrusted',
  )
  if (hardFailures.length > 0) {
    return 'invalid'
  }

  if (failureCodes.some((c) => INCOMPLETE_FAILURE_CODES.has(c))) {
    return 'incomplete'
  }

  if (failureCodes.includes('signingCredential.untrusted')) {
    return 'untrusted'
  }

  if (!hasTrustAnchors) {
    return 'untrusted'
  }

  if (normalized === 'trusted' && successCodes.includes('signingCredential.trusted')) {
    return 'trusted'
  }

  if (normalized === 'valid') {
    return 'untrusted'
  }

  return 'incomplete'
}

function evaluateStore(
  store: Record<string, unknown>,
  mime: string,
  hasTrustAnchors: boolean,
): Evidence {
  const metadata: Record<string, string> = {
    verification_mode: 'offline',
    trust_list: hasTrustAnchors ? 'local_pem' : 'none',
  }
  if (MIME_RE.test(mime)) {
    metadata.format = mime
  }

  const activeId = store.active_manifest
  const manifests = store.manifests
  if (typeof activeId !== 'string' || !isRecord(manifests)) {
    return makeEvidence('missing', false, [], metadata)
  }

  const active = manifests[activeId]
  if (!isRecord(active)) {
    return makeEvidence('invalid', false, [], {
      ...metadata,
      error_code: 'active_manifest_missing',
    })
  }

  metadata.manifest_count = String(Object.keys(manifests).length)
  metadata.assertion_count = Array.isArray(active.assertions) ? String(active.assertions.length) : '0'
  metadata.ingredient_count = Array.isArray(active.ingredients)
    ? String(active.ingredients.length)
    : '0'

  if (typeof active.claim_version === 'number' && Number.isInteger(active.claim_version)) {
    metadata.claim_version = String(active.claim_version)
  }

  if (isRecord(active.signature_info)) {
    const alg = active.signature_info.alg
    if (typeof alg === 'string' && ALLOWLISTED_SIG_ALGS.has(alg.trim().toLowerCase())) {
      metadata.signature_alg = alg.trim().toLowerCase()
    }
    const signedAt = active.signature_info.time
    if (typeof signedAt === 'string' && ISO_UTC_RE.test(signedAt.trim())) {
      metadata.signed_at = signedAt.trim()
    }
  }

  const genInfo = active.claim_generator_info
  if (Array.isArray(genInfo) && genInfo.length > 0 && isRecord(genInfo[0])) {
    const rsVer = genInfo[0]['org.contentauth.c2pa_rs']
    if (typeof rsVer === 'string' && SEMVER_RE.test(rsVer.trim())) {
      metadata.c2pa_rs_version = rsVer.trim()
    }
  }

  let failureCodes: string[] = []
  let infoCodes: string[] = []
  let successCodes: string[] = []
  const vr = store.validation_results
  if (isRecord(vr)) {
    const specVer = vr.specVersion
    if (typeof specVer === 'string' && SEMVER_RE.test(specVer.trim())) {
      metadata.spec_version = specVer.trim()
    }
    if (isRecord(vr.activeManifest)) {
      failureCodes = collectCodes(vr.activeManifest.failure)
      infoCodes = collectCodes(vr.activeManifest.informational)
      successCodes = collectCodes(vr.activeManifest.success)
    }
  }

  if (failureCodes.length === 0 && successCodes.length === 0) {
    failureCodes = collectCodes(store.validation_status)
  }

  if (failureCodes.includes('signingCredential.revoked')) {
    metadata.ocsp_status = 'revoked'
  } else if (infoCodes.includes('signingCredential.ocsp.skipped')) {
    metadata.ocsp_status = 'skipped_offline'
  } else {
    metadata.ocsp_status = 'offline_unchecked'
  }

  const rawState = typeof store.validation_state === 'string' ? store.validation_state : null
  if (rawState && ['trusted', 'valid', 'invalid'].includes(rawState.trim().toLowerCase())) {
    metadata.validation_state = rawState.trim().toLowerCase()
  }

  if (failureCodes.length > 0) {
    metadata.failure_codes = Array.from(new Set(failureCodes)).slice(0, 8).join(',')
  }

  const { actions, dstTokens, ai } = extractActionsAndDst(active)
  if (dstTokens.length > 0) {
    metadata.digital_source_type = [...dstTokens].sort().join(',')
  }

  const state = classifyState(rawState, failureCodes, successCodes, hasTrustAnchors)
  return makeEvidence(state, ai, actions, metadata)
}

function classifyError(err: unknown, mime: string, hasTrustAnchors: boolean): Evidence {
  const metadata: Record<string, string> = {
    verification_mode: 'offline',
    trust_list: hasTrustAnchors ? 'local_pem' : 'none',
  }
  if (MIME_RE.test(mime)) {
    metadata.format = mime
  }

  const msg = (err instanceof Error ? err.message : String(err)).toLowerCase()
  if (
    msg.includes('must fetch remote manifest') ||
    msg.includes('remote manifest') ||
    msg.includes('remotemanifest')
  ) {
    metadata.remote_manifest = 'not_fetched_offline'
    metadata.error_code = 'remote_manifest_blocked'
    return makeEvidence('incomplete', false, [], metadata)
  }
  if (
    msg.includes('manifestnotfound') ||
    msg.includes('no jumbf data') ||
    msg.includes('no manifest')
  ) {
    metadata.error_code = 'manifest_not_found'
    return makeEvidence('missing', false, [], metadata)
  }
  if (
    msg.includes('notsupported') ||
    msg.includes('type is unsupported') ||
    msg.includes('unsupported')
  ) {
    metadata.error_code = 'not_supported'
    return makeEvidence('unsupported', false, [], metadata)
  }
  if (
    msg.includes('could not be parsed') ||
    msg.includes('out of range') ||
    msg.includes('corrupt') ||
    msg.includes('decoding')
  ) {
    metadata.error_code = 'parse_error'
    return makeEvidence('invalid', false, [], metadata)
  }
  if (msg.includes('signature') || msg.includes('cose') || msg.includes('verify')) {
    metadata.error_code = 'invalid_manifest'
    return makeEvidence('invalid', false, [], metadata)
  }
  metadata.error_code = 'read_error'
  return makeEvidence('invalid', false, [], metadata)
}

function buildOfflineContext(anchorsPem: string, tsaPem: string): Context {
  const settings: ConstructorParameters<typeof Context>[0] = {
    verify: {
      verifyAfterReading: true,
      verifyTrust: true,
      verifyTimestampTrust: Boolean(tsaPem),
      remoteManifestFetch: false,
      ocspFetch: false,
    },
  }
  if (anchorsPem) {
    // Only ever pass validated PEM certificate blocks (never URLs).
    settings.trust = { trustAnchors: anchorsPem }
  }
  if (tsaPem) {
    settings.tsaTrust = { trustAnchors: tsaPem }
  }
  return new Context(settings)
}

export async function inspect(file: File, options?: InspectOptions): Promise<Evidence> {
  const mime = guessMime(file)
  const [unsignedMeta, { anchorsPem, tsaPem }] = await Promise.all([
    extractUnsignedMetadata(file, mime),
    resolveLocalTrust(options),
  ])
  const hasTrustAnchors = anchorsPem.length > 0

  const withUnsigned = (ev: Evidence): Evidence => {
    if (Object.keys(unsignedMeta).length > 0) {
      const merged = { ...ev.metadata }
      for (const [k, v] of Object.entries(unsignedMeta)) {
        if (!(k in merged)) merged[k] = v
      }
      return { ...ev, metadata: merged }
    }
    return ev
  }

  if (!SUPPORTED_MIMES.has(mime)) {
    return withUnsigned(
      makeEvidence('unsupported', false, [], {
        format: MIME_RE.test(mime) ? mime : 'application/octet-stream',
        verification_mode: 'offline',
        trust_list: hasTrustAnchors ? 'local_pem' : 'none',
        error_code: 'not_supported',
      }),
    )
  }

  let reader: Reader | null = null
  try {
    const c2pa = await getC2pa()
    const context = buildOfflineContext(anchorsPem, tsaPem)
    reader = await Reader.fromBlob(c2pa, mime, file, context)
    if (!reader) {
      return withUnsigned(
        makeEvidence('missing', false, [], {
          format: mime,
          verification_mode: 'offline',
          trust_list: hasTrustAnchors ? 'local_pem' : 'none',
          error_code: 'manifest_not_found',
        }),
      )
    }
    const store = await reader.manifestStore()
    if (!isRecord(store)) {
      return withUnsigned(
        makeEvidence('invalid', false, [], {
          format: mime,
          verification_mode: 'offline',
          trust_list: hasTrustAnchors ? 'local_pem' : 'none',
          error_code: 'invalid_store',
        }),
      )
    }
    return withUnsigned(evaluateStore(store, mime, hasTrustAnchors))
  } catch (err) {
    return withUnsigned(classifyError(err, mime, hasTrustAnchors))
  } finally {
    if (reader) {
      try {
        await reader.free()
      } catch {
        // Reader may already be freed by worker on error.
      }
    }
  }
}
