/**
 * Solid 3D Terrain Surface, Hypsometric Shading, 5m Contour Lines & Perimeter Skirt
 * Supports interactive vertical exaggeration (1x..5x) while keeping getTerrainHeightAt()
 * strictly anchored in true unscaled DVR90 metres.
 */
import { localToWgs84 } from './utils.js';
import { BELLINGE_LAT, BELLINGE_LON } from './config.js';

let terrainPrimitive = null;
let contourPrimitive = null;
let terrainStats = null;
let terrainSampler = null;
let verticalScale = 1;
let lastTerrainArgs = null;

const ELEV_BANDS = 24;
const ELEV_COLOR_STOPS = [
  { t: 0.00, rgb: [0.09, 0.20, 0.25] }, // #163240 low flood-prone valley
  { t: 0.25, rgb: [0.14, 0.28, 0.26] }, // #234742 lower bench
  { t: 0.50, rgb: [0.27, 0.33, 0.25] }, // #465341 mid slope
  { t: 0.75, rgb: [0.43, 0.36, 0.27] }, // #6e5d44 upper rise
  { t: 1.00, rgb: [0.60, 0.51, 0.38] }, // #998160 ridge crest
];

const SKIRT_COLOR = new Cesium.Color(0.06, 0.07, 0.08, 1.0);

function median(values, fallback) {
  if (!values.length) return fallback;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 !== 0
    ? sorted[mid]
    : (sorted[mid - 1] + sorted[mid]) / 2;
}

/**
 * Expands compact terrain_grid (or falls back to raw cells) into uniform grid records.
 */
export function expandTerrainCells(terrainGrid, fallbackCells) {
  if (terrainGrid && Array.isArray(terrainGrid.heights) && terrainGrid.heights.length) {
    const cols = Number(terrainGrid.cols || 0);
    const rows = Number(terrainGrid.rows || 0);
    const w = Number(terrainGrid.cell_w || 20);
    const h = Number(terrainGrid.cell_h || 20);
    const ox = Number(terrainGrid.origin_x || 0);
    const oz = Number(terrainGrid.origin_z || 0);
    const cells = [];

    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const val = terrainGrid.heights[r * cols + c];
        if (val === null || val === undefined) continue;
        cells.push({
          x: ox + c * w,
          z: oz + r * h,
          width: w,
          depth: h,
          ground: Number(val),
          ix: c,
          iz: r,
        });
      }
    }
    if (cells.length) {
      return { cells, stepX: w, stepZ: h };
    }
  }

  const raw = fallbackCells || [];
  const widths = raw.map(c => Number(c.width)).filter(v => v > 0);
  const depths = raw.map(c => Number(c.depth)).filter(v => v > 0);
  const stepX = median(widths, 20);
  const stepZ = median(depths, 20);

  const cells = raw.map(c => {
    const w = Number(c.width || stepX);
    const d = Number(c.depth || stepZ);
    const x = Number(c.x);
    const z = Number(c.z);
    return {
      x,
      z,
      width: w,
      depth: d,
      ground: Number(c.ground || 0),
      ix: Math.round((x + w / 2) / stepX),
      iz: Math.round((z + d / 2) / stepZ),
    };
  });

  return { cells, stepX, stepZ };
}

/**
 * Extracts marching-squares topographic contour line segments at stepMeters (default 5 m).
 * Returns { minor, major } arrays of [x1, z1, level, x2, z2, level] (major at 10 m multiples).
 */
