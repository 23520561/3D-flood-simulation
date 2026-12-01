/**
 * Cesium Viewer Initialization & Camera Controls
 */
import { BELLINGE_CENTER_LAT, BELLINGE_CENTER_LON, THEME } from './config.js';

let viewer = null;

export function initCesiumViewer(containerId = 'cesiumContainer') {
  viewer = new Cesium.Viewer(containerId, {
    baseLayerPicker: false,
    geocoder: false,
    homeButton: false,
    infoBox: false,
    selectionIndicator: false,
    timeline: false,
    animation: false,
    navigationHelpButton: false,
    sceneModePicker: false,
    fullscreenButton: false,
    vrButton: false,
    baseLayer: new Cesium.ImageryLayer(
      new Cesium.UrlTemplateImageryProvider({
        url: 'https://basemaps.cartocdn.com/rastertiles/dark_all/{z}/{x}/{y}.png',
        credit: 'CartoDB Dark Matter',
      })
    ),
  });

  const scene = viewer.scene;
  scene.globe.depthTestAgainstTerrain = false;
  scene.globe.enableLighting = false;
  scene.globe.baseColor = Cesium.Color.fromCssColorString(THEME.background);
  scene.backgroundColor = Cesium.Color.fromCssColorString(THEME.background);

  // Pin afternoon sun light so lit 3D terrain & buildings always have clear shading regardless of local time
  viewer.clock.currentTime = Cesium.JulianDate.fromIso8601('2026-06-21T13:30:00Z');
  viewer.clock.shouldAnimate = false;

  if (scene.skyAtmosphere) scene.skyAtmosphere.show = false;
  if (scene.fog) {
    scene.fog.enabled = true;
    scene.fog.density = 0.0003;
  }

  return viewer;
}

export function getViewer() {
  return viewer;
}

export function fitCamera() {
  if (!viewer) return;
  // Position camera south of Bellinge tilted toward the north
  const destination = Cesium.Cartesian3.fromDegrees(
    BELLINGE_CENTER_LON,
    BELLINGE_CENTER_LAT - 0.016,
    2200
  );

  viewer.camera.flyTo({
    destination: destination,
    orientation: {
      heading: Cesium.Math.toRadians(-12.0),
      pitch: Cesium.Math.toRadians(-38.0),
      roll: 0.0,
    },
    duration: 1.5,
  });
}

export function zoomIn(amount = 50) {
  if (viewer) viewer.camera.zoomIn(amount);
}

export function zoomOut(amount = 50) {
  if (viewer) viewer.camera.zoomOut(amount);
}
