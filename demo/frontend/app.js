/**
 * Layer 1 — CesiumJS WebGIS Client
 * Modular Orchestrator
 */

import { API_BASE_URL, THEME } from './modules/config.js';
import { $, qs, fmt, jsonRequest } from './modules/utils.js';
import { appState } from './modules/state.js';
import { initCesiumViewer } from './modules/viewer.js';
import { loadCesium3DTiles, applyBuildingDamageStyle, setTilesetVerticalScale, syncTilesPill } from './modules/tileset.js';
import { buildWaterGrid, applyWaterState, setWaterVerticalScale } from './modules/water.js';
import { buildSolidTerrain, setTerrainVerticalScale } from './modules/terrain.js';
import { buildSlopeLayer, setSlopeVerticalScale, refreshSlopeLegendLanguage } from './modules/slope.js';
import { buildDrainageNetwork, applyPipeFlowState, applyNodeFlowState, setDrainageVerticalScale, getPipeLiveState, getNodeLiveState } from './modules/drainage.js';
import { setupBuildingPicking, setPickingVerticalScale } from './modules/picking.js';
import { stopPlayback } from './modules/timeline.js';
import { t, applyTranslations } from './modules/i18n.js';

import {
  setModeBadge,
  updateExtrapolationBanner,
  renderScenarioCards,
  updateTimelineUI,
  updateMetricsUI,
  updatePopupWaterDepth,
  renderBuildingPopup,
  renderDrainagePopup,
  renderWaterCellPopup,
  bindEventListeners,
} from './modules/ui.js';

const DEFAULT_VERTICAL_SCALE = 2;

let stepRequestSeq = 0;
let stepAbortController = null;
let scenarioSwitchSeq = 0;
let scenarioAbortController = null;
let lastVerticalScale = DEFAULT_VERTICAL_SCALE;
let lastMetricsPayload = null;
let cachedScenarios = [];

function applyVerticalExaggeration(scale = DEFAULT_VERTICAL_SCALE) {
  const zScale = Math.max(1, Number(scale) || 1);
  lastVerticalScale = zScale;
  setTerrainVerticalScale(zScale);
  setTilesetVerticalScale(zScale);
  setWaterVerticalScale(zScale);
  setDrainageVerticalScale(zScale);
  setSlopeVerticalScale(zScale);
  setPickingVerticalScale(zScale);
  const elevEl = $('elev-readout');
  if (elevEl) {
    elevEl.textContent = t('map.elevReadout', { scale: zScale });
  }
}

/**
 * Moves simulation to a specific step (race-condition safe via sequence + AbortController)
 */
