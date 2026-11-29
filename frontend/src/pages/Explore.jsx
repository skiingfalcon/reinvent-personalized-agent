/**
 * Explore.jsx — Suburb and Property Discovery
 *
 * WHAT IT SHOWS:
 *   - Pill toggle: Suburbs | Properties
 *   - Suburbs: ranked by overall_match (dynamic score from priorities × base_scores),
 *     expandable cards with match reasons, median price, growth data
 *   - Properties: filterable list with match scores, expandable details,
 *     "Ask agent" button to deep-dive via chat
 *
 * STATE CONSUMED:
 *   state.suburbs[]         — [{name, overall_match, scores{}, median_price, growth_10yr, ...}]
 *     .scores{}             — {schools, commute, nature, cafes, safety, community} per suburb
 *     .overall_match        — computed: sum(scores[k] × priorities[k]) / sum(priorities)
 *   state.properties[]      — [{id, address, price, bedrooms, match_score, tags[], ...}]
 *   state.life_profile      — used to generate match reasons (attributes drive "why" text)
 *   state.affordability     — max_property used to flag "above budget" suburbs/properties
 *
 * HOW SCORES UPDATE:
 *   1. Simulate "pull_suburb_data" → seeds suburbs with base_scores from DynamoDB
 *   2. Chat message with keywords ("schools", "beach") → _extract_and_rescore()
 *      boosts priorities → re-computes overall_match for all suburbs → save_state()
 *   3. On chat close, fetchState() re-renders this tab with new rankings
 *
 * CURRENT LIMITATIONS (backlog items):
 *   - Property match_score is static/seeded, not computed from life profile (US-9)
 *   - Match reasons are frontend if/else, not server-generated (US-9)
 *   - No per-constraint indicators (US-0)
 *   - No suburb→property cascade (US-9)
 */
import { useState } from 'react';
import { api } from '../utils/api';
import { formatCurrency } from '../utils/format';
import { icon } from '../utils/icons';
import ValuationPanel from '../components/ValuationPanel';


export default function Explore({ state, navigate, onAction }) {
  const [view, setView] = useState('suburbs');
  const [suburbFilter, setSuburbFilter] = useState('');
  const [pendingRemove, setPendingRemove] = useState(null);

  const removeConstraint = async (constraintId) => {
    const remaining = (state?.constraints || []).filter(c => c.id !== constraintId);
    setPendingRemove(null);
    await api.post('/simulate', { event: 'update_constraints', constraints: remaining });
    if (onAction) onAction();
  };

  const viewPropertiesIn = (suburbName) => {
    setSuburbFilter(suburbName);
    setView('properties');
  };

  const constraints = state?.constraints || [];

  return (
    <div className="tab-content">

      {constraints.length > 0 && <ConstraintBar constraints={constraints} onRemove={removeConstraint} pendingRemove={pendingRemove} setPendingRemove={setPendingRemove} />}

      <div className="pill-toggle">
        <button className={view === 'suburbs' ? 'active' : ''} onClick={() => setView('suburbs')}>Suburbs</button>
        <button className={view === 'properties' ? 'active' : ''} onClick={() => setView('properties')}>Properties</button>
      </div>

      {view === 'suburbs' && <Suburbs state={state} onViewProperties={viewPropertiesIn} />}
      {view === 'properties' && <Properties state={state} initialQuery={suburbFilter} navigate={navigate} />}
    </div>
  );
}

// WHY: Inline SVGs per code standard — no raw emoji in UI
const ENTITY_ICONS = {
  kid: <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M4 19.5v-15A2.5 2.5 0 016.5 2H20v20H6.5a2.5 2.5 0 010-5H20"/></svg>,
  child: <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M4 19.5v-15A2.5 2.5 0 016.5 2H20v20H6.5a2.5 2.5 0 010-5H20"/></svg>,
  Jenny: <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M4 11h16"/><path d="M12 3v8"/></svg>,
  partner: <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M4 11h16"/><path d="M12 3v8"/></svg>,
  household: <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M3 9l9-7 9 7v11a2 2 0 01-2 2H5a2 2 0 01-2-2z"/></svg>,
  customer: <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M20 21v-2a4 4 0 00-4-4H8a4 4 0 00-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>,
};
const DEFAULT_ENTITY_ICON = <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0118 0z"/><circle cx="12" cy="10" r="3"/></svg>;