export function extractContourSegments(cells, getCornerGround, minGround, maxGround, stepMeters = 5) {
  const minor = [];
  const major = [];
  if (!cells.length || !Number.isFinite(minGround) || !Number.isFinite(maxGround) || stepMeters <= 0) {
    return { minor, major };
  }

  const startLevel = Math.ceil(minGround / stepMeters) * stepMeters;
  const endLevel = Math.floor(maxGround / stepMeters) * stepMeters;
  if (endLevel < startLevel) return { minor, major };

  const interpEdge = (ax, az, ah, bx, bz, bh, level) => {
    const dh = bh - ah;
    const t = Math.abs(dh) < 1e-6 ? 0.5 : Math.min(1, Math.max(0, (level - ah) / dh));
    return [ax + t * (bx - ax), az + t * (bz - az)];
  };

  for (const node of cells) {
    const { x, z, width, depth, ix, iz } = node;
    const hSW = getCornerGround(ix, iz);
    const hSE = getCornerGround(ix + 1, iz);
    const hNE = getCornerGround(ix + 1, iz + 1);
    const hNW = getCornerGround(ix, iz + 1);

    const cellMin = Math.min(hSW, hSE, hNE, hNW);
    const cellMax = Math.max(hSW, hSE, hNE, hNW);

    for (let level = startLevel; level <= endLevel + 1e-6; level += stepMeters) {
      if (level < cellMin || level > cellMax) continue;

      const pts = [];
      // Edge 0: SW -> SE
      if ((hSW < level) !== (hSE < level)) pts.push(interpEdge(x, z, hSW, x + width, z, hSE, level));
      // Edge 1: SE -> NE
      if ((hSE < level) !== (hNE < level)) pts.push(interpEdge(x + width, z, hSE, x + width, z + depth, hNE, level));
      // Edge 2: NE -> NW
      if ((hNE < level) !== (hNW < level)) pts.push(interpEdge(x + width, z + depth, hNE, x, z + depth, hNW, level));
      // Edge 3: NW -> SW
      if ((hNW < level) !== (hSW < level)) pts.push(interpEdge(x, z + depth, hNW, x, z, hSW, level));

      if (pts.length >= 2) {
        const target = Math.abs(Math.round(level) % (stepMeters * 2)) < 1e-6 ? major : minor;
        target.push(pts[0][0], pts[0][1], level, pts[1][0], pts[1][1], level);
        if (pts.length === 4) {
          target.push(pts[2][0], pts[2][1], level, pts[3][0], pts[3][1], level);
        }
      }
    }
  }

  return { minor, major };
}

/**
 * Extracts topographic contour segments across adaptive 2.5D TIN triangles (default 5 m).
 */
export function extractTinContourSegments(vertices, triangles, minGround, maxGround, stepMeters = 5) {
  const minor = [];
  const major = [];
  if (!vertices?.length || !triangles?.length || !Number.isFinite(minGround) || !Number.isFinite(maxGround) || stepMeters <= 0) {
    return { minor, major };
  }

  const startLevel = Math.ceil(minGround / stepMeters) * stepMeters;
  const endLevel = Math.floor(maxGround / stepMeters) * stepMeters;
  if (endLevel < startLevel) return { minor, major };

  const interpEdge = (ax, az, ah, bx, bz, bh, level) => {
    const dh = bh - ah;
    const t = Math.abs(dh) < 1e-6 ? 0.5 : Math.min(1, Math.max(0, (level - ah) / dh));
    return [ax + t * (bx - ax), az + t * (bz - az)];
  };

  const tCount = triangles.length / 3;
  for (let t = 0; t < tCount; t++) {
    const i0 = triangles[t * 3];
    const i1 = triangles[t * 3 + 1];
    const i2 = triangles[t * 3 + 2];

    const x0 = vertices[i0 * 3], z0 = vertices[i0 * 3 + 1], h0 = vertices[i0 * 3 + 2];
    const x1 = vertices[i1 * 3], z1 = vertices[i1 * 3 + 1], h1 = vertices[i1 * 3 + 2];
    const x2 = vertices[i2 * 3], z2 = vertices[i2 * 3 + 1], h2 = vertices[i2 * 3 + 2];

    const triMin = Math.min(h0, h1, h2);
    const triMax = Math.max(h0, h1, h2);

    for (let level = startLevel; level <= endLevel + 1e-6; level += stepMeters) {
      if (level < triMin || level > triMax) continue;

      const pts = [];
      if ((h0 < level) !== (h1 < level)) pts.push(interpEdge(x0, z0, h0, x1, z1, h1, level));
      if ((h1 < level) !== (h2 < level)) pts.push(interpEdge(x1, z1, h1, x2, z2, h2, level));
      if ((h2 < level) !== (h0 < level)) pts.push(interpEdge(x2, z2, h2, x0, z0, h0, level));

      if (pts.length >= 2) {
        const target = Math.abs(Math.round(level) % (stepMeters * 2)) < 1e-6 ? major : minor;
        target.push(pts[0][0], pts[0][1], level, pts[1][0], pts[1][1], level);
      }
    }
  }

  return { minor, major };
}

