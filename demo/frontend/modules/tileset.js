/**
 * OGC 3D Tiles Streaming & Lifecycle
 */
import { $ } from './utils.js';
import { t } from './i18n.js';

let tileset = null;
let viewerRef = null;
let lodMode = 'AUTO';
const frameLods = new Set();
let lastLodText = '';
let lastDamageSignature = '';
let verticalScale = 1;
let baseRootTransform = null;
let pendingDamageState = null;

function getTileUri(tile) {
  return tile?._header?.content?.uri || tile?.content?.url || tile?._content?._resource?._url || '';
}

function classifyTileLod(tile) {
  const uri = getTileUri(tile);
  if (!uri) return null;
  if (uri.includes('lod0')) return 'LOD0';
  if (uri.includes('lod1')) return 'LOD1';
  if (uri.includes('lod2')) return 'LOD2';
  return null;
}

export function syncTilesPill() {
  const pill = $('tiles-pill');
  if (!pill) return;
  const active = ['LOD0', 'LOD1', 'LOD2'].filter(l => frameLods.has(l));
  let text = t('topbar.tilesReady');
  if (active.length) {
    const joined = active.join('+');
    text = `OGC 3D TILES · ${joined}${lodMode !== 'AUTO' ? t('topbar.tilesLock') : ''}`;
  }
  if (text !== lastLodText) {
    lastLodText = text;
    let dot = pill.querySelector('.live-dot');
    if (!dot) {
      dot = document.createElement('span');
      dot.className = 'live-dot';
      dot.style.background = '#59e8cf';
    }
    pill.replaceChildren(dot, document.createTextNode(` ${text}`));
  }
}

function traverseTiles(node, visitor) {
  if (!node) return;
  visitor(node);
  const children = node.children || [];
  for (const child of children) {
    traverseTiles(child, visitor);
  }
}

export function setLodMode(mode = 'AUTO') {
  lodMode = mode;
  if (!tileset || !tileset.root) return;

  const root = tileset.root;
  traverseTiles(root, (node) => {
    if (node._origGeomErr === undefined) {
      node._origGeomErr = node.geometricError;
    }
  });

  if (mode === 'LOD0') {
    traverseTiles(root, (node) => {
      node.geometricError = node._origGeomErr;
    });
    tileset.maximumScreenSpaceError = 100000;
  } else if (mode === 'LOD1') {
    traverseTiles(root, (node) => {
      const uri = getTileUri(node);
      if (uri.includes('lod1')) {
        node.geometricError = 0.0;
      } else if (uri.includes('lod2')) {
        node.geometricError = node._origGeomErr;
      } else {
        // Root (lod0) and intermediate adaptive quadtree grouping nodes
        node.geometricError = 10000;
      }
    });
    tileset.maximumScreenSpaceError = 8;
  } else if (mode === 'LOD2') {
    traverseTiles(root, (node) => {
      node.geometricError = node._origGeomErr;
    });
    tileset.maximumScreenSpaceError = 0.05;
  } else {
    traverseTiles(root, (node) => {
      node.geometricError = node._origGeomErr;
    });
    tileset.maximumScreenSpaceError = 8;
  }

  lastLodText = '';
  viewerRef?.scene?.requestRender?.();
}

export function setTilesetVerticalScale(scale = 1) {
  verticalScale = Math.max(1, Number(scale) || 1);
  if (!tileset || typeof Cesium === 'undefined' || !Cesium.Matrix4) return;
  if (verticalScale === 1 || !baseRootTransform) {
    tileset.modelMatrix = Cesium.Matrix4.IDENTITY;
  } else {
    const mInv = Cesium.Matrix4.inverse(baseRootTransform, new Cesium.Matrix4());
    const scaleMat = Cesium.Matrix4.fromScale(
      new Cesium.Cartesian3(1.0, 1.0, verticalScale),
      new Cesium.Matrix4()
    );
    const scaled = Cesium.Matrix4.multiply(baseRootTransform, scaleMat, new Cesium.Matrix4());
    tileset.modelMatrix = Cesium.Matrix4.multiply(scaled, mInv, new Cesium.Matrix4());
  }
  viewerRef?.scene?.requestRender?.();
}

