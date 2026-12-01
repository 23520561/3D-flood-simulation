import test from 'node:test';
import assert from 'node:assert/strict';

// Minimal Cesium mock so browser-targeted modules can be unit-tested in Node
class FakeColor {
  constructor(r = 1, g = 1, b = 1, a = 1) {
    this.red = r;
    this.green = g;
    this.blue = b;
    this.alpha = a;
  }
  withAlpha(a) {
    return new FakeColor(this.red, this.green, this.blue, a);
  }
  static fromCssColorString(str) {
    return new FakeColor(str, str, str, 1);
  }
}

function createFakeViewer() {
  const primitives = [];
  const dataSources = [];
  return {
    scene: {
      primitives: {
        add(p) { primitives.push(p); return p; },
        remove(p) {
          const idx = primitives.indexOf(p);
          if (idx >= 0) primitives.splice(idx, 1);
        },
        _items: primitives,
      },
    },
    dataSources: {
      _items: dataSources,
      contains(ds) { return dataSources.includes(ds); },
      add(ds) { dataSources.push(ds); },
    },
  };
}

globalThis.Cesium = {
  Color: FakeColor,
  Cartesian3: {
    fromDegrees(lon, lat, alt = 0) {
      return { x: lon, y: lat, z: alt };
    },
  },
  CustomDataSource: class {
    constructor(name) {
      this.name = name;
      this.show = true;
      const list = [];
      this.entities = {
        _list: list,
        suspendEvents() {},
        resumeEvents() {},
        removeAll() { list.length = 0; },
        add(obj) { list.push(obj); return obj; },
      };
    }
  },
  PolylineDashMaterialProperty: class {
    constructor(opts) { Object.assign(this, opts); }
  },
  GeometryAttribute: class {
    constructor(opts) { Object.assign(this, opts); }
  },
  ComponentDatatype: { DOUBLE: 'DOUBLE' },
  PrimitiveType: { TRIANGLES: 'TRIANGLES' },
  BoundingSphere: { fromVertices: () => ({ center: {}, radius: 10 }) },
  Geometry: class {
    constructor(opts) { Object.assign(this, opts); }
  },
  ColorGeometryInstanceAttribute: {
    fromColor: (c) => ({ value: c }),
  },
  GeometryInstance: class {
    constructor(opts) { Object.assign(this, opts); }
  },
  PerInstanceColorAppearance: class {
    constructor(opts) { Object.assign(this, opts); }
  },
  Primitive: class {
    constructor(opts) { Object.assign(this, opts); }
  },
};

const { escapeHtml, localToWgs84, wgs84ToLocal, fmt, formatPipeLoad } = await import('../modules/utils.js');
const { extractContourSegments, extractTinContourSegments } = await import('../modules/terrain.js');
const { buildTinSlopeBuckets, computeCellSlopes } = await import('../modules/slope.js');
const {
  startPlayback,
  stopPlayback,
  cyclePlaybackSpeed,
  getPlaybackSpeed,
  setPlaybackSpeed,
} = await import('../modules/timeline.js');
const {
  buildDrainageNetwork,
  applyPipeFlowState,
  applyNodeFlowState,
  getPipeLiveState,
  getNodeLiveState,
  setDrainageVerticalScale,
} = await import('../modules/drainage.js');
const {
  buildWaterGrid,
  applyWaterState,
  setWaterVisibility,
  setWaterVerticalScale,
  getWaterColor,
  findCellDepthAtWgs84,
  waterEntities,
} = await import('../modules/water.js');
const { getBuildingDamageColor, loadCesium3DTiles } = await import('../modules/tileset.js');
const { getLang, setLang, toggleLang, t, getScenarioCopy } = await import('../modules/i18n.js');

