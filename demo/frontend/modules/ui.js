/**
 * DOM Binding, Controls, KPIs, Extrapolation Banner & Popups
 */
import { $, fmt, escapeHtml, formatPipeLoad } from './utils.js';
import { appState } from './state.js';
import { zoomIn, zoomOut, fitCamera } from './viewer.js';
import { setTilesetVisibility, setLodMode } from './tileset.js';
import { setWaterVisibility } from './water.js';
import { setTerrainVisibility } from './terrain.js';
import { setSlopeVisibility } from './slope.js';
import { setDrainageVisibility } from './drainage.js';
import { clearSelection } from './picking.js';
import { togglePlayback, stopPlayback, cyclePlaybackSpeed } from './timeline.js';
import { t, getLang, toggleLang, getScenarioCopy } from './i18n.js';

export function setModeBadge(mode, message) {
  const pill = $('mode-pill');
  if (!pill) return;
  pill.className = 'mode-pill ' + (mode === 'database' ? 'database' : 'warning');
  pill.innerHTML = '';
  const dot = document.createElement('span');
  dot.className = 'live-dot';
  pill.appendChild(dot);
  pill.appendChild(document.createTextNode(t(mode === 'database' ? 'topbar.modeDb' : 'topbar.modeDemo')));
  $('source-notice').textContent = message || t('sidebar.sourceNotice');
  $('source-label').textContent = t(mode === 'database' ? 'metrics.sourceDb' : 'metrics.sourceDemo');
}

export function updateExtrapolationBanner(scenario) {
  const banner = $('extrapolation-banner');
  if (!banner) return;
  banner.hidden = !scenario?.is_extrapolated;
}

export function renderScenarioCards(scenarios, onSelectScenario, activeScenarioId = null) {
  const container = $('scenario-list');
  if (!container) return;
  container.innerHTML = '';
  const selectedId = activeScenarioId || scenarios[0]?.id;

  scenarios.forEach((sc) => {
    const card = document.createElement('button');
    card.type = 'button';
    card.className = 'scenario-card' + (sc.id === selectedId ? ' active' : '');
    card.dataset.id = sc.id;

    let severityClass = 'sc-rp-low';
    if (sc.return_period > 100) {
      severityClass = 'sc-rp-catastrophic';
    } else if (sc.return_period >= 100) {
      severityClass = 'sc-rp-extreme';
    } else if (sc.return_period >= 25) {
      severityClass = 'sc-rp-high';
    } else if (sc.return_period >= 10) {
      severityClass = 'sc-rp-med';
    }

    const copy = getScenarioCopy(sc);
    const rpBadge = copy.rpBadge
      ? `<span class="sc-badge ${severityClass}">${escapeHtml(copy.rpBadge)}</span>`
      : '';

    const extrapTag = sc.is_extrapolated ? `<span class="sc-tag-extrap">${escapeHtml(t('scenario.extrapTag'))}</span>` : '';
    const extrapHint = sc.is_extrapolated
      ? `<div class="sc-disclaimer">${escapeHtml(t('scenario.extrapHint'))}</div>`
      : '';

    card.innerHTML = `
      <div class="sc-header">
        <div class="sc-title">${escapeHtml(copy.title)}</div>
        <div class="sc-badges">${extrapTag}${rpBadge}</div>
      </div>
      <div class="sc-sub">${escapeHtml(copy.desc)}</div>
      ${extrapHint}
      <div class="sc-param">
        <span>${escapeHtml(copy.outfall)}</span>
        <span class="sc-param-sep">·</span>
        <span>${escapeHtml(copy.duration)}</span>
        <div class="radio-ring"></div>
      </div>
    `;

    card.addEventListener('click', () => {
      document.querySelectorAll('.scenario-card').forEach(c => {
        c.classList.toggle('active', c.dataset.id === sc.id);
      });
      if (typeof onSelectScenario === 'function') {
        onSelectScenario(sc);
      }
    });
    container.appendChild(card);
  });
}

