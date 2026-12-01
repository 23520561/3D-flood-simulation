/**
 * Terrain Slope Analysis & Visualization Layer
 * Computes local terrain slope (degrees & % grade) from terrain_grid or elevation cells
 * and renders a batched Cesium Primitive above the solid terrain and below flood water.
 */
import { localToWgs84 } from './utils.js';
import { expandTerrainCells } from './terrain.js';
import { t } from './i18n.js';

let slopePrimitive = null;
let slopeStats = null;
let pendingSlopeArgs = null;
let lastSlopeBuildArgs = null;
let verticalScale = 1;

const SLOPE_BANDS = 24;
const SLOPE_COLOR_STOPS = [
  { t: 0.0, rgb: [0.12, 0.42, 0.32] },  // #1e6b52 flat
  { t: 0.33, rgb: [0.52, 0.80, 0.09] }, // #84cc16 gentle
  { t: 0.66, rgb: [0.96, 0.62, 0.04] }, // #f59e0b moderate
  { t: 1.0, rgb: [0.94, 0.27, 0.27] },  // #ef4444 steep
];

/**
 * Computes terrain slope in degrees and percent grade for each elevation cell
 * using central finite differences (with one-sided / 3x3 fallback at boundaries).
 */
export function computeCellSlopes(cellsInput, terrainGrid = null) {
  const { cells } = expandTerrainCells(terrainGrid, cellsInput);
  if (!cells.length) {
    return { items: [], stats: { minDeg: 0, maxDeg: 0, scaleMaxDeg: 1, meanDeg: 0, maxPct: 1.7 } };
  }

  const grid = new Map();
  const nodes = cells.map(c => {
    const cx = c.x + c.width / 2;
    const cz = c.z + c.depth / 2;
    const node = { cell: c, cx, cz, ix: c.ix, iz: c.iz, ground: c.ground };
    grid.set(`${c.ix}:${c.iz}`, node);
    return node;
  });

  const items = [];
  const degValues = [];

  for (const node of nodes) {
    const east = grid.get(`${node.ix + 1}:${node.iz}`);
    const west = grid.get(`${node.ix - 1}:${node.iz}`);
    const north = grid.get(`${node.ix}:${node.iz + 1}`);
    const south = grid.get(`${node.ix}:${node.iz - 1}`);

    let dzdx = null;
    if (east && west && east.cx !== west.cx) {
      dzdx = (east.ground - west.ground) / (east.cx - west.cx);
    } else if (east && east.cx !== node.cx) {
      dzdx = (east.ground - node.ground) / (east.cx - node.cx);
    } else if (west && node.cx !== west.cx) {
      dzdx = (node.ground - west.ground) / (node.cx - west.cx);
    }

    let dzdz = null;
    if (north && south && north.cz !== south.cz) {
      dzdz = (north.ground - south.ground) / (north.cz - south.cz);
    } else if (north && north.cz !== node.cz) {
      dzdz = (north.ground - node.ground) / (north.cz - node.cz);
    } else if (south && node.cz !== south.cz) {
      dzdz = (node.ground - south.ground) / (node.cz - south.cz);
    }

    if (dzdx === null || dzdz === null) {
      let sumWX = 0, sumWZ = 0, sumWAxisX = 0, sumWAxisZ = 0;
      for (let ox = -1; ox <= 1; ox++) {
        for (let oz = -1; oz <= 1; oz++) {
          if (ox === 0 && oz === 0) continue;
          const nb = grid.get(`${node.ix + ox}:${node.iz + oz}`);
          if (!nb) continue;
          const dx = nb.cx - node.cx;
          const dz = nb.cz - node.cz;
          const dist2 = dx * dx + dz * dz;
          if (dist2 <= 0) continue;
          const dg = nb.ground - node.ground;
          const weight = 1 / dist2;
          if (Math.abs(dx) > 1e-6) {
            const wX = weight * ((dx * dx) / dist2);
            sumWX += (dg / dx) * wX;
            sumWAxisX += wX;
          }
          if (Math.abs(dz) > 1e-6) {
            const wZ = weight * ((dz * dz) / dist2);
            sumWZ += (dg / dz) * wZ;
            sumWAxisZ += wZ;
          }
        }
      }
      if (dzdx === null) dzdx = sumWAxisX > 0 ? sumWX / sumWAxisX : 0;
      if (dzdz === null) dzdz = sumWAxisZ > 0 ? sumWZ / sumWAxisZ : 0;
    }

    const ratio = Math.hypot(dzdx || 0, dzdz || 0);
    const slopeDeg = Math.atan(ratio) * (180 / Math.PI);
    const slopePct = ratio * 100;

    degValues.push(slopeDeg);
    items.push({ cell: node.cell, slopeDeg, slopePct });
  }

  const sorted = [...degValues].sort((a, b) => a - b);
  const minDeg = sorted[0] ?? 0;
  const maxDeg = sorted[sorted.length - 1] ?? 0;
  const p98Idx = Math.min(sorted.length - 1, Math.floor(sorted.length * 0.98));
  const p98Deg = sorted[p98Idx] ?? maxDeg;
  const scaleMaxDeg = Math.max(0.5, p98Deg || maxDeg || 1.0);
  const meanDeg = degValues.length
    ? degValues.reduce((acc, v) => acc + v, 0) / degValues.length
    : 0;
  const maxPct = Math.tan((scaleMaxDeg * Math.PI) / 180) * 100;

  return {
    items,
    stats: { minDeg, maxDeg, scaleMaxDeg, meanDeg, maxPct },
  };
}

