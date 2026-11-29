/**
 * Alerts.jsx — Insights & Proactive Notifications
 *
 * WHAT IT SHOWS:
 *   - Chronological feed of alerts and proactive nudges
 *   - Types: journey (progress), protect (insurance), rate (refinance), lifecycle
 *   - Each alert has: title, subtitle, highlight, timestamp, optional CTA + options
 *   - Dismissable via onDismiss(id) → POST /dismiss → removed from state.alerts[]
 *
 * STATE CONSUMED:
 *   state.alerts[]  — [{id, type, title, subtitle, highlight, timestamp, cta?, options?}]
 *
 * HOW ALERTS ARE CREATED:
 *   Events append to state.alerts[]: connect_open_banking (OB connected),
 *   fetch_insurance (quotes ready), rate_change (refinance opportunity),
 *   insurance_gap (missing coverage), lease_renewal (buy vs renew)
 *
 * NAVIGATE:
 *   navigate("chat:message") — opens chat with auto-sent message (for alert CTAs)
 *   navigate("finance") — deep link to finance tab
 */
import { useState } from 'react';
import { formatCurrency } from '../utils/format';

export default function Alerts({ state, onDismiss, navigate }) {
  const currency = state?.region_config?.currency;
  const fmt = (v) => formatCurrency(v, currency);
  const [actioned, setActioned] = useState({});
  const alerts = state?.alerts || [];
  const gaps = (state?.gaps || []).filter(g => !g.resolved);

  if (alerts.length === 0 && gaps.length === 0) return (
    <div className="tab-content">
      <div className="empty-state">
        <p style={{ fontSize: 32, marginBottom: 12 }}>💡</p>
        <p><strong>No insights yet</strong></p>
        <p className="muted" style={{ marginTop: 8 }}>As your journey progresses, your agent will surface proactive insights here.</p>
      </div>
    </div>
  );

  return (
    <div className="tab-content">
      {alerts.length > 0 && (
        <>
          <p className="page-subtitle">{alerts.length} update{alerts.length !== 1 ? 's' : ''}</p>
          <div className="alert-grid">
            {alerts.map(alert => (
              <div key={alert.id} className={`alert-card alert-${alert.type} ${actioned[alert.id] ? 'actioned' : ''}`}>
                <div className="alert-header">
                  <strong>{alert.title}</strong>
                  <button className="alert-dismiss" onClick={() => onDismiss(alert.id)}>✕</button>
                </div>
                {alert.subtitle && <p className="muted">{alert.subtitle}</p>}
                {alert.highlight && <p className="alert-highlight">{alert.highlight}</p>}

                {alert.data && (
                  <div className="alert-data">
                    <div className="stat-card small">
                      <span className="stat-label">Property Value</span>
                      <span className="stat-value">{fmt(alert.data.property_value)}</span>
                      <span className="stat-sub accent">{alert.data.growth}</span>
                    </div>
                  </div>
                )}

                {alert.options && !actioned[alert.id] && (
                  <div className="alert-options">
                    {alert.options?.map((o, i) => (
                      <button key={i} className="option-btn" onClick={() => setActioned(a => ({...a, [alert.id]: o.name}))}>
                        <strong>{o.name}</strong>
                        <span className="muted">{o.detail}</span>
                      </button>
                    ))}
                  </div>
                )}

                {actioned[alert.id] && (
                  <div className="alert-actioned">
                    <span>✓ Selected: <strong>{actioned[alert.id]}</strong></span>
                  </div>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