function getBandColor(t) {
  const clamped = Math.min(1.0, Math.max(0.0, t));
  let lower = ELEV_COLOR_STOPS[0];
  let upper = ELEV_COLOR_STOPS[ELEV_COLOR_STOPS.length - 1];
  for (let i = 0; i < ELEV_COLOR_STOPS.length - 1; i++) {
    if (clamped >= ELEV_COLOR_STOPS[i].t && clamped <= ELEV_COLOR_STOPS[i + 1].t) {
      lower = ELEV_COLOR_STOPS[i];
      upper = ELEV_COLOR_STOPS[i + 1];
      break;
    }
  }
  const f = (clamped - lower.t) / (upper.t - lower.t || 1);
  return new Cesium.Color(
    lower.rgb[0] + f * (upper.rgb[0] - lower.rgb[0]),
    lower.rgb[1] + f * (upper.rgb[1] - lower.rgb[1]),
    lower.rgb[2] + f * (upper.rgb[2] - lower.rgb[2]),
    1.0
  );
}

function pushQuad(bucket, p0, p1, p2, p3, n0, n1, n2, n3) {
  const baseIdx = bucket.positions.length / 3;
  bucket.positions.push(
    p0.x, p0.y, p0.z,
    p1.x, p1.y, p1.z,
    p2.x, p2.y, p2.z,
    p3.x, p3.y, p3.z
  );
  if (bucket.normals) {
    bucket.normals.push(
      n0.x, n0.y, n0.z,
      n1.x, n1.y, n1.z,
      n2.x, n2.y, n2.z,
      n3.x, n3.y, n3.z
    );
  }
  bucket.indices.push(baseIdx, baseIdx + 1, baseIdx + 2, baseIdx, baseIdx + 2, baseIdx + 3);
}

function pushSkirtQuad(bucket, topA, topB, baseA, baseB) {
  const e1 = Cesium.Cartesian3.subtract(topB, topA, new Cesium.Cartesian3());
  const e2 = Cesium.Cartesian3.subtract(baseA, topA, new Cesium.Cartesian3());
  const n = Cesium.Cartesian3.cross(e1, e2, new Cesium.Cartesian3());
  if (Cesium.Cartesian3.magnitudeSquared(n) < 1e-10) return;
  Cesium.Cartesian3.normalize(n, n);
  pushQuad(bucket, topA, topB, baseB, baseA, n, n, n, n);
}

function buildBucketGeometry(bucket, withNormals, primitiveType = Cesium.PrimitiveType.TRIANGLES) {
  const posTyped = new Float64Array(bucket.positions);
  const vertexCount = bucket.positions.length / 3;
  const idxTyped = vertexCount > 65535
    ? new Uint32Array(bucket.indices)
    : new Uint16Array(bucket.indices);

  const attributes = {
    position: new Cesium.GeometryAttribute({
      componentDatatype: Cesium.ComponentDatatype.DOUBLE,
      componentsPerAttribute: 3,
      values: posTyped,
    }),
  };

  if (withNormals) {
    attributes.normal = new Cesium.GeometryAttribute({
      componentDatatype: Cesium.ComponentDatatype.FLOAT,
      componentsPerAttribute: 3,
      values: new Float32Array(bucket.normals),
    });
  }

  return new Cesium.Geometry({
    attributes,
    indices: idxTyped,
    primitiveType,
    boundingSphere: Cesium.BoundingSphere.fromVertices(posTyped),
  });
}

function buildContourPrimitive(viewer, segments, vScale, visible) {
  if (contourPrimitive) {
    viewer.scene.primitives.remove(contourPrimitive);
    contourPrimitive = null;
  }

  const instances = [];
  const defs = [
    { arr: segments.minor, color: new Cesium.Color(0.89, 0.91, 0.94, 0.24) },
    { arr: segments.major, color: new Cesium.Color(0.97, 0.98, 0.99, 0.48) },
  ];

  for (const { arr, color } of defs) {
    if (!arr.length) continue;
    const bucket = { positions: [], indices: [] };
    for (let i = 0; i < arr.length; i += 6) {
      const c1 = localToWgs84(arr[i], arr[i + 1]);
      const c2 = localToWgs84(arr[i + 3], arr[i + 4]);
      const alt = (arr[i + 2] + 0.04) * vScale;
      const p1 = Cesium.Cartesian3.fromDegrees(c1.lon, c1.lat, alt);
      const p2 = Cesium.Cartesian3.fromDegrees(c2.lon, c2.lat, alt);
      const idx = bucket.positions.length / 3;
      bucket.positions.push(p1.x, p1.y, p1.z, p2.x, p2.y, p2.z);
      bucket.indices.push(idx, idx + 1);
    }
    instances.push(
      new Cesium.GeometryInstance({
        geometry: buildBucketGeometry(bucket, false, Cesium.PrimitiveType.LINES),
        attributes: {
          color: Cesium.ColorGeometryInstanceAttribute.fromColor(color),
        },
      })
    );
  }

  if (!instances.length) return;

  contourPrimitive = new Cesium.Primitive({
    geometryInstances: instances,
    appearance: new Cesium.PerInstanceColorAppearance({
      flat: true,
      translucent: true,
    }),
    asynchronous: false,
    allowPicking: false,
    show: Boolean(visible),
  });
  viewer.scene.primitives.add(contourPrimitive);
}