async function setStep(stepIndex) {
  if (!appState.currentScenario) return;
  const maxStep = Array.isArray(appState.currentTimesteps) ? Math.max(0, appState.currentTimesteps.length - 1) : 24;
  const boundedStep = Math.max(0, Math.min(stepIndex, maxStep));
  appState.setStepIndex(boundedStep);

  updateTimelineUI(boundedStep, appState.currentTimesteps);

  if (stepAbortController) {
    stepAbortController.abort();
  }
  const controller = new AbortController();
  stepAbortController = controller;
  const reqSeq = ++stepRequestSeq;

  const realStep = appState.currentTimesteps?.[boundedStep]?.step ?? boundedStep;
  const scenarioId = encodeURIComponent(appState.currentScenario.id);

  try {
    // Parallel fetch: water state, pipe flow rates, building damage, and node surcharge states
    const reqOpts = { signal: controller.signal };
    const [stateRes, pipeRes, damageRes, nodeRes] = await Promise.allSettled([
      jsonRequest(`/api/state?scenario_id=${scenarioId}&step=${realStep}`, reqOpts),
      jsonRequest(`/api/v1/scenarios/${scenarioId}/pipes?step=${realStep}`, reqOpts),
      jsonRequest(`/api/v1/scenarios/${scenarioId}/damage?step=${realStep}`, reqOpts),
      jsonRequest(`/api/v1/scenarios/${scenarioId}/nodes?step=${realStep}`, reqOpts),
    ]);

    // Discard stale responses from superseded requests
    if (reqSeq !== stepRequestSeq || controller.signal.aborted) {
      return;
    }

    const state = stateRes.status === 'fulfilled' ? stateRes.value : { cells: [] };
    const pipeData = pipeRes.status === 'fulfilled' ? pipeRes.value : null;
    const damageData = damageRes.status === 'fulfilled' ? damageRes.value : null;
    const nodeData = nodeRes.status === 'fulfilled' ? nodeRes.value : null;

    // 1. Update Subsurface Pipe Flows & Surcharges (always pass object so previous step resets)
    applyPipeFlowState(pipeData || { conduits: [] });

    // 2. Update Drainage Inlets / Manhole Surcharges
    applyNodeFlowState(nodeData || { nodes: [] });

    // 3. Update 3D Building Inundation & Vulnerability Styling
    appState.currentBuildingLosses.clear();
    if (damageData?.structures?.length) {
      damageData.structures.forEach(s => {
        appState.currentBuildingLosses.set(s.structure_id, {
          submerged_depth: Number(s.submerged_depth || 0),
          damage_index: Number(s.damage_index || 0),
          usage_category: s.usage_category,
          base_elevation: s.base_elevation,
          water_surface_z: s.water_surface_z,
        });
      });
    }
    applyBuildingDamageStyle(damageData);
    if (appState.selectedFeature) {
      try {
        appState.selectedFeature.color = Cesium.Color.fromCssColorString(THEME.selectionHighlight);
      } catch (e) {}
    }

    // 4. Save cell depths & absolute water surface elevation in state store
    appState.currentCellStates.clear();
    (state.cells || []).forEach(sc => {
      appState.currentCellStates.set(sc.cell_id, {
        depth: Number(sc.depth || 0),
        water_surface_z: sc.water_surface_z !== null && sc.water_surface_z !== undefined ? Number(sc.water_surface_z) : null,
      });
    });

    const waterLayerChecked = qs('input[data-layer="water"]')?.checked ?? true;
    const metrics = applyWaterState(state, appState.cellBuildingCount, waterLayerChecked);

    if (metrics) {
      lastMetricsPayload = {
        maxDepth: state.stats?.max_depth ?? metrics.maxDepth,
        avgDepth: state.stats?.average_depth ?? 0.0,
        floodedArea: state.stats?.flooded_area_m2 ?? metrics.floodedArea,
        affectedBuildings: damageData?.stats?.submerged_structures ?? metrics.affectedBuildings,
        criticalFacilities: damageData?.stats?.critical_facilities_at_risk ?? 0,
        source: state.source,
        surchargedPipes: pipeData?.stats?.surcharged_pipes ?? 0,
        flowSurchargedPipes: pipeData?.stats?.flow_surcharged_pipes ?? 0,
        backwaterFullPipes: pipeData?.stats?.backwater_full_pipes ?? 0,
        totalPipes: pipeData?.stats?.total_pipes ?? (appState.sceneData?.conduits?.length || 0),
        maxCapacityRatio: pipeData?.stats?.max_capacity_ratio ?? 0.0,
        surchargedNodes: nodeData?.stats?.surcharged_nodes ?? 0,
        totalNodes: nodeData?.stats?.total_nodes ?? (appState.sceneData?.nodes?.length || 0),
        maxSurcharge: nodeData?.stats?.max_surcharge ?? 0.0,
      };
      updateMetricsUI(lastMetricsPayload);
    }

    // Synchronize popup depth if a building is selected
    if (appState.selectedBuildingInfo) {
      const bldgId = appState.selectedBuildingInfo.id;
      const cellId = appState.selectedBuildingInfo.cell_id;
      const cellState = cellId ? appState.currentCellStates.get(cellId) : null;
      const depth = cellState ? cellState.depth : 0.0;
      const wse = cellState ? cellState.water_surface_z : null;
      const lossInfo = appState.currentBuildingLosses.get(bldgId);
      updatePopupWaterDepth(depth, wse, lossInfo, appState.selectedBuildingInfo.base);
    } else if (appState.selectedWaterCellInfo) {
      const cid = appState.selectedWaterCellInfo.cell_id;
      const cellState = appState.currentCellStates.get(cid);
      const updated = {
        ...appState.selectedWaterCellInfo,
        depth: cellState ? cellState.depth : 0.0,
        waterSurfaceZ: cellState ? cellState.water_surface_z : null,
      };
      appState.selectedWaterCellInfo = updated;
      renderWaterCellPopup(updated);
    } else if (appState.selectedPipeInfo) {
      const live = getPipeLiveState(appState.selectedPipeInfo.id);
      if (live) {
        const updated = { ...appState.selectedPipeInfo, ...live };
        appState.selectedPipeInfo = updated;
        renderDrainagePopup(updated);
      }
    } else if (appState.selectedNodeInfo) {
      const live = getNodeLiveState(appState.selectedNodeInfo.id);
      if (live) {
        const updated = { ...appState.selectedNodeInfo, ...live };
        appState.selectedNodeInfo = updated;
        renderDrainagePopup(updated);
      }
    }
  } catch (err) {
    if (err?.name === 'AbortError') return;
    console.error('Failed to load step state:', err);
  }
}

