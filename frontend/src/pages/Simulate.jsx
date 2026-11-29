/**
 * Simulate.jsx — Event triggers for demo orchestration
 *
 * WHAT IT DOES:
 *   - "Control panel" for the demo — buttons that trigger backend events
 *   - Two sections: Ecosystem Partners (data connections) and Life Events (state changes)
 *   - Each button calls onSimulate(eventId) → Shell.simulate() → POST /simulate
 *   - Shows loading animation with step-by-step progress text
 *   - Buttons conditionally enabled based on current state (relevance checks)
 *
 * ECOSYSTEM PARTNERS (top section):
 *   connect_open_banking   → pulls financial data via MCP (Open Banking providers)
 *   generate_life_profile  → infers lifestyle from transactions (12 detectors)
 *   pull_suburb_data       → scores suburbs against life priorities
 *   pull_properties        → fetches property listings via MCP (property portals)
 *   run_credit_check       → soft credit check via MCP (credit bureaus)
 *   get_valuations         → automated property valuations via MCP, from whichever provider the
 *                            Gateway's `valuation` target points at (Domuval, or Valtrove
 *                            once Module 2's swap-partner exercise has re-pointed it)
 *   check_land_registry    → title search via MCP (Land Registry/State Registry)
 *   fetch_insurance        → quotes via MCP (home insurers)
 *
 * LIFE EVENTS (bottom section):
 *   life_change_expecting  → shifts priorities (schools ↑, safety ↑)
 *   life_change_new_job    → shifts commute priority up
 *   salary_increase        → updates affordability (+10%)
 *   time_advance_6m        → triggers rate alert
 *   solicitor_complete     → advances journey stage
 *   rate_change            → triggers refinance alert
 *   insurance_gap          → triggers insurance nudge
 *   lease_renewal          → triggers "buy vs renew" proactive message
 *   reset                  → wipes session, starts fresh
 *
 * PARTNER NAMES:
 *   Sourced from state.region_config.partners{} — changes per region
 *   (the regional open banking provider)
 *
 *   The valuation name is the one exception: region config is only its default. Once a valuation
 *   has actually been fetched, the name comes from the `valuation_source` the partner returned, so
 *   the card follows the Gateway's `valuation` target rather than the app's own config. That is
 *   what makes Module 2's swap-partner exercise visible here instead of contradicted here.
 *
 * STATE CONSUMED:
 *   state.region_config.partners  — partner names for button labels
 *   state.readiness               — enables credit/valuation/insurance buttons
 *   state.life_profile            — enables suburb/property buttons
 *   state.properties              — enables valuation/title/insurance buttons, and supplies
 *                                   valuation_source for the Get Valuations label
 */
import { useEffect, useRef, useState } from 'react';
import { pathIcon, icon } from '../utils/icons';

const getEcosystem = (p) => [
  { id: 'connect_open_banking', label: 'Connect Open Banking', icon: pathIcon('M3 21h18M3 10h18M5 6l7-3 7 3M4 10v11M20 10v11M8 14v4M12 14v4M16 14v4'), desc: `Pull 3 months of transactions via ${p.open_banking}`, source: p.open_banking, relevant: () => true },
  { id: 'generate_life_profile', label: 'Build Dream Home Profile', icon: pathIcon('M20 21v-2a4 4 0 00-4-4H8a4 4 0 00-4 4v2M12 3a4 4 0 100 8 4 4 0 000-8'), desc: 'Infer life stage, attributes, and priorities from transactions', source: 'Amazon AI', relevant: (s) => !!s?.readiness },
  { id: 'pull_suburb_data', label: 'Pull Suburb Data', icon: pathIcon('M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0118 0zM12 7a3 3 0 100 6 3 3 0 000-6'), desc: 'Score suburbs against your life priorities', source: 'Amazon AI', relevant: (s) => !!s?.life_profile },
  { id: 'pull_properties', label: 'Pull Property Listings', icon: pathIcon('M3 9l9-7 9 7v11a2 2 0 01-2 2H5a2 2 0 01-2-2zM9 22V12h6v10'), desc: `Fetch lifestyle-matched listings from ${p.property} via MCP`, source: p.property, relevant: (s) => !!s?.life_profile },
  { id: 'run_credit_check', label: 'Run Credit Check', icon: pathIcon('M18 20V10M12 20V4M6 20v-6'), desc: `Pull credit score and commitments from ${p.credit}`, source: p.credit, relevant: (s) => !!s?.readiness },
  { id: 'get_valuations', label: 'Get Valuations', icon: pathIcon('M23 6l-9.5 9.5-5-5L1 18'), desc: `Automated valuations from ${p.valuation}`, source: p.valuation, relevant: (s) => !!s?.properties?.length },
  { id: 'check_land_registry', label: 'Check Title', icon: pathIcon('M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2'), desc: `Title search via ${p.title}`, source: p.title, relevant: (s) => !!s?.properties?.length },
  { id: 'fetch_insurance', label: 'Fetch Insurance Quotes', icon: pathIcon('M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z'), desc: `Buildings and contents quotes from ${p.insurance}`, source: p.insurance, relevant: (s) => !!s?.properties?.length },
];

