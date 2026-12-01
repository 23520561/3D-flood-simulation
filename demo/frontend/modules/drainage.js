/**
 * Sewage & Drainage Network Visualization
 * Renders storm drains, manholes / inlets and underground connectivity (pipes / conduits)
 */
import { localToWgs84 } from './utils.js';
import { THEME, BELLINGE_HEIGHT } from './config.js';
import { appState } from './state.js';
import { getTerrainHeightAt } from './terrain.js';

let drainageDataSource = null;
const conduitEntityMap = new Map();
const nodeEntityMap = new Map();
const pipeLiveStates = new Map();
const nodeLiveStates = new Map();
let verticalScale = 1;
let lastDrainageBuildArgs = null;
let lastPipeState = null;
let lastNodeState = null;

function ensureDrainageDataSource() {
  if (!drainageDataSource && typeof Cesium !== 'undefined') {
    drainageDataSource = new Cesium.CustomDataSource('drainage-layer');
  }
  return drainageDataSource;
}

export function getPipeLiveState(conduitId) {
  return pipeLiveStates.get(conduitId) || null;
}

export function getNodeLiveState(nodeId) {
  return nodeLiveStates.get(nodeId) || null;
}

/**
 * Builds drainage inlet node markers and network conduits in Cesium
 */
export function buildDrainageNetwork(viewer, nodes, conduits = [], sampleGround = getTerrainHeightAt, vScale = verticalScale) {
  if (!viewer) return;
  const ds = ensureDrainageDataSource();
  if (!ds) return;

  verticalScale = Math.max(1, Number(vScale) || 1);
  lastDrainageBuildArgs = { viewer, nodes, conduits, sampleGround };

  if (!viewer.dataSources.contains(ds)) {
    viewer.dataSources.add(ds);
  }

  ds.entities.suspendEvents();
  ds.entities.removeAll();
  conduitEntityMap.clear();
  nodeEntityMap.clear();
  pipeLiveStates.clear();
  nodeLiveStates.clear();

  const nodeMap = new Map();

  // 1. Create Inlets / Manholes with True 3D Subsurface Shafts (Risers)
  if (nodes && nodes.length) {
    for (const n of nodes) {
      const coords = localToWgs84(n.x, n.z);
      const rawRim = (n.z_rim !== undefined && n.z_rim > 0) ? Number(n.z_rim) : (Number(n.elevation) || BELLINGE_HEIGHT);
      const rawInvert = (n.z_invert !== undefined && n.z_invert > 0) ? Number(n.z_invert) : Math.max(0.5, rawRim - 2.5);
      const naturalDepth = Math.max(1.2, Math.min(6.0, rawRim - rawInvert));

      const groundZ = typeof sampleGround === 'function' ? sampleGround(n.x, n.z) : null;
      let renderRim = rawRim;
      let renderInvert = rawInvert;
      if (groundZ !== null && Number.isFinite(groundZ)) {
        if (renderRim > groundZ + 0.15) renderRim = groundZ + 0.15;
        if (renderInvert > groundZ - 0.8) {
          // Corrupted above-ground invert: drop below ground preserving shaft depth
          renderInvert = Math.min(renderRim - naturalDepth, groundZ - 0.8);
        } else {
          // Invert is already safely underground: just ensure rim stays above invert
          renderInvert = Math.min(renderInvert, renderRim - 1.2);
        }
      }
      const invertClamped = renderInvert < rawInvert - 0.05;

      const shaftHeight = Math.max(1.2, renderRim - renderInvert);
      const centerZ = (renderRim + renderInvert) / 2.0;
      const scaledShaftHeight = shaftHeight * verticalScale;
      const scaledCenterZ = centerZ * verticalScale;

      const nodeEntity = ds.entities.add({
        position: Cesium.Cartesian3.fromDegrees(coords.lon, coords.lat, scaledCenterZ),
        cylinder: {
          length: scaledShaftHeight,
          topRadius: 1.4,
          bottomRadius: 1.4,
          material: Cesium.Color.fromCssColorString(THEME.drainageNode).withAlpha(0.85),
          outline: true,
          outlineColor: Cesium.Color.fromCssColorString('#0f3f33'),
          outlineWidth: 2,
        },
        properties: {
          isDrainage: true,
          nodeId: n.id,
          nodeType: n.type || 'INLET',
          elevation: rawRim,
          z_rim: rawRim,
          z_invert: rawInvert,
          shaftHeight: scaledShaftHeight,
        },
      });

      nodeEntityMap.set(n.id, nodeEntity);
      nodeMap.set(n.id, { x: n.x, z: n.z, coords, altitude: renderRim, invertElev: renderInvert, invertClamped });
    }
  }

  // 2. Render Conduits / Underground Pipes
  if (conduits && conduits.length) {
    for (const c of conduits) {
      if (!c.points || c.points.length < 2) continue;

      const startNode = nodeMap.get(c.start_node_id);
      const endNode = nodeMap.get(c.end_node_id);
      const minCover = Math.max(0.8, (Number(c.diameter) || 0.5) * 0.5 + 0.5);

      const groundZs = c.points.map(pt =>
        typeof sampleGround === 'function' ? sampleGround(pt[0], pt[1]) : null
      );
      const rawAlts = c.points.map((pt, idx) => {
        if (pt[2] && pt[2] > 0) return Number(pt[2]);
        const gZ = groundZs[idx];
        return gZ !== null && Number.isFinite(gZ) ? gZ - 1.5 : BELLINGE_HEIGHT - 1.5;
      });

      const lastIdx = c.points.length - 1;
      let startAlt = rawAlts[0];
      let endAlt = rawAlts[lastIdx];
      if (startNode?.invertClamped) startAlt = Math.min(startAlt, startNode.invertElev);
      if (endNode?.invertClamped) endAlt = Math.min(endAlt, endNode.invertElev);
      if (groundZs[0] !== null && Number.isFinite(groundZs[0])) {
        startAlt = Math.min(startAlt, groundZs[0] - minCover);
      }
      if (groundZs[lastIdx] !== null && Number.isFinite(groundZs[lastIdx])) {
        endAlt = Math.min(endAlt, groundZs[lastIdx] - minCover);
      }

      const positions = c.points.map((pt, idx) => {
        const coords = localToWgs84(pt[0], pt[1]);
        let alt;
        if (idx === 0) {
          alt = startAlt;
        } else if (idx === lastIdx) {
          alt = endAlt;
        } else {
          alt = rawAlts[idx];
          if (startNode?.invertClamped || endNode?.invertClamped) {
            const interpAlt = startAlt + (idx / lastIdx) * (endAlt - startAlt);
            alt = Math.min(alt, interpAlt);
          }
        }
        const gZ = groundZs[idx];
        if (gZ !== null && Number.isFinite(gZ)) {
          alt = Math.min(alt, gZ - minCover);
        }
        return Cesium.Cartesian3.fromDegrees(coords.lon, coords.lat, alt * verticalScale);
      });

      const baseWidth = Math.max(3.5, Math.min(8, (c.diameter || 0.5) * 6));
      const pipeEntity = ds.entities.add({
        polyline: {
          positions: positions,
          width: baseWidth,
          material: Cesium.Color.fromCssColorString(THEME.drainagePipe).withAlpha(0.95),
          depthFailMaterial: Cesium.Color.fromCssColorString(THEME.drainagePipe).withAlpha(0.60),
          clampToGround: false,
        },
        properties: {
          isConduit: true,
          conduitId: c.id,
          diameter: c.diameter,
          width: c.width,
          roughness_n: c.roughness_n,
          length: c.length,
          shape: c.shape,
          baseWidth: baseWidth,
        },
      });

      conduitEntityMap.set(c.id, pipeEntity);
    }
  } else if (nodes && nodes.length) {
    // Fallback: connect adjacent nodes on synthetic grid (for demo mode)
    const nodePositions = [];
    nodes.forEach(n => {
      const coords = localToWgs84(n.x, n.z);
      nodePositions.push({
        x: n.x,
        z: n.z,
        cartesian: Cesium.Cartesian3.fromDegrees(coords.lon, coords.lat, (BELLINGE_HEIGHT + 0.1) * verticalScale),
      });
    });

    const connectedPairs = new Set();
    for (let i = 0; i < nodePositions.length; i++) {
      for (let j = i + 1; j < nodePositions.length; j++) {
        const p1 = nodePositions[i];
        const p2 = nodePositions[j];
        const dx = Math.abs(p1.x - p2.x);
        const dz = Math.abs(p1.z - p2.z);

        if ((dx <= 41 && dz === 0) || (dz <= 41 && dx === 0)) {
          const pairKey = `${i}-${j}`;
          if (!connectedPairs.has(pairKey)) {
            connectedPairs.add(pairKey);
            ds.entities.add({
              polyline: {
                positions: [p1.cartesian, p2.cartesian],
                width: 3.5,
                material: new Cesium.PolylineDashMaterialProperty({
                  color: Cesium.Color.fromCssColorString(THEME.drainagePipe).withAlpha(0.75),
                  dashLength: 12.0,
                }),
              },
            });
          }
        }
      }
    }
  }

  ds.entities.resumeEvents();
}