test('utils: escapeHtml escapes all dangerous HTML characters', () => {
  const dirty = `<script>alert("xss" & '1')</script>`;
  assert.equal(
    escapeHtml(dirty),
    '&lt;script&gt;alert(&quot;xss&quot; &amp; &#39;1&#39;)&lt;/script&gt;'
  );
  assert.equal(escapeHtml(null), '');
  assert.equal(escapeHtml(42), '42');
  assert.ok(fmt(1.234, 2).includes('1'));
  const wgs = localToWgs84(0, 0);
  assert.equal(wgs.lat, 55.325259);
  assert.equal(wgs.lon, 10.251414);
  const roundTrip = localToWgs84(1234.5, 678.9);
  const backLocal = wgs84ToLocal(roundTrip.lon, roundTrip.lat);
  assert.ok(Math.abs(backLocal.x - 1234.5) < 1e-6);
  assert.ok(Math.abs(backLocal.z - 678.9) < 1e-6);
});

test('timeline: cyclePlaybackSpeed cycles [0.5, 1, 2, 4] and awaits slow step ticks without overlap', async () => {
  setPlaybackSpeed(1);
  assert.equal(getPlaybackSpeed(), 1);
  assert.equal(cyclePlaybackSpeed(), 2);
  assert.equal(cyclePlaybackSpeed(), 4);
  assert.equal(cyclePlaybackSpeed(), 0.5);
  assert.equal(cyclePlaybackSpeed(), 1);

  const mockState = {
    isPlaying: false,
    currentStepIndex: 0,
    currentTimesteps: [{ step: 0 }, { step: 1 }, { step: 2 }],
    setPlaying(v) { this.isPlaying = v; },
  };

  let inFlight = 0;
  let maxInFlight = 0;
  const ticks = [];

  setPlaybackSpeed(4); // delay = 80ms with baseIntervalMs=100 -> 80ms
  startPlayback(async (nextStep) => {
    inFlight += 1;
    maxInFlight = Math.max(maxInFlight, inFlight);
    ticks.push(nextStep);
    mockState.currentStepIndex = nextStep;
    await new Promise((r) => setTimeout(r, 120));
    inFlight -= 1;
  }, 100, mockState);

  await new Promise((r) => setTimeout(r, 420));
  stopPlayback(mockState);

  assert.equal(mockState.isPlaying, false);
  assert.equal(maxInFlight, 1, 'Playback must never overlap concurrent onStepTick calls');
  assert.ok(ticks.length >= 2, `Expected >=2 completed ticks, got ${ticks.length}`);
  assert.deepEqual(ticks.slice(0, 2), [1, 2]);
  setPlaybackSpeed(1);
});

