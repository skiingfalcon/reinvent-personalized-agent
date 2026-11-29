/**
 * Dream.jsx — Life DNA, Dream Brief, and Readiness
 *
 * WHAT IT SHOWS:
 *   - Before life profile: empty state or readiness signals (if OB connected)
 *   - After life profile: Life DNA card (attributes with icons + evidence),
 *     readiness score, dream brief (must_have / important / nice_to_have),
 *     affordability snapshot, savings trajectory
 *
 * STATE CONSUMED:
 *   state.life_profile      — {life_stage, attributes[], priorities{}, agent_message}
 *     .attributes[]         — [{label, icon, evidence, confidence}] from transaction detectors
 *     .priorities{}         — {schools: 85, commute: 70, ...} drives suburb scoring
 *   state.dream_brief       — {must_have[], important[], nice_to_have[]} synthesised preferences
 *   state.readiness         — {score, signals[], agent_message}
 *   state.affordability     — {income, savings, borrowing_power, max_property, ltv, monthly_payment}
 *   state.savings_trajectory — {current_deposit, monthly_savings, months_remaining, milestones[]}
 *   state.gaps[]            — knowledge gaps the agent hasn't resolved yet
 *
 * HOW DATA ARRIVES:
 *   Simulate "generate_life_profile" → events/life_profile.py reads transactions,
 *   runs 12 detectors, classifies life stage, sets priorities, generates dream brief,
 *   detects gaps, writes to AgentCore Memory. All stored in state.
 *
 * INTERACTION WITH CHAT:
 *   Chat post-processing (_extract_and_rescore) updates priorities from conversation.
 *   Gap resolution from chat enriches dream_brief. On chat close, fetchState()
 *   re-renders this tab with updated data.
 */
import { useState } from 'react';
import { formatCurrency } from '../utils/format';
import { attrIcon, icon } from '../utils/icons';