function updateElevationLegend() {
  if (typeof document === 'undefined' || !terrainStats) return;
  const minEl = document.getElementById('elev-legend-min');
  const maxEl = document.getElementById('elev-legend-max');
  if (minEl) minEl.textContent = `${terrainStats.minGround.toFixed(1)} m`;
  if (maxEl) maxEl.textContent = `${terrainStats.maxGround.toFixed(1)} m`;
}

function addBucketVertex(bucket, bandMap, vIdx, cart, norm) {
  const cached = bandMap.get(vIdx);
  if (cached !== undefined) return cached;
  const localIdx = bucket.positions.length / 3;
  bandMap.set(vIdx, localIdx);
  bucket.positions.push(cart.x, cart.y, cart.z);
  bucket.normals.push(norm.x, norm.y, norm.z);
  return localIdx;
}

function createTinSampler(vertices, triangles) {
  const bucketSize = 40;
  const bins = new Map();
  const tCount = triangles.length / 3;

  for (let t = 0; t < tCount; t++) {
    const i0 = triangles[t * 3];
    const i1 = triangles[t * 3 + 1];
    const i2 = triangles[t * 3 + 2];
    const minX = Math.min(vertices[i0 * 3], vertices[i1 * 3], vertices[i2 * 3]);
    const maxX = Math.max(vertices[i0 * 3], vertices[i1 * 3], vertices[i2 * 3]);
    const minZ = Math.min(vertices[i0 * 3 + 1], vertices[i1 * 3 + 1], vertices[i2 * 3 + 1]);
    const maxZ = Math.max(vertices[i0 * 3 + 1], vertices[i1 * 3 + 1], vertices[i2 * 3 + 1]);

    const gx0 = Math.floor(minX / bucketSize);
    const gx1 = Math.floor(maxX / bucketSize);
    const gz0 = Math.floor(minZ / bucketSize);
    const gz1 = Math.floor(maxZ / bucketSize);
    for (let gx = gx0; gx <= gx1; gx++) {
      for (let gz = gz0; gz <= gz1; gz++) {
        const key = `${gx}:${gz}`;
        let list = bins.get(key);
        if (!list) {
          list = [];
          bins.set(key, list);
        }
        list.push(t);
      }
    }
  }

  return (x, z) => {
    const gx = Math.floor(x / bucketSize);
    const gz = Math.floor(z / bucketSize);
    const candidates = bins.get(`${gx}:${gz}`);
    if (!candidates) return null;

    for (const t of candidates) {
      const i0 = triangles[t * 3];
      const i1 = triangles[t * 3 + 1];
      const i2 = triangles[t * 3 + 2];

      const x0 = vertices[i0 * 3], z0 = vertices[i0 * 3 + 1];
      const x1 = vertices[i1 * 3], z1 = vertices[i1 * 3 + 1];
      const x2 = vertices[i2 * 3], z2 = vertices[i2 * 3 + 1];

      const denom = (z1 - z2) * (x0 - x2) + (x2 - x1) * (z0 - z2);
      if (Math.abs(denom) < 1e-10) continue;

      const u = ((z1 - z2) * (x - x2) + (x2 - x1) * (z - z2)) / denom;
      const v = ((z2 - z0) * (x - x2) + (x0 - x2) * (z - z2)) / denom;
      const w = 1 - u - v;
      if (u >= -1e-4 && v >= -1e-4 && w >= -1e-4) {
        const h = u * vertices[i0 * 3 + 2] + v * vertices[i1 * 3 + 2] + w * vertices[i2 * 3 + 2];
        return h - 0.05;
      }
    }
    return null;
  };
}

