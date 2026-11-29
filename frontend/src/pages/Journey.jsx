/**
 * Journey.jsx — The home buying journey timeline
 *
 * WHAT IT SHOWS:
 *   - Before OB connect: hero animation + "Connect my accounts" CTA
 *   - After OB connect: 6-stage vertical journey (Dream → Finance → Transact → Protect → Move → Refinance)
 *   - Each stage has status: future | in_progress | complete
 *
 * STATE CONSUMED:
 *   state.journey.stages[]  — array of {name, status, detail} driving the timeline
 *   state.readiness         — null = show connect CTA, exists = show journey
 *   state.life_profile      — null = show "Build profile" prompt, exists = show full journey
 *   state.region_config     — partner names for display, per region
 *
 * TRIGGERS:
 *   onSimulate("connect_open_banking") — user clicks connect button
 *   navigate("dream") / navigate("explore") — deep links to other tabs
 *
 * HOW STAGES PROGRESS:
 *   Stages are updated by backend events (ecosystem.py, lifecycle.py).
 *   This component only READS state.journey — it never mutates.
 *   After onSimulate fires, Shell re-fetches state and Journey re-renders.
 */
import { useState, useEffect } from 'react';
import { formatCurrency } from '../utils/format';

const HERO_TEXTS = ['find your dream home', 'get approved fast', 'move in with confidence'];

