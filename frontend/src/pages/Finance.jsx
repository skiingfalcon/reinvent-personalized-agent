/**
 * Finance.jsx — Affordability, Best Deal, Application, and Settlement
 *
 * WHAT IT SHOWS (pill toggle views):
 *   - Overview: donut chart (deposit/borrowing/costs), affordability summary
 *   - Best Deal: personalised mortgage recommendation (rate, monthly, term, why it fits)
 *   - Apply: pre-filled application form with verified items from partners
 *   - Settle: settlement cost breakdown (stamp duty, legal, transfer fees)
 *
 * STATE CONSUMED:
 *   state.affordability     — {income, savings, borrowing_power, max_property, ltv, monthly_payment, dti, credit_score, schemes[]}
 *   state.best_deal         — {rate, type, monthly, total_cost, term, why_right, why_beats, alternatives[]}
 *   state.application       — {verified[], remaining[], form_fields[], still_required[]}
 *   state.coaching          — tips and next-step guidance
 *   state.region_config     — currency, region-specific calculations (stamp duty bands, etc.)
 *
 * HOW DATA ARRIVES:
 *   "connect_open_banking" event → affordability + best_deal populated from MCP
 *   "run_credit_check" event → credit_score added to affordability
 *   "salary_increase" event → affordability recalculated (+10% income)
 *   Chat can also surface affordability via get_affordability tool
 */
import { useState } from 'react';
import { formatCurrency } from '../utils/format';
import { icon } from '../utils/icons';

