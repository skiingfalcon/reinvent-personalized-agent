/**
 * ValuationPanel.jsx — what the registered valuation partner said about one property
 *
 * WHY IT IS A PANEL AND NOT A LINE OF TEXT:
 *   Module 2 ends by re-pointing the Gateway's `valuation` target from Domuval to Valtrove.
 *   That is a control-plane change with no code deploy, and the only way a participant can see
 *   it land is if the app renders enough of the partner's answer to tell two partners apart.
 *   A single muted line showing the figure could not: both providers return a number.
 *
 *   So this shows the four things that actually differ between providers:
 *     source      — who answered (the headline of the swap)
 *     figure      — Domuval anchors on asking; Valtrove values off comparables
 *     delta       — and so Valtrove can land ABOVE asking, which Domuval never does
 *     confidence  — constant for Domuval, a function of comparable count for Valtrove
 *     basis       — the provider's own words for its method
 *
 * PROPS: the property object from GET /state, which carries valuation, valuation_confidence,
 * valuation_source and valuation_basis once the get_valuations event has run. Renders nothing
 * before then — an unvalued property card should look untouched.
 */
import { formatCurrency } from '../utils/format';

const CONFIDENCE_CLASS = {
  High: 'high',
  Medium: 'medium',
  Low: 'low',
};

export default function ValuationPanel({ property, currency }) {
  const { valuation, valuation_confidence: confidence, valuation_source: source, valuation_basis: basis } = property;
  if (!valuation) return null;

  const fmt = (v) => formatCurrency(v, currency);
  const delta = valuation - property.price;
  // Above asking is good news for a buyer (the property appraises for more than the ask),
  // below asking is a warning that they would be paying over the odds. Hence green/red.
  const direction = delta > 0 ? 'over' : delta < 0 ? 'under' : 'level';

  return (
    <div className="valuation-panel">
      <div className="valuation-head">
        <span className="valuation-label">Independent valuation</span>
        <span className="valuation-source">{source}</span>
      </div>
      <div className="valuation-figure">
        <strong>{fmt(valuation)}</strong>
        <span className={`valuation-delta valuation-delta--${direction}`}>
          {direction === 'level'
            ? 'matches the asking price'
            : `${fmt(Math.abs(delta))} ${direction === 'over' ? 'above' : 'below'} asking`}
        </span>
      </div>
      <p className="valuation-basis">
        <span className={`valuation-confidence valuation-confidence--${CONFIDENCE_CLASS[confidence] || 'low'}`}>
          {confidence}
        </span>
        {basis && <span className="valuation-method">{basis}</span>}
      </p>
    </div>
  );
}