export function updateTimelineUI(stepIndex, timesteps) {
  const timeline = $('timeline');
  if (timeline) timeline.value = stepIndex;

  const totalSteps = Array.isArray(timesteps) ? Math.max(0, timesteps.length - 1) : 24;
  $('step-count').textContent = t('sidebar.stepCount', {
    cur: String(stepIndex + 1).padStart(2, '0'),
    total: String(totalSteps + 1).padStart(2, '0'),
  });

  const ts = timesteps?.[stepIndex];
  if (ts?.sim_time) {
    const timeParts = String(ts.sim_time).split(' ');
    const dateStr = escapeHtml(timeParts[0] || '');
    const timeStr = escapeHtml(timeParts[1] ? timeParts[1].substring(0, 5) : '');
    $('clock-readout').innerHTML = `${timeStr} <span>${dateStr}</span>`;
  } else {
    const minutes = ts?.minute ?? stepIndex * 10;
    const hrs = Math.floor(minutes / 60);
    const mins = minutes % 60;
    const lastTs = timesteps?.[timesteps.length - 1];
    const totalMinutes = lastTs?.minute ?? totalSteps * 10;
    const endHrs = Math.floor(totalMinutes / 60);
    const endMins = totalMinutes % 60;
    $('clock-readout').innerHTML = `${String(hrs).padStart(2, '0')}:${String(mins).padStart(2, '0')}<span> / ${String(endHrs).padStart(2, '0')}:${String(endMins).padStart(2, '0')}</span>`;
  }
}

export function updateMetricsUI({
  maxDepth,
  avgDepth,
  floodedArea,
  affectedBuildings,
  criticalFacilities,
  source,
  surchargedPipes,
  flowSurchargedPipes,
  backwaterFullPipes,
  totalPipes,
  maxCapacityRatio,
  surchargedNodes,
  totalNodes,
  maxSurcharge,
}) {
  $('max-depth').textContent = fmt(maxDepth, 2);
  const maxSub = $('max-depth-sub');
  if (maxSub) maxSub.textContent = fmt(maxDepth, 2);
  const avgSub = $('avg-depth-sub');
  if (avgSub) avgSub.textContent = fmt(avgDepth || 0.0, 2);

  $('flooded-area').textContent = fmt(floodedArea);
  $('affected-buildings').textContent = fmt(affectedBuildings);

  const critEl = $('critical-facilities');
  if (critEl) {
    critEl.textContent = criticalFacilities !== undefined ? criticalFacilities : 0;
    critEl.style.color = (criticalFacilities || 0) > 0 ? '#f87171' : '#86efac';
  }

  let stateText = t('metrics.stateSynth');
  if (source === 'postgis') {
    stateText = t('metrics.statePostgis');
  } else if (source === 'postgis-extrapolated') {
    stateText = t('metrics.stateExtrap');
  }
  $('state-label').textContent = stateText;

  const surchargedEl = $('surcharged-pipes');
  if (surchargedEl) {
    surchargedEl.textContent = surchargedPipes !== undefined ? surchargedPipes : 0;
    surchargedEl.style.color = (surchargedPipes || 0) > 0 ? '#f87171' : 'inherit';
  }
  const totalPipesEl = $('total-pipes');
  if (totalPipesEl) {
    totalPipesEl.textContent = totalPipes !== undefined ? totalPipes : 0;
  }
  const maxPipeLoadEl = $('max-pipe-load');
  if (maxPipeLoadEl) {
    maxPipeLoadEl.textContent = formatPipeLoad(maxCapacityRatio);
    maxPipeLoadEl.style.color = (maxCapacityRatio || 0) >= 1.0 ? '#f87171' : 'inherit';
  }
  const pipeBreakdownEl = $('pipe-breakdown');
  if (pipeBreakdownEl) {
    const fCnt = flowSurchargedPipes || 0;
    const bCnt = backwaterFullPipes || 0;
    pipeBreakdownEl.textContent = (fCnt > 0 || bCnt > 0)
      ? t('metrics.pipeBreakdown', { flow: fCnt, backwater: bCnt })
      : '';
  }

  const surchargedNodesEl = $('surcharged-nodes');
  if (surchargedNodesEl) {
    surchargedNodesEl.textContent = surchargedNodes !== undefined ? surchargedNodes : 0;
    surchargedNodesEl.style.color = (surchargedNodes || 0) > 0 ? '#fb7185' : 'inherit';
  }
  const totalNodesEl = $('total-nodes');
  if (totalNodesEl) {
    totalNodesEl.textContent = totalNodes !== undefined ? totalNodes : 0;
  }
  const maxSpillEl = $('max-manhole-spill');
  if (maxSpillEl) {
    maxSpillEl.textContent = fmt(maxSurcharge || 0.0, 2);
    maxSpillEl.style.color = (maxSurcharge || 0) > 0 ? '#fb7185' : 'inherit';
  }
}