function computeSlopeStats(degValues) {
  const sorted = [...degValues].sort((a, b) => a - b);
  const minDeg = sorted[0] ?? 0;
  const maxDeg = sorted[sorted.length - 1] ?? 0;
  const p98Idx = Math.min(sorted.length - 1, Math.floor(sorted.length * 0.98));
  const p98Deg = sorted[p98Idx] ?? maxDeg;
  const scaleMaxDeg = Math.max(0.5, p98Deg || maxDeg || 1.0);
  const meanDeg = degValues.length
    ? degValues.reduce((acc, v) => acc + v, 0) / degValues.length
    : 0;
  const maxPct = Math.tan((scaleMaxDeg * Math.PI) / 180) * 100;
  return { minDeg, maxDeg, scaleMaxDeg, meanDeg, maxPct };
}

/**
 * Interpolates a Cesium.Color across the terrain slope color ramp.
 */
export function getSlopeColor(slopeDeg, scaleMaxDeg) {
  const t = Math.min(1.0, Math.max(0.0, slopeDeg / (scaleMaxDeg || 1.0)));

  let lower = SLOPE_COLOR_STOPS[0];
  let upper = SLOPE_COLOR_STOPS[SLOPE_COLOR_STOPS.length - 1];
  for (let i = 0; i < SLOPE_COLOR_STOPS.length - 1; i++) {
    if (t >= SLOPE_COLOR_STOPS[i].t && t <= SLOPE_COLOR_STOPS[i + 1].t) {
      lower = SLOPE_COLOR_STOPS[i];
      upper = SLOPE_COLOR_STOPS[i + 1];
      break;
    }
  }

  const span = upper.t - lower.t || 1;
  const f = (t - lower.t) / span;
  return new Cesium.Color(
    lower.rgb[0] + f * (upper.rgb[0] - lower.rgb[0]),
    lower.rgb[1] + f * (upper.rgb[1] - lower.rgb[1]),
    lower.rgb[2] + f * (upper.rgb[2] - lower.rgb[2]),
    0.76
  );
}

function updateSlopeLegend(visible) {
  const legend = document.getElementById('slope-legend');
  if (!legend) return;

  legend.hidden = !visible || !slopeStats;
  if (!visible || !slopeStats) return;

  const maxEl = document.getElementById('slope-legend-max');
  const meanEl = document.getElementById('slope-legend-mean');
  if (maxEl) {
    maxEl.textContent = `≥ ${slopeStats.scaleMaxDeg.toFixed(1)}° (${slopeStats.maxPct.toFixed(1)}%)`;
  }
  if (meanEl) {
    meanEl.textContent = t('slope.summary', {
      mean: slopeStats.meanDeg.toFixed(2),
      max: slopeStats.maxDeg.toFixed(2),
    });
  }
}

export function refreshSlopeLegendLanguage() {
  const legend = document.getElementById('slope-legend');
  if (legend && !legend.hidden) {
    updateSlopeLegend(true);
  }
}