test('drainage: applyPipeFlowState and applyNodeFlowState reset prior surcharged states', () => {
  const viewer = createFakeViewer();
  buildDrainageNetwork(
    viewer,
    [
      { id: 'N1', x: 10, z: 10, elevation: 12, z_rim: 12, z_invert: 9.5 },
      { id: 'N2', x: 30, z: 10, elevation: 12, z_rim: 12, z_invert: 9.5 },
    ],
    [
      { id: 'P1', diameter: 0.6, length: 20, shape: 'CIRCULAR', points: [[10, 10, 10], [30, 10, 10]] },
      { id: 'P2', diameter: 0.6, length: 20, shape: 'CIRCULAR', points: [[30, 10, 10], [50, 10, 10]] },
      { id: 'P3', diameter: 2.2, length: 20, shape: 'CIRCULAR', points: [[50, 10, 10], [70, 10, 10]] },
    ]
  );

  // Step 1: P1 flow-surcharged (>= 1.0), P2 near-full (0.75-0.99), P3 full-backwater (depth >= 95% D, low Q), N1 surcharged
  applyPipeFlowState({
    conduits: [
      { conduit_id: 'P1', flow_rate: 1.5, depth: 0.6, capacity_ratio: 1.25, velocity: 2.1, diameter: 0.6, fill_ratio: 1.0, is_surcharged: true, is_flow_surcharged: true, pipe_status: 'FLOW_SURCHARGED' },
      { conduit_id: 'P2', flow_rate: 0.9, depth: 0.45, capacity_ratio: 0.80, velocity: 1.5, diameter: 0.6, fill_ratio: 0.75, is_surcharged: false, pipe_status: 'NEAR_FULL' },
      { conduit_id: 'P3', flow_rate: 1.75, depth: 2.2, capacity_ratio: 0.20, velocity: 0.46, diameter: 2.2, fill_ratio: 1.0, is_surcharged: true, is_flow_surcharged: false, is_full_backwater: true, pipe_status: 'FULL_BACKWATER' },
    ],
  });
  applyNodeFlowState({
    nodes: [{ node_id: 'N1', head: 13.1, surcharge: 1.1, inflow: 0.4, is_surcharged: true }],
  });

  assert.equal(getPipeLiveState('P1').isSurcharged, true);
  assert.equal(getPipeLiveState('P3').isFullBackwater, true);
  assert.equal(getNodeLiveState('N1').isSurcharged, true);

  const entities = viewer.dataSources._items[0].entities._list;
  const p1Entity = entities.find((e) => e.properties?.conduitId === 'P1');
  const p2Entity = entities.find((e) => e.properties?.conduitId === 'P2');
  const p3Entity = entities.find((e) => e.properties?.conduitId === 'P3');
  assert.ok(p1Entity && p2Entity && p3Entity);
  assert.equal(p1Entity.polyline.material.red, '#ef4444');
  assert.equal(p1Entity.polyline.depthFailMaterial.red, '#ef4444');
  assert.equal(p2Entity.polyline.material.red, '#f59e0b');
  assert.equal(p2Entity.polyline.depthFailMaterial.red, '#f59e0b');
  assert.equal(p3Entity.polyline.material.red, '#e11d48');
  assert.equal(p3Entity.polyline.depthFailMaterial.red, '#e11d48');

  // Step 2: Reset -> must reset BOTH material and depthFailMaterial to baseline for all pipes
  applyPipeFlowState({ conduits: [] });
  applyNodeFlowState({ nodes: [] });

  assert.equal(getPipeLiveState('P1'), null);
  assert.equal(getPipeLiveState('P3'), null);
  assert.equal(getNodeLiveState('N1'), null);
  assert.equal(p1Entity.polyline.material.red, '#4ade80');
  assert.equal(p1Entity.polyline.depthFailMaterial.red, '#4ade80');
  assert.equal(p2Entity.polyline.material.red, '#4ade80');
  assert.equal(p2Entity.polyline.depthFailMaterial.red, '#4ade80');
  assert.equal(p3Entity.polyline.material.red, '#4ade80');
  assert.equal(p3Entity.polyline.depthFailMaterial.red, '#4ade80');
});

test('water: batched Primitive builds geometry and computes KPIs accurately', () => {
  const viewer = createFakeViewer();
  const cells = [
    { id: 'C1', x: 0, z: 0, width: 10, depth: 10, ground: 1.0 },
    { id: 'C2', x: 10, z: 0, width: 10, depth: 10, ground: 1.2 },
    { id: 'C3', x: 20, z: 0, width: 10, depth: 10, ground: 1.5 },
  ];
  buildWaterGrid(viewer, cells);
  assert.equal(waterEntities.size, 3);

  const cellBuildingCount = new Map([['C1', 2], ['C2', 1]]);
  const metrics = applyWaterState(
    {
      cells: [
        { cell_id: 'C1', depth: 0.5, water_surface_z: 1.5 },
        { cell_id: 'C2', depth: 0.05, water_surface_z: 1.25 },
        { cell_id: 'C3', depth: 0.0, water_surface_z: 1.5 },
      ],
    },
    cellBuildingCount,
    true
  );

  assert.equal(metrics.maxDepth, 0.5);
  assert.equal(metrics.floodedArea, 100);
  assert.equal(metrics.affectedBuildings, 2);
  assert.equal(viewer.scene.primitives._items.length, 1);

  setWaterVisibility(false);
  assert.equal(viewer.scene.primitives._items[0].show, false);
  setWaterVisibility(true);
  assert.equal(viewer.scene.primitives._items[0].show, true);

  const shallowCol = getWaterColor(0.10);
  const deepCol = getWaterColor(1.00);
  const veryDeepCol = getWaterColor(2.30);
  const catCol = getWaterColor(4.30);
  assert.ok(shallowCol.green > deepCol.green);
  assert.ok(veryDeepCol.red > deepCol.red);
  assert.notEqual(veryDeepCol.green, catCol.green);
  assert.ok(catCol.alpha > shallowCol.alpha);

  const c1 = waterEntities.get('C1');
  const hit = findCellDepthAtWgs84((c1.minLon + c1.maxLon) / 2, (c1.minLat + c1.maxLat) / 2);
  assert.ok(hit);
  assert.equal(hit.cell_id, 'C1');
  assert.equal(hit.depth, 0.5);
  assert.equal(findCellDepthAtWgs84(0, 0), null);
});