const EVENTS = [
  { id: 'life_change_expecting', label: 'Expecting Child', icon: pathIcon('M12 21a9 9 0 100-18 9 9 0 000 18zM9 10h.01M15 10h.01M8 14s1.5 2 4 2 4-2 4-2'), desc: 'Shifts priorities to schools + safety', relevant: (s) => !s?.life_profile?.attributes?.some(a => a.label?.toLowerCase().includes('expecting')) },
  { id: 'life_change_new_job', label: 'New Job (CBD)', icon: pathIcon('M6 2L3 6v14a2 2 0 002 2h14a2 2 0 002-2V6l-3-4zM3 6h18M16 10a4 4 0 01-8 0'), desc: 'Shifts commute priority up', relevant: () => true },
  { id: 'salary_increase', label: 'Salary Increase (+10%)', icon: pathIcon('M12 1v22M17 5H9.5a3.5 3.5 0 000 7h5a3.5 3.5 0 010 7H6'), desc: 'Updates affordability', relevant: (s) => !!s?.affordability },
  { id: 'time_advance_6m', label: 'Advance 6 Months', icon: pathIcon('M5 12h14M12 5l7 7-7 7'), desc: 'Triggers rate alert', relevant: () => true },
  { id: 'solicitor_complete', label: 'Solicitor Completes', icon: pathIcon('M22 11.08V12a10 10 0 11-5.93-9.14M22 4L12 14.01l-3-3'), desc: 'Advances journey', relevant: (s) => s?.journey?.stages?.[2]?.status === 'in_progress' },
  { id: 'rate_change', label: 'Rate Change', icon: pathIcon('M23 18l-9.5-9.5-5 5L1 6'), desc: 'Central bank rate cut alert', relevant: (s) => s?.life_profile?.life_stage === 'established_homeowner' },
  { id: 'insurance_gap', label: 'Insurance Gap', icon: pathIcon('M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0zM12 9v4M12 17h.01'), desc: 'Drops insurance alert', relevant: (s) => s?.journey?.stages?.[2]?.status === 'complete' },
  { id: 'lease_renewal', label: 'Lease Renewal Notice', icon: pathIcon('M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2zM22 6l-10 7L2 6'), desc: 'Adds urgency signal', relevant: (s) => !s?.life_profile?.attributes?.some(a => a.label?.toLowerCase().includes('homeowner')) },
  { id: 'stub_constraints', label: "Set Sarah's must-haves", icon: pathIcon('M9 11l3 3L22 4M21 12v7a2 2 0 01-2 2H5a2 2 0 01-2-2V5a2 2 0 012-2h11'), desc: 'Saves walking distance to school and station, and one car, to her Life DNA', relevant: (s) => !!s?.suburbs?.length },
  { id: 'reset_profile', label: 'Reset Profile', icon: pathIcon('M1 4v6h6M23 20v-6h-6M20.49 9A9 9 0 005.64 5.64L1 10m22 4l-4.64 4.36A9 9 0 013.51 15'), desc: 'Reload current profile defaults', relevant: () => true },
];