export async function loadCesium3DTiles(viewer, tilesetUrl) {
  try {
    viewerRef = viewer;
    lastDamageSignature = '';
    tileset = await Cesium.Cesium3DTileset.fromUrl(tilesetUrl, {
      maximumScreenSpaceError: 8,
      skipLevelOfDetail: false,
    });
    tileset.colorBlendMode = Cesium.Cesium3DTileColorBlendMode.HIGHLIGHT;
    if (typeof Cesium.Matrix4 !== 'undefined' && tileset.root?.transform) {
      baseRootTransform = Cesium.Matrix4.clone(tileset.root.transform, new Cesium.Matrix4());
    } else {
      baseRootTransform = null;
    }

    viewer.scene.primitives.add(tileset);
    if (verticalScale !== 1) {
      setTilesetVerticalScale(verticalScale);
    }

    let initialZoomDone = false;
    const onReady = (ts) => {
      if (initialZoomDone) return;
      initialZoomDone = true;
      if (lodMode !== 'AUTO') setLodMode(lodMode);
      viewer.zoomTo(
        ts,
        new Cesium.HeadingPitchRange(
          Cesium.Math.toRadians(0.0),
          Cesium.Math.toRadians(-45.0),
          3400.0
        )
      );
    };

    // Cesium 1.115+ fromUrl() resolves once the root tileset is ready;
    // never hook onReady to allTilesLoaded (which re-fires whenever zooming in loads LOD tiles).
    onReady(tileset);

    viewer.scene.preUpdate.addEventListener(() => {
      frameLods.clear();
    });

    tileset.tileVisible.addEventListener((tile) => {
      const lod = classifyTileLod(tile);
      if (lod) frameLods.add(lod);
    });

    viewer.scene.postRender.addEventListener(() => {
      syncTilesPill();
    });

    if (pendingDamageState) {
      applyBuildingDamageStyle(pendingDamageState);
    }

    return tileset;
  } catch (err) {
    console.error('Failed loading Cesium 3D Tiles:', err);
    return null;
  }
}

export function getTileset() {
  return tileset;
}

export function setTilesetVisibility(visible) {
  if (tileset) {
    tileset.show = visible;
  }
}

/**
 * Resolves the Cesium.Color for a building based on its current flood damage state.
 */
export function getBuildingDamageColor(lossInfo) {
  if (lossInfo?.damage_index > 0.5) {
    return Cesium.Color.fromCssColorString('#e63946').withAlpha(0.95);
  }
  if (lossInfo?.damage_index > 0.2) {
    return Cesium.Color.fromCssColorString('#f4a261').withAlpha(0.95);
  }
  if (lossInfo?.submerged_depth > 0) {
    return Cesium.Color.fromCssColorString('#e9c46a').withAlpha(0.90);
  }
  return Cesium.Color.WHITE;
}

/**
 * Dynamically highlights 3D buildings based on flood inundation and damage index
 */
export function applyBuildingDamageStyle(damageState) {
  pendingDamageState = damageState;
  if (!tileset) return;

  const structures = damageState?.structures || [];
  if (!structures.length) {
    if (lastDamageSignature !== '') {
      lastDamageSignature = '';
      tileset.style = undefined;
    }
    return;
  }

  // Build conditions for damaged buildings
  // High damage (> 0.5) -> Red, Moderate (> 0.2) -> Orange, Slight (> 0.0) -> Yellow
  const conditions = [];
  const sigParts = [];
  for (const s of structures) {
    if (s.damage_index > 0.5) {
      conditions.push([`\${id} === '${s.structure_id}'`, "color('#e63946', 0.95)"]);
      sigParts.push(`${s.structure_id}:3`);
    } else if (s.damage_index > 0.2) {
      conditions.push([`\${id} === '${s.structure_id}'`, "color('#f4a261', 0.95)"]);
      sigParts.push(`${s.structure_id}:2`);
    } else if (s.submerged_depth > 0) {
      conditions.push([`\${id} === '${s.structure_id}'`, "color('#e9c46a', 0.90)"]);
      sigParts.push(`${s.structure_id}:1`);
    }
  }

  const nextSignature = sigParts.join('|');
  if (nextSignature === lastDamageSignature) {
    return;
  }
  lastDamageSignature = nextSignature;

  if (!conditions.length) {
    tileset.style = undefined;
    return;
  }

  // Preserve baked vertex colors (walls/roofs) on undamaged buildings via HIGHLIGHT blend mode
  conditions.push(['true', "color('#ffffff', 1.0)"]);

  tileset.style = new Cesium.Cesium3DTileStyle({
    color: {
      conditions: conditions,
    },
  });
}