export function updatePopupWaterDepth(depth = 0.0, waterSurfaceZ = null, lossInfo = null, buildingBase = null) {
  // Single source of truth: building submerged_depth & damage_index come from backend /damage
  // (overlapping cells with coverage >= 15% + slope clamp), matching 3D building colors 1:1.
  const hasLoss = lossInfo !== null && lossInfo !== undefined;
  const submergedDepth = hasLoss ? Number(lossInfo.submerged_depth || 0.0) : 0.0;
  const damageIndex = hasLoss ? Number(lossInfo.damage_index || 0.0) : 0.0;
  const effectiveDepth = hasLoss ? submergedDepth : Number(depth || 0.0);

  const popupDepthEl = $('popup-depth');
  if (popupDepthEl) {
    popupDepthEl.textContent = `${fmt(effectiveDepth, 2)} m`;
    popupDepthEl.style.color = effectiveDepth >= 0.10 ? '#fbbf24' : (effectiveDepth > 0 ? '#38bdf8' : '#86efac');
  }

  let effectiveWse = (hasLoss && submergedDepth > 0 && lossInfo.water_surface_z !== null && lossInfo.water_surface_z !== undefined)
    ? lossInfo.water_surface_z
    : null;
  if (effectiveWse === null && submergedDepth > 0 && buildingBase) {
    effectiveWse = Number(buildingBase) + submergedDepth;
  } else if (effectiveWse === null && !hasLoss && waterSurfaceZ !== null && waterSurfaceZ !== undefined) {
    effectiveWse = waterSurfaceZ;
  }

  const wseEl = $('popup-wse');
  if (wseEl) {
    if (effectiveWse !== null && effectiveWse !== undefined && !isNaN(effectiveWse)) {
      wseEl.textContent = `+${fmt(effectiveWse, 2)} m`;
      wseEl.style.color = '#93c5fd';
    } else {
      wseEl.textContent = t('popup.groundDry');
      wseEl.style.color = '#9fb3c8';
    }
  }

  const damagePct = Math.min(100, Math.max(0, damageIndex * 100));

  const damageValEl = $('popup-damage-val');
  const damageBarEl = $('popup-damage-bar');
  const submergedEl = $('popup-submerged-depth');
  const riskLevelEl = $('popup-risk-level');

  if (damageValEl) damageValEl.textContent = `${damagePct.toFixed(1)}%`;
  if (submergedEl) submergedEl.textContent = `${fmt(submergedDepth, 2)} m`;

  let barColor = '#34d399';
  let riskText = t('popup.riskSafe');

  if (damageIndex > 0.5) {
    barColor = '#ef4444';
    riskText = t('popup.riskSevere');
  } else if (damageIndex > 0.2) {
    barColor = '#f97316';
    riskText = t('popup.riskModerate');
  } else if (damageIndex > 0.05 || submergedDepth > 0) {
    barColor = '#eab308';
    riskText = t('popup.riskSlight');
  }

  if (damageBarEl) {
    damageBarEl.style.width = `${damagePct}%`;
    damageBarEl.style.backgroundColor = barColor;
  }
  if (damageValEl) damageValEl.style.color = barColor;
  if (riskLevelEl) {
    riskLevelEl.textContent = riskText;
    riskLevelEl.style.color = barColor;
  }
}

