import { create } from 'zustand';
import {
  getMe,
  login as apiLogin,
  logout as apiLogout,
  register as apiRegister,
} from '../api/auth';
import { activateAgentSessionForUser } from './useAgentStore';
import { activateWorkspaceStorageForUser } from './useWorkspaceStore';

export const useAuthStore = create((set, get) => ({
  status: 'unknown',
  user: null,
  error: null,

  async refresh() {
    if (get().status === 'loading') return;
    set({ status: 'loading', error: null });
    try {
      const result = await getMe();
      if (result.authenticated) {
        activateAgentSessionForUser(result.user?.id);
        await activateWorkspaceStorageForUser(result.user?.id);
        set({ status: 'authed', user: result.user, error: null });
      } else {
        activateAgentSessionForUser(null);
        await activateWorkspaceStorageForUser(null);
        set({ status: 'guest', user: null, error: null });
      }
    } catch (error) {
      activateAgentSessionForUser(null);
      await activateWorkspaceStorageForUser(null);
      set({ status: 'guest', user: null, error: String(error) });
    }
  },

  async loginWithPassword({ email, password }) {
    set({ status: 'loading', error: null });
    try {
      const result = await apiLogin({ email, password });
      activateAgentSessionForUser(result.user?.id);
      await activateWorkspaceStorageForUser(result.user?.id);
      set({ status: 'authed', user: result.user, error: null });
      return result;
    } catch (error) {
      activateAgentSessionForUser(null);
      await activateWorkspaceStorageForUser(null);
      set({ status: 'guest', user: null, error: String(error.message || error) });
      throw error;
    }
  },

  async registerWithPassword({ email, password, name }) {
    set({ status: 'loading', error: null });
    try {
      const result = await apiRegister({ email, password, name });
      activateAgentSessionForUser(result.user?.id);
      await activateWorkspaceStorageForUser(result.user?.id);
      set({ status: 'authed', user: result.user, error: null });
      return result;
    } catch (error) {
      activateAgentSessionForUser(null);
      await activateWorkspaceStorageForUser(null);
      set({ status: 'guest', user: null, error: String(error.message || error) });
      throw error;
    }
  },

  async logout() {
    try {
      await apiLogout();
    } catch {
      // Local state still needs to be cleared if the server session is already gone.
    }
    activateAgentSessionForUser(null);
    await activateWorkspaceStorageForUser(null);
    set({ status: 'guest', user: null, error: null });
  },
}));