function buildTinTerrainBuckets(terrainTin, enuMatrix, vScale) {
  const { vertices, triangles } = terrainTin;
  const vCount = vertices.length / 3;
  const tCount = triangles.length / 3;

  let minGround = Infinity;
  let maxGround = -Infinity;
  for (let v = 0; v < vCount; v++) {
    const elev = vertices[v * 3 + 2];
    if (elev < minGround) minGround = elev;
    if (elev > maxGround) maxGround = elev;
  }

  terrainStats = { minGround, maxGround };
  updateElevationLegend();
  const groundSpan = maxGround - minGround;

  const wgsPoints = new Array(vCount);
  const posCartesians = new Array(vCount);
  for (let v = 0; v < vCount; v++) {
    const vx = vertices[v * 3];
    const vz = vertices[v * 3 + 1];
    const elev = vertices[v * 3 + 2];
    const wgs = localToWgs84(vx, vz);
    wgsPoints[v] = wgs;
    posCartesians[v] = Cesium.Cartesian3.fromDegrees(wgs.lon, wgs.lat, (elev - 0.05) * vScale);
  }

  const normAcc = new Float64Array(vCount * 3);
  const orientedTris = [];
  const edgeMap = new Map();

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

    let nx = uz * ve - ue * vz;
    let ny = ue * vx - ux * ve;
    let nz = ux * vz - uz * vx;
    if (Math.abs(nz) < 1e-10) continue;

    if (nz < 0) {
      [i1, i2] = [i2, i1];
      nx = -nx;
      ny = -ny;
      nz = -nz;
    }

    for (const idx of [i0, i1, i2]) {
      normAcc[idx * 3] += nx;
      normAcc[idx * 3 + 1] += ny;
      normAcc[idx * 3 + 2] += nz;
    }

    for (const [u, v] of [[i0, i1], [i1, i2], [i2, i0]]) {
      const key = u < v ? `${u}:${v}` : `${v}:${u}`;
      const existing = edgeMap.get(key);
      if (existing) {
        existing.count += 1;
      } else {
        edgeMap.set(key, { count: 1, u, v });
      }
    }

    const triElev = (vertices[i0 * 3 + 2] + vertices[i1 * 3 + 2] + vertices[i2 * 3 + 2]) / 3;
    orientedTris.push(i0, i1, i2, triElev);
  }

  const vertNormals = new Array(vCount);
  const enuVec = new Cesium.Cartesian3();
  const normalAmp = 2.5 * vScale;
  for (let v = 0; v < vCount; v++) {
    const nx = normAcc[v * 3] * normalAmp;
    const ny = normAcc[v * 3 + 1] * normalAmp;
    const nz = normAcc[v * 3 + 2];
    const mag = Math.hypot(nx, ny, nz);
    if (mag > 1e-12) {
      Cesium.Cartesian3.fromElements(nx / mag, ny / mag, nz / mag, enuVec);
    } else {
      Cesium.Cartesian3.fromElements(0, 0, 1, enuVec);
    }
    const ecef = Cesium.Matrix4.multiplyByPointAsVector(enuMatrix, enuVec, new Cesium.Cartesian3());
    Cesium.Cartesian3.normalize(ecef, ecef);
    vertNormals[v] = ecef;
  }

  const elevBuckets = Array.from({ length: ELEV_BANDS }, () => ({
    positions: [],
    normals: [],
    indices: [],
  }));
  const bandMaps = Array.from({ length: ELEV_BANDS }, () => new Map());

  for (let k = 0; k < orientedTris.length; k += 4) {
    const i0 = orientedTris[k];
    const i1 = orientedTris[k + 1];
    const i2 = orientedTris[k + 2];
    const triElev = orientedTris[k + 3];

    const t = groundSpan > 1e-4 ? Math.min(1.0, Math.max(0.0, (triElev - minGround) / groundSpan)) : 0.5;
    const bandIdx = Math.min(ELEV_BANDS - 1, Math.floor(t * ELEV_BANDS));
    const bucket = elevBuckets[bandIdx];
    const bMap = bandMaps[bandIdx];

    const a = addBucketVertex(bucket, bMap, i0, posCartesians[i0], vertNormals[i0]);
    const b = addBucketVertex(bucket, bMap, i1, posCartesians[i1], vertNormals[i1]);
    const c = addBucketVertex(bucket, bMap, i2, posCartesians[i2], vertNormals[i2]);
    bucket.indices.push(a, b, c);
  }

  const skirtBucket = { positions: [], normals: [], indices: [] };
  const baseAlt = Math.min(0.0, (minGround - 0.5) * vScale);
  for (const edge of edgeMap.values()) {
    if (edge.count !== 1) continue;
    const wU = wgsPoints[edge.u];
    const wV = wgsPoints[edge.v];
    const bU = Cesium.Cartesian3.fromDegrees(wU.lon, wU.lat, baseAlt);
    const bV = Cesium.Cartesian3.fromDegrees(wV.lon, wV.lat, baseAlt);
    pushSkirtQuad(skirtBucket, posCartesians[edge.v], posCartesians[edge.u], bV, bU);
  }

  return { elevBuckets, skirtBucket, minGround, maxGround };
}