export function renderWaterCellPopup(info) {
  const popup = $('building-popup');
  if (!popup) return;

  if (!info) {
    popup.hidden = true;
    return;
  }

  const eyebrowEl = popup.querySelector('.popup-eyebrow');
  if (eyebrowEl) {
    eyebrowEl.textContent = t('popup.waterTitle');
    eyebrowEl.style.color = '#38bdf8';
  }

  const depth = Number(info.depth || 0);
  let levelLabel = t('popup.sevShallow');
  let levelColor = '#38bdf8';
  if (depth >= 2.2) {
    levelLabel = t('popup.sevCatastrophic');
    levelColor = '#fb7185';
  } else if (depth >= 1.2) {
    levelLabel = t('popup.sevVeryDeep');
    levelColor = '#e879f9';
  } else if (depth >= 0.6) {
    levelLabel = t('popup.sevDeep');
    levelColor = '#60a5fa';
  } else if (depth >= 0.25) {
    levelLabel = t('popup.sevModerate');
    levelColor = '#38bdf8';
  }

  $('popup-id').textContent = `${t('popup.gridCellPrefix')} ${info.cell_id}`;
  $('popup-meta').innerHTML = `
    ${escapeHtml(t('popup.groundElev'))}: <b>+${fmt(info.groundAlt, 2)} m</b><br>
    ${escapeHtml(t('popup.wseShort'))}: <b>${info.waterSurfaceZ !== null ? '+' + fmt(info.waterSurfaceZ, 2) + ' m' : '--'}</b>
  `;

  const depthWrap = popup.querySelector('.popup-depth');
  if (depthWrap) {
    depthWrap.innerHTML = `
      <div>${escapeHtml(t('popup.pointFloodDepth'))}: <b id="popup-depth" style="color:${levelColor};">${fmt(depth, 2)} m</b></div>
    `;
  }

  const damageSec = $('popup-damage-section');
  if (damageSec) {
    const pct = Math.min(100, Math.round((depth / 4.5) * 100));
    damageSec.innerHTML = `
      <div class="popup-bar-head">
        <span>${escapeHtml(t('popup.inundationSeverity'))}</span>
        <b style="color:${levelColor};">${escapeHtml(levelLabel)}</b>
      </div>
      <div class="popup-bar-track">
        <div class="popup-bar-fill" style="width:${pct}%;background:${levelColor};"></div>
      </div>
    `;
  }

  popup.hidden = false;
}