export default function Simulate({ state, onSimulate }) {
  const [processing, setProcessing] = useState(null);
  const [narration, setNarration] = useState(null);
  // What the last event did, shown after it finishes. Life Events used to give no sign that anything
  // happened (dry run, Oct 2026): Set Sarah's must-haves changes the Dream page, not this one.
  const [done, setDone] = useState(null);
  // The bar sits at the top of the page, so a click on a card lower down left it out of view (test
  // event, Oct 2026). Bring it into view whenever it appears.
  const doneRef = useRef(null);
  useEffect(() => {
    if (done) doneRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [done]);

  const configured = state?.region_config?.partners || {open_banking: 'Open banking provider', credit: 'Credit bureau', property: 'Property portal', valuation: 'Domuval', title: 'HM Land Registry', insurance: 'Home insurance provider'};

  // Prefer the provider that actually answered over the one config names. `valuation_source` is
  // "Domuval AVM" / "Valtrove AVM"; the card wants the company, so drop the product suffix.
  const answered = state?.properties?.find(x => x.valuation_source)?.valuation_source;
  const p = {...configured, valuation: answered ? answered.replace(/\s+AVM$/, '') : configured.valuation};
  const ECOSYSTEM = getEcosystem(p);

  const NARRATION_STEPS = {
    connect_open_banking: [`Connecting to ${p.open_banking}...`, 'Pulling three months of transactions...', 'Building financial profile...'],
    generate_life_profile: ['Analysing spending patterns...', 'Inferring lifestyle signals...', 'Scoring priorities...'],
    pull_properties: [`Querying ${p.property} via MCP...`, 'Matching against your profile...', 'Ranking by lifestyle fit...'],
    run_credit_check: [`Connecting to ${p.credit}...`, 'Pulling credit history...', 'Calculating score...'],
    pull_suburb_data: ['Scoring suburbs against priorities...', 'Calculating commute times...', 'Ranking matches...'],
    stub_constraints: ["Saving Sarah's must-haves...", 'Re-scoring areas and homes...'],
  };

  // Shown in the bar once the event has finished, until the next event starts.
  const DONE_MESSAGES = {
    stub_constraints: "Saved. Open Dream: under Your Life DNA, Sarah's requirements now read Walking distance to high school, Walking distance to station and Single car household.",
    reset: 'Demo reset. All personas are back to their starting state.',
    reset_profile: 'Profile reloaded from its defaults.',
  };

  // Derive connected status from app state
  const connected = {
    connect_open_banking: !!state?.readiness,
    pull_properties: !!state?.properties?.length,
    run_credit_check: !!state?.affordability?.credit_score,
    get_valuations: !!state?.properties?.some(p => p.valuation),
    check_land_registry: !!state?.journey?.stages?.[2]?.sub,
    fetch_insurance: !!state?.alerts?.some(a => a.type === 'protect'),
  };

  const trigger = async (eventId) => {
    setProcessing(eventId);
    setDone(null);
    const steps = NARRATION_STEPS[eventId];
    if (steps) {
      for (let i = 0; i < steps.length; i++) {
        setNarration(steps[i]);
        await new Promise(r => setTimeout(r, 600));
      }
    }
    await onSimulate(eventId);
    setNarration(null);
    const label = [...ECOSYSTEM, ...EVENTS].find(e => e.id === eventId)?.label || eventId;
    setDone(DONE_MESSAGES[eventId] || `${label}: done.`);
    setTimeout(() => setProcessing(null), 500);
  };

  return (
    <div className="tab-content">

      {narration && <div className="narration-bar">{narration}</div>}
      {!narration && done && <div ref={doneRef} className="narration-bar done" role="status">{done}</div>}

      <p className="section-label">Ecosystem Connections (MCP)</p>
      <p className="page-subtitle">Simulate agent pulling data from partners via AgentCore Gateway</p>

      <div className="eco-grid">
        {ECOSYSTEM.filter(e => e.relevant(state)).map(e => (
          <button
            key={e.id}
            className={`eco-btn ${connected[e.id] ? 'connected' : ''} ${processing === e.id ? 'processing' : ''}`}
            onClick={() => trigger(e.id)}
            disabled={!!processing}
          >
            <div className="eco-top">
              <span className="eco-icon">{e.icon}</span>
              {connected[e.id] && <span className="eco-check">✓</span>}
            </div>
            <strong>{e.label}</strong>
            <span className="eco-desc">{e.desc}</span>
            <span className="eco-source">
              {processing === e.id ? `Connecting to ${e.source}...` : connected[e.id] ? `Connected · ${e.source}` : `via ${e.source}`}
            </span>
          </button>
        ))}
      </div>

      <p className="section-label" style={{ marginTop: 24 }}>Life Events</p>
      <p className="page-subtitle">Trigger events that drive the narrative forward</p>

      <div className="sim-grid">
        {EVENTS.filter(e => e.relevant(state)).map(e => (
          <button
            key={e.id}
            className={`sim-btn ${processing === e.id ? 'processing' : ''}`}
            onClick={() => trigger(e.id)}
            disabled={!!processing}
          >
            <span className="sim-icon">{e.icon}</span>
            <strong>{e.label}</strong>
            <span className="sim-desc">{e.desc}</span>
          </button>
        ))}
      </div>

      <button className="btn-outline reset-btn" onClick={() => trigger('reset')}>
        {icon.refresh}
        Reset Demo
      </button>
    </div>
  );
}