export default function Journey({ state, onSimulate, navigate }) {
  const [processing, setProcessing] = useState(null);
  const [heroIdx, setHeroIdx] = useState(0);
  useEffect(() => { const t = setInterval(() => setHeroIdx(i => (i + 1) % HERO_TEXTS.length), 3000); return () => clearInterval(t); }, []);
  const [dismissed, setDismissed] = useState({});
  const config = state?.region_config || {};
  const currency = config.currency;
  const fmt = (v) => formatCurrency(v, currency);
  const market = config.market || {};
  const schemes = config.schemes || [];
  const readiness = state?.readiness;
  const affordability = state?.affordability;
  const lifeProfile = state?.life_profile;
  const journey = state?.journey;

  const runEvent = async (event) => {
    setProcessing(event);
    await onSimulate(event);
    setProcessing(null);
  };

  const profile = state?.profile || {};
  const intent = profile.situation?.split('·')[0]?.replace(/"/g, '').trim();

  // State 1: Not started
  if (!readiness) {
    const city = {uk:'Bristol',au:'Sydney',us:'Austin',sg:'Singapore',fr:'Paris'}[state?.region] || 'your area';
    return (
      <div className="tab-content">
        {/* Hero card — rotating background + text + quick nav */}
        <div className="card" style={{ padding: 0, marginBottom: 32, overflow: 'hidden', position: 'relative' }}>
          <div style={{ position: 'absolute', inset: 0, backgroundSize: 'cover', backgroundPosition: 'center', animation: 'heroRotate 16s infinite', filter: 'brightness(0.3)' }} />
          <div style={{ position: 'relative', zIndex: 1, padding: '40px 24px 24px', textAlign: 'center' }}>
            <p style={{ fontSize: 14, color: 'rgba(255,255,255,0.7)', margin: '0 0 6px' }}>My Home Journey helps you</p>
            <h1 style={{ fontSize: 32, fontWeight: 800, color: '#fff', margin: '0 0 20px', lineHeight: 1.1 }}>{HERO_TEXTS[heroIdx]}</h1>
            <button className="btn-primary" style={{ padding: '12px 28px', fontSize: 15, borderRadius: 24, fontWeight: 600 }} onClick={() => navigate('chat:What can I afford?')}>
              See what I can afford
            </button>
          </div>
          <div style={{ position: 'relative', zIndex: 1, display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', borderTop: '1px solid rgba(255,255,255,0.1)' }}>
            {['Buying', 'Refinancing', `${city} rates`].map((label, i) => (
              <button key={label} style={{ padding: '14px 12px', background: 'none', border: 'none', borderRight: i < 2 ? '1px solid rgba(255,255,255,0.1)' : 'none', color: '#fff', fontSize: 14, fontWeight: 500, cursor: 'pointer', transition: 'background 0.2s', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}
                onClick={() => navigate('chat:' + label)} onMouseEnter={e => { e.target.style.background = 'rgba(255,255,255,0.1)'; e.target.style.color = '#f90'; }} onMouseLeave={e => { e.target.style.background = 'none'; e.target.style.color = '#fff'; }}>
                <span>{label}</span><span style={{ opacity: 0.5 }}>→</span>
              </button>
            ))}
          </div>
        </div>

        {/* Why — not clickable, just messaging */}
        <div className="card" style={{ padding: 28, marginBottom: 40 }}>
          <h2 style={{ fontSize: 22, fontWeight: 800, textAlign: 'center', margin: '0 0 16px' }}>Why My Home Journey</h2>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 20, textAlign: 'left' }}>
          <div>
            <strong style={{ color: 'var(--accent)', fontSize: 15 }}>No forms</strong>
            <p style={{ fontSize: 14, opacity: 0.7, margin: '6px 0 0', lineHeight: 1.5 }}>One click to see what you can afford.</p>
          </div>
          <div>
            <strong style={{ color: 'var(--accent)', fontSize: 15 }}>Learns your life</strong>
            <p style={{ fontSize: 14, opacity: 0.7, margin: '6px 0 0', lineHeight: 1.5 }}>Matches homes to how you actually live.</p>
          </div>
          <div>
            <strong style={{ color: 'var(--accent)', fontSize: 15 }}>Every step</strong>
            <p style={{ fontSize: 14, opacity: 0.7, margin: '6px 0 0', lineHeight: 1.5 }}>From dreaming to keys in hand.</p>
          </div>
        </div>
        </div>

        {/* Journey paths + connect footer */}
        <h2 style={{ fontSize: 22, fontWeight: 800, textAlign: 'center', margin: '0 0 16px' }}>Your journey starts here</h2>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 14, marginBottom: 16 }}>
          {[
            { label: 'First-time buyers', sub: 'Get on the ladder with confidence.', img: '/images/card-first-home.jpg' },
            { label: 'Growing families', sub: 'More space, better neighbourhood.', img: '/images/card-family.jpg' },
            { label: 'Refinancers', sub: 'Lower repayments. Unlock equity.', img: '/images/card-refinance.jpg' },
          ].map(opt => (
            <button key={opt.label} className="card" style={{ padding: 18, textAlign: 'left', cursor: 'pointer', background: 'var(--surface-2)' }}
              onClick={() => navigate('chat:' + opt.label)}>
              <div style={{ width: 44, height: 44, borderRadius: '50%', backgroundImage: `url(${opt.img})`, backgroundSize: 'cover', backgroundPosition: 'center', marginBottom: 10 }} />
              <strong style={{ fontSize: 14, display: 'block', marginBottom: 4 }}>{opt.label}</strong>
              <p style={{ fontSize: 13, opacity: 0.7, margin: 0, lineHeight: 1.4 }}>{opt.sub}</p>
              <span style={{ fontSize: 14, opacity: 0.3, display: 'block', marginTop: 10 }}>→</span>
            </button>
          ))}
        </div>
        <div style={{ textAlign: 'center', padding: '16px 0 32px' }}>
          <button className="btn-primary" style={{ padding: '12px 28px', fontSize: 14, borderRadius: 24, fontWeight: 600 }} onClick={() => runEvent('connect_open_banking')} disabled={!!processing}>
            {processing === 'connect_open_banking' ? 'Connecting...' : 'Connect my accounts to get started'}
          </button>
        </div>

        {/* Market */}
        <div className="card" style={{ padding: 24 }}>
          <h2 style={{ fontSize: 22, fontWeight: 800, textAlign: 'center', margin: '0 0 16px' }}>{city} at a glance</h2>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 20, marginBottom: 16 }}>
            <div><span style={{ fontSize: 12, opacity: 0.5 }}>Median Price</span><strong style={{ display: 'block', fontSize: 20, marginTop: 4 }}>{fmt(market.median_price)}</strong></div>
            <div><span style={{ fontSize: 12, opacity: 0.5 }}>Avg Interest Rate</span><strong style={{ display: 'block', fontSize: 20, marginTop: 4 }}>{market.avg_rate || "—"}%</strong></div>
            <div><span style={{ fontSize: 12, opacity: 0.5 }}>Market Trend</span><strong style={{ display: 'block', fontSize: 20, marginTop: 4 }}>{market.trend || "—"}</strong></div>
          </div>
          {market.insights && (
            <div style={{ borderTop: '1px solid var(--border)', paddingTop: 12 }}>
              {market.insights.map((insight, i) => <p key={i} style={{ fontSize: 13, opacity: 0.7, padding: '8px 0', borderBottom: '1px solid var(--border)' }}>{insight}</p>)}
            </div>
          )}
        </div>
      </div>
    );
  }

  // State 2: OB connected, no life profile yet
  if (!lifeProfile) {
    return (
      <div className="tab-content">
        {!dismissed.ob && (
          <div className="card" style={{ marginBottom: 20, border: '1px solid var(--green)', background: 'rgba(34,197,94,0.05)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ fontSize: 14 }}>✓ Accounts connected via {config.partners?.open_banking}</span>
            <button onClick={() => setDismissed({...dismissed, ob: true})} style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 16, color: 'var(--muted)', padding: '0 4px' }}>×</button>
          </div>
        )}

        {/* Your position */}
        <h2 style={{ fontSize: 22, fontWeight: 800, textAlign: 'center', margin: '0 0 16px' }}>Your position</h2>
        <div className="card" style={{ padding: 28, marginBottom: 32, textAlign: 'center', position: 'relative', overflow: 'hidden' }}><div style={{ position: 'absolute', inset: 0, backgroundImage: 'url(/images/home-2.jpg)', backgroundSize: 'cover', backgroundPosition: 'center', opacity: 0.06 }} />
          <svg width="80" height="80" viewBox="0 0 64 64" style={{ margin: '0 auto 16px', display: 'block' }}>
            <circle cx="32" cy="32" r="27" fill="none" stroke="var(--border)" strokeWidth="6" />
            <circle cx="32" cy="32" r="27" fill="none" stroke="var(--green)" strokeWidth="6" strokeDasharray={`${readiness.score * 1.696} 169.6`} strokeLinecap="round" transform="rotate(-90 32 32)" />
            <text x="32" y="36" textAnchor="middle" fontSize="15" fontWeight="bold" fill="currentColor">{readiness.score}</text>
          </svg>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 24 }}>
            <div><span style={{ fontSize: 13, opacity: 0.5 }}>Readiness</span><strong style={{ display: 'block', fontSize: 20, marginTop: 4 }}>{readiness.score}/100</strong></div>
            <div><span style={{ fontSize: 13, opacity: 0.5 }}>Max Budget</span><strong style={{ display: 'block', fontSize: 20, marginTop: 4 }}>{fmt(affordability?.max_property)}</strong></div>
            <div><span style={{ fontSize: 13, opacity: 0.5 }}>vs Median</span><strong style={{ display: 'block', fontSize: 20, marginTop: 4 }}>{Math.round((affordability?.max_property || 0) / (market.median_price || 1) * 100)}%</strong></div>
          </div>
        </div>

        {/* Signs you're ready */}
        <h2 style={{ fontSize: 22, fontWeight: 800, textAlign: 'center', margin: '0 0 16px' }}>Signs you're ready</h2>
        <div className="card" style={{ padding: 28, marginBottom: 32 }}>
          {readiness.signals?.map((s, i) => (
            <p key={i} style={{ fontSize: 14, opacity: 0.7, padding: '8px 0', borderBottom: i < (readiness.signals.length - 1) ? '1px solid var(--border)' : 'none' }}>{s.icon} {s.text}</p>
          ))}
        </div>

        {/* Next step */}
        <div className="card" style={{ padding: 28, textAlign: 'center' }}>
          <h2 style={{ fontSize: 22, fontWeight: 800, margin: '0 0 8px' }}>Next step</h2>
          <p style={{ fontSize: 14, opacity: 0.7, margin: '0 0 20px' }}>Let me analyse your spending to understand your lifestyle.</p>
          <button className="btn-primary" style={{ padding: '12px 28px', fontSize: 15, borderRadius: 24, fontWeight: 600 }} onClick={async () => { await runEvent('generate_life_profile'); await runEvent('pull_suburb_data'); await runEvent('pull_properties'); }} disabled={!!processing}>
            {processing ? 'Analysing...' : 'Build my dream home profile'}
          </button>
        </div>
      </div>
    );
  }

  // State 3: Full journey active
  const stages = journey?.stages || [];
  const propertyCount = state?.properties?.length || 0;
  const suburbCount = state?.suburbs?.length || 0;

  return (
    <div className="tab-content">
      {!dismissed.agent && (
        <div className="agent-bubble" style={{ marginBottom: 20, display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
          <p style={{ margin: 0, fontSize: 14 }}>"{journey?.agent_message || `Your profile is complete. I've found ${suburbCount} suburbs and ${propertyCount} properties that match your life.`}"</p>
          <button onClick={() => setDismissed({...dismissed, agent: true})} style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 16, color: 'var(--muted)', padding: '0 4px', flexShrink: 0 }}>×</button>
        </div>
      )}

      {/* Your position */}
      <h2 style={{ fontSize: 22, fontWeight: 800, textAlign: 'center', margin: '0 0 16px' }}>Your position</h2>
      <div className="card" style={{ padding: 28, marginBottom: 32, textAlign: 'center', position: 'relative', overflow: 'hidden' }}><div style={{ position: 'absolute', inset: 0, backgroundImage: 'url(/images/home-2.jpg)', backgroundSize: 'cover', backgroundPosition: 'center', opacity: 0.06 }} />
        <svg width="80" height="80" viewBox="0 0 64 64" style={{ margin: '0 auto 16px', display: 'block' }}>
          <circle cx="32" cy="32" r="27" fill="none" stroke="var(--border)" strokeWidth="6" />
          <circle cx="32" cy="32" r="27" fill="none" stroke="var(--green)" strokeWidth="6" strokeDasharray={`${readiness.score * 1.696} 169.6`} strokeLinecap="round" transform="rotate(-90 32 32)" />
          <text x="32" y="36" textAnchor="middle" fontSize="15" fontWeight="bold" fill="currentColor">{readiness.score}</text>
        </svg>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 24 }}>
          <div><span style={{ fontSize: 13, opacity: 0.5 }}>Max Budget</span><strong style={{ display: 'block', fontSize: 20, marginTop: 4 }}>{fmt(affordability?.max_property)}</strong></div>
          <div><span style={{ fontSize: 13, opacity: 0.5 }}>Suburbs Matched</span><strong style={{ display: 'block', fontSize: 20, marginTop: 4 }}>{suburbCount}</strong></div>
          <div><span style={{ fontSize: 13, opacity: 0.5 }}>Properties Found</span><strong style={{ display: 'block', fontSize: 20, marginTop: 4 }}>{propertyCount}</strong></div>
        </div>
      </div>

      {/* Help me find / How to improve */}
      {state?.gaps?.filter(g => !g.resolved).length > 0 ? (
        <>
          <h2 style={{ fontSize: 22, fontWeight: 800, textAlign: 'center', margin: '0 0 16px' }}>Help me find your dream home</h2>
          <div className="card" style={{ padding: 28, marginBottom: 32 }}>
            {state.gaps.filter(g => !g.resolved).slice(0, 3).map((g, i) => (
              <div key={i} style={{ padding: '10px 0', borderBottom: i < 2 ? '1px solid var(--border)' : 'none', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
                <p style={{ fontSize: 14, opacity: 0.7, margin: 0 }}>{g.question}</p>
                <button className="btn-outline" style={{ fontSize: 13, padding: '4px 12px', flexShrink: 0 }}
                  onClick={() => navigate('chat:' + g.question)}>→</button>
              </div>
            ))}
          </div>
        </>
      ) : (
        <>
          <h2 style={{ fontSize: 22, fontWeight: 800, textAlign: 'center', margin: '0 0 16px' }}>How to improve</h2>
          <div className="card" style={{ padding: 28, marginBottom: 32 }}>
            <p style={{ fontSize: 14, opacity: 0.7, padding: '8px 0', borderBottom: '1px solid var(--border)' }}>💡 +{fmt(Math.round((affordability?.savings || 0) * 0.05))} deposit → {fmt(Math.round((affordability?.savings || 0) * 0.05 * (config.terminology?.multiplier || 4.5)))} more power</p>
            <p style={{ fontSize: 14, opacity: 0.7, padding: '8px 0', borderBottom: '1px solid var(--border)' }}>💡 Reduce monthly spend → lower DTI, better rates</p>
            <p style={{ fontSize: 14, opacity: 0.7, padding: '8px 0' }}>💡 {schemes[0] || 'Check schemes for your region'}</p>
          </div>
        </>
      )}

      {/* My Progress */}
      <h2 style={{ fontSize: 22, fontWeight: 800, textAlign: 'center', margin: '0 0 16px' }}>My Progress</h2>
      <div className="journey-timeline">
        {stages.map((s, i) => (
          <div key={i} className={`journey-stage journey-stage--${s.status || 'future'}`}>
            <span className="journey-dot">{s.status === 'complete' ? '✓' : s.status === 'in_progress' ? '●' : '○'}</span>
            <div>
              <strong style={{ fontSize: 14 }}>{s.name}</strong>
              {s.detail && <span className="muted" style={{ fontSize: 13, marginLeft: 8 }}>{s.detail}</span>}
            </div>
          </div>
        ))}
      </div>

      <div className="btn-stack" style={{ marginTop: 24 }}>
        <button className="btn-primary full" onClick={() => navigate('dream')}>See my dream home brief</button>
        <button className="btn-outline full" onClick={() => navigate('explore')}>Discover homes</button>
      </div>
    </div>
  );
}