export function renderDrainagePopup(info) {
  const popup = $('building-popup');
  if (!popup) return;

  if (!info) {
    popup.hidden = true;
    return;
  }

  const isPipe = info.type === 'PIPE';
  const eyebrowEl = popup.querySelector('.popup-eyebrow');
  if (eyebrowEl) {
    eyebrowEl.textContent = t(isPipe ? 'popup.pipeTitle' : 'popup.nodeTitle');
    eyebrowEl.style.color = isPipe ? '#4ade80' : '#fb7185';
  }

  $('popup-id').textContent = info.id;

  if (isPipe) {
    const loadPct = ((info.capacityRatio || 0) * 100).toFixed(1);
    const fillPct = ((info.fillRatio || (info.depth / Math.max(0.05, info.diameter || 0.5))) * 100).toFixed(1);
    const pipeStatus = info.pipeStatus || (
      info.isFlowSurcharged || info.capacityRatio >= 1.0 ? 'FLOW_SURCHARGED'
        : (info.isFullBackwater || Number(fillPct) >= 95.0 ? 'FULL_BACKWATER'
          : ((info.capacityRatio >= 0.75 || Number(fillPct) >= 75.0) ? 'NEAR_FULL' : 'NORMAL'))
    );
    const dimLabel = info.width && info.width > 0
      ? `${fmt(info.diameter, 2)} × ${fmt(info.width, 2)} m`
      : `Ø ${fmt(info.diameter, 2)} m`;
    const roughHtml = info.roughness_n ? `<br>${escapeHtml(t('popup.manningN'))}: <b>${fmt(info.roughness_n, 3)}</b>` : '';
    $('popup-meta').innerHTML = `
      ${escapeHtml(t('popup.crossSection'))}: <b>${escapeHtml(info.shape)} (${escapeHtml(dimLabel)})</b><br>
      ${escapeHtml(t('popup.length'))}: <b>${fmt(info.length, 1)} m</b>${roughHtml}<br>
      ${escapeHtml(t('popup.flowVelocity'))}: <b>${fmt(info.velocity, 2)} m/s</b>
    `;

    const depthWrap = popup.querySelector('.popup-depth');
    if (depthWrap) {
      depthWrap.innerHTML = `
        <div>${escapeHtml(t('popup.dischargeFlow'))}: <b id="popup-depth" style="color:#38bdf8;">${fmt(info.flowRate, 3)} m³/s</b></div>
        <div class="popup-sub-line">${escapeHtml(t('popup.pipeWaterDepth'))}: <b>${fmt(info.depth, 2)} m</b> (${escapeHtml(fillPct)}% ${escapeHtml(t('popup.ofDiameter'))})</div>
      `;
    }

    const damageSec = $('popup-damage-section');
    if (damageSec) {
      let statusColor = '#4ade80';
      let statusLabel = t('popup.pipeNormal');
      let flowModeLabel = t('popup.modeFree');
      let barPct = Math.min(100, Number(loadPct));
      let barHeader = t('popup.flowLoad');
      let barValueText = Number(info.capacityRatio || 0) >= 1.0
        ? formatPipeLoad(info.capacityRatio)
        : `${escapeHtml(loadPct)}%`;

      if (pipeStatus === 'FLOW_SURCHARGED') {
        statusColor = '#ef4444';
        statusLabel = t('popup.pipeSurcharged');
        flowModeLabel = t('popup.modeOver');
      } else if (pipeStatus === 'FULL_BACKWATER') {
        statusColor = '#e11d48';
        statusLabel = t('popup.pipeBackwater');
        flowModeLabel = t('popup.modeRisk');
        barPct = Math.min(100, Number(fillPct));
        barHeader = t('popup.crossSectionFill');
        barValueText = `${escapeHtml(fillPct)}% (Q: ${escapeHtml(loadPct)}%)`;
      } else if (pipeStatus === 'NEAR_FULL') {
        statusColor = '#f59e0b';
        statusLabel = t('popup.pipeNearFull');
        flowModeLabel = t('popup.modeHigh');
        barPct = Math.min(100, Math.max(Number(loadPct), Number(fillPct)));
      }

      damageSec.innerHTML = `
        <div class="popup-bar-head">
          <span>${escapeHtml(barHeader)}</span>
          <b id="popup-damage-val" style="color:${statusColor};">${barValueText}</b>
        </div>
        <div class="popup-bar-track">
          <div class="popup-bar-fill" style="width:${barPct}%;background:${statusColor};"></div>
        </div>
        <div class="popup-bar-foot">
          <span>${escapeHtml(t('popup.status'))}: <b style="color:${pipeStatus !== 'NORMAL' ? statusColor : '#e8eef5'};">${escapeHtml(statusLabel)}</b></span>
          <span style="font-weight:600;color:${statusColor};">${escapeHtml(flowModeLabel)}</span>
        </div>
      `;
    }
  } else {
    const spilling = info.isSurcharged || info.surcharge > 0;
    const rimZ = info.z_rim ?? info.elevation ?? 0;
    const invZ = info.z_invert ?? (rimZ - 2.5);
    const dropDepth = (rimZ - invZ).toFixed(2);

    $('popup-meta').innerHTML = `
      ${escapeHtml(t('popup.nodeType'))}: <b>${escapeHtml(info.nodeType)}</b><br>
      ${escapeHtml(t('popup.groundRim'))}: <b>+${fmt(rimZ, 2)} m</b><br>
      ${escapeHtml(t('popup.invertBase'))}: <b>+${fmt(invZ, 2)} m</b><br>
      ${escapeHtml(t('popup.shaftDrop'))}: <b>${escapeHtml(dropDepth)} ${escapeHtml(t('popup.underground'))}</b>
    `;

    const depthWrap = popup.querySelector('.popup-depth');
    if (depthWrap) {
      depthWrap.innerHTML = `
        <div>${escapeHtml(t('popup.piezoHead'))}: <b id="popup-depth" style="color:${spilling ? '#fb7185' : '#86efac'};">+${fmt(info.head, 2)} m</b></div>
        <div class="popup-sub-line" style="color:${spilling ? '#fb7185' : '#9fb3c8'};">${escapeHtml(t('popup.surfaceSpill'))}: <b>${spilling ? '+' + fmt(info.surcharge, 2) + ' m' : escapeHtml(t('popup.contained'))}</b></div>
        <div class="popup-sub-line">${escapeHtml(t('popup.inflowCapture'))}: <b>${fmt(info.inflow, 3)} m³/s</b></div>
      `;
    }

    const damageSec = $('popup-damage-section');
    if (damageSec) {
      damageSec.innerHTML = `
        <div class="popup-bar-head">
          <span>${escapeHtml(t('popup.surchargePressure'))}</span>
          <b style="color:${spilling ? '#fb7185' : '#34d399'};">${escapeHtml(t(spilling ? 'popup.overflowing' : 'popup.pipeNormal'))}</b>
        </div>
        <div class="popup-bar-foot">
          <span>${escapeHtml(t('popup.rimStatus'))}: <b style="color:${spilling ? '#fb7185' : '#34d399'};">${escapeHtml(t(spilling ? 'popup.rimExceeding' : 'popup.rimSubsurface'))}</b></span>
        </div>
      `;
    }
  }

  popup.hidden = false;
}

