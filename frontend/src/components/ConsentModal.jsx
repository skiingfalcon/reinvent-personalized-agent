/**
 * ConsentModal.jsx — Open Banking consent capture screen
 *
 * WHAT IT DOES:
 *   Presents a clear data access consent screen before connecting Open Banking.
 *   Shows what data will be accessed, which partner provides it, read-only nature,
 *   and revocation rights. User must explicitly confirm before data flows.
 *
 * WHY:
 *   Banks require explicit, informed consent before accessing customer financial data.
 *   This is a regulatory requirement (CDR in AU, PSD2 in EU/UK, CFPB 1033 in US).
 *   Even in a demo, showing this builds trust with bank audiences.
 *
 * PROPS:
 *   partnerName  — Open Banking provider label for the region
 *   onConfirm    — Called when user grants consent
 *   onCancel     — Called when user declines
 */

export const DATA_SCOPE = [
  { icon: '↔', label: 'Transaction history', detail: 'your spending and income (the demo data covers three months)' },
  { icon: '◎', label: 'Account balances', detail: 'Current and savings accounts' },
  { icon: '↻', label: 'Regular payments', detail: 'Direct debits and standing orders' },
];

export default function ConsentModal({ partnerName, onConfirm, onCancel }) {
  return (
    <div className="arch-overlay" onClick={onCancel}>
      <div className="consent-modal" onClick={e => e.stopPropagation()}>
        <div className="consent-header">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
            <rect x="3" y="11" width="18" height="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0110 0v4"/>
          </svg>
          <h3>Data Access Consent</h3>
        </div>

        <p className="consent-intro">
          To personalise your home buying journey, we need read-only access to your financial data via <strong>{partnerName}</strong>.
        </p>

        <div className="consent-scope">
          <span className="consent-scope-label">What we'll access:</span>
          {DATA_SCOPE.map(item => (
            <div key={item.label} className="consent-scope-item">
              <span className="consent-scope-icon">{item.icon}</span>
              <div>
                <strong>{item.label}</strong>
                <span className="muted"> — {item.detail}</span>
              </div>
            </div>
          ))}
        </div>

        <div className="consent-assurances">
          <div className="consent-assurance">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polyline points="20 6 9 17 4 12"/></svg>
            <span>Read-only — we can never move your money</span>
          </div>
          <div className="consent-assurance">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polyline points="20 6 9 17 4 12"/></svg>
            <span>No credentials stored — secure token from your bank</span>
          </div>
          <div className="consent-assurance">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polyline points="20 6 9 17 4 12"/></svg>
            <span>Revoke anytime from your account settings</span>
          </div>
        </div>

        <div className="consent-actions">
          <button className="btn-primary" onClick={onConfirm}>I consent — connect my accounts</button>
          <button className="btn-outline" onClick={onCancel}>Not now</button>
        </div>

        <p className="consent-legal muted">
          By consenting, you authorise your open banking provider to share your financial data with this service for the purpose of assessing home buying readiness. This consent is valid for 90 days.
        </p>
      </div>
    </div>
  );
}
