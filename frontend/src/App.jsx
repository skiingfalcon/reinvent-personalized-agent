/**
 * App.jsx — Shell
 *
 * Uses useAppState() hook for all backend state management.
 * Shell handles only UI state: tabs, modals, theme, menu.
 */
import { useState, useEffect } from 'react';
import { getSession, logout } from './utils/auth';
import { api } from './utils/api';
import { icon } from './utils/icons';
import { useAppState } from './hooks/useAppState';

import Login from './components/Login';
import ErrorBoundary from './ErrorBoundary';
import ArchitectureModal from './components/ArchitectureModal';
import SettingsModal from './components/SettingsModal';
import ConsentModal from './components/ConsentModal';
import Dream from './pages/Dream';
import Finance from './pages/Finance';
import Explore from './pages/Explore';
import Journey from './pages/Journey';
import Alerts from './pages/Alerts';
import Simulate from './pages/Simulate';
import ChatPopup from './components/ChatPopup';

const TABS = [
  { id: 'journey', label: 'Journey', icon: icon.tabJourney },
  { id: 'dream', label: 'Dream', icon: icon.tabDream },
  { id: 'explore', label: 'Discover', icon: icon.tabExplore },
  { id: 'finance', label: 'Finance', icon: icon.tabFinance },
  { id: 'alerts', label: 'Insights', icon: icon.tabAlerts },
  { id: 'simulate', label: 'Simulate', icon: icon.tabSimulate },
];