export function renderBuildingPopup(info) {
  const popup = $('building-popup');
  if (!popup) return;

  if (!info) {
    popup.hidden = true;
    return;
  }

  const eyebrowEl = popup.querySelector('.popup-eyebrow');
  if (eyebrowEl) {
    eyebrowEl.textContent = t('popup.bldgTitle');
    eyebrowEl.style.color = '#38bdf8';
  }

  const roofLine = info.roof_type
    ? `<br>${escapeHtml(t('popup.roofForm'))}: <b>${escapeHtml(info.roof_type)}</b>${info.height_source ? ` (${escapeHtml(info.height_source)})` : ''}`
    : '';
  const usageKey = info.usageRaw ? `usage.${String(info.usageRaw).toUpperCase()}` : null;
  const translatedUsage = usageKey ? t(usageKey) : null;
  const usageLabel = (translatedUsage && translatedUsage !== usageKey) ? translatedUsage : (info.usage || info.usageRaw || '');
  $('popup-id').textContent = info.id;
  $('popup-meta').innerHTML = `
    ${escapeHtml(t('popup.usage'))}: <b>${escapeHtml(usageLabel)}</b><br>
    ${escapeHtml(t('popup.height'))}: <b>${fmt(info.height, 1)} m</b>${roofLine}<br>
    ${escapeHtml(t('popup.baseElev'))}: <b>${fmt(info.base, 2)} m</b><br>
    ${escapeHtml(t('popup.gridCell'))}: <b>${escapeHtml(info.cell_id || t('popup.unassigned'))}</b>
  `;

  const depthWrap = popup.querySelector('.popup-depth');
  if (depthWrap) {
    depthWrap.innerHTML = `
      <div>${escapeHtml(t('popup.cellWaterDepth'))}: <b id="popup-depth">0.00 m</b></div>
      <div id="popup-wse-row" class="popup-sub-line">${escapeHtml(t('popup.wse'))}: <b id="popup-wse">--</b></div>
    `;
  }

  const damageSec = $('popup-damage-section');
  if (damageSec) {
    damageSec.innerHTML = `
      <div class="popup-bar-head">
        <span>${escapeHtml(t('popup.structuralDamage'))}</span>
        <b id="popup-damage-val">0.0%</b>
      </div>
      <div class="popup-bar-track">
        <div id="popup-damage-bar" class="popup-bar-fill"></div>
      </div>
      <div class="popup-bar-foot">
        <span>${escapeHtml(t('popup.submerged'))}: <b id="popup-submerged-depth">0.00 m</b></span>
        <span id="popup-risk-level">${escapeHtml(t('popup.riskSafe'))}</span>
      </div>
    `;
  }

  popup.hidden = false;
}