test('tileset: getBuildingDamageColor resolves damage tier or clean white', () => {
  globalThis.Cesium.Color.WHITE = new FakeColor(1, 1, 1, 1);
  assert.equal(getBuildingDamageColor({ damage_index: 0.7 }).red, '#e63946');
  assert.equal(getBuildingDamageColor({ damage_index: 0.3 }).red, '#f4a261');
  assert.equal(getBuildingDamageColor({ damage_index: 0.05, submerged_depth: 0.1 }).red, '#e9c46a');
  assert.equal(getBuildingDamageColor(null), globalThis.Cesium.Color.WHITE);
});

test('drainage: floating nodes and conduits are clamped below real DEM ground while valid pipes remain intact', () => {
  const viewer = createFakeViewer();
  const sampleGround = (x) => (x < 50 ? 11.9 : 23.5);
  buildDrainageNetwork(
    viewer,
    [
      { id: 'FLOAT_N', x: 10, z: 10, elevation: 38.28, z_rim: 38.28, z_invert: 34.63 },
      { id: 'OK_N', x: 100, z: 10, elevation: 24.5, z_rim: 24.5, z_invert: 20.0 },
    ],
    [
      {
        id: 'FLOAT_P',
        start_node_id: 'FLOAT_N',
        end_node_id: 'OK_N',
        diameter: 0.6,
        length: 90,
        shape: 'CIRCULAR',
        points: [[10, 10, 34.63], [30, 10, 34.63], [100, 10, 20.0]],
      },
      {
        id: 'OK_P',
        start_node_id: 'OK_N',
        end_node_id: 'OK_N',
        diameter: 0.5,
        length: 20,
        shape: 'CIRCULAR',
        points: [[80, 10, 20.0], [100, 10, 20.0]],
      },
    ],
    sampleGround
  );

  const entities = viewer.dataSources._items[0].entities._list;
  const floatNode = entities.find((e) => e.properties?.nodeId === 'FLOAT_N');
  const floatPipe = entities.find((e) => e.properties?.conduitId === 'FLOAT_P');
  const okPipe = entities.find((e) => e.properties?.conduitId === 'OK_P');

  assert.ok(floatNode && floatPipe && okPipe);
  const floatTopZ = floatNode.position.z + floatNode.cylinder.length / 2;
  assert.ok(floatTopZ <= 11.9 + 0.2, `Expected clamped node top <= 12.1m, got ${floatTopZ}`);
  assert.ok(floatPipe.polyline.positions[0].z <= 11.9 - 0.8, `Expected start vertex underground, got ${floatPipe.polyline.positions[0].z}`);
  assert.ok(floatPipe.polyline.positions[1].z <= 11.9 - 0.8, `Expected mid vertex underground, got ${floatPipe.polyline.positions[1].z}`);
  assert.equal(okPipe.polyline.positions[0].z, 20.0);
  assert.equal(okPipe.polyline.positions[1].z, 20.0);
});