export default function Dream({ state, navigate }) {
  const [expanded, setExpanded] = useState(null);
  const currency = state?.region_config?.currency; const fmt = (v) => formatCurrency(v, currency);
  const lp = state?.life_profile;
  const db = state?.dream_brief;

  // Dream tab only shows full view when life profile is built from transactions
  // (life_stage is set by generate_life_profile, never by constraint extraction)
  if (!lp || !lp.life_stage) {
    const readiness = state?.readiness;
    return (
      <div className="tab-content">
        {readiness ? (
          <>
            <div className="agent-bubble" style={{ marginBottom: 14 }}><p>"{readiness.agent_message || 'Open Banking connected. Build your Dream Home Profile to unlock your full brief.'}"</p></div>
            <div className="card">
              <strong style={{ fontSize: 14 }}>Signs you're ready</strong>
              <div style={{ marginTop: 6 }}>
                {readiness.signals?.map((s, i) => (
                  <p key={i} className="muted" style={{ fontSize: 13, marginBottom: 6 }}>{s.icon} {s.text}</p>
                ))}
              </div>
            </div>
            <p className="muted" style={{ textAlign: 'center', fontSize: 14, marginTop: 12 }}>Build your <strong>Dream Home Profile</strong> in Simulate to unlock Life DNA and Dream Brief.</p>
          </>
        ) : (
          <div className="empty-state">
            <p style={{ fontSize: 32, marginBottom: 12 }}>{icon.home}</p>
            <p><strong>No data yet</strong></p>
            <p className="muted" style={{ marginTop: 8 }}>Connect Open Banking to get started.</p>
          </div>
        )}
      </div>
    );
  }

  const readiness = state?.readiness;
  const affordability = state?.affordability;

  return (
    <div className="tab-content">
      {lp.agent_message && <div className="agent-bubble" style={{ marginBottom: 14 }}><p>"{lp.agent_message}"</p></div>}

      {/* Readiness */}
      {readiness && (
        <div className="card" style={{ marginBottom: 14, cursor: 'pointer' }} onClick={() => setExpanded(expanded === 'readiness' ? null : 'readiness')}>
          <div className="card-row" style={{ justifyContent: 'space-between' }}>
            <div>
              <strong>Are you ready to buy?</strong>
              <p className="muted" style={{ fontSize: 13, marginTop: 4 }}>{readiness.score >= 80 ? 'Yes — your finances say you\'re ready' : readiness.score >= 50 ? 'Getting there — a few things to work on' : 'Not yet — but here\'s what to do'}</p>
            </div>
            <span className={`score-badge ${readiness.score >= 80 ? 'score-badge--good' : readiness.score >= 50 ? '' : 'score-badge--muted'}`}>{readiness.score}/100</span>
          </div>
          {expanded === 'readiness' && (
            <div className="match-explanation" style={{ marginTop: 8 }}>
              <strong>Signals detected</strong>
              <div className="match-reasons">
                {readiness.signals?.map((s, i) => (
                  <div key={i} className="match-reason match-reason--good">✓ {s.text}</div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Life DNA */}
      <div className="card">
        <div className="card-row">
          <span className="card-icon-lg">{icon.profile}</span>
          <div>
            <strong>Your Life DNA</strong>
            <p className="muted">{lp.life_stage ? lp.life_stage.replace(/_/g, ' ') : 'Building from conversation...'}</p>
          </div>
        </div>
        <div className="divider" />
        {(lp.attributes || []).map((a, i) => (
          <div key={i}>
            <div className="signal-row signal-row--clickable" onClick={() => setExpanded(expanded === i ? null : i)}>
              <span>{attrIcon(a.icon)}</span>
              <div style={{ flex: 1 }}>
                <strong style={{ fontSize: 13 }}>{a.label}{a.for && a.for !== 'household' ? ` (${a.for})` : ''}</strong>
                <p className="muted">{a.source === 'conversation' ? '💬 you told me' : '📊 inferred from spending'}</p>
              </div>
              {(a.evidence || a.quote) && <span className="evidence-toggle">{expanded === i ? '▾' : '▸'}</span>}
            </div>
            {expanded === i && a.quote && (
              <div className="evidence-drawer">
                <div className="evidence-summary" style={{ fontStyle: 'italic' }}>"{a.quote}"</div>
              </div>
            )}
            {expanded === i && a.evidence && !a.quote && (
              <div className="evidence-drawer">
                {a.evidence.count != null && (
                  <div className="evidence-summary">{a.evidence.count} transactions · {fmt(Math.round(a.evidence.total))} over 3 months</div>
                )}
                {(a.evidence.samples || a.evidence).map((t, j) => (
                  <div key={j} className="evidence-row">
                    <span className="evidence-merchant">{t.merchant}</span>
                    <span className="evidence-amount">{currency}{Math.abs(t.amount).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</span>
                    <span className="evidence-date">{t.date}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Completeness */}
      {(() => {
        const gaps = state?.gaps || [];
        const total = Math.max(gaps.length, 6);
        const resolved = gaps.filter(g => g.resolved).length;
        const pct = Math.round((resolved / total) * 100);
        const nextGap = gaps.find(g => !g.resolved);
        return (
          <div className="card" style={{ marginBottom: 14 }}>
            <div className="card-row" style={{ justifyContent: 'space-between' }}>
              <strong style={{ fontSize: 13 }}>What I know about you</strong>
              <span className="score-badge">{pct}%</span>
            </div>
            {nextGap && (
              <p className="muted" style={{ fontSize: 12, marginTop: 6 }}>💬 Next: "{nextGap.question}"</p>
            )}
          </div>
        );
      })()}

      {/* Your Dream Brief - priorities + wish list */}
      <div className="card" style={{ cursor: 'pointer' }} onClick={() => setExpanded(expanded === 'dream' ? null : 'dream')}>
        <div className="card-row" style={{ justifyContent: 'space-between' }}>
          <strong>Your Dream Home</strong>
          <span className="evidence-toggle">{expanded === 'dream' ? '▾' : '▸'}</span>
        </div>
        <div className="priorities-grid" style={{ marginTop: 10 }}>
          {Object.entries(lp.priorities || {}).sort((a, b) => b[1] - a[1]).slice(0, 4).map(([key, val]) => (
            <div key={key} className="priority-bar">
              <span className="priority-label">{key}</span>
              <div className="priority-track"><div className="priority-fill" style={{ width: `${val}%` }} /></div>
              <span className="priority-value">{val}</span>
            </div>
          ))}
        </div>
        {db && (
          <div style={{ marginTop: 10, fontSize: 13 }}>
            {db.must_have.map((item, i) => <span key={i} className="tag tag-good" style={{ marginRight: 4, marginBottom: 4 }}>✓ {typeof item === 'string' ? item : item.item}</span>)}
            {db.important.map((item, i) => <span key={i} className="tag" style={{ marginRight: 4, marginBottom: 4 }}>{typeof item === 'string' ? item : item.item}</span>)}
          </div>
        )}
        {expanded === 'dream' && (
          <div className="match-explanation" style={{ marginTop: 10 }}>
            <strong>How we determined this</strong>
            <div className="match-reasons">
              {lp.priority_reasons && Object.entries(lp.priority_reasons).filter(([,r]) => r !== 'Default weighting').map(([key, reason]) => (
                <div key={key} className="match-reason match-reason--good">✓ {key}: {reason}</div>
              ))}
              {db && [...db.must_have, ...db.important, ...db.nice_to_have].filter(i => (typeof i !== 'string' && i.reason)).map((item, i) => (
                <div key={`e${i}`} className="match-reason match-reason--good">✓ {item.item}: <span className="muted">{item.reason}</span> {item.reason?.toLowerCase().includes('you told') ? <span className="tag" style={{ fontSize: 11, padding: '2px 6px', marginLeft: 4 }}>you told me</span> : <span className="tag tag-good" style={{ fontSize: 11, padding: '2px 6px', marginLeft: 4 }}>inferred</span>}</div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Affordability */}
      {affordability && (
        <div className="card" style={{ cursor: 'pointer' }} onClick={() => setExpanded(expanded === 'affordability' ? null : 'affordability')}>
          <div className="card-row" style={{ justifyContent: 'space-between' }}>
            <strong>Your Affordability</strong>
            <span className="evidence-toggle">{expanded === 'affordability' ? '▾' : '▸'}</span>
          </div>
          <div className="stat-row" style={{ marginTop: 10 }}>
            <div className="stat-card small">
              <span className="stat-label">Income</span>
              <span className="stat-value stat-value--md">{fmt(affordability.income)}</span>
            </div>
            <div className="stat-card small">
              <span className="stat-label">Max property</span>
              <span className="stat-value stat-value--md">{fmt(affordability.max_property)}</span>
            </div>
          </div>
          {expanded === 'affordability' && (
            <div className="match-explanation">
              <strong>How we calculated this</strong>
              <div className="match-reasons">
                <div className="match-reason match-reason--good">✓ Income: 3 salary deposits verified via Open Banking</div>
                <div className="match-reason match-reason--good">✓ Deposit: Savings {fmt(affordability.savings)}</div>
                <div className="match-reason match-reason--good">✓ Borrowing: 4.5x income, DTI {affordability.dti > 1 ? affordability.dti : Math.round(affordability.dti * 100)}%</div>
              </div>
            </div>
          )}
        </div>
      )}

      <div className="btn-stack">
        <button className="btn-primary full" onClick={() => navigate('explore')}>Find homes that fit me</button>
        <button className="btn-outline full" onClick={() => navigate('finance')}>Find my best deal</button>
      </div>
    </div>
  );
}