export function bindEventListeners({ onStepChange, onVerticalScaleChange, onLanguageChange }) {
  // Navigation
  $('zoom-in')?.addEventListener('click', () => zoomIn(50));
  $('zoom-out')?.addEventListener('click', () => zoomOut(50));
  $('reset-camera')?.addEventListener('click', fitCamera);

  // Timeline
  $('play-btn')?.addEventListener('click', () => togglePlayback(onStepChange));
  $('reset-time')?.addEventListener('click', () => {
    stopPlayback();
    onStepChange(0);
  });

  $('peak-btn')?.addEventListener('click', () => {
    stopPlayback();
    const timesteps = appState.currentTimesteps || [];
    const maxIdx = Math.max(0, timesteps.length - 1);
    const defaultPeak = Math.floor(timesteps.length / 2);
    const peakIdx = Math.min(maxIdx, Math.max(0, appState.currentScenario?.peak_step ?? defaultPeak));
    onStepChange(peakIdx);
  });

  $('speed-btn')?.addEventListener('click', () => {
    const nextSpeed = cyclePlaybackSpeed();
    const speedValEl = $('speed-value');
    if (speedValEl) {
      speedValEl.textContent = `${nextSpeed}×`;
    }
  });

  const timeline = $('timeline');
  timeline?.addEventListener('input', (e) => {
    stopPlayback();
    onStepChange(parseInt(e.target.value, 10));
  });

  // Language Toggle (EN / VI)
  $('lang-toggle')?.addEventListener('click', () => {
    const nextLang = toggleLang();
    const legendBody = $('map-legend-body');
    const legendBtn = $('legend-toggle');
    if (legendBody && legendBtn) {
      legendBtn.textContent = t(legendBody.hidden ? 'legend.expand' : 'legend.collapse');
    }
    const playLabel = $('play-label');
    if (playLabel) {
      playLabel.textContent = t(appState.isPlaying ? 'sidebar.pause' : 'sidebar.play');
    }
    if (typeof onLanguageChange === 'function') {
      onLanguageChange(nextLang);
    }
  });

  // Legend collapse/expand
  $('legend-toggle')?.addEventListener('click', () => {
    const body = $('map-legend-body');
    const btn = $('legend-toggle');
    if (!body || !btn) return;
    body.hidden = !body.hidden;
    btn.textContent = t(body.hidden ? 'legend.expand' : 'legend.collapse');
  });

  // Layer Visibility
  document.querySelectorAll('input[data-layer]').forEach(el => {
    el.addEventListener('change', () => {
      const layer = el.dataset.layer;
      if (layer === 'buildings') {
        setTilesetVisibility(el.checked);
        if (!el.checked && appState.selectedBuildingInfo) clearSelection();
      } else if (layer === 'water') {
        setWaterVisibility(el.checked);
        if (!el.checked && appState.selectedWaterCellInfo) clearSelection();
      } else if (layer === 'drains') {
        setDrainageVisibility(el.checked);
        if (!el.checked && (appState.selectedPipeInfo || appState.selectedNodeInfo)) clearSelection();
      } else if (layer === 'terrain') {
        setTerrainVisibility(el.checked);
      } else if (layer === 'slope') {
        setSlopeVisibility(el.checked);
      }
    });
  });

  // CityGML Multi-LOD Switcher
  document.querySelectorAll('.lod-btn[data-lod]').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.lod-btn[data-lod]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      setLodMode(btn.dataset.lod || 'AUTO');
    });
  });

  // Vertical Z Exaggeration Switcher (1x / 2x / 3x / 5x)
  document.querySelectorAll('.zscale-btn[data-zscale]').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.zscale-btn[data-zscale]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      const scale = Number(btn.dataset.zscale || 1);
      if (typeof onVerticalScaleChange === 'function') {
        onVerticalScaleChange(scale);
      }
    });
  });

  // Popup close button
  $('popup-close')?.addEventListener('click', () => {
    clearSelection();
  });

  // Reactive state subscriptions
  appState.on('playbackChanged', (isPlaying) => {
    const playBtn = $('play-btn');
    const playIcon = $('play-icon');
    const playLabel = $('play-label');
    if (isPlaying) {
      playBtn?.classList.add('playing');
      if (playIcon) playIcon.textContent = '❚❚';
      if (playLabel) playLabel.textContent = t('sidebar.pause');
    } else {
      playBtn?.classList.remove('playing');
      if (playIcon) playIcon.textContent = '▶';
      if (playLabel) playLabel.textContent = t('sidebar.play');
    }
  });

  appState.on('selectionChanged', ({ info }) => {
    renderBuildingPopup(info);
    const bldgId = info.id;
    const cellId = info.cell_id;
    const cellState = cellId ? appState.currentCellStates.get(cellId) : null;
    const depth = cellState ? cellState.depth : 0.0;
    const wse = cellState ? cellState.water_surface_z : null;
    const lossInfo = appState.currentBuildingLosses.get(bldgId);
    updatePopupWaterDepth(depth, wse, lossInfo, info.base);
  });

  appState.on('pipeSelectionChanged', ({ info }) => {
    renderDrainagePopup(info);
  });

  appState.on('nodeSelectionChanged', ({ info }) => {
    renderDrainagePopup(info);
  });

  appState.on('waterCellSelectionChanged', ({ info }) => {
    renderWaterCellPopup(info);
  });

  appState.on('selectionCleared', () => {
    renderBuildingPopup(null);
  });
}