function ConstraintBar({ constraints, onRemove, pendingRemove, setPendingRemove }) {
  return (
    <div className="constraint-bar">
      <span className="constraint-bar-label">Your needs:</span>
      <div className="constraint-chips">
        {constraints.map((c, i) => (
          <span key={i} className={`constraint-chip constraint-chip--${c.priority === 'must' ? 'must' : c.priority === 'important' ? 'important' : 'nice'}`}>
            <span className="constraint-entity">{ENTITY_ICONS[c.for] || DEFAULT_ENTITY_ICON}</span>
            {pendingRemove === c.id ? (
              <span className="constraint-confirm">Remove? <button onClick={() => onRemove(c.id)}>Yes</button> <button onClick={() => setPendingRemove(null)}>No</button></span>
            ) : (
              <>{c.label}{onRemove && <button className="constraint-remove" onClick={() => setPendingRemove(c.id)} aria-label="Remove">×</button>}</>
            )}
          </span>
        ))}
      </div>
    </div>
  );
}

function Suburbs({ state, onViewProperties }) {
  const suburbs = state?.suburbs;
  const attrs = state?.life_profile?.attributes || [];
  const [expandedSuburb, setExpandedSuburb] = useState(null);
  const currency = state?.region_config?.currency; const fmt = (v) => formatCurrency(v, currency);

  // Build match reasons from life profile + suburb scores
  const getMatchReasons = (s) => {
    const reasons = [];
    if (s.scores.schools >= 90 && attrs.some(a => a.label.includes('child') || a.label.includes('School')))
      reasons.push({ text: 'Outstanding schools (school-age child)', good: true });
    if (s.scores.commute >= 80 && attrs.some(a => a.label.includes('commuter')))
      reasons.push({ text: 'Short commute (you commute regularly)', good: true });
    if (s.scores.nature >= 80 && attrs.some(a => a.label.includes('Dog') || a.label.includes('Active')))
      reasons.push({ text: 'Green space (active lifestyle)', good: true });
    if (s.scores.cafes >= 80 && attrs.some(a => a.label.includes('Cafe')))
      reasons.push({ text: 'Cafe culture (matches your spending)', good: true });
    if (s.scores.safety >= 85)
      reasons.push({ text: 'Low crime area', good: true });
    if (s.scores.commute < 60)
      reasons.push({ text: 'Longer commute than ideal', good: false });
    if (s.median_price > state?.affordability?.max_property)
      reasons.push({ text: 'Median price above your budget', good: false });
    return reasons.slice(0, 4);
  };

  if (!suburbs) return (
    <div className="empty-state">
      <p>Pull Suburb Data in the Simulate tab to see scored suburbs.</p>
    </div>
  );

  return (
    <>
      <p className="page-subtitle">Neighbourhoods that fit your life</p>
      <div className="suburb-grid">
      {suburbs.map((s, i) => (
        <div key={i} className="card" style={{ marginBottom: 0, cursor: 'pointer', padding: 0, overflow: 'hidden' }} onClick={() => setExpandedSuburb(expandedSuburb === i ? null : i)}>
          <div style={{ height: 48, backgroundImage: `url(/images/home-${(i % 4) + 1}.jpg)`, backgroundSize: 'cover', backgroundPosition: 'center' }} />
          <div style={{ padding: '14px 22px' }}>
          <div className="card-row" style={{ justifyContent: 'space-between' }}>
            <strong>{s.name}</strong>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span className={`match-badge ${s.overall_match >= 85 ? '' : s.overall_match >= 70 ? 'match-badge--amber' : 'match-badge--muted'}`}>{s.overall_match}% match</span>
              <span className="evidence-toggle">{expandedSuburb === i ? '▾' : '▸'}</span>
            </div>
          </div>

          {s.constraint_results?.length > 0 && (
            <div className="constraint-indicators" style={{ marginTop: 8 }}>
              {s.constraint_results.map((cr, j) => (
                <span key={j} className={`constraint-indicator constraint-indicator--${cr.status}`} title={cr.detail}>
                  {cr.status === 'met' ? '✓' : cr.status === 'partial' ? '△' : '✗'} {cr.constraint_name}
                </span>
              ))}
            </div>
          )}

          <div className="priorities-grid">
            {Object.entries(s.scores).map(([key, val]) => (
              <div key={key} className="priority-bar">
                <span className="priority-label">{key}</span>
                <div className="priority-track"><div className="priority-fill" style={{ width: `${val}%` }} /></div>
                <span className="priority-value">{val}</span>
              </div>
            ))}
          </div>

          <div className="stat-row" style={{ marginTop: 12 }}>
            <div className="stat-card small">
              <span className="stat-label">Median price</span>
              <span className="stat-value stat-value--md">{fmt(s.median_price)}</span>
            </div>
            <div className="stat-card small">
              <span className="stat-label">10yr growth</span>
              <span className={`stat-value stat-value--md ${parseFloat(s.growth_10yr) >= 7 ? 'tier-good' : parseFloat(s.growth_10yr) >= 5 ? 'tier-warn' : ''}`}>{s.growth_10yr}</span>
            </div>
            <div className="stat-card small">
              <span className="stat-label">Days on market</span>
              <span className={`stat-value stat-value--md ${s.days_on_market <= 21 ? 'tier-good' : s.days_on_market <= 45 ? 'tier-warn' : 'tier-bad'}`}>{s.days_on_market}</span>
            </div>
          </div>

          <div className="agent-insight" style={{ marginTop: 10 }}>
            <p>"{s.narrative}"</p>
          </div>

          {expandedSuburb === i && (
            <div className="match-explanation">
              <strong>Why this matches you</strong>
              <div className="match-reasons">
                {s.constraint_results?.length > 0 ? s.constraint_results.map((cr, j) => (
                  <div key={j} className={`match-reason ${cr.status === 'met' ? 'match-reason--good' : cr.status === 'partial' ? 'match-reason--neutral' : 'match-reason--warn'}`}>
                    {cr.status === 'met' ? '✓' : cr.status === 'partial' ? '△' : '✗'} {cr.detail || cr.constraint_name}
                    {cr.entity && cr.entity !== 'household' && <span className="muted"> ({cr.entity})</span>}
                  </div>
                )) : getMatchReasons(s).map((r, j) => (
                  <div key={j} className={`match-reason ${r.good ? 'match-reason--good' : 'match-reason--warn'}`}>{r.good ? '✓' : '△'} {r.text}</div>
                ))}
              </div>
            </div>
          )}

          <button className="btn-outline suburb-btn" onClick={(e) => { e.stopPropagation(); onViewProperties(s.name); }}>
            View properties in {s.name}
          </button>
        </div></div>
      ))}
      </div>
    </>
  );
}