function Shell({ onLogout }) {
  // --- Backend state (from hook) ---
  const {
    state, loading, profiles, activeProfile, agentReady,
    chatInitial, setChatInitial, chatMsgKey,
    toast, fetchState, simulate, switchProfile,
  } = useAppState();

  // --- UI state (local to Shell) ---
  const [tab, setTab] = useState(() => sessionStorage.getItem('he_tab') || 'journey');
  const changeTab = (t) => { setTab(t); sessionStorage.setItem('he_tab', t); };
  const [chatOpen, setChatOpen] = useState(false);
  // A proactive message (e.g. the readiness score after consent) marks the chat unread instead of
  // opening it over the page: auto-opening covered the Journey page's next step mid-workshop.
  const [chatUnread, setChatUnread] = useState(false);
  const [theme, setTheme] = useState(() => localStorage.getItem('he_theme') || 'dark');
  const [showArch, setShowArch] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [showConsent, setShowConsent] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('he_theme', theme);
  }, [theme]);

  // Auto-refresh on simulate tab
  useEffect(() => {
    if (tab !== 'simulate') return;
    const interval = setInterval(fetchState, 3000);
    return () => clearInterval(interval);
  }, [tab, fetchState]);

  const handleSimulate = async (event) => {
    if (event === 'connect_open_banking' && !state?.readiness) {
      setShowConsent(true);
      return;
    }
    await simulate(event, {
      onReset: () => { changeTab('journey'); setChatOpen(false); },
      onProactive: () => { if (!chatOpen) setChatUnread(true); },
    });
  };

  const handleSwitchProfile = async (profileId) => {
    setChatOpen(false);
    await switchProfile(profileId);
    changeTab('journey');
  };

  const navigate = (tabId) => {
    if (tabId.startsWith('chat:')) {
      setChatInitial({ text: tabId.slice(5), suggestions: [], autoSend: true });
      setChatOpen(true);
    } else {
      changeTab(tabId);
    }
  };

  if (loading) return <div className="loading">Loading...</div>;

  const alertCount = state?.alerts?.length || 0;

  return (
    <div className="shell">
      <header className="shell-header">
        <span className="shell-logo-icon">H</span>
        <div className="header-context">
          <span className="header-persona">{state?.profile?.short_name || 'Guest'}</span>
          <span className="header-region">{{uk:'🇬🇧 UK',au:'🇦🇺 AU',us:'🇺🇸 US',sg:'🇸🇬 SG',fr:'🇫🇷 FR',be:'🇧🇪 BE',es:'🇪🇸 ES',br:'🇧🇷 BR',nl:'🇳🇱 NL'}[state?.region] || '🇬🇧 UK'}</span>
        </div>
        <div className="header-spacer"></div>
        <button className="theme-toggle" onClick={() => setTheme(t => t === 'dark' ? 'light' : 'dark')} aria-label="Toggle theme">
          {theme === 'dark' ? icon.sun : icon.moon}
        </button>
        <div className="avatar-menu">
          <button className="avatar-btn" onClick={() => setMenuOpen(m => !m)}>
            {activeProfile?.[0]?.toUpperCase() || '?'}
          </button>
          {menuOpen && <div className="avatar-dropdown">
            <div className="dropdown-section">
              <span className="dropdown-label">Persona</span>
              {profiles.filter(p => !p.region || p.region === (state?.region || 'uk')).map(p => (
                <button key={p.id} className={`dropdown-item persona ${p.id === activeProfile ? 'active' : ''}`} onClick={() => { handleSwitchProfile(p.id); setMenuOpen(false); }}>
                  <span className="dropdown-avatar">{p.short_name?.[0]}</span>
                  <div className="persona-info">
                    <strong>{p.short_name}</strong>
                    <span className="persona-situation">{p.situation}</span>
                  </div>
                </button>
              ))}
            </div>
            <div className="dropdown-divider"></div>
            <button className="dropdown-item" onClick={() => { setShowArch(true); setMenuOpen(false); }}>
              <span className="dropdown-avatar">A</span>
              <div className="persona-info"><strong>Architecture</strong><span className="persona-situation">View system diagram</span></div>
            </button>
            <button className="dropdown-item" onClick={() => { setShowSettings(true); setMenuOpen(false); }}>
              <span className="dropdown-avatar">S</span>
              <div className="persona-info"><strong>Settings</strong><span className="persona-situation">Region, model, partners</span></div>
            </button>
            <div className="dropdown-divider"></div>
            <button className="dropdown-item logout" onClick={onLogout}>Sign out</button>
          </div>}
        </div>
      </header>

      <main className="shell-content">
        {tab === 'dream' && <Dream key={activeProfile} state={state} navigate={navigate} />}
        {tab === 'explore' && <Explore key={activeProfile} state={state} navigate={navigate} onAction={fetchState} />}
        {tab === 'finance' && <Finance key={activeProfile} state={state} navigate={navigate} />}
        {tab === 'journey' && <Journey key={activeProfile} state={state} onSimulate={handleSimulate} navigate={navigate} />}
        {tab === 'alerts' && <Alerts key={activeProfile} state={state} onDismiss={async (id) => { await api.dismiss(id); await fetchState(); }} navigate={navigate} />}
        {tab === 'simulate' && <Simulate state={state} onSimulate={handleSimulate} />}
      </main>

      <nav className="tab-bar">
        {TABS.map(t => (
          <button
            key={t.id}
            className={`tab-item ${tab === t.id ? 'active' : ''}`}
            onClick={() => changeTab(t.id)}
          >
            <span className="tab-icon">{t.icon}</span>
            <span className="tab-label">{t.label}</span>
            {t.id === 'alerts' && alertCount > 0 && <span className="tab-badge">{alertCount}</span>}
          </button>
        ))}
      </nav>

      <button className="chat-fab" onClick={() => { setChatUnread(false); setChatOpen(o => !o); }}>{icon.chat}<span className="chat-fab-label">{agentReady ? "Let's chat" : "Warming up..."}</span>{chatUnread && <span className="chat-fab-unread" aria-label="New message" />}</button>
      {chatOpen && <ChatPopup initialMessage={chatInitial} msgKey={chatMsgKey} profileName={state?.profile?.short_name} chatHistory={state?.chat_history} sessionId={state?.session_id} onClose={() => { setChatOpen(false); setChatInitial(null); fetchState(); }} onAction={fetchState} />}
      {showArch && <ArchitectureModal onClose={() => setShowArch(false)} />}
      {showSettings && <SettingsModal state={state} onClose={() => setShowSettings(false)} onRegionChange={(profileId) => { if (profileId) { handleSwitchProfile(profileId); } else { fetchState(); } changeTab('journey'); }} />}
      {showConsent && <ConsentModal partnerName={state?.region_config?.partners?.open_banking || 'Open Banking'} onConfirm={() => { setShowConsent(false); simulate('connect_open_banking', { onProactive: () => { if (!chatOpen) setChatUnread(true); } }); }} onCancel={() => setShowConsent(false)} />}
      {toast && <div className="toast-error">{toast}</div>}
    </div>
  );
}

export default function App() {
  const [authed, setAuthed] = useState(null);

  useEffect(() => {
    const theme = localStorage.getItem('he_theme') || 'dark';
    document.documentElement.setAttribute('data-theme', theme);
  }, []);

  useEffect(() => {
    getSession().then(() => setAuthed(true)).catch(() => setAuthed(false));
  }, []);

  if (authed === null) return <div className="loading">Loading...</div>;
  if (!authed) return <Login onSuccess={() => setAuthed(true)} />;
  return <ErrorBoundary><Shell onLogout={() => { logout(); setAuthed(false); }} /></ErrorBoundary>;
}
