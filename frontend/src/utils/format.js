/**
 * Format a numeric value as currency with locale separators.
 * Returns '—' for null/undefined values.
 *
 * @param {number|null} value - The amount to format
 * @param {string} currency - Currency symbol (e.g. '£', '$', 'A$')
 * @returns {string} Formatted string like "£321,700" or "—"
 */
export function formatCurrency(value, currency) {
  return value != null ? currency + Number(value).toLocaleString() : '—';
}
