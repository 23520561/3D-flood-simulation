/**
 * Central Reactive Application State & Event Dispatcher
 */
import { getBuildingDamageColor } from './tileset.js';

class StateManager {
  constructor() {
    this.sceneData = null;
    this.currentScenario = null;
    this.currentTimesteps = [];
    this.currentStepIndex = 0;
    this.isPlaying = false;
    this.playInterval = null;

    // Simulation mapping
    this.currentCellStates = new Map(); // cell_id -> { depth, water_surface_z }
    this.currentBuildingLosses = new Map(); // structure_id -> { submerged_depth, damage_index, usage_category }
    this.cellBuildingCount = new Map(); // cell_id -> count

    // Inspection
    this.selectedFeature = null;
    this.originalColor = null;
    this.selectedBuildingInfo = null;
    this.selectedPipeInfo = null;
    this.selectedNodeInfo = null;
    this.selectedWaterCellInfo = null;
    this.selectedDrainageEntity = null;

    // Subscriptions
    this.listeners = new Map();
  }

  on(event, callback) {
    if (!this.listeners.has(event)) {
      this.listeners.set(event, []);
    }
    this.listeners.get(event).push(callback);
    return () => {
      const arr = this.listeners.get(event) || [];
      this.listeners.set(event, arr.filter(cb => cb !== callback));
    };
  }

  emit(event, payload) {
    const arr = this.listeners.get(event) || [];
    arr.forEach(cb => {
      try {
        cb(payload);
      } catch (err) {
        console.error(`Error in event listener for ${event}:`, err);
      }
    });
  }

  setSceneData(data) {
    this.sceneData = data;
    this.cellBuildingCount.clear();
    (data.buildings || []).forEach(b => {
      if (b.cell_id) {
        this.cellBuildingCount.set(
          b.cell_id,
          (this.cellBuildingCount.get(b.cell_id) || 0) + 1
        );
      }
    });
    this.emit('sceneLoaded', data);
  }

  setScenario(scenario, timesteps) {
    this.currentScenario = scenario;
    this.currentTimesteps = timesteps || [];
    this.emit('scenarioChanged', { scenario, timesteps: this.currentTimesteps });
  }

  setStepIndex(stepIndex) {
    this.currentStepIndex = stepIndex;
    this.emit('stepChanged', stepIndex);
  }

  setPlaying(playing) {
    this.isPlaying = playing;
    this.emit('playbackChanged', playing);
  }

  setSelectedBuilding(feature, info, originalColor) {
    this.clearSelection(false);
    this.selectedFeature = feature;
    this.selectedBuildingInfo = info;
    this.originalColor = originalColor;
    this.emit('selectionChanged', { feature, info });
  }

  setSelectedPipe(entity, info) {
    this.clearSelection(false);
    this.selectedDrainageEntity = entity;
    this.selectedPipeInfo = info;
    this.emit('pipeSelectionChanged', { entity, info });
  }

  setSelectedNode(entity, info) {
    this.clearSelection(false);
    this.selectedDrainageEntity = entity;
    this.selectedNodeInfo = info;
    this.emit('nodeSelectionChanged', { entity, info });
  }

  setSelectedWaterCell(info) {
    this.clearSelection(false);
    this.selectedWaterCellInfo = info;
    this.emit('waterCellSelectionChanged', { info });
  }

  clearSelection(emitEvent = true) {
    if (this.selectedFeature) {
      try {
        const lossInfo = this.selectedBuildingInfo
          ? this.currentBuildingLosses.get(this.selectedBuildingInfo.id)
          : null;
        this.selectedFeature.color = getBuildingDamageColor(lossInfo);
      } catch (e) {}
    }
    this.selectedFeature = null;
    this.selectedBuildingInfo = null;
    this.selectedPipeInfo = null;
    this.selectedNodeInfo = null;
    this.selectedWaterCellInfo = null;
    this.selectedDrainageEntity = null;
    this.originalColor = null;
    if (emitEvent) {
      this.emit('selectionCleared');
    }
  }
}

export const appState = new StateManager();