function Properties({ state, initialQuery, navigate }) {
  const [expandedProp, setExpandedProp] = useState(null);
  const [query, setQuery] = useState(initialQuery || '');
  const [budgetCap, setBudgetCap] = useState(true);
  const currency = state?.region_config?.currency; const fmt = (v) => formatCurrency(v, currency);

  // Extract property addresses mentioned in the last agent message for highlighting
  const lastAgentMsg = (state?.chat_history || []).filter(m => m.role === 'assistant').slice(-1)[0]?.content?.[0]?.text || '';
  const highlightedAddresses = (state?.properties || [])
    .filter(p => p.address && lastAgentMsg.toLowerCase().includes(p.address.toLowerCase()))
    .map(p => p.address.toLowerCase());

  const allProperties = state?.properties;
  const budget = state?.affordability?.max_property;
  // Client-side filter on already-scored properties
  const properties = allProperties?.filter(p => {
    if (budgetCap && budget && p.price > budget) return false;
    if (!query.trim()) return true;
    const q = query.toLowerCase();
    return p.address?.toLowerCase().includes(q) ||
      p.type?.toLowerCase().includes(q) ||
      String(p.bedrooms).includes(q) ||
      p.tags?.some(t => t.toLowerCase().includes(q));
  });

  const topSuburb = state?.suburbs?.[0];

  // Affordability traffic light against user's max_property
  const affordTier = (price) => {
    if (!budget) return '';
    const ratio = price / budget;
    if (ratio <= 0.9) return 'afford-good';
    if (ratio <= 1.0) return 'afford-stretch';
    return 'afford-over';
  };

  // Tag sentiment: green for must-haves, red for known risk words, default otherwise
  const must = (state?.dream_brief?.must_have || []).map(s => (typeof s === 'string' ? s : s.item || '').toLowerCase());
  const RISK_WORDS = ['flood', 'leasehold short', 'epc g', 'epc f', 'subsidence'];
  const tagTier = (tag) => {
    const t = tag.toLowerCase();
    if (RISK_WORDS.some(r => t.includes(r))) return 'tag-bad';
    if (must.some(m => t.includes(m) || m.includes(t))) return 'tag-good';
    return '';
  };

  return (
    <>
      {(budget || topSuburb) && (
        <div className="card" style={{ marginBottom: 14, display: 'flex', gap: 16, alignItems: 'center', flexWrap: 'wrap' }}>
          {budget && <span><strong>Budget:</strong> {fmt(budget)}</span>}
          {topSuburb && <span><strong>Top suburb:</strong> {topSuburb.name} ({topSuburb.overall_match}% match)</span>}
        </div>
      )}
      {allProperties?.length > 0 && (
        <div className="search-bar">
          <input
            type="text"
            value={query}
            onChange={e => setQuery(e.target.value)}
            placeholder="Filter by area, type, beds..."
          />
          {query && <button className="constraint-remove" onClick={() => setQuery('')}>×</button>}
        </div>
      )}

      {allProperties?.length > 0 && budget && (
        <div className="filter-row">
          <label className="toggle-label">
            <input type="checkbox" checked={budgetCap} onChange={e => setBudgetCap(e.target.checked)} />
            <span>Limit to my affordability ({fmt(budget)})</span>
          </label>
        </div>
      )}

      {!allProperties?.length && (
        <div className="card" style={{ textAlign: 'center', padding: 24 }}>
          <p className="muted">No properties loaded yet. The agent will pull listings once your needs are clear.</p>
        </div>
      )}

      {properties && properties.length > 0 && (
        <>
          <p className="muted" style={{ marginBottom: 12 }}>{properties.length} properties · Source: {state?.region_config?.partners?.property || 'Property Portal'} MCP</p>
          <div className="property-grid">
            {properties.map((p, i) => (
              <div key={(p.listing_id || p.id)} className={`property-card ${highlightedAddresses.includes(p.address?.toLowerCase()) ? 'highlighted' : ''}`} onClick={() => setExpandedProp(expandedProp === (p.listing_id || p.id) ? null : (p.listing_id || p.id))}>
                <div className="property-image" style={{ backgroundImage: `url(/images/home-${(i % 4) + 1}.jpg)`, backgroundSize: 'cover', backgroundPosition: 'center' }}>
                  <span className="property-type-badge">{p.type}</span>
                  {p.match_score && <span className={`match-badge ${p.match_score >= 85 ? '' : p.match_score >= 70 ? 'match-badge--amber' : 'match-badge--muted'}`}>{p.match_score}% match</span>}
                </div>
                <div className="property-info">
                  <div className="property-header">
                    <div>
                      <strong>{p.address}</strong>
                      <span className={`property-price ${affordTier(p.price)}`}>{fmt(p.price)}</span>
                    </div>
                    <span className="commute">{p.commute_mins} min</span>
                  </div>
                  {p.constraint_results?.length > 0 && (
                    <div className="constraint-indicators" style={{ margin: '8px 0' }}>
                      {p.constraint_results.map((cr, j) => (
                        <span key={j} className={`constraint-indicator constraint-indicator--${cr.status}`} title={cr.detail}>
                          {cr.status === 'met' ? '✓' : cr.status === 'partial' ? '△' : '✗'} {cr.constraint_name}
                        </span>
                      ))}
                    </div>
                  )}
                  <div className="property-tags">
                    {p.tags?.map(t => <span key={t} className={`tag ${tagTier(t)}`}>✓ {t}</span>)}
                  </div>
                  {/* Renders only once the get_valuations event has run, and shows whichever
                      provider the Gateway's `valuation` target currently points at. This is
                      the surface Module 2's partner swap changes. */}
                  <ValuationPanel property={p} currency={currency} />
                  {p.agent_insight && (
                    <div className="agent-insight">
                      <p>"{p.agent_insight}"</p>
                    </div>
                  )}
                  {expandedProp === (p.listing_id || p.id) && (
                    <div className="match-explanation">
                      <strong>Why this matched</strong>
                      <div className="match-reasons">
                        {p.commute_mins <= 25 && <div className="match-reason match-reason--good">✓ {p.commute_mins} min commute fits your pattern</div>}
                        {p.commute_mins > 25 && <div className="match-reason match-reason--neutral">○ {p.commute_mins} min commute (longer than usual)</div>}
                        {p.tags?.includes('Garden') && state?.life_profile?.attributes?.some(a => a.label.includes('Dog')) && <div className="match-reason match-reason--good">✓ Garden (you have a dog)</div>}
                        {p.school_rating === 'Outstanding' && <div className="match-reason match-reason--good">✓ Outstanding school catchment</div>}
                        {p.school_rating === 'Good' && <div className="match-reason match-reason--neutral">○ Good school rating</div>}
                        {budget && (p.price <= budget ? <div className="match-reason match-reason--good">✓ Within your {fmt(budget)} budget</div> : <div className="match-reason match-reason--warn">△ {fmt(p.price - budget)} above budget</div>)}
                        {p.tags?.includes('Period features') && <div className="match-reason match-reason--neutral">○ Period features (character property)</div>}
                        {p.tags?.includes('Quiet street') && <div className="match-reason match-reason--good">✓ Quiet street</div>}
                      </div>
                      {navigate && <button className="btn-outline" style={{ marginTop: 10, fontSize: 12, padding: '6px 12px' }} onClick={(e) => { e.stopPropagation(); navigate('finance'); }}>Find my best deal for this →</button>}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
          {navigate && (
            <button className="btn-outline full" style={{ marginTop: 14 }} onClick={() => navigate('finance')}>Find my best deal</button>
          )}
        </>
      )}

      {!properties?.length && <div className="empty-state"><p>Properties will appear here once the agent loads them based on your needs.</p></div>}
      {properties && properties.length === 0 && <div className="empty-state">No properties match your criteria.</div>}
    </>
  );
}
