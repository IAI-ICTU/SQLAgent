// Workspace UI preferences persisted to localStorage.
// Transient agent runtime state stays in useAgentStore.

import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { AGENT_MODEL_RECOMMENDATIONS, MODEL_OPTIONS, RECOMMENDATIONS_BY_MODE } from './agentModelOptions';

const VALID_MODELS = new Set(MODEL_OPTIONS.map((model) => model.value));
const VALID_PROVIDER_MODES = new Set(['direct', 'openrouter']);
const VALID_MODELS_BY_MODE = MODEL_OPTIONS.reduce((acc, model) => {
  const mode = model.providerMode || 'direct';
  if (!acc[mode]) acc[mode] = new Set();
  acc[mode].add(model.value);
  return acc;
}, {});
const VALID_SCREENS = new Set(['orchestrator', 'sql', 'tables', 'datamodel', 'analysis', 'schema', 'brainstorm', 'knowledge', 'dashboard']);
const VALID_AGENTS = new Set(['orchestrator', 'sql', 'analysis', 'schema', 'brainstorm', 'planner']);
// Chat-mode bar values — direct chat agents plus 'orchestrator'
// (which means "no force_agent: route the question through the orchestrator").
const VALID_CHAT_AGENTS = new Set(['orchestrator', 'sql', 'analysis', 'schema']);

const DEFAULT_TWEAKS = Object.freeze({
  showSchemaPanel: true,
  showResultsPanel: true,
  showHistorySidebar: true,
});

const DEFAULT_SCREEN = 'sql';
const DEFAULT_CHAT_AGENT = 'orchestrator';
const WORKSPACE_STORAGE_PREFIX = 'sql-agents-workspace';

const normalizeProviderMode = (mode) => (VALID_PROVIDER_MODES.has(mode) ? mode : 'direct');

const defaultAgentModels = (mode = 'direct') => ({
  ...(RECOMMENDATIONS_BY_MODE[normalizeProviderMode(mode)] || AGENT_MODEL_RECOMMENDATIONS),
});

const isModelValidForMode = (model, mode = 'direct') => {
  const normalizedMode = normalizeProviderMode(mode);
  return Boolean(VALID_MODELS_BY_MODE[normalizedMode]?.has(model));
};

const mergeAgentModelsForMode = (mode, models) => {
  const normalizedMode = normalizeProviderMode(mode);
  const merged = defaultAgentModels(normalizedMode);
  if (!models || typeof models !== 'object') return merged;
  for (const agent of VALID_AGENTS) {
    const model = models[agent];
    if (typeof model === 'string' && isModelValidForMode(model, normalizedMode)) {
      merged[agent] = model;
    }
  }
  return merged;
};

const defaultAgentModelsByMode = () => ({
  direct: defaultAgentModels('direct'),
  openrouter: defaultAgentModels('openrouter'),
});

const defaultWorkspaceState = () => ({
  tweaks: { ...DEFAULT_TWEAKS },
  screen: DEFAULT_SCREEN,
  chatAgent: DEFAULT_CHAT_AGENT,
  modelProviderMode: 'direct',
  agentModelsByProviderMode: defaultAgentModelsByMode(),
  agentModels: defaultAgentModels('direct'),
  memoryEnabled: true,
  planModeEnabled: false,
});

const normalizeUserId = (userId) => {
  if (typeof userId !== 'string') return 'guest';
  const value = userId.trim();
  return value || 'guest';
};

export const workspaceStorageKeyForUser = (userId) =>
  `${WORKSPACE_STORAGE_PREFIX}:user:${encodeURIComponent(normalizeUserId(userId))}`;

let activeStorageName = null;

export async function activateWorkspaceStorageForUser(userId) {
  const nextName = workspaceStorageKeyForUser(userId);
  if (activeStorageName === nextName && useWorkspaceStore.persist.hasHydrated()) {
    return;
  }

  activeStorageName = nextName;
  useWorkspaceStore.persist.setOptions({ name: nextName });
  await useWorkspaceStore.persist.rehydrate();
}

