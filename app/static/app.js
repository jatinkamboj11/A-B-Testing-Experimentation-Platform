/* Shared helpers + the CI number-line renderer (the signature visual:
   the 95% confidence interval drawn against zero, so you can SEE
   significance - the band clearing zero - instead of trusting a p-value). */

const fmt = new Intl.NumberFormat("en-US");
const num = (v) => fmt.format(Math.round(v));
const pct = (v, d = 2) => (100 * v).toFixed(d) + "%";

async function getJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url} -> ${r.status}`);
  return r.json();
}
async function postJSON(url, body) {
  const r = await fetch(url, { method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}) });
  const d = await r.json();
  if (!r.ok) throw new Error(d.detail ? JSON.stringify(d.detail) : r.status);
  return d;
}

/* Render the CI band for (treatment - control) against the zero line. */
function renderCILine(el, ciLow, ciHigh, diff) {
  const pad = 0.25; // fraction of range as padding
  let lo = Math.min(ciLow, 0), hi = Math.max(ciHigh, 0);
  const range = (hi - lo) || 1e-9;
  lo -= range * pad; hi += range * pad;
  const X = (v) => ((v - lo) / (hi - lo) * 100).toFixed(2) + "%";
  el.innerHTML = `
    <div class="axis"></div>
    <div class="zero" style="left:${X(0)}"></div>
    <div class="zero-label" style="left:${X(0)}">0 (no effect)</div>
    <div class="band" style="left:${X(ciLow)}; width:calc(${X(ciHigh)} - ${X(ciLow)})"></div>
    <div class="point" style="left:${X(diff)}"></div>
    <div class="end-label" style="left:${X(ciLow)}">${pct(ciLow)}</div>
    <div class="end-label" style="left:${X(ciHigh)}">${pct(ciHigh)}</div>`;
}
