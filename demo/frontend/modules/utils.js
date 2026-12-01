/**
 * Math, formatting, escaping, and network helper utilities
 */
import { API_BASE_URL, BELLINGE_LAT, BELLINGE_LON, WGS84_A, WGS84_E2 } from './config.js';

export const $ = (id) => document.getElementById(id);

export const qs = (selector, root = document) => root.querySelector(selector);

const HTML_ESCAPE_MAP = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
};

export function escapeHtml(value) {
  if (value === null || value === undefined) return '';
  return String(value).replace(/[&<>"']/g, (ch) => HTML_ESCAPE_MAP[ch]);
}

export const fmt = (n, digits = 0) =>
  Number(n || 0).toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });

export function formatPipeLoad(capacityRatio) {
  const r = Number(capacityRatio || 0);
  if (!Number.isFinite(r) || r <= 0) return '0%';
  return r >= 1.0 ? `${r.toFixed(1)}×` : `${Math.round(r * 100)}%`;
}

/**
 * Earth conversion helper: ENU local meters (X: East, Z: North) to WGS84 (lon, lat)
 * using exact WGS84 ellipsoidal meridional (M) and prime-vertical (N) radii.
 */
export function localToWgs84(x, z) {
  const lat0 = (BELLINGE_LAT * Math.PI) / 180;
  const sinLat0 = Math.sin(lat0);
  const w0 = Math.sqrt(1.0 - WGS84_E2 * sinLat0 * sinLat0);
  const m0 = (WGS84_A * (1.0 - WGS84_E2)) / (w0 * w0 * w0);

  const dLatRad = z / m0;
  const latMid = lat0 + 0.5 * dLatRad;
  const sinMid = Math.sin(latMid);
  const nMid = WGS84_A / Math.sqrt(1.0 - WGS84_E2 * sinMid * sinMid);
  const dLonRad = x / (nMid * Math.cos(latMid));

  return {
    lat: BELLINGE_LAT + (dLatRad * 180) / Math.PI,
    lon: BELLINGE_LON + (dLonRad * 180) / Math.PI,
  };
}

/**
 * Exact inverse conversion: WGS84 (lon, lat) back to ENU local meters (X: East, Z: North)
 */
export function wgs84ToLocal(lon, lat) {
  const lat0 = (BELLINGE_LAT * Math.PI) / 180;
  const sinLat0 = Math.sin(lat0);
  const w0 = Math.sqrt(1.0 - WGS84_E2 * sinLat0 * sinLat0);
  const m0 = (WGS84_A * (1.0 - WGS84_E2)) / (w0 * w0 * w0);

  const dLatRad = ((lat - BELLINGE_LAT) * Math.PI) / 180;
  const z = dLatRad * m0;
  const latMid = lat0 + 0.5 * dLatRad;
  const sinMid = Math.sin(latMid);
  const nMid = WGS84_A / Math.sqrt(1.0 - WGS84_E2 * sinMid * sinMid);
  const dLonRad = ((lon - BELLINGE_LON) * Math.PI) / 180;
  const x = dLonRad * nMid * Math.cos(latMid);
  return { x, z };
}

/**
 * Robust JSON request wrapper with timeout & optional AbortSignal support
 */
export async function jsonRequest(url, options = {}) {
  const target = url.startsWith('/') ? `${API_BASE_URL}${url}` : url;
  const timeoutMs = Number(options.timeoutMs ?? 20000);
  const controller = new AbortController();

  let timer = null;
  if (timeoutMs > 0 && Number.isFinite(timeoutMs)) {
    timer = setTimeout(() => {
      controller.abort(new DOMException(`Request timeout after ${timeoutMs}ms`, 'TimeoutError'));
    }, timeoutMs);
  }

  let onExternalAbort = null;
  if (options.signal) {
    if (options.signal.aborted) {
      if (timer) clearTimeout(timer);
      controller.abort(options.signal.reason);
    } else {
      onExternalAbort = () => controller.abort(options.signal.reason);
      options.signal.addEventListener('abort', onExternalAbort, { once: true });
    }
  }

  try {
    const res = await fetch(target, { signal: controller.signal });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status} calling ${url}`);
    }
    return await res.json();
  } finally {
    if (timer) clearTimeout(timer);
    if (options.signal && onExternalAbort) {
      options.signal.removeEventListener('abort', onExternalAbort);
    }
  }
}
