/**
 * Global Configuration & Theme Constants
 */

// Cesium assets base path
export const CESIUM_BASE_URL = 'https://cdn.jsdelivr.net/npm/cesium@1.115.0/Build/Cesium/';
if (typeof window !== 'undefined') {
  window.CESIUM_BASE_URL = CESIUM_BASE_URL;
}

const DEV_STATIC_PORTS = new Set(['5500', '5501', '3000', '5173', '8080']);

function resolveApiBaseUrl() {
  if (typeof window !== 'undefined') {
    if (typeof window.__FLOODLAB_API_BASE__ === 'string') {
      return window.__FLOODLAB_API_BASE__.replace(/\/+$/, '');
    }
    if (window.location && window.location.protocol.startsWith('http')) {
      const port = String(window.location.port || '');
      if (!DEV_STATIC_PORTS.has(port)) {
        return '';
      }
    }
  }
  return 'http://127.0.0.1:8000';
}

export const API_BASE_URL = resolveApiBaseUrl();

// Bellinge, Odense, Denmark SW origin (EPSG:25832 UTM origin: 579400, 6131700)
export const BELLINGE_LAT = 55.325259;
export const BELLINGE_LON = 10.251414;
export const BELLINGE_HEIGHT = 29.7;
// Center of the unified drainage + urban study area (583100, 6133900)
export const BELLINGE_CENTER_LAT = 55.344411;
export const BELLINGE_CENTER_LON = 10.310364;
export const WGS84_A = 6378137.0;
export const WGS84_E2 = 0.00669437999014;
export const EARTH_RADIUS = WGS84_A;

// Building usage dictionary (Vietnamese fallback)
export const USAGE_VI = {
  RESIDENTIAL: 'Nhà ở',
  COMMERCIAL: 'Thương mại / Dịch vụ',
  INDUSTRIAL: 'Công nghiệp / Kho bãi',
  HOSPITAL: 'Bệnh viện / Y tế',
  PUBLIC: 'Công trình công cộng',
  OTHER: 'Khác',
};

// UI & 3D styling color tokens
export const THEME = {
  background: '#061522',
  selectionHighlight: '#5eead4',
  waterBase: '#38bdf8',
  drainageNode: '#ed8796',
  drainagePipe: '#4ade80',
};
