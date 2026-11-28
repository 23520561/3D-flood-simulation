/**
 * Flood Water Grid Geometry & Batched Primitive Inundation Styling
 * Batches wet flood cells into 20 non-linear depth color bands (0.05m -> 4.50m+)
 * and supports fast WGS84 click-to-inspect point depth lookup.
 */
import { localToWgs84 } from './utils.js';

// Map of cell_id -> { groundAlt, width, depth, area, currentDepth, cSW, cSE, cNE, cNW, minLon, maxLon, minLat, maxLat }
export const waterEntities = new Map();

const WATER_BANDS = 20;
const WATER_MIN_DEPTH = 0.05;
const WATER_MAX_DEPTH = 4.50;
const WATER_DEPTH_SPAN = WATER_MAX_DEPTH - WATER_MIN_DEPTH;

// 6-stop piecewise hydrological ramp [0.05m .. 4.50m+]
const WATER_COLOR_STOPS = [
  { t: 0.000, rgba: [0.22, 0.74, 0.97, 0.66] }, // 0.05 m: #38bdf8 Ngập nông
  { t: 0.045, rgba: [0.05, 0.65, 0.91, 0.74] }, // 0.25 m: #0ea5e9 Ngập vừa
  { t: 0.124, rgba: [0.15, 0.39, 0.92, 0.82] }, // 0.60 m: #2563eb Ngập sâu
  { t: 0.258, rgba: [0.43, 0.16, 0.85, 0.88] }, // 1.20 m: #6d28d9 Ngập rất sâu
  { t: 0.483, rgba: [0.75, 0.15, 0.83, 0.92] }, // 2.20 m: #c026d3 Ngập tầng 1
  { t: 1.000, rgba: [0.62, 0.07, 0.22, 0.96] }, // >= 4.50 m: #9f1239 Ngập đặc biệt nghiêm trọng
];

let viewerRef = null;
let waterPrimitive = null;
let waterVisible = true;
let verticalScale = 1;
let lastWaterApplyArgs = null;

function updateWaterLegend(visible) {
  if (typeof document === 'undefined') return;
  const section = document.getElementById('legend-water-section');
  if (section) {
    section.hidden = !visible;
  }
}

/**
 * Color interpolation helper for 6-stop hydrological water depth visualization [0.05m .. 4.50m+]
 */
export function getWaterColor(depth) {
  const t = Math.min(1.0, Math.max(0.0, (Number(depth || 0) - WATER_MIN_DEPTH) / WATER_DEPTH_SPAN));
  let lower = WATER_COLOR_STOPS[0];
  let upper = WATER_COLOR_STOPS[WATER_COLOR_STOPS.length - 1];
  for (let i = 0; i < WATER_COLOR_STOPS.length - 1; i++) {
    if (t >= WATER_COLOR_STOPS[i].t && t <= WATER_COLOR_STOPS[i + 1].t) {
      lower = WATER_COLOR_STOPS[i];
      upper = WATER_COLOR_STOPS[i + 1];
      break;
    }
  }
  const f = (t - lower.t) / (upper.t - lower.t || 1);
  return new Cesium.Color(
    lower.rgba[0] + f * (upper.rgba[0] - lower.rgba[0]),
    lower.rgba[1] + f * (upper.rgba[1] - lower.rgba[1]),
    lower.rgba[2] + f * (upper.rgba[2] - lower.rgba[2]),
    lower.rgba[3] + f * (upper.rgba[3] - lower.rgba[3])
  );
}

/**
 * Finds flood depth and elevation metadata at a given WGS84 (lon, lat) point
 */
export function findCellDepthAtWgs84(lon, lat) {
  for (const [cellId, item] of waterEntities.entries()) {
    if (lon >= item.minLon && lon <= item.maxLon && lat >= item.minLat && lat <= item.maxLat) {
      const depth = Number(item.currentDepth || 0);
      return {
        cell_id: cellId,
        groundAlt: item.groundAlt,
        depth,
        waterSurfaceZ: depth > 0 ? Number((item.groundAlt + depth).toFixed(3)) : null,
      };
    }
  }
  return null;
}

/**
 * Pre-computes cell footprints for batched water mesh generation
 */
export function buildWaterGrid(viewer, cells) {
  if (!viewer || !cells || !cells.length) return;

  viewerRef = viewer;
  if (waterPrimitive) {
    viewer.scene.primitives.remove(waterPrimitive);
    waterPrimitive = null;
  }
  waterEntities.clear();

  for (const c of cells) {
    const x = Number(c.x);
    const z = Number(c.z);
    const width = Number(c.width || 10);
    const depth = Number(c.depth || 10);
    const groundAlt = Number(c.ground || 0.0);

    const cSW = localToWgs84(x, z);
    const cSE = localToWgs84(x + width, z);
    const cNE = localToWgs84(x + width, z + depth);
    const cNW = localToWgs84(x, z + depth);

    waterEntities.set(c.id, {
      groundAlt,
      width,
      depth,
      area: width * depth,
      currentDepth: 0,
      cSW,
      cSE,
      cNE,
      cNW,
      minLon: Math.min(cSW.lon, cSE.lon, cNE.lon, cNW.lon),
      maxLon: Math.max(cSW.lon, cSE.lon, cNE.lon, cNW.lon),
      minLat: Math.min(cSW.lat, cSE.lat, cNE.lat, cNW.lat),
      maxLat: Math.max(cSW.lat, cSE.lat, cNE.lat, cNW.lat),
    });
  }
}