/**
 * Handles scenario switching and jumps directly to the peak flood step
 * so differences between return periods (T=2y .. T=1000y) are immediately visible.
 */
async function switchScenario(sc) {
  stopPlayback();
  if (stepAbortController) {
    stepAbortController.abort();
  }
  stepRequestSeq += 1;
  if (scenarioAbortController) {
    scenarioAbortController.abort();
  }
  const controller = new AbortController();
  scenarioAbortController = controller;
  const switchSeq = ++scenarioSwitchSeq;

  let timesteps = [];
  try {
    const res = await jsonRequest(`/api/scenarios/${encodeURIComponent(sc.id)}/timesteps`, { signal: controller.signal });
    if (switchSeq !== scenarioSwitchSeq || controller.signal.aborted) return;
    timesteps = res.timesteps || [];
  } catch (err) {
    if (err?.name === 'AbortError' || switchSeq !== scenarioSwitchSeq) return;
    console.warn('Could not load scenario timesteps, using fallback 24 steps', err);
    timesteps = Array.from({ length: 25 }, (_, i) => ({ step: i, minute: i * 10 }));
  }

  updateExtrapolationBanner(sc);
  const slider = $('timeline');
  if (slider) {
    slider.max = Math.max(0, timesteps.length - 1);
  }
  appState.setScenario(sc, timesteps);

  const maxIdx = Math.max(0, timesteps.length - 1);
  const defaultPeak = Math.floor(timesteps.length / 2);
  const peakIdx = Math.min(maxIdx, Math.max(0, sc.peak_step ?? defaultPeak));
  await setStep(peakIdx);
}

function setLoadingStatus(title, detail) {
  const wrap = $('viewport-loading');
  if (!wrap) return;
  const children = wrap.querySelectorAll('div, small');
  // Layout inside #viewport-loading: .loading-ring, <div>title</div>, <small>detail</small>
  const divs = wrap.querySelectorAll('div');
  const titleEl = divs.length > 1 ? divs[1] : divs[0];
  const smallEl = wrap.querySelector('small');
  if (titleEl && title) titleEl.textContent = title;
  if (smallEl && detail) smallEl.textContent = detail;
}

function syncDynamicLanguageUI() {
  const data = appState.sceneData;
  if (data) {
    setModeBadge(data.mode, data.notice);
    $('map-subtitle').textContent = t('map.subtitle', {
      w: fmt(data.extent.width),
      h: fmt(data.extent.height),
      mode: t(data.mode === 'database' ? 'map.modeDb' : 'map.modeDemo'),
    });
  }
  const elevEl = $('elev-readout');
  if (elevEl) {
    elevEl.textContent = t('map.elevReadout', { scale: lastVerticalScale });
  }
  if (cachedScenarios.length) {
    renderScenarioCards(cachedScenarios, switchScenario, appState.currentScenario?.id);
  }
  if (appState.currentTimesteps?.length) {
    updateTimelineUI(appState.currentStepIndex, appState.currentTimesteps);
  }
  if (lastMetricsPayload) {
    updateMetricsUI(lastMetricsPayload);
  }
  syncTilesPill();
  refreshSlopeLegendLanguage();
  if (appState.selectedBuildingInfo) {
    const info = appState.selectedBuildingInfo;
    renderBuildingPopup(info);
    const cellState = info.cell_id ? appState.currentCellStates.get(info.cell_id) : null;
    updatePopupWaterDepth(
      cellState ? cellState.depth : 0.0,
      cellState ? cellState.water_surface_z : null,
      appState.currentBuildingLosses.get(info.id),
      info.base
    );
  } else if (appState.selectedPipeInfo) {
    renderDrainagePopup(appState.selectedPipeInfo);
  } else if (appState.selectedNodeInfo) {
    renderDrainagePopup(appState.selectedNodeInfo);
  } else if (appState.selectedWaterCellInfo) {
    renderWaterCellPopup(appState.selectedWaterCellInfo);
  }
}

