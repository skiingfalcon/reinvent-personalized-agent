/**
 * SettingsModal.jsx — Region and model configuration
 *
 * WHAT IT DOES:
 *   - Switch demo region (UK, AU, US, SG, FR) → triggers profile switch to region's persona
 *   - Shows MCP partner ecosystem per region (who provides OB, credit, property, etc.)
 *   - Region switch resets session and loads the appropriate persona
 *
 * REGIONS:
 *   UK → open banking provider, credit bureau, property portal, Domuval, HM Land Registry, home insurer
 *   AU → open banking (CDR), credit bureau, property portal, Valtrove, State Land Registry, home insurer
 *   US → open banking, credit score, property portal, automated valuation, Title Company, home insurer
 *   SG → SGFinDex, CBS, property portal, automated valuation, SLA, home insurer
 *   FR → open banking (DSP2), Banque de France, property portal, automated valuation, Notaire, Assurance Emprunteur
 */
import { useState, useEffect } from 'react';
import { api } from '../utils/api';

const REGION_LABELS = { uk: '🇬🇧 United Kingdom', au: '🇦🇺 Australia', us: '🇺🇸 United States', sg: '🇸🇬 Singapore', fr: '🇫🇷 France', be: '🇧🇪 Belgium', es: '🇪🇸 Spain', br: '🇧🇷 Brazil', nl: '🇳🇱 Netherlands' };

const REGION_CONFIGS = {
  uk: { currency: '£', currency_code: 'GBP', partners: { 'Open Banking': 'Open banking provider', Credit: 'Credit bureau', Property: 'Property portal', Valuation: 'Domuval', Title: 'HM Land Registry', Insurance: 'Home insurance provider' } },
  au: { currency: '$', currency_code: 'AUD', partners: { 'Open Banking': 'Open banking provider (CDR)', Credit: 'Credit bureau', Property: 'Property portal', Valuation: 'Valtrove', Title: 'State Land Registry', Insurance: 'Home insurance provider' } },
  us: { currency: '$', currency_code: 'USD', partners: { 'Open Banking': 'Open banking provider', Credit: 'Credit score provider', Property: 'Property portal', Valuation: 'Automated valuation provider', Title: 'Title Company', Insurance: 'Home insurance provider' } },
  sg: { currency: 'S$', currency_code: 'SGD', partners: { 'Open Banking': 'SGFinDex', Credit: 'CBS', Property: 'Property portal', Valuation: 'Automated valuation provider', Title: 'SLA', Insurance: 'Home insurance provider' } },
  fr: { currency: '€', currency_code: 'EUR', partners: { 'Open Banking': "Open banking provider (DSP2)", Credit: 'Banque de France', Property: 'Property portal', Valuation: 'Automated valuation provider', Title: 'Notaire', Insurance: 'Assurance Emprunteur' } },
  be: { currency: '€', currency_code: 'EUR', partners: { 'Open Banking': 'Open banking provider (PSD2)', Credit: 'NBB', Property: 'Property portal', Valuation: 'Automated valuation provider', Title: 'Notaire', Insurance: 'Home insurance provider' } },
  es: { currency: '€', currency_code: 'EUR', partners: { 'Open Banking': 'Open banking provider (PSD2)', Credit: 'Credit bureau', Property: 'Property portal', Valuation: 'Automated valuation provider', Title: 'Registro', Insurance: 'Home insurance provider' } },
  br: { currency: 'R$', currency_code: 'BRL', partners: { 'Open Banking': 'Open Finance Brasil', Credit: 'Credit bureau', Property: 'Property portal', Valuation: 'FIPE/ZAP', Title: 'Cartório', Insurance: 'Home insurance provider' } },
  nl: { currency: '€', currency_code: 'EUR', partners: { 'Open Banking': 'Open banking provider (PSD2)', Credit: 'BKR', Property: 'Property portal', Valuation: 'Automated valuation provider', Title: 'Kadaster', Insurance: 'Home insurance provider' } },
};

export default function SettingsModal({ state, onClose, onRegionChange }) {
  const [region, setRegion] = useState(state?.region || 'uk');
  const [model, setModel] = useState('');
  const [models, setModels] = useState({});
  const [saving, setSaving] = useState(false);

  // Populate the model dropdown from the deployment's available models (backend decides
  // which models are valid in the deployment region). Model is a GLOBAL setting.
  useEffect(() => {
    api.getSettings()
      .then(d => { setModels(d.available_models || {}); setModel(d.model || ''); })
      .catch(() => {});
  }, []);

  const config = REGION_CONFIGS[region] || REGION_CONFIGS.uk;

  const apply = async () => {
    setSaving(true);
    // WHY: Changing region = switching to the default persona for that region.
    // The backend /settings returns the profile_id, then we call switchProfile
    // which sets the correct session_id and initializes fresh state.
    const result = await api.post('/settings', { region, model });
    if (result.profile && result.profile !== state?.profile?.id) {
      // Region changed — switch to the new region's default profile
      onRegionChange(result.profile);
    } else {
      onRegionChange(null); // Just refresh state
    }
    setSaving(false);
    onClose();
  };

  return (
    <div className="arch-overlay" onClick={onClose}>
      <div className="settings-modal" onClick={e => e.stopPropagation()}>
        <button className="arch-close" onClick={onClose}>✕</button>
        <h2 className="arch-title">⚙️ Demo Settings</h2>

        <div className="settings-form">
          <label className="settings-label">Region</label>
          <select className="settings-select" value={region} onChange={e => setRegion(e.target.value)}>
            {Object.entries(REGION_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </div>

        <div className="settings-config">
          <p className="settings-section">Region Configuration</p>
          <div className="settings-grid">
            <span className="settings-key">💰 Currency</span><span className="settings-val">{config.currency} {config.currency_code}</span>
            {Object.entries(config.partners).map(([k, v]) => (
              <><span key={k} className="settings-key">🔌 {k}</span><span className="settings-val">{v}</span></>
            ))}
          </div>
        </div>

        <div className="settings-form">
          <label className="settings-label">AI Model</label>
          <select className="settings-select" value={model} onChange={e => setModel(e.target.value)}>
            {Object.entries(models).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </div>

        <button className="btn-primary full" style={{ marginTop: 16 }} onClick={apply} disabled={saving}>
          {saving ? 'Applying...' : 'Apply Settings'}
        </button>
      </div>
    </div>
  );
}