function addSlopeBucketVertex(bucket, bandMap, vIdx, cart) {
  const cached = bandMap.get(vIdx);
  if (cached !== undefined) return cached;
  const localIdx = bucket.positions.length / 3;
  bandMap.set(vIdx, localIdx);
  bucket.positions.push(cart.x, cart.y, cart.z);
  return localIdx;
}

export function buildTinSlopeBuckets(terrainTin, vScale = 1) {
  const { vertices, triangles } = terrainTin;
  const vCount = vertices.length / 3;
  const tCount = triangles.length / 3;

  const degValues = [];
  const triSlopes = [];

  for (let t = 0; t < tCount; t++) {
    let i0 = triangles[t * 3];
    let i1 = triangles[t * 3 + 1];
    let i2 = triangles[t * 3 + 2];

    const ax = vertices[i0 * 3];
    const az = vertices[i0 * 3 + 1];
    const ae = vertices[i0 * 3 + 2];

    const ux = vertices[i1 * 3] - ax;
    const uz = vertices[i1 * 3 + 1] - az;
    const ue = vertices[i1 * 3 + 2] - ae;

    const vx = vertices[i2 * 3] - ax;
    const vz = vertices[i2 * 3 + 1] - az;
    const ve = vertices[i2 * 3 + 2] - ae;

    const nx = uz * ve - ue * vz;
    const ny = ue * vx - ux * ve;
    const nz = ux * vz - uz * vx;
    if (Math.abs(nz) < 1e-10) continue;

    if (nz < 0) [i1, i2] = [i2, i1];

    const ratio = Math.hypot(nx, ny) / Math.abs(nz);
    const slopeDeg = Math.atan(ratio) * (180 / Math.PI);
    degValues.push(slopeDeg);
    triSlopes.push(i0, i1, i2, slopeDeg);
  }

  if (!triSlopes.length) return null;

  const stats = computeSlopeStats(degValues);
  const posCartesians = new Array(vCount);
  for (let v = 0; v < vCount; v++) {
    const wgs = localToWgs84(vertices[v * 3], vertices[v * 3 + 1]);
    posCartesians[v] = Cesium.Cartesian3.fromDegrees(
      wgs.lon,
      wgs.lat,
      (vertices[v * 3 + 2] + 0.02) * vScale
    );
  }

  const buckets = Array.from({ length: SLOPE_BANDS }, () => ({
    positions: [],
    indices: [],
  }));
  const bandMaps = Array.from({ length: SLOPE_BANDS }, () => new Map());

  for (let k = 0; k < triSlopes.length; k += 4) {
    const i0 = triSlopes[k];
    const i1 = triSlopes[k + 1];
    const i2 = triSlopes[k + 2];
    const slopeDeg = triSlopes[k + 3];

    const t = Math.min(1.0, Math.max(0.0, slopeDeg / (stats.scaleMaxDeg || 1.0)));
    const bandIdx = Math.min(SLOPE_BANDS - 1, Math.floor(t * SLOPE_BANDS));
    const bucket = buckets[bandIdx];
    const bMap = bandMaps[bandIdx];

    const a = addSlopeBucketVertex(bucket, bMap, i0, posCartesians[i0]);
    const b = addSlopeBucketVertex(bucket, bMap, i1, posCartesians[i1]);
    const c = addSlopeBucketVertex(bucket, bMap, i2, posCartesians[i2]);
    bucket.indices.push(a, b, c);
  }

  return { buckets, stats };
}

