/**
 * useAppState — all backend state management in one hook.
 *
 * Owns: state fetching, simulate dispatch, profile switching, proactive messages.
 * Does NOT own: UI state (tab, modals, theme, menu) — that stays in Shell.
 */
import { useState, useEffect, useCallback } from 'react';
import { api } from '../utils/api';

export function useAppState() {
  const [state, setState] = useState(null);
  const [loading, setLoading] = useState(true);
  const [profiles, setProfiles] = useState([]);
  const [activeProfile, setActiveProfile] = useState(null);
  const [chatInitial, setChatInitial] = useState(null);
  const [chatMsgKey, setChatMsgKey] = useState(0);
  const [agentReady, setAgentReady] = useState(false);
  const [toast, setToast] = useState(null);

  const showError = (msg) => {
    setToast(msg);
    setTimeout(() => setToast(null), 4000);
  };

  const fetchState = useCallback(async () => {
    try {
      const data = await api.getState();
      setState(data);
      if (data.profile) {
        setActiveProfile(data.profile.id);
      } else if (data.region) {
        const p = await api.getProfiles();
        const regionProfile = p.profiles?.find(pr => pr.region === data.region);
        if (regionProfile) setActiveProfile(regionProfile.id);
      }
      return data;
    } catch (e) {
      showError('Failed to load state');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchState(); }, [fetchState]);
  useEffect(() => {
    api.getProfiles().then(d => setProfiles(d.profiles || [])).catch(() => {});
    api.warmup(`demo-${activeProfile}`).then(() => setAgentReady(true)).catch(() => setAgentReady(true));
  }, []);

  const simulate = async (event, { onReset, onProactive, onError } = {}) => {
    try {
      // Connecting only ever follows a click on the consent modal, so it records that click as the
      // grant (POST /consent) - the agent's connect_open_banking tool refuses without one.
      const result = event === 'connect_open_banking' ? await api.consent('allow') : await api.simulate(event);
      if (event === 'reset' || event === 'reset_profile') {
        setChatInitial(null);
        await fetchState();
        onReset?.();
      } else {
        if (result.proactive_message) {
          setChatInitial(result.proactive_message);
          setChatMsgKey(k => k + 1);
          onProactive?.();
        }
        const newState = await fetchState();
        const checks = { connect_open_banking: 'affordability', generate_life_profile: 'life_profile', pull_suburb_data: 'suburbs', pull_properties: 'properties' };
        if (checks[event] && newState && !newState[checks[event]]) {
          showError(`${event} completed but data didn't load. Try again.`);
        }
      }
    } catch (e) {
      showError(`Event failed: ${event}`);
      onError?.(e);
    }
  };

  const switchProfile = async (profileId) => {
    setActiveProfile(profileId);
    setChatInitial(null);
    setLoading(true);
    try {
      const result = await api.switchProfile(profileId);
      setState(result.state);
    } catch (e) {
      showError('Failed to switch profile');
    } finally {
      setLoading(false);
    }
    api.warmup(`demo-${profileId}`);
  };

  return {
    state, loading, profiles, activeProfile, agentReady,
    chatInitial, setChatInitial, chatMsgKey,
    toast, showError,
    fetchState, simulate, switchProfile,
  };
}