export function setDrainageVisibility(visible) {
  const ds = ensureDrainageDataSource();
  if (ds) {
    ds.show = Boolean(visible);
  }
}

function readProp(props, key, fallback) {
  const val = props?.[key];
  if (val && typeof val.getValue === 'function') {
    const resolved = val.getValue();
    return resolved !== undefined && resolved !== null ? resolved : fallback;
  }
  return val !== undefined && val !== null ? val : fallback;
}

/**
 * Dynamically updates conduit colors and dimensions based on pipe flow & surcharge state
 */
export function applyPipeFlowState(pipeState) {
  lastPipeState = pipeState;
  const ds = ensureDrainageDataSource();
  if (!ds) return;

  ds.entities.suspendEvents();

  const normalColor = Cesium.Color.fromCssColorString(THEME.drainagePipe).withAlpha(0.95);
  const normalDepthFailColor = Cesium.Color.fromCssColorString(THEME.drainagePipe).withAlpha(0.60);
  const flowSurchargedColor = Cesium.Color.fromCssColorString('#ef4444').withAlpha(1.0);
  const flowSurchargedDepthFailColor = Cesium.Color.fromCssColorString('#ef4444').withAlpha(0.95);
  const backwaterFullColor = Cesium.Color.fromCssColorString('#e11d48').withAlpha(0.98);
  const backwaterFullDepthFailColor = Cesium.Color.fromCssColorString('#e11d48').withAlpha(0.92);
  const warningColor = Cesium.Color.fromCssColorString('#f59e0b').withAlpha(0.95);
  const warningDepthFailColor = Cesium.Color.fromCssColorString('#f59e0b').withAlpha(0.85);

  // Always reset every conduit (both visible and occluded depthFail materials) to baseline before applying current timestep values
  pipeLiveStates.clear();
  for (const entity of conduitEntityMap.values()) {
    if (!entity?.polyline) continue;
    const baseWidth = readProp(entity.properties, 'baseWidth', 4.0);
    entity.polyline.material = normalColor;
    entity.polyline.depthFailMaterial = normalDepthFailColor;
    entity.polyline.width = baseWidth;
  }

  const conduits = pipeState?.conduits || [];
  for (const c of conduits) {
    const flowRate = Number(c.flow_rate || 0.0);
    const depth = Number(c.depth || 0.0);
    const ratio = Number(c.capacity_ratio || 0.0);
    const velocity = Number(c.velocity || 0.0);

    const entity = conduitEntityMap.get(c.conduit_id);
    const entityDiam = entity ? readProp(entity.properties, 'diameter', 0.5) : 0.5;
    const diam = Number(c.diameter || entityDiam || 0.5);
    const fillRatio = c.fill_ratio !== undefined
      ? Number(c.fill_ratio)
      : Math.min(1.5, depth / Math.max(0.05, diam));
    const isFlowSurcharged = c.is_flow_surcharged !== undefined
      ? Boolean(c.is_flow_surcharged)
      : (ratio >= 1.0);
    const isFullBackwater = c.is_full_backwater !== undefined
      ? Boolean(c.is_full_backwater)
      : (!isFlowSurcharged && fillRatio >= 0.95);
    const isSurcharged = Boolean(c.is_surcharged || isFlowSurcharged || isFullBackwater);
    const pipeStatus = c.pipe_status || (
      isFlowSurcharged ? 'FLOW_SURCHARGED'
        : (isFullBackwater ? 'FULL_BACKWATER'
          : ((ratio >= 0.75 || fillRatio >= 0.75) ? 'NEAR_FULL' : 'NORMAL'))
    );

    pipeLiveStates.set(c.conduit_id, {
      flowRate,
      depth,
      capacityRatio: ratio,
      velocity,
      fillRatio,
      isSurcharged,
      isFlowSurcharged,
      isFullBackwater,
      pipeStatus,
    });

    if (!entity || !entity.polyline) continue;

    const baseWidth = readProp(entity.properties, 'baseWidth', 4.0);

    if (pipeStatus === 'FLOW_SURCHARGED') {
      entity.polyline.material = flowSurchargedColor;
      entity.polyline.depthFailMaterial = flowSurchargedDepthFailColor;
      entity.polyline.width = baseWidth + 3.0;
    } else if (pipeStatus === 'FULL_BACKWATER') {
      entity.polyline.material = backwaterFullColor;
      entity.polyline.depthFailMaterial = backwaterFullDepthFailColor;
      entity.polyline.width = baseWidth + 2.5;
    } else if (pipeStatus === 'NEAR_FULL') {
      entity.polyline.material = warningColor;
      entity.polyline.depthFailMaterial = warningDepthFailColor;
      entity.polyline.width = baseWidth + 1.5;
    } else {
      entity.polyline.material = normalColor;
      entity.polyline.depthFailMaterial = normalDepthFailColor;
      entity.polyline.width = baseWidth;
    }
  }

  ds.entities.resumeEvents();

  // If a pipe is currently inspected, update its live popup values
  if (appState.selectedPipeInfo) {
    const inspectedEntity = conduitEntityMap.get(appState.selectedPipeInfo.id);
    const live = pipeLiveStates.get(appState.selectedPipeInfo.id);
    appState.selectedPipeInfo.flowRate = live ? live.flowRate : 0.0;
    appState.selectedPipeInfo.depth = live ? live.depth : 0.0;
    appState.selectedPipeInfo.capacityRatio = live ? live.capacityRatio : 0.0;
    appState.selectedPipeInfo.velocity = live ? live.velocity : 0.0;
    appState.selectedPipeInfo.fillRatio = live ? live.fillRatio : 0.0;
    appState.selectedPipeInfo.isSurcharged = live ? live.isSurcharged : false;
    appState.selectedPipeInfo.isFlowSurcharged = live ? live.isFlowSurcharged : false;
    appState.selectedPipeInfo.isFullBackwater = live ? live.isFullBackwater : false;
    appState.selectedPipeInfo.pipeStatus = live ? live.pipeStatus : 'NORMAL';
    appState.emit('pipeSelectionChanged', { entity: inspectedEntity, info: appState.selectedPipeInfo });
  }
}