export default function Finance({ state, navigate }) {
  const [view, setView] = useState(() => sessionStorage.getItem('finance_view') || 'affordability');
  const changeView = (v) => { setView(v); sessionStorage.setItem('finance_view', v); };
  const [productExpanded, setProductExpanded] = useState(false);
  const [formExpanded, setFormExpanded] = useState(false);
  const currency = state?.region_config?.currency;
  const fmt = (v) => formatCurrency(v, currency);

  const affordability = state?.affordability;
  const application = state?.application;
  const deal = state?.best_deal;

  if (!affordability) return (
    <div className="tab-content">
      <div className="empty-state">
        <p style={{ fontSize: 32, marginBottom: 12 }}>{icon.dollar}</p>
        <p><strong>No financial data yet</strong></p>
        <p className="muted" style={{ marginTop: 8 }}>Connect Open Banking to verify income, savings, and calculate affordability.</p>
      </div>
    </div>
  );

  const depositTarget = affordability.max_property * 0.15;
  const depositProgress = Math.min(100, Math.round(affordability.savings / depositTarget * 100));
  const depositReached = affordability.savings >= depositTarget;
  const dtiDisplay = affordability.dti > 1 ? affordability.dti : Math.round(affordability.dti * 100);
  const dtiTier = dtiDisplay <= 35 ? 'tier-good' : dtiDisplay <= 43 ? 'tier-warn' : 'tier-bad';

  return (
    <div className="tab-content">
      <div className="pill-toggle">
        <button className={view === 'affordability' ? 'active' : ''} onClick={() => changeView('affordability')}>Affordability</button>
        <button className={view === 'deal' ? 'active' : ''} onClick={() => changeView('deal')}>Best Deal</button>
        <button className={view === 'apply' ? 'active' : ''} onClick={() => changeView('apply')}>Apply</button>
      </div>

      {view === 'affordability' && (
        <>
          <p className="page-subtitle">What can I afford?</p>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <div className="card" style={{ padding: 28 }}>
              <span className="stat-label">What I can buy</span>
              {(() => {
                const rc = state?.region_config?.costs || {};
                const stampPct = rc.stamp_duty_pct || 0.035;
                const legal = rc.legal || 3000;
                const moving = rc.moving || 3000;
                const costs = Math.round((affordability.max_property || 0) * stampPct) + legal + moving;
                const deposit = affordability.savings || 0;
                const borrow = affordability.borrowing_power || 0;
                const total = deposit + borrow;
                const circumference = 175.9;
                const depositArc = (deposit / total) * circumference;
                const borrowArc = (borrow / total) * circumference;
                const costsArc = (costs / total) * circumference;
                const effectiveBorrowArc = borrowArc - costsArc;
                return (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 20, marginTop: 8 }}>
                    <svg width="150" height="150" viewBox="0 0 70 70" style={{ flexShrink: 0 }}>
                      <circle cx="35" cy="35" r="28" fill="none" stroke="var(--border)" strokeWidth="7" />
                      <circle cx="35" cy="35" r="28" fill="none" stroke="var(--green)" strokeWidth="7"
                        strokeDasharray={`${depositArc} ${circumference}`} strokeLinecap="round" transform="rotate(-90 35 35)" />
                      <circle cx="35" cy="35" r="28" fill="none" stroke="var(--accent)" strokeWidth="7"
                        strokeDasharray={`${effectiveBorrowArc} ${circumference}`} strokeDashoffset={`-${depositArc}`}
                        strokeLinecap="round" transform="rotate(-90 35 35)" />
                      <circle cx="35" cy="35" r="28" fill="none" stroke="#e74c3c" strokeWidth="7"
                        strokeDasharray={`${costsArc} ${circumference}`} strokeDashoffset={`-${depositArc + effectiveBorrowArc}`}
                        transform="rotate(-90 35 35)" />
                      <text x="35" y="34" textAnchor="middle" fontSize="7" fill="currentColor" fontWeight="bold">{fmt(affordability.max_property)}</text>
                      <text x="35" y="41" textAnchor="middle" fontSize="5" fill="var(--muted)">max property</text>
                    </svg>
                    <div style={{ flex: 1 }}>
                      <div style={{ fontSize: 12, marginBottom: 10 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 3 }}><span><span style={{ color: 'var(--green)' }}>●</span> Deposit</span><strong>{fmt(deposit)}</strong></div>
                        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 3 }}><span><span style={{ color: 'var(--accent)' }}>●</span> Borrowing</span><strong>{fmt(borrow - costs)}</strong></div>
                        <div style={{ display: 'flex', justifyContent: 'space-between' }}><span><span style={{ color: '#e74c3c' }}>●</span> Settlement</span><strong>{fmt(costs)}</strong></div>
                      </div>
                      <div style={{ borderTop: '1px solid var(--border)', paddingTop: 8 }}>
                        <p className="muted" style={{ fontSize: 12, margin: '0 0 6px' }}>💡 +{fmt(Math.round(deposit * 0.05))} deposit → {fmt(Math.round(deposit * 0.05 * (state?.region_config?.terminology?.multiplier || 4.5)))} more buying power</p>
                        <p className="muted" style={{ fontSize: 12, margin: '0 0 6px' }}>💡 Reduce monthly spend → improves DTI from {dtiDisplay}% toward 35%</p>
                        <p className="muted" style={{ fontSize: 13, margin: 0 }}>💡 {affordability.schemes?.[0] || 'Check government schemes for your region'}</p>
                      </div>
                    </div>
                  </div>
                );
              })()}
            </div>

            <div className="card" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
              <div style={{ marginBottom: 12 }}>
                <span className="stat-label">Monthly Payment</span>
                <span className="stat-value" style={{ fontSize: 22, display: 'block' }}>{fmt(affordability.monthly_payment)}</span>
                <div className="priority-track" style={{ marginTop: 4, height: 5 }}>
                  <div className="priority-fill" style={{ width: `${dtiDisplay}%`, background: dtiDisplay <= 35 ? 'var(--green)' : dtiDisplay <= 43 ? 'var(--accent)' : 'var(--warn)' }} />
                </div>
                <span className="muted" style={{ fontSize: 13 }}>DTI: {dtiDisplay}% of income</span>
              </div>
              <div>
                <span className="stat-label">Deposit Progress</span>
                <div className="priority-track" style={{ marginTop: 4, height: 5 }}>
                  <div className="priority-fill" style={{ width: `${depositProgress}%`, background: depositReached ? 'var(--green)' : 'var(--accent)' }} />
                </div>
                <span className="muted" style={{ fontSize: 13 }}>{depositReached ? 'Target reached ✓' : `${depositProgress}% of ${fmt(Math.round(depositTarget / 1000) * 1000)}`}</span>
                {state?.savings_trajectory && state.savings_trajectory.monthly_savings > 0 && (
                  <span className="muted" style={{ fontSize: 13, display: 'block' }}>Saving {fmt(state.savings_trajectory.monthly_savings)}/mo · {state.savings_trajectory.ready ? 'Ready' : `${state.savings_trajectory.months_remaining}mo to target`}</span>
                )}
              </div>
            </div>
          </div>

          <div className="card" style={{ marginTop: 32 }}>
            <strong style={{ fontSize: 22, fontWeight: 800 }}>Costs when you buy</strong>
            {(() => {
              const rc = state?.region_config?.costs || {};
              const stampPct = rc.stamp_duty_pct || 0.035;
              const legal = rc.legal || 3000;
              const moving = rc.moving || 3000;
              const stampAmt = Math.round((affordability.max_property || 0) * stampPct);
              const totalCosts = stampAmt + legal + moving;
              return (
                <>
                  <div style={{ marginTop: 6, display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8 }}>
                    <div>
                      <span className="muted" style={{ fontSize: 13 }}>{rc.label_stamp || 'Stamp Duty'}</span>
                      <span style={{ fontSize: 15, display: 'block', fontWeight: 600 }}>{fmt(stampAmt)}</span>
                    </div>
                    {legal > 0 && <div>
                      <span className="muted" style={{ fontSize: 13 }}>{rc.label_legal || 'Legal'}</span>
                      <span style={{ fontSize: 15, display: 'block', fontWeight: 600 }}>{fmt(legal)}</span>
                    </div>}
                    <div>
                      <span className="muted" style={{ fontSize: 13 }}>Moving & Setup</span>
                      <span style={{ fontSize: 15, display: 'block', fontWeight: 600 }}>{fmt(moving)}</span>
                    </div>
                  </div>
                  <p className="muted" style={{ fontSize: 13, marginTop: 8 }}>Total: {fmt(totalCosts)} · Effective budget: {fmt((affordability.max_property || 0) - totalCosts)}</p>
                  <div className="priority-track" style={{ marginTop: 4, height: 5 }}>
                    <div className="priority-fill" style={{ width: `${Math.round(totalCosts / (affordability.max_property || 1) * 100)}%`, background: '#e74c3c' }} />
                  </div>
                  <span className="muted" style={{ fontSize: 12 }}>{Math.round(totalCosts / (affordability.max_property || 1) * 100)}% of property value goes to costs</span>
                </>
              );
            })()}
          </div>

          <div className="card" style={{ marginTop: 32 }}>
            <strong style={{ fontSize: 22, fontWeight: 800 }}>How your wealth grows</strong>
            <p className="muted" style={{ fontSize: 13, margin: '6px 0 10px' }}>Based on {state?.region_config?.market?.trend || '5%'} market growth, here's how your equity could grow if you buy at your max budget.</p>
            <div className="stat-row" style={{ marginTop: 8 }}>
              {[1, 3, 5].map(yr => {
                const growthRate = (state?.region_config?.market?.growth_pct || 5) / 100;
                const futureValue = Math.round((affordability.max_property || 0) * Math.pow(1 + growthRate, yr));
                const remainingLoan = Math.round((affordability.borrowing_power || 0) * (1 - yr * 0.02));
                const equity = futureValue - remainingLoan;
                return (
                  <div key={yr} className="stat-card small">
                    <span className="stat-label">Year {yr}</span>
                    <span className="stat-value stat-value--md">{fmt(equity)}</span>
                    <span className="muted" style={{ fontSize: 12 }}>equity est.</span>
                  </div>
                );
              })}
            </div>
          </div>

          {affordability.schemes?.length > 0 && (
            <div style={{ marginTop: 10, display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {affordability.schemes.map((s, i) => <span key={i} className="tag tag-good" style={{ fontSize: 13 }}>✓ {s}</span>)}
            </div>
          )}

          <div className="btn-stack" style={{ marginTop: 14 }}>
            <button className="btn-primary full" onClick={() => changeView('deal')}>Find my best deal</button>
            <button className="btn-outline full" onClick={() => navigate('explore')}>Discover Homes</button>
          </div>
        </>
      )}

      {view === 'deal' && (
        <>
          <p className="page-subtitle">Am I getting the best deal?</p>

          {deal ? (
            <div className="card" style={{ cursor: 'pointer' }} onClick={() => setProductExpanded(!productExpanded)}>
              <div className="card-row" style={{ justifyContent: 'space-between' }}>
                <div>
                  <strong>Our recommendation</strong>
                  <p className="muted" style={{ fontSize: 13, marginTop: 4 }}>Compared across the market, personalised to your life</p>
                </div>
                <span className="evidence-toggle">{productExpanded ? '▾' : '▸'}</span>
              </div>
              <div className="stat-row" style={{ marginTop: 10 }}>
                <div className="stat-card small">
                  <span className="stat-label">Rate</span>
                  <span className="stat-value tier-good">{deal.rate}%</span>
                  <span className="stat-source">{deal.type}</span>
                </div>
                <div className="stat-card small">
                  <span className="stat-label">Monthly</span>
                  <span className="stat-value">{fmt(deal.monthly)}</span>
                  <span className="stat-source">{deal.term}</span>
                </div>
                <div className="stat-card small">
                  <span className="stat-label">Total cost</span>
                  <span className="stat-value">{fmt(deal.total_cost)}</span>
                  <span className="stat-source">Over fix period</span>
                </div>
              </div>
              {productExpanded && (
                <div className="match-explanation" style={{ marginTop: 32 }}>
                  <strong>Why this is right for you</strong>
                  <div className="match-reasons">
                    {deal.why_right?.map((r, i) => <div key={i} className="match-reason match-reason--good">✓ {r}</div>)}
                  </div>

                  <strong style={{ marginTop: 12, display: 'block' }}>Why this beats the alternatives</strong>
                  <div className="match-reasons">
                    {deal.why_beats?.map((r, i) => <div key={i} className="match-reason match-reason--good">✓ {r}</div>)}
                    {deal.alternatives?.map((r, i) => <div key={i} className="match-reason match-reason--neutral">○ {r}</div>)}
                  </div>

                  {affordability.schemes?.length > 0 && (
                    <>
                      <strong style={{ marginTop: 12, display: 'block' }}>Schemes working for you</strong>
                      <div className="match-reasons">
                        {affordability.schemes.map((s, i) => <div key={i} className="match-reason match-reason--good">✓ {s}</div>)}
                      </div>
                    </>
                  )}

                  <p className="muted" style={{ marginTop: 10, fontSize: 13 }}>Based on your income, spending, savings pattern, and life stage — sourced from Open Banking and your Life Profile.</p>
                </div>
              )}
            </div>
          ) : (
            <div className="empty-state">
              <p className="muted">Connect Open Banking to get a personalised deal recommendation.</p>
            </div>
          )}

          <div className="btn-stack">
            <button className="btn-primary full" onClick={() => changeView('apply')}>Apply with this deal</button>
          </div>
        </>
      )}

      {view === 'apply' && (
        <>
          <p className="page-subtitle">Your application</p>

          {application ? (
            <>
              <p className="section-label">Verified ({application.verified?.length || 0} items)</p>
              {application.verified?.map((v, i) => (
                <div key={i} className="verify-row">
                  <span className="verify-icon">{v.icon}</span>
                  <span>{v.item} <span className="muted">({v.source})</span></span>
                </div>
              ))}

              <p className="section-label">Remaining ({application.remaining?.length || 0} items only)</p>
              {application.remaining?.map((r, i) => (
                <div key={i} className="remaining-row">
                  <span>{r.icon}</span>
                  <span>{r.item}</span>
                </div>
              ))}

              <div className="card" style={{ marginTop: 14, cursor: 'pointer' }} onClick={() => setFormExpanded(!formExpanded)}>
                <div className="card-row" style={{ justifyContent: 'space-between' }}>
                  <div>
                    <strong>Full Application</strong>
                    <p className="muted" style={{ fontSize: 13, marginTop: 4 }}>
                      {application.form_fields ? `${application.form_fields.reduce((n, s) => n + s.fields.length, 0)} fields pre-filled` : 'Loading...'} · {application.remaining?.length || 0} remaining
                    </p>
                  </div>
                  <span className="evidence-toggle">{formExpanded ? '▾' : '▸'}</span>
                </div>
                {formExpanded && application.form_fields && (
                  <div className="app-form">
                    {application.form_fields.map((section, si) => (
                      <div key={si}>
                        <p className="app-section">{section.section}</p>
                        {section.fields.map((f, fi) => (
                          <div key={fi} className="app-field app-field--filled">
                            <span className="app-field-label">{f.label}</span>
                            <span className="app-field-value">{f.value}</span>
                            <span className="app-field-badge">✓ {f.source}</span>
                          </div>
                        ))}
                      </div>
                    ))}

                    {application.still_required && (
                      <>
                        <p className="app-section">Still Required</p>
                        {application.still_required.map((f, i) => (
                          <div key={i} className="app-field app-field--empty">
                            <span className="app-field-label">{f.label}</span>
                            <span className="app-field-value">{f.value}</span>
                          </div>
                        ))}
                      </>
                    )}
                  </div>
                )}
              </div>

              <button className="btn-primary full" onClick={() => navigate('journey')}>Submit Application</button>
              <p className="footer-note">Data sourced and verified across ecosystem partners</p>
            </>
          ) : (
            <div className="empty-state">
              <p className="muted">Connect Open Banking to pre-fill your application.</p>
            </div>
          )}
        </>
      )}
    </div>
  );
}