function finalizeTerrainPrimitive(viewer, elevBuckets, skirtBucket, initialVisible) {
  const instances = [];
  for (let b = 0; b < ELEV_BANDS; b++) {
    const bucket = elevBuckets[b];
    if (!bucket.indices.length) continue;
    const bandColor = getBandColor((b + 0.5) / ELEV_BANDS);
    instances.push(
      new Cesium.GeometryInstance({
        geometry: buildBucketGeometry(bucket, true),
        attributes: {
          color: Cesium.ColorGeometryInstanceAttribute.fromColor(bandColor),
        },
      })
    );
  }

  if (skirtBucket.indices.length) {
    instances.push(
      new Cesium.GeometryInstance({
        geometry: buildBucketGeometry(skirtBucket, true),
        attributes: {
          color: Cesium.ColorGeometryInstanceAttribute.fromColor(SKIRT_COLOR),
        },
      })
    );
  }

  if (!instances.length) return;

  terrainPrimitive = new Cesium.Primitive({
    geometryInstances: instances,
    appearance: new Cesium.PerInstanceColorAppearance({
      flat: false,
      translucent: false,
      closed: false,
    }),
    asynchronous: false,
    allowPicking: false,
    show: Boolean(initialVisible),
  });

  viewer.scene.primitives.add(terrainPrimitive);
}

/**
 * Builds the solid 3D terrain mesh (2.5D Adaptive TIN preferred, uniform grid fallback) + 5m contours.
 */