test('tileset: loadCesium3DTiles zooms only once and ignores subsequent allTilesLoaded events on zoom-in', async () => {
  const allTilesListeners = [];
  const fakeTileset = {
    root: { geometricError: 24, children: [] },
    maximumScreenSpaceError: 8,
    allTilesLoaded: { addEventListener: (cb) => allTilesListeners.push(cb) },
    tileVisible: { addEventListener: () => {} },
  };
  globalThis.Cesium.Cesium3DTileset = { fromUrl: async () => fakeTileset };
  globalThis.Cesium.Cesium3DTileColorBlendMode = { HIGHLIGHT: 'HIGHLIGHT' };
  globalThis.Cesium.HeadingPitchRange = class { constructor(h, p, r) { this.h = h; this.p = p; this.r = r; } };
  globalThis.Cesium.Math = { toRadians: (d) => (d * Math.PI) / 180 };

  let zoomCount = 0;
  const viewer = createFakeViewer();
  viewer.scene.preUpdate = { addEventListener: () => {} };
  viewer.scene.postRender = { addEventListener: () => {} };
  viewer.zoomTo = () => { zoomCount += 1; };

  await loadCesium3DTiles(viewer, '/tiles/buildings/tileset.json');
  assert.equal(zoomCount, 1);

  for (const cb of allTilesListeners) cb();
  for (const cb of allTilesListeners) cb();
  assert.equal(zoomCount, 1, 'Camera must not snap back when LOD tiles finish streaming on zoom-in');
});

test('terrain: extractContourSegments produces 5m minor and 10m major contours across sloped grid', () => {
  const cells = [
    { x: 0, z: 0, width: 20, depth: 20, ix: 0, iz: 0 },
    { x: 20, z: 0, width: 20, depth: 20, ix: 1, iz: 0 },
  ];
  const heights = {
    '0:0': 12.0, '1:0': 18.0, '2:0': 24.0,
    '0:1': 12.0, '1:1': 18.0, '2:1': 24.0,
  };
  const { minor, major } = extractContourSegments(
    cells,
    (ix, iz) => heights[`${ix}:${iz}`] ?? 12.0,
    12.0,
    24.0,
    5
  );
  // Levels 15m (minor) and 20m (major) cross this slope
  assert.equal(minor.length, 6);
  assert.equal(minor[2], 15);
  assert.equal(major.length, 6);
  assert.equal(major[2], 20);
});

test('vertical exaggeration: scales water and drainage Z heights while keeping physical KPIs unchanged', () => {
  const viewer = createFakeViewer();
  setWaterVerticalScale(1);
  buildWaterGrid(viewer, [{ id: 'W1', x: 0, z: 0, width: 10, depth: 10, ground: 15.0 }]);
  const state = { cells: [{ cell_id: 'W1', depth: 1.0, water_surface_z: 16.0 }] };
  const kpi1x = applyWaterState(state, new Map([['W1', 1]]), true);

  setWaterVerticalScale(3);
  const kpi3x = applyWaterState(state, new Map([['W1', 1]]), true);
  assert.equal(kpi3x.maxDepth, kpi1x.maxDepth);
  assert.equal(kpi3x.floodedArea, kpi1x.floodedArea);
  const pos3x = viewer.scene.primitives._items[0].geometryInstances[0].geometry.attributes.position.values;
  assert.equal(pos3x[2], 48.0); // 16.0m * 3x
  setWaterVerticalScale(1);

  buildDrainageNetwork(
    viewer,
    [{ id: 'DN1', x: 10, z: 10, elevation: 20, z_rim: 20, z_invert: 17 }],
    [{ id: 'DP1', start_node_id: 'DN1', end_node_id: 'DN1', diameter: 0.5, length: 10, shape: 'CIRCULAR', points: [[10, 10, 17], [20, 10, 17]] }],
    () => 20.0,
    3
  );
  const entities = viewer.dataSources._items[0].entities._list;
  const pipe = entities.find((e) => e.properties?.conduitId === 'DP1');
  assert.equal(pipe.polyline.positions[0].z, 51.0); // 17.0m * 3x
  setDrainageVerticalScale(1);
});

