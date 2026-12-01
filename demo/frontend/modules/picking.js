/**
 * Feature Picking, Raycasting, and Highlights
 */
import { USAGE_VI, THEME, BELLINGE_HEIGHT } from './config.js';
import { wgs84ToLocal } from './utils.js';
import { appState } from './state.js';
import { getPipeLiveState, getNodeLiveState } from './drainage.js';
import { getTerrainHeightAt } from './terrain.js';
import { findCellDepthAtWgs84 } from './water.js';
import { t } from './i18n.js';

let handler = null;
let verticalScale = 1;

export function setPickingVerticalScale(scale = 1) {
  verticalScale = Math.max(1, Number(scale) || 1);
}

function pickTerrainOrWaterPosition(viewer, windowPosition) {
  if (viewer.scene.pickPositionSupported && typeof viewer.scene.pickPosition === 'function') {
    const pickedPos = viewer.scene.pickPosition(windowPosition);
    if (Cesium.defined(pickedPos)) {
      const carto = Cesium.Cartographic.fromCartesian(pickedPos);
      const maxValidH = 150 * verticalScale;
      if (carto && Number.isFinite(carto.height) && carto.height >= -5 && carto.height <= maxValidH) {
        return pickedPos;
      }
    }
  }

  const baseEllipsoid = viewer.scene?.globe?.ellipsoid || Cesium.Ellipsoid.WGS84;
  const radii = baseEllipsoid?.radii;
  const offsetZ = BELLINGE_HEIGHT * verticalScale;
  const targetEllipsoid = radii
    ? new Cesium.Ellipsoid(radii.x + offsetZ, radii.y + offsetZ, radii.z + offsetZ)
    : baseEllipsoid;
  return viewer.camera.pickEllipsoid(windowPosition, targetEllipsoid);
}

function updateCursorElevationHud(viewer, endPosition) {
  const elevEl = typeof document !== 'undefined' ? document.getElementById('elev-readout') : null;
  if (!elevEl) return;

  const pos = pickTerrainOrWaterPosition(viewer, endPosition);
  if (pos) {
    const carto = Cesium.Cartographic.fromCartesian(pos);
    const lon = Cesium.Math.toDegrees(carto.longitude);
    const lat = Cesium.Math.toDegrees(carto.latitude);
    const local = wgs84ToLocal(lon, lat);
    const groundElev = getTerrainHeightAt(local.x, local.z);
    if (groundElev !== null && Number.isFinite(groundElev)) {
      elevEl.textContent = t('map.elevReadoutVal', { elev: `+${groundElev.toFixed(1)}`, scale: verticalScale });
      return;
    }
  }
  elevEl.textContent = t('map.elevReadout', { scale: verticalScale });
}

function readProp(props, key, fallback) {
  const val = props?.[key];
  if (val && typeof val.getValue === 'function') {
    const resolved = val.getValue();
    return resolved !== undefined && resolved !== null ? resolved : fallback;
  }
  return val !== undefined && val !== null ? val : fallback;
}

export function clearSelection() {
  appState.clearSelection();
}

export function selectBuilding(feature) {
  if (!feature || !(feature instanceof Cesium.Cesium3DTileFeature)) {
    clearSelection();
    return;
  }

  // If clicking already selected feature
  if (appState.selectedFeature === feature) return;

  clearSelection();

  const originalColor = Cesium.Color.clone(feature.color, new Cesium.Color());
  feature.color = Cesium.Color.fromCssColorString(THEME.selectionHighlight);

  const bldgId = feature.getProperty('id') || 'B-000';
  const usageRaw = feature.getProperty('usage') || 'RESIDENTIAL';
  const usageVi = USAGE_VI[usageRaw] || usageRaw;
  const height = feature.getProperty('height') || 0;
  const base = feature.getProperty('base') || 0;
  const cellId = feature.getProperty('cell_id') || '';
  const roofType = feature.getProperty('roof_type') || '';
  const heightSource = feature.getProperty('height_source') || '';

  const info = {
    id: bldgId,
    usageRaw,
    usage: usageVi,
    height: Number(height),
    base: Number(base),
    cell_id: cellId,
    roof_type: roofType,
    height_source: heightSource,
  };

  appState.setSelectedBuilding(feature, info, originalColor);
}

