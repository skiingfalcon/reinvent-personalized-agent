/**
 * Search.jsx — Natural language property search
 *
 * NOT REACHABLE IN THE APP. App.jsx does not import this page, so nothing renders it and vite
 * tree-shakes it out of the bundle entirely. It survives as the reference implementation for
 * POST /search. If you are looking for the property cards a participant actually sees, they
 * are in Explore.jsx.
 *
 * WHAT IT DOES:
 *   - Text input for freeform property queries ("3 bed near beach under $800K")
 *   - Calls POST /search → backend parses query → filters properties from state or MCP
 *   - Toggle: budget cap on/off (show results above affordability limit)
 *   - Displays filtered results as property cards
 *
 * STATE CONSUMED:
 *   state.properties[]      — existing loaded properties (filtered client-side if available)
 *   state.region_config     — currency for display
 *   state.affordability     — max_property for budget cap toggle
 *
 * NOTE: This is a simpler search than the agent's MCP-based constraint search.
 *   The agent (via chat) does richer constraint decomposition.
 *   This page is a quick filter UI for already-loaded properties.
 */
import { useState, useEffect } from 'react';
import { api } from '../utils/api';
import { formatCurrency } from '../utils/format';
import ValuationPanel from '../components/ValuationPanel';

export default function Search({ state }) {
  const currency = state?.region_config?.currency;
  const fmt = (v) => formatCurrency(v, currency);
  const [query, setQuery] = useState('');
  const [searching, setSearching] = useState(false);
  const [budgetCap, setBudgetCap] = useState(true);
  const [filtered, setFiltered] = useState(null);

  // Clear filter when new properties are pulled
  const propCount = state?.properties?.length || 0;
  const [lastCount, setLastCount] = useState(propCount);
  if (propCount !== lastCount) {
    setFiltered(null);
    setLastCount(propCount);
  }

  const doSearch = async () => {
    setSearching(true);
    try {
      const data = await api.search(query, !budgetCap);
      setFiltered(data.properties);
    } catch (e) {
      console.error('Search failed:', e);
    }
    setSearching(false);
  };

  // Auto-search on mount
  useEffect(() => { doSearch(); }, []);

  // Show filtered results if user searched, otherwise all from state
  const properties = filtered ?? state?.properties;

  return (
    <div className="tab-content">
      <h2 className="page-title">Property Search</h2>
      {state?.affordability && (
        <p className="page-subtitle">Budget: up to {fmt(state.affordability.max_property)} (based on verified income)</p>
      )}

      <div className="search-bar">
        <input
          type="text"
          value={query}
          onChange={e => setQuery(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && doSearch()}
          placeholder="e.g. 2 bed in Bristol under 300k"
        />
        <button className="search-btn" onClick={doSearch} disabled={searching}>
          {searching ? '...' : '🔍'}
        </button>
      </div>

      <div className="filter-row">
        <label className="toggle-label">
          <input type="checkbox" checked={budgetCap} onChange={e => { setBudgetCap(e.target.checked); }} />
          <span>Limit to my affordability</span>
        </label>
      </div>

      {searching && <div className="search-loading">Searching {state?.region_config?.partners?.property || 'Property Portal'} via MCP...</div>}

      {properties && properties.length > 0 && (
        <>
          <p className="muted" style={{ marginBottom: 12 }}>{properties.length} properties · Source: {state?.region_config?.partners?.property || 'Property Portal'} MCP</p>
          <div className="property-grid">
            {properties.map(p => (
              <div key={p.listing_id} className="property-card">
                <div className="property-image">
                  <span className="property-type-badge">{p.type}</span>
                  {p.match_score && <span className="match-badge">{p.match_score}% match</span>}
                </div>
                <div className="property-info">
                  <div className="property-header">
                    <div>
                      <strong>{p.address}</strong>
                      <span className="property-price">{fmt(p.price)}</span>
                    </div>
                    <span className="commute">{p.commute_mins} min</span>
                  </div>
                  <div className="property-tags">
                    {p.tags.map(t => (
                      <span key={t} className="tag">✓ {t}</span>
                    ))}
                  </div>
                  <ValuationPanel property={p} currency={currency} />
                  {p.agent_insight && (
                    <div className="agent-insight">
                      <strong>Agent Insight</strong>
                      <p>"{p.agent_insight}"</p>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </>
      )}

      {!properties && !searching && (
        <div className="empty-state">
          <p>Search for properties or use Simulate → Pull Property Listings</p>
        </div>
      )}

      {properties && properties.length === 0 && <div className="empty-state">No properties match your criteria.</div>}
    </div>
  );
}