test('terrain & slope TIN: extractTinContourSegments and buildTinSlopeBuckets operate on 2.5D TIN with vScale', () => {
  const tin = {
    vertices: [
      0, 0, 12.0,
      20, 0, 24.0,
      20, 20, 24.0,
      0, 20, 12.0,
    ],
    triangles: [0, 1, 2, 0, 2, 3],
  };

  const { minor, major } = extractTinContourSegments(tin.vertices, tin.triangles, 12.0, 24.0, 5);
  assert.equal(minor.length, 12); // two triangles crossed at 15 m
  assert.equal(minor[2], 15);
  assert.equal(major.length, 12); // two triangles crossed at 20 m
  assert.equal(major[2], 20);

  const slopeRes = buildTinSlopeBuckets(tin, 2);
  assert.ok(slopeRes);
  const expectedDeg = Math.atan(12.0 / 20.0) * (180 / Math.PI);
  assert.ok(Math.abs(slopeRes.stats.meanDeg - expectedDeg) < 1e-6);
  const allPos = slopeRes.buckets.flatMap((b) => b.positions);
  assert.ok(allPos.some((z) => Math.abs(z - (24.0 + 0.02) * 2) < 1e-6));
});

test('i18n: switches between en and vi with interpolation and fallback', () => {
  assert.equal(getLang(), 'en');
  assert.equal(t('sidebar.stepCount', { cur: '01', total: '25' }), 'Step 01 / 25');
  assert.equal(setLang('vi'), 'vi');
  assert.equal(t('sidebar.stepCount', { cur: '01', total: '25' }), 'Bước 01 / 25');
  assert.equal(toggleLang(), 'en');
  const enCopy = getScenarioCopy({ id: 'BELLINGE_HIST_2013_W', return_period: 2, tide_regime: 'Free Outfall', total_steps: 60, dt_seconds: 60 });
  assert.equal(enCopy.title, '2-Year Rain · Light (2013)');
  assert.equal(enCopy.duration, '60 min (60 steps)');
  setLang('vi');
  const viCopy = getScenarioCopy({ id: 'BELLINGE_HIST_2013_W', return_period: 2, tide_regime: 'Free Outfall', total_steps: 60, dt_seconds: 60 });
  assert.equal(viCopy.title, 'Mưa nhẹ · 2 năm/lần (2013)');
  assert.equal(viCopy.outfall, 'Thoát tự do');
  assert.equal(setLang('fr'), 'en');
  const fallbackCopy = getScenarioCopy({ id: 'CUSTOM_DEMO', name: 'Demo Rain', subtitle: 'Synthetic', return_period: 10, total_steps: 24 });
  assert.equal(fallbackCopy.title, 'Demo Rain');
});

test('utils: formatPipeLoad formats <=1x as percentage and >=1x as multiplier', () => {
  assert.equal(formatPipeLoad(0), '0%');
  assert.equal(formatPipeLoad(0.72), '72%');
  assert.equal(formatPipeLoad(1.0), '1.0×');
  assert.equal(formatPipeLoad(12.53), '12.5×');
});

test('slope: 3x3 boundary fallback normalizes by axis weight (no 50% underestimate)', () => {
  // 3-cell L-shape: cell (0,0) has north=(0,10) (dzdz=0) and no east/west neighbor,
  // so dzdx falls back to the 3x3 diagonal neighbor (10,10) with dz/dx = 1.0 (45 deg).
  const cells = [
    { x: 0, z: 0, width: 10, depth: 10, ground: 0 },
    { x: 0, z: 10, width: 10, depth: 10, ground: 0 },
    { x: 10, z: 10, width: 10, depth: 10, ground: 10 },
  ];
  const { items } = computeCellSlopes(cells);
  const corner = items.find((it) => it.cell.x === 0 && it.cell.z === 0);
  assert.ok(corner, 'Expected corner cell (0,0) in slope output');
  assert.ok(Math.abs(corner.slopeDeg - 45) < 1e-6, `Expected 45 deg, got ${corner.slopeDeg}`);
});