/**
 * Dynamically updates manholes / drainage node markers based on surcharge & water head
 */
export function applyNodeFlowState(nodeState) {
  lastNodeState = nodeState;
  const ds = ensureDrainageDataSource();
  if (!ds) return;

  ds.entities.suspendEvents();

  const normalColor = Cesium.Color.fromCssColorString(THEME.drainageNode).withAlpha(0.85);
  const surchargedColor = Cesium.Color.fromCssColorString('#ff2d55').withAlpha(0.95);

  // Always reset every node to baseline before applying current timestep values
  nodeLiveStates.clear();
  for (const entity of nodeEntityMap.values()) {
    if (!entity?.cylinder) continue;
    const baseHeight = readProp(entity.properties, 'shaftHeight', 1.5);
    entity.cylinder.material = normalColor;
    entity.cylinder.topRadius = 1.4;
    entity.cylinder.bottomRadius = 1.4;
    entity.cylinder.length = baseHeight;
  }

  const nodes = nodeState?.nodes || [];
  for (const n of nodes) {
    const head = Number(n.head || 0.0);
    const surcharge = Number(n.surcharge || 0.0);
    const inflow = Number(n.inflow || 0.0);
    const isSurcharged = Boolean(n.is_surcharged || surcharge > 0);

    nodeLiveStates.set(n.node_id, {
      head,
      surcharge,
      inflow,
      isSurcharged,
    });

    const entity = nodeEntityMap.get(n.node_id);
    if (!entity || !entity.cylinder) continue;

    const baseHeight = readProp(entity.properties, 'shaftHeight', 1.5);

    if (isSurcharged) {
      entity.cylinder.material = surchargedColor;
      entity.cylinder.topRadius = 3.2;
      entity.cylinder.bottomRadius = 2.4;
      entity.cylinder.length = baseHeight + 1.2 * verticalScale;
    } else {
      entity.cylinder.material = normalColor;
      entity.cylinder.topRadius = 1.4;
      entity.cylinder.bottomRadius = 1.4;
      entity.cylinder.length = baseHeight;
    }
  }

  ds.entities.resumeEvents();

  // If a manhole is currently inspected, update its live popup values
  if (appState.selectedNodeInfo) {
    const inspectedEntity = nodeEntityMap.get(appState.selectedNodeInfo.id);
    const live = nodeLiveStates.get(appState.selectedNodeInfo.id);
    appState.selectedNodeInfo.head = live ? live.head : 0.0;
    appState.selectedNodeInfo.surcharge = live ? live.surcharge : 0.0;
    appState.selectedNodeInfo.inflow = live ? live.inflow : 0.0;
    appState.selectedNodeInfo.isSurcharged = live ? live.isSurcharged : false;
    appState.emit('nodeSelectionChanged', { entity: inspectedEntity, info: appState.selectedNodeInfo });
  }
}

export function setDrainageVerticalScale(scale = 1) {
  verticalScale = Math.max(1, Number(scale) || 1);
  if (!lastDrainageBuildArgs) return;
  buildDrainageNetwork(
    lastDrainageBuildArgs.viewer,
    lastDrainageBuildArgs.nodes,
    lastDrainageBuildArgs.conduits,
    lastDrainageBuildArgs.sampleGround,
    verticalScale
  );
  if (lastPipeState) applyPipeFlowState(lastPipeState);
  if (lastNodeState) applyNodeFlowState(lastNodeState);
}