export const useWorkspaceStore = create(
  persist(
    (set) => ({
      ...defaultWorkspaceState(),

      setTweak: (key, value) => {
        if (!(key in DEFAULT_TWEAKS)) return;
        set((state) => ({ tweaks: { ...state.tweaks, [key]: Boolean(value) } }));
      },
      resetTweaks: () => set({ tweaks: { ...DEFAULT_TWEAKS } }),

      setScreen: (next) => {
        if (!VALID_SCREENS.has(next)) return;
        set({ screen: next });
      },

      setChatAgent: (next) => {
        if (!VALID_CHAT_AGENTS.has(next)) return;
        set({ chatAgent: next });
      },

      setModelProviderMode: (mode) => {
        const nextMode = normalizeProviderMode(mode);
        set((state) => {
          const previousMode = normalizeProviderMode(state.modelProviderMode);
          const currentByMode = state.agentModelsByProviderMode || defaultAgentModelsByMode();
          const previousModels = mergeAgentModelsForMode(previousMode, state.agentModels);
          const byMode = {
            ...currentByMode,
            [previousMode]: previousModels,
          };
          const nextModels = mergeAgentModelsForMode(nextMode, byMode[nextMode]);
          return {
            modelProviderMode: nextMode,
            agentModels: nextModels,
            agentModelsByProviderMode: {
              ...byMode,
              [nextMode]: nextModels,
            },
          };
        });
      },

      setAgentModel: (agent, model) => {
        if (!VALID_AGENTS.has(agent) || !VALID_MODELS.has(model)) return;
        set((state) => {
          const mode = normalizeProviderMode(state.modelProviderMode);
          if (!isModelValidForMode(model, mode)) return {};
          const agentModels = { ...state.agentModels, [agent]: model };
          return {
            agentModels,
            agentModelsByProviderMode: {
              ...(state.agentModelsByProviderMode || defaultAgentModelsByMode()),
              [mode]: agentModels,
            },
          };
        });
      },
      resetAgentModels: () => set((state) => {
        const mode = normalizeProviderMode(state.modelProviderMode);
        const agentModels = defaultAgentModels(mode);
        return {
          agentModels,
          agentModelsByProviderMode: {
            ...(state.agentModelsByProviderMode || defaultAgentModelsByMode()),
            [mode]: agentModels,
          },
        };
      }),

      setMemoryEnabled: (value) => set({ memoryEnabled: Boolean(value) }),
      setPlanModeEnabled: (value) => set({ planModeEnabled: Boolean(value) }),
    }),
    {
      name: workspaceStorageKeyForUser(null),
      version: 2,
      skipHydration: true,
      partialize: (state) => ({
        tweaks: state.tweaks,
        screen: state.screen,
        chatAgent: state.chatAgent,
        modelProviderMode: state.modelProviderMode,
        agentModelsByProviderMode: state.agentModelsByProviderMode,
        agentModels: state.agentModels,
        memoryEnabled: state.memoryEnabled,
        planModeEnabled: state.planModeEnabled,
      }),
      merge: (persisted, current) => {
        const out = { ...current, ...defaultWorkspaceState() };

        if (!persisted || typeof persisted !== 'object') return out;

        if (persisted.tweaks && typeof persisted.tweaks === 'object') {
          out.tweaks = {
            showSchemaPanel: persisted.tweaks.showSchemaPanel !== false,
            showResultsPanel: persisted.tweaks.showResultsPanel !== false,
            showHistorySidebar: persisted.tweaks.showHistorySidebar !== false,
          };
        }

        if (typeof persisted.screen === 'string' && VALID_SCREENS.has(persisted.screen)) {
          out.screen = persisted.screen;
        }

        if (typeof persisted.chatAgent === 'string' && VALID_CHAT_AGENTS.has(persisted.chatAgent)) {
          out.chatAgent = persisted.chatAgent;
        }

        const persistedMode = normalizeProviderMode(persisted.modelProviderMode);
        const persistedByMode = persisted.agentModelsByProviderMode && typeof persisted.agentModelsByProviderMode === 'object'
          ? persisted.agentModelsByProviderMode
          : {};
        const byMode = {
          direct: mergeAgentModelsForMode('direct', persistedByMode.direct || persisted.agentModels),
          openrouter: mergeAgentModelsForMode('openrouter', persistedByMode.openrouter),
        };
        out.modelProviderMode = persistedMode;
        out.agentModelsByProviderMode = byMode;
        out.agentModels = byMode[persistedMode];

        if (typeof persisted.memoryEnabled === 'boolean') {
          out.memoryEnabled = persisted.memoryEnabled;
        }
        if (typeof persisted.planModeEnabled === 'boolean') {
          out.planModeEnabled = persisted.planModeEnabled;
        }

        return out;
      },
      migrate: (state, fromVersion) => {
        if (fromVersion < 2 && state?.tweaks) {
          return {
            ...state,
            tweaks: {
              ...state.tweaks,
              showHistorySidebar: true,
            },
          };
        }
        return state;
      },
      onRehydrateStorage: () => (_state, error) => {
        if (error) {
          console.warn('useWorkspaceStore rehydrate failed', error);
        }
      },
    },
  ),
);

export { AGENT_MODEL_RECOMMENDATIONS, MODEL_OPTIONS };