/**
 * Bootstrap application
 */
async function start() {
  applyTranslations();
  try {
    setLoadingStatus(t('map.connectingTitle'), t('map.connectingDetail'));

    // Launch scene metadata fetch & Cesium WebGL globe creation concurrently
    const scenePromise = jsonRequest('/api/scene', { timeoutMs: 25000 });
    const viewer = initCesiumViewer('cesiumContainer');

    const data = await scenePromise;
    if (!data?.extent) throw new Error('API scene payload invalid');

    appState.setSceneData(data);
    setModeBadge(data.mode, data.notice);
    $('map-subtitle').textContent = t('map.subtitle', {
      w: fmt(data.extent.width),
      h: fmt(data.extent.height),
      mode: t(data.mode === 'database' ? 'map.modeDb' : 'map.modeDemo'),
    });
    $('total-buildings').textContent = fmt((data.buildings || []).length);

    setLoadingStatus(t('map.buildingTitle'), t('map.buildingDetail'));

    // 1. Build Solid 3D Terrain Base (2.5D Adaptive TIN preferred), lazy Slope Layer & Dynamic Water Grid
    setPickingVerticalScale(DEFAULT_VERTICAL_SCALE);
    setWaterVerticalScale(DEFAULT_VERTICAL_SCALE);
    setTilesetVerticalScale(DEFAULT_VERTICAL_SCALE);
    if (data.cells || data.terrain_grid || data.terrain_tin) {
      const terrainLayerChecked = qs('input[data-layer="terrain"]')?.checked ?? true;
      const slopeLayerChecked = qs('input[data-layer="slope"]')?.checked ?? false;
      buildSolidTerrain(viewer, data.cells, terrainLayerChecked, data.terrain_grid, DEFAULT_VERTICAL_SCALE, data.terrain_tin);
      buildSlopeLayer(viewer, data.cells, slopeLayerChecked, data.terrain_grid, DEFAULT_VERTICAL_SCALE, data.terrain_tin);
      if (data.cells) {
        buildWaterGrid(viewer, data.cells);
      }
    }

    // 2. Build Sewage / Drainage Network (Nodes & Underground Conduits)
    if (data.nodes || data.conduits) {
      buildDrainageNetwork(viewer, data.nodes, data.conduits, undefined, DEFAULT_VERTICAL_SCALE);
    }

    // 3. Setup Interactive Picking & UI Controls immediately
    setupBuildingPicking(viewer);
    bindEventListeners({
      onStepChange: setStep,
      onVerticalScaleChange: applyVerticalExaggeration,
      onLanguageChange: syncDynamicLanguageUI,
    });

    // 4. Scenarios Setup - Use embedded scenarios from /api/scene directly to skip redundant round-trip
    let scenariosList = data.scenarios || [];
    if (!scenariosList.length) {
      try {
        const scRes = await jsonRequest('/api/v1/scenarios');
        if (scRes?.scenarios?.length) {
          scenariosList = scRes.scenarios;
        }
      } catch (e) {
        console.warn('Could not load scenarios fallback:', e);
      }
    }

    cachedScenarios = scenariosList;
    if (scenariosList.length) {
      renderScenarioCards(scenariosList, switchScenario);
    }

    // 5. Stream OGC 3D Tiles and initial flood step concurrently; dismiss loader once 3D Tiles root is ready
    const tilesUrl = data.tileset_url
      ? (data.tileset_url.startsWith('/') ? `${API_BASE_URL}${data.tileset_url}` : data.tileset_url)
      : null;

    const tilesPromise = tilesUrl ? loadCesium3DTiles(viewer, tilesUrl) : Promise.resolve(null);
    const scenarioPromise = scenariosList.length ? switchScenario(scenariosList[0]) : Promise.resolve();

    await tilesPromise;
    $('viewport-loading')?.remove();

    await scenarioPromise;
  } catch (err) {
    console.error('Cesium startup error:', err);
    const viewportLoading = $('viewport-loading');
    if (viewportLoading) {
      viewportLoading.replaceChildren();
      const info = document.createElement('div');
      info.textContent = t('map.errorTitle');
      const help = document.createElement('small');
      help.textContent = err?.message || t('map.errorFallback');
      viewportLoading.append(info, help);
    }
    setModeBadge('demo', t('map.errorNotice'));
  }
}

// Launch application
start();