function finalizeSlopePrimitive(viewer, buckets, stats, initialVisible) {
  const instances = [];
  for (let b = 0; b < SLOPE_BANDS; b++) {
    const bucket = buckets[b];
    if (!bucket.indices.length) continue;

    const posTyped = new Float64Array(bucket.positions);
    const vertexCount = bucket.positions.length / 3;
    const idxTyped = vertexCount > 65535
      ? new Uint32Array(bucket.indices)
      : new Uint16Array(bucket.indices);

    const bandDeg = ((b + 0.5) / SLOPE_BANDS) * stats.scaleMaxDeg;
    const color = getSlopeColor(bandDeg, stats.scaleMaxDeg);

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

  if (!instances.length) return;

  slopePrimitive = new Cesium.Primitive({
    geometryInstances: instances,
    appearance: new Cesium.PerInstanceColorAppearance({
      flat: true,
      translucent: true,
    }),
    asynchronous: false,
    allowPicking: false,
    show: Boolean(initialVisible),
  });

  viewer.scene.primitives.add(slopePrimitive);
  updateSlopeLegend(Boolean(initialVisible));
}

/**
 * Builds the terrain slope visualization primitive from terrain_tin, terrain_grid, or /api/scene cells.
 */
export function buildSlopeLayer(viewer, cells, initialVisible = false, terrainGrid = null, vScale = verticalScale, terrainTin = null) {
  if (!viewer) return;

  verticalScale = Math.max(1, Number(vScale) || 1);
  lastSlopeBuildArgs = { viewer, cells, terrainGrid, terrainTin };

  if (slopePrimitive) {
    viewer.scene.primitives.remove(slopePrimitive);
    slopePrimitive = null;
  }

  if (!initialVisible) {
    // Defer computing 20k+ slope cells / 189k TIN triangles until the user enables the slope layer
    pendingSlopeArgs = { viewer, cells, terrainGrid, terrainTin };
    updateSlopeLegend(false);
    return;
  }
  pendingSlopeArgs = null;

  if (terrainTin?.vertices?.length && terrainTin?.triangles?.length) {
    const tinSlope = buildTinSlopeBuckets(terrainTin, verticalScale);
    if (tinSlope) {
      slopeStats = tinSlope.stats;
      finalizeSlopePrimitive(viewer, tinSlope.buckets, tinSlope.stats, initialVisible);
      return;
    }
  }

  const { items, stats } = computeCellSlopes(cells, terrainGrid);
  if (!items.length) return;
  slopeStats = stats;

  const buckets = Array.from({ length: SLOPE_BANDS }, () => ({
    positions: [],
    indices: [],
  }));

  for (const { cell, slopeDeg } of items) {
    const cSW = localToWgs84(cell.x, cell.z);
    const cSE = localToWgs84(cell.x + cell.width, cell.z);
    const cNE = localToWgs84(cell.x + cell.width, cell.z + cell.depth);
    const cNW = localToWgs84(cell.x, cell.z + cell.depth);

    // Sit cleanly above solid 3D terrain ((ground - 0.05) * scale) and below flood water ((ground + >= 0.08) * scale)
    const alt = (0.02 + cell.ground) * verticalScale;
    const pSW = Cesium.Cartesian3.fromDegrees(cSW.lon, cSW.lat, alt);
    const pSE = Cesium.Cartesian3.fromDegrees(cSE.lon, cSE.lat, alt);
    const pNE = Cesium.Cartesian3.fromDegrees(cNE.lon, cNE.lat, alt);
    const pNW = Cesium.Cartesian3.fromDegrees(cNW.lon, cNW.lat, alt);

    const t = Math.min(1.0, Math.max(0.0, slopeDeg / (stats.scaleMaxDeg || 1.0)));
    const bandIdx = Math.min(SLOPE_BANDS - 1, Math.floor(t * SLOPE_BANDS));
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

  finalizeSlopePrimitive(viewer, buckets, stats, initialVisible);
}

export function setSlopeVisibility(visible) {
  const show = Boolean(visible);
  if (show && !slopePrimitive && pendingSlopeArgs) {
    const args = pendingSlopeArgs;
    pendingSlopeArgs = null;
    buildSlopeLayer(args.viewer, args.cells, true, args.terrainGrid, verticalScale, args.terrainTin);
    return;
  }
  if (slopePrimitive) {
    slopePrimitive.show = show;
  }
  updateSlopeLegend(show);
}

export function setSlopeVerticalScale(scale = 1) {
  verticalScale = Math.max(1, Number(scale) || 1);
  if (slopePrimitive && lastSlopeBuildArgs) {
    const show = slopePrimitive.show;
    buildSlopeLayer(
      lastSlopeBuildArgs.viewer,
      lastSlopeBuildArgs.cells,
      show,
      lastSlopeBuildArgs.terrainGrid,
      verticalScale,
      lastSlopeBuildArgs.terrainTin
    );
  }
}

export function getSlopeStats() {
  return slopeStats;
}