export function buildSolidTerrain(viewer, fallbackCells, initialVisible = true, terrainGrid = null, vScale = verticalScale, terrainTin = null) {
  if (!viewer) return;

  verticalScale = Math.max(1, Number(vScale) || 1);
  lastTerrainArgs = { viewer, fallbackCells, terrainGrid, terrainTin };

  if (terrainPrimitive) {
    viewer.scene.primitives.remove(terrainPrimitive);
    terrainPrimitive = null;
  }
  if (contourPrimitive) {
    viewer.scene.primitives.remove(contourPrimitive);
    contourPrimitive = null;
  }
  terrainSampler = null;

  const originPos = Cesium.Cartesian3.fromDegrees(BELLINGE_LON, BELLINGE_LAT, 0);
  const enuMatrix = Cesium.Transforms.eastNorthUpToFixedFrame(originPos);

  if (terrainTin?.vertices?.length && terrainTin?.triangles?.length) {
    const { elevBuckets, skirtBucket, minGround, maxGround } = buildTinTerrainBuckets(
      terrainTin,
      enuMatrix,
      verticalScale
    );
    terrainSampler = createTinSampler(terrainTin.vertices, terrainTin.triangles);
    finalizeTerrainPrimitive(viewer, elevBuckets, skirtBucket, initialVisible);
    const contours = extractTinContourSegments(terrainTin.vertices, terrainTin.triangles, minGround, maxGround, 5);
    buildContourPrimitive(viewer, contours, verticalScale, initialVisible);
    return;
  }

  const { cells, stepX, stepZ } = expandTerrainCells(terrainGrid, fallbackCells);
  if (!cells.length) return;

  let minGround = Infinity;
  let maxGround = -Infinity;

  const grid = new Map();
  for (const node of cells) {
    if (node.ground < minGround) minGround = node.ground;
    if (node.ground > maxGround) maxGround = node.ground;
    grid.set(`${node.ix}:${node.iz}`, node);
  }

  terrainStats = { minGround, maxGround };
  updateElevationLegend();
  const groundSpan = maxGround - minGround;

  const hasCorner = (cix, ciz) => {
    for (const [ox, oz] of [[0, 0], [-1, 0], [0, -1], [-1, -1]]) {
      if (grid.has(`${cix + ox}:${ciz + oz}`)) return true;
    }
    return false;
  };

  const cornerHeightCache = new Map();
  const getCornerGround = (cix, ciz) => {
    const key = `${cix}:${ciz}`;
    if (cornerHeightCache.has(key)) return cornerHeightCache.get(key);

    let sum = 0;
    let count = 0;
    for (const [ox, oz] of [[0, 0], [-1, 0], [0, -1], [-1, -1]]) {
      const nb = grid.get(`${cix + ox}:${ciz + oz}`);
      if (nb) {
        sum += nb.ground;
        count++;
      }
    }
    const h = count > 0 ? sum / count : 0;
    cornerHeightCache.set(key, h);
    return h;
  };

  const cornerNormalCache = new Map();
  const normalAmp = 3.2 * verticalScale;
  const getCornerNormal = (cix, ciz) => {
    const key = `${cix}:${ciz}`;
    if (cornerNormalCache.has(key)) return cornerNormalCache.get(key);

    const hC = getCornerGround(cix, ciz);
    const hasE = hasCorner(cix + 1, ciz);
    const hasW = hasCorner(cix - 1, ciz);
    const hasN = hasCorner(cix, ciz + 1);
    const hasS = hasCorner(cix, ciz - 1);

    const dzdx = hasE && hasW
      ? (getCornerGround(cix + 1, ciz) - getCornerGround(cix - 1, ciz)) / (2 * stepX)
      : hasE
        ? (getCornerGround(cix + 1, ciz) - hC) / stepX
        : hasW
          ? (hC - getCornerGround(cix - 1, ciz)) / stepX
          : 0;

    const dzdz = hasN && hasS
      ? (getCornerGround(cix, ciz + 1) - getCornerGround(cix, ciz - 1)) / (2 * stepZ)
      : hasN
        ? (getCornerGround(cix, ciz + 1) - hC) / stepZ
        : hasS
          ? (hC - getCornerGround(cix, ciz - 1)) / stepZ
          : 0;

    const enuNormal = Cesium.Cartesian3.normalize(
      new Cesium.Cartesian3(-dzdx * normalAmp, -dzdz * normalAmp, 1.0),
      new Cesium.Cartesian3()
    );
    const ecefNormal = Cesium.Matrix4.multiplyByPointAsVector(
      enuMatrix,
      enuNormal,
      new Cesium.Cartesian3()
    );
    Cesium.Cartesian3.normalize(ecefNormal, ecefNormal);
    cornerNormalCache.set(key, ecefNormal);
    return ecefNormal;
  };

  const ox = terrainGrid ? Number(terrainGrid.origin_x || 0) : 0;
  const oz = terrainGrid ? Number(terrainGrid.origin_z || 0) : 0;
  const useOriginOffset = Boolean(terrainGrid && Array.isArray(terrainGrid.heights) && terrainGrid.heights.length);

  // Sampler ALWAYS returns unscaled real DVR90 ground elevation in metres
  terrainSampler = (x, z) => {
    const fx = useOriginOffset ? (x - ox) / stepX : x / stepX;
    const fz = useOriginOffset ? (z - oz) / stepZ : z / stepZ;
    const ix = Math.floor(fx);
    const iz = Math.floor(fz);

    if (!grid.has(`${ix}:${iz}`)) {
      for (let dx = -1; dx <= 1; dx++) {
        for (let dz = -1; dz <= 1; dz++) {
          const nb = grid.get(`${ix + dx}:${iz + dz}`);
          if (nb) return nb.ground - 0.05;
        }
      }
      return null;
    }

    const tx = Math.min(1.0, Math.max(0.0, fx - ix));
    const tz = Math.min(1.0, Math.max(0.0, fz - iz));
    const hSW = getCornerGround(ix, iz) - 0.05;
    const hSE = getCornerGround(ix + 1, iz) - 0.05;
    const hNE = getCornerGround(ix + 1, iz + 1) - 0.05;
    const hNW = getCornerGround(ix, iz + 1) - 0.05;

    const hS = hSW + (hSE - hSW) * tx;
    const hN = hNW + (hNE - hNW) * tx;
    return hS + (hN - hS) * tz;
  };

  const elevBuckets = Array.from({ length: ELEV_BANDS }, () => ({
    positions: [],
    normals: [],
    indices: [],
  }));
  const skirtBucket = { positions: [], normals: [], indices: [] };

  for (const node of cells) {
    const { x, z, width, depth, ix, iz, ground } = node;

    const hSW = (getCornerGround(ix, iz) - 0.05) * verticalScale;
    const hSE = (getCornerGround(ix + 1, iz) - 0.05) * verticalScale;
    const hNE = (getCornerGround(ix + 1, iz + 1) - 0.05) * verticalScale;
    const hNW = (getCornerGround(ix, iz + 1) - 0.05) * verticalScale;

    const cSW = localToWgs84(x, z);
    const cSE = localToWgs84(x + width, z);
    const cNE = localToWgs84(x + width, z + depth);
    const cNW = localToWgs84(x, z + depth);

    const pSW = Cesium.Cartesian3.fromDegrees(cSW.lon, cSW.lat, hSW);
    const pSE = Cesium.Cartesian3.fromDegrees(cSE.lon, cSE.lat, hSE);
    const pNE = Cesium.Cartesian3.fromDegrees(cNE.lon, cNE.lat, hNE);
    const pNW = Cesium.Cartesian3.fromDegrees(cNW.lon, cNW.lat, hNW);

    const nSW = getCornerNormal(ix, iz);
    const nSE = getCornerNormal(ix + 1, iz);
    const nNE = getCornerNormal(ix + 1, iz + 1);
    const nNW = getCornerNormal(ix, iz + 1);

    const t = groundSpan > 1e-4 ? Math.min(1.0, Math.max(0.0, (ground - minGround) / groundSpan)) : 0.5;
    const bandIdx = Math.min(ELEV_BANDS - 1, Math.floor(t * ELEV_BANDS));
    pushQuad(elevBuckets[bandIdx], pSW, pSE, pNE, pNW, nSW, nSE, nNE, nNW);

    // Emit outer perimeter skirt walls down to 0 m datum where adjacent cell is absent
    const baseAlt = Math.min(0.0, Math.min(hSW, hSE, hNE, hNW) - 0.5 * verticalScale);

    if (!grid.has(`${ix}:${iz - 1}`)) {
      const bSW = Cesium.Cartesian3.fromDegrees(cSW.lon, cSW.lat, baseAlt);
      const bSE = Cesium.Cartesian3.fromDegrees(cSE.lon, cSE.lat, baseAlt);
      pushSkirtQuad(skirtBucket, pSW, pSE, bSW, bSE);
    }
    if (!grid.has(`${ix + 1}:${iz}`)) {
      const bSE = Cesium.Cartesian3.fromDegrees(cSE.lon, cSE.lat, baseAlt);
      const bNE = Cesium.Cartesian3.fromDegrees(cNE.lon, cNE.lat, baseAlt);
      pushSkirtQuad(skirtBucket, pSE, pNE, bSE, bNE);
    }
    if (!grid.has(`${ix}:${iz + 1}`)) {
      const bNE = Cesium.Cartesian3.fromDegrees(cNE.lon, cNE.lat, baseAlt);
      const bNW = Cesium.Cartesian3.fromDegrees(cNW.lon, cNW.lat, baseAlt);
      pushSkirtQuad(skirtBucket, pNE, pNW, bNE, bNW);
    }
    if (!grid.has(`${ix - 1}:${iz}`)) {
      const bNW = Cesium.Cartesian3.fromDegrees(cNW.lon, cNW.lat, baseAlt);
      const bSW = Cesium.Cartesian3.fromDegrees(cSW.lon, cSW.lat, baseAlt);
      pushSkirtQuad(skirtBucket, pNW, pSW, bNW, bSW);
    }
  }

  finalizeTerrainPrimitive(viewer, elevBuckets, skirtBucket, initialVisible);

  const contours = extractContourSegments(cells, getCornerGround, minGround, maxGround, 5);
  buildContourPrimitive(viewer, contours, verticalScale, initialVisible);
}

export function setTerrainVisibility(visible) {
  const show = Boolean(visible);
  if (terrainPrimitive) {
    terrainPrimitive.show = show;
  }
  if (contourPrimitive) {
    contourPrimitive.show = show;
  }
  if (typeof document !== 'undefined') {
    const elevSec = document.getElementById('legend-elev-section');
    if (elevSec) elevSec.hidden = !show;
  }
}

export function setTerrainVerticalScale(scale = 1) {
  verticalScale = Math.max(1, Number(scale) || 1);
  if (!lastTerrainArgs) return;
  const isVisible = terrainPrimitive ? terrainPrimitive.show : true;
  buildSolidTerrain(
    lastTerrainArgs.viewer,
    lastTerrainArgs.fallbackCells,
    isVisible,
    lastTerrainArgs.terrainGrid,
    verticalScale,
    lastTerrainArgs.terrainTin
  );
}

export function getTerrainStats() {
  return terrainStats;
}

export function getTerrainHeightAt(x, z) {
  return terrainSampler ? terrainSampler(x, z) : null;
}