export function selectPipe(entity) {
  if (!entity || !entity.properties?.isConduit) return;

  const props = entity.properties;
  const conduitId = readProp(props, 'conduitId', 'Unknown');
  const diameter = readProp(props, 'diameter', 0.5);
  const width = readProp(props, 'width', null);
  const roughnessN = readProp(props, 'roughness_n', null);
  const length = readProp(props, 'length', 0);
  const shape = readProp(props, 'shape', 'CIRCULAR');

  const live = getPipeLiveState(conduitId);
  const flowRate = live ? live.flowRate : 0.0;
  const depth = live ? live.depth : 0.0;
  const capacityRatio = live ? live.capacityRatio : 0.0;
  const velocity = live ? live.velocity : 0.0;
  const fillRatio = live ? (live.fillRatio || 0.0) : Math.min(1.5, depth / Math.max(0.05, Number(diameter || 0.5)));
  const isFlowSurcharged = live ? Boolean(live.isFlowSurcharged) : (capacityRatio >= 1.0);
  const isFullBackwater = live ? Boolean(live.isFullBackwater) : (!isFlowSurcharged && fillRatio >= 0.95);
  const isSurcharged = live ? live.isSurcharged : (isFlowSurcharged || isFullBackwater);
  const pipeStatus = live?.pipeStatus || (
    isFlowSurcharged ? 'FLOW_SURCHARGED'
      : (isFullBackwater ? 'FULL_BACKWATER'
        : ((capacityRatio >= 0.75 || fillRatio >= 0.75) ? 'NEAR_FULL' : 'NORMAL'))
  );

  const info = {
    id: conduitId,
    type: 'PIPE',
    diameter: Number(diameter),
    width: width !== null ? Number(width) : null,
    roughness_n: roughnessN !== null ? Number(roughnessN) : null,
    length: Number(length),
    shape: shape,
    flowRate: Number(flowRate),
    depth: Number(depth),
    capacityRatio: Number(capacityRatio),
    velocity: Number(velocity),
    fillRatio: Number(fillRatio),
    isSurcharged: Boolean(isSurcharged),
    isFlowSurcharged: Boolean(isFlowSurcharged),
    isFullBackwater: Boolean(isFullBackwater),
    pipeStatus,
  };

  appState.setSelectedPipe(entity, info);
}

export function selectNode(entity) {
  if (!entity || !entity.properties?.isDrainage) return;

  const props = entity.properties;
  const nodeId = readProp(props, 'nodeId', 'Unknown');
  const nodeType = readProp(props, 'nodeType', 'MANHOLE');
  const elevation = readProp(props, 'elevation', 0);
  const zRim = readProp(props, 'z_rim', elevation);
  const zInvert = readProp(props, 'z_invert', zRim - 2.5);

  const live = getNodeLiveState(nodeId);
  const head = live ? live.head : 0.0;
  const surcharge = live ? live.surcharge : 0.0;
  const inflow = live ? live.inflow : 0.0;
  const isSurcharged = live ? live.isSurcharged : (surcharge > 0);

  const info = {
    id: nodeId,
    type: 'MANHOLE',
    nodeType: nodeType,
    elevation: Number(elevation),
    z_rim: Number(zRim),
    z_invert: Number(zInvert),
    burialDepth: Math.max(0, Number(zRim - zInvert)),
    head: Number(head),
    surcharge: Number(surcharge),
    inflow: Number(inflow),
    isSurcharged: Boolean(isSurcharged),
  };

  appState.setSelectedNode(entity, info);
}

export function setupBuildingPicking(viewer) {
  if (!viewer) return;

  if (handler) {
    handler.destroy();
  }

  handler = new Cesium.ScreenSpaceEventHandler(viewer.scene.canvas);

  // Left click: Pick building, pipe, or manhole
  handler.setInputAction((movement) => {
    const pickedObject = viewer.scene.pick(movement.position);

    if (Cesium.defined(pickedObject)) {
      if (pickedObject instanceof Cesium.Cesium3DTileFeature) {
        selectBuilding(pickedObject);
        return;
      }
      if (pickedObject.id && pickedObject.id.properties) {
        if (pickedObject.id.properties.isConduit) {
          selectPipe(pickedObject.id);
          return;
        }
        if (pickedObject.id.properties.isDrainage) {
          selectNode(pickedObject.id);
          return;
        }
      }
    }

    // Raycast onto terrain/water surface at local datum elevation to inspect point flood depth
    const waterVisible = document.querySelector('input[data-layer="water"]')?.checked !== false;
    if (waterVisible) {
      const cartesian = pickTerrainOrWaterPosition(viewer, movement.position);
      if (cartesian) {
        const cartographic = Cesium.Cartographic.fromCartesian(cartesian);
        const lon = Cesium.Math.toDegrees(cartographic.longitude);
        const lat = Cesium.Math.toDegrees(cartographic.latitude);
        const cellHit = findCellDepthAtWgs84(lon, lat);
        if (cellHit && cellHit.depth > 0.005) {
          appState.setSelectedWaterCell(cellHit);
          return;
        }
      }
    }

    clearSelection();
  }, Cesium.ScreenSpaceEventType.LEFT_CLICK);

  // Mouse move: Interactive hover pointer cursor + live cursor elevation readout
  handler.setInputAction((movement) => {
    updateCursorElevationHud(viewer, movement.endPosition);
    const pickedObject = viewer.scene.pick(movement.endPosition);
    if (Cesium.defined(pickedObject)) {
      if (pickedObject instanceof Cesium.Cesium3DTileFeature) {
        viewer.scene.canvas.style.cursor = 'pointer';
        return;
      }
      if (pickedObject.id?.properties?.isConduit || pickedObject.id?.properties?.isDrainage) {
        viewer.scene.canvas.style.cursor = 'pointer';
        return;
      }
    }
    viewer.scene.canvas.style.cursor = 'default';
  }, Cesium.ScreenSpaceEventType.MOUSE_MOVE);
}