/**
 * Rebuilds batched water Primitive for a simulation timestep and calculates KPI stats
 */
export function applyWaterState(state, cellBuildingCount, isWaterLayerVisible = true) {
  waterVisible = Boolean(isWaterLayerVisible);
  updateWaterLegend(waterVisible);
  lastWaterApplyArgs = state ? { state, cellBuildingCount } : null;

  waterEntities.forEach(item => {
    item.currentDepth = 0;
  });

  if (viewerRef && waterPrimitive) {
    viewerRef.scene.primitives.remove(waterPrimitive);
    waterPrimitive = null;
  }

  if (!state || !state.cells) {
    return null;
  }

  let maxDepth = 0;
  let floodedArea = 0;
  let affectedBuildings = 0;

  const buckets = Array.from({ length: WATER_BANDS }, () => ({
    positions: [],
    indices: [],
  }));

  for (const sc of state.cells) {
    const depth = Number(sc.depth || 0);
    const item = waterEntities.get(sc.cell_id);
    if (!item) continue;

    item.currentDepth = depth;
    if (depth > maxDepth) maxDepth = depth;

    if (depth >= 0.10) {
      floodedArea += item.area;
      const bldgCount = cellBuildingCount?.get(sc.cell_id) || 0;
      affectedBuildings += bldgCount;
    }

    if (depth < 0.005) continue;

    const waterSurface = (sc.water_surface_z !== null && sc.water_surface_z !== undefined)
      ? Number(sc.water_surface_z)
      : (item.groundAlt + depth);
    const alt = Math.max(item.groundAlt + 0.08, waterSurface) * verticalScale;

    const pSW = Cesium.Cartesian3.fromDegrees(item.cSW.lon, item.cSW.lat, alt);
    const pSE = Cesium.Cartesian3.fromDegrees(item.cSE.lon, item.cSE.lat, alt);
    const pNE = Cesium.Cartesian3.fromDegrees(item.cNE.lon, item.cNE.lat, alt);
    const pNW = Cesium.Cartesian3.fromDegrees(item.cNW.lon, item.cNW.lat, alt);

    const t = Math.min(1.0, Math.max(0.0, (depth - WATER_MIN_DEPTH) / WATER_DEPTH_SPAN));
    const bandIdx = Math.min(WATER_BANDS - 1, Math.floor(t * WATER_BANDS));
    const bucket = buckets[bandIdx];
    const baseIdx = bucket.positions.length / 3;

    bucket.positions.push(
      pSW.x, pSW.y, pSW.z,
      pSE.x, pSE.y, pSE.z,
      pNE.x, pNE.y, pNE.z,
      pNW.x, pNW.y, pNW.z
    );
    bucket.indices.push(baseIdx, baseIdx + 1, baseIdx + 2, baseIdx, baseIdx + 2, baseIdx + 3);
  }

  const instances = [];
  for (let b = 0; b < WATER_BANDS; b++) {
    const bucket = buckets[b];
    if (!bucket.indices.length) continue;

    const posTyped = new Float64Array(bucket.positions);
    const vertexCount = bucket.positions.length / 3;
    const idxTyped = vertexCount > 65535
      ? new Uint32Array(bucket.indices)
      : new Uint16Array(bucket.indices);

    const bandDepth = WATER_MIN_DEPTH + ((b + 0.5) / WATER_BANDS) * WATER_DEPTH_SPAN;
    const color = getWaterColor(bandDepth);

    instances.push(
      new Cesium.GeometryInstance({
        geometry: new Cesium.Geometry({
          attributes: {
            position: new Cesium.GeometryAttribute({
              componentDatatype: Cesium.ComponentDatatype.DOUBLE,
              componentsPerAttribute: 3,
              values: posTyped,
            }),
          },
          indices: idxTyped,
          primitiveType: Cesium.PrimitiveType.TRIANGLES,
          boundingSphere: Cesium.BoundingSphere.fromVertices(posTyped),
        }),
        attributes: {
          color: Cesium.ColorGeometryInstanceAttribute.fromColor(color),
        },
      })
    );
  }

  if (viewerRef && instances.length) {
    waterPrimitive = new Cesium.Primitive({
      geometryInstances: instances,
      appearance: new Cesium.PerInstanceColorAppearance({
        flat: true,
        translucent: true,
      }),
      asynchronous: false,
      allowPicking: false,
      show: waterVisible,
    });
    viewerRef.scene.primitives.add(waterPrimitive);
  }

  return { maxDepth, floodedArea, affectedBuildings };
}

export function setWaterVisibility(visible) {
  waterVisible = Boolean(visible);
  if (waterPrimitive) {
    waterPrimitive.show = waterVisible;
  }
  updateWaterLegend(waterVisible);
}

export function setWaterVerticalScale(scale = 1) {
  verticalScale = Math.max(1, Number(scale) || 1);
  if (lastWaterApplyArgs) {
    applyWaterState(lastWaterApplyArgs.state, lastWaterApplyArgs.cellBuildingCount, waterVisible);
  }
}
