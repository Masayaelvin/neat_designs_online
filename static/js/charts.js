/* ============================================================
   NEAT DESIGNS — hand-built SVG charts
   Extracted from the reference dashboard.js. No dependencies.
   ============================================================ */

/* ============================================================
   SVG CHART HELPERS
   ============================================================ */
const SVG_NS = 'http://www.w3.org/2000/svg';
function el(tag, attrs = {}, parent = null) {
  const n = document.createElementNS(SVG_NS, tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(n);
  return n;
}

function smoothPath(pts) {
  if (pts.length < 2) return '';
  let d = `M${pts[0][0]},${pts[0][1]}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i === 0 ? 0 : i - 1], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
    const c1x = p1[0] + (p2[0] - p0[0]) / 6, c1y = p1[1] + (p2[1] - p0[1]) / 6;
    const c2x = p2[0] - (p3[0] - p1[0]) / 6, c2y = p2[1] - (p3[1] - p1[1]) / 6;
    d += ` C${c1x},${c1y} ${c2x},${c2y} ${p2[0]},${p2[1]}`;
  }
  return d;
}

/* ---------- Area / line chart ---------- */
function areaChart(container, labels, series, opts = {}) {
  container.innerHTML = '';
  const W = container.clientWidth || 660;
  const H = opts.height || 250;
  const P = { t: 16, r: 14, b: 30, l: 46 };
  const iw = W - P.l - P.r, ih = H - P.t - P.b;

  const all = series.flatMap(s => s.data);
  const max = Math.max(...all, 1) * 1.12;
  const min = 0;
  const x = i => P.l + (labels.length === 1 ? iw / 2 : (i / (labels.length - 1)) * iw);
  const y = v => P.t + ih - ((v - min) / (max - min)) * ih;

  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, width: '100%', height: H, role: 'img' }, container);

  // Gridlines
  const ticks = 4;
  for (let i = 0; i <= ticks; i++) {
    const val = (max / ticks) * i;
    const yy = y(val);
    el('line', { x1: P.l, y1: yy, x2: W - P.r, y2: yy, stroke: '#e8e1da', 'stroke-width': 1 }, svg);
    el('text', { x: P.l - 10, y: yy + 4, 'text-anchor': 'end', 'font-size': 10.5, fill: '#8d8177', 'font-family': 'Arial, sans-serif' }, svg)
      .textContent = opts.fmt ? opts.fmt(val) : Math.round(val);
  }

  // X labels
  labels.forEach((l, i) => {
    if (labels.length > 8 && i % 2) return;
    el('text', { x: x(i), y: H - 9, 'text-anchor': 'middle', 'font-size': 11, fill: '#8d8177', 'font-family': 'Arial, sans-serif' }, svg)
      .textContent = l;
  });

  series.forEach((s) => {
    const pts = s.data.map((v, i) => [x(i), y(v)]);
    const d = smoothPath(pts);

    if (s.fill) {
      const gid = 'g' + Math.random().toString(36).slice(2, 8);
      const defs = el('defs', {}, svg);
      const lg = el('linearGradient', { id: gid, x1: '0', y1: '0', x2: '0', y2: '1' }, defs);
      el('stop', { offset: '0%', 'stop-color': s.color, 'stop-opacity': .26 }, lg);
      el('stop', { offset: '100%', 'stop-color': s.color, 'stop-opacity': 0 }, lg);
      el('path', { d: `${d} L${x(labels.length - 1)},${P.t + ih} L${x(0)},${P.t + ih} Z`, fill: `url(#${gid})` }, svg);
    }

    el('path', { d, fill: 'none', stroke: s.color, 'stroke-width': s.width || 2.4, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, svg);

    if (s.dots) {
      pts.forEach((p, i) => {
        el('circle', { cx: p[0], cy: p[1], r: 3.6, fill: '#fff', stroke: s.color, 'stroke-width': 2 }, svg);
      });
    }
  });

  // Hover targets
  const hover = el('g', {}, svg);
  const vline = el('line', { x1: 0, y1: P.t, x2: 0, y2: P.t + ih, stroke: '#d4ccc3', 'stroke-width': 1, 'stroke-dasharray': '3 3', opacity: 0 }, hover);

  labels.forEach((l, i) => {
    const rect = el('rect', { x: x(i) - iw / (labels.length * 2) - 4, y: P.t, width: iw / labels.length + 8, height: ih, fill: 'transparent', style: 'cursor:pointer' }, hover);
    rect.addEventListener('mouseenter', () => {
      vline.setAttribute('x1', x(i)); vline.setAttribute('x2', x(i)); vline.setAttribute('opacity', 1);
      if (opts.onHover) opts.onHover(i, l);
    });
    rect.addEventListener('mouseleave', () => { vline.setAttribute('opacity', 0); if (opts.onHover) opts.onHover(null); });
  });
}

/* ---------- Donut ---------- */
function donut(container, items, opts = {}) {
  container.innerHTML = '';
  const size = opts.size || 150;
  const r = size / 2 - 13;
  const cx = size / 2, cy = size / 2;
  const circ = 2 * Math.PI * r;
  const total = items.reduce((s, i) => s + i.value, 0);

  const svg = el('svg', { viewBox: `0 0 ${size} ${size}`, width: size, height: size }, container);
  el('circle', { cx, cy, r, fill: 'none', stroke: '#f1ede8', 'stroke-width': 15 }, svg);

  let offset = 0;
  items.forEach(it => {
    const frac = it.value / total;
    const len = frac * circ;
    const seg = el('circle', {
      cx, cy, r, fill: 'none', stroke: it.color, 'stroke-width': 15,
      'stroke-dasharray': `${len - 3} ${circ - len + 3}`,
      'stroke-dashoffset': -offset,
      transform: `rotate(-90 ${cx} ${cy})`,
      style: 'transition:stroke-dasharray .8s cubic-bezier(.16,1,.3,1)'
    }, svg);
    seg.addEventListener('mouseenter', () => seg.setAttribute('stroke-width', 18));
    seg.addEventListener('mouseleave', () => seg.setAttribute('stroke-width', 15));
    offset += len;
  });

  if (opts.center) {
    el('text', { x: cx, y: cy - 2, 'text-anchor': 'middle', 'font-size': 19, 'font-family': 'Georgia, serif', 'font-weight': 400, fill: '#171614' }, svg)
      .textContent = opts.center;
    el('text', { x: cx, y: cy + 15, 'text-anchor': 'middle', 'font-size': 10, 'font-family': 'Arial, sans-serif', fill: '#8d8177', 'letter-spacing': '.08em' }, svg)
      .textContent = (opts.sub || '').toUpperCase();
  }
}

/* ---------- Funnel ---------- */
function funnel(container, steps) {
  container.innerHTML = '';
  const max = steps[0].v;
  steps.forEach((s, i) => {
    const w = (s.v / max) * 100;
    const row = document.createElement('div');
    row.style.cssText = 'margin-bottom:16px';
    row.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:7px">
        <span style="font-size:13.5px;font-weight:600;color:var(--color-text)">${s.label}</span>
        <span style="font-size:13px;color:var(--color-secondary);font-variant-numeric:tabular-nums">
          <b style="color:var(--color-text)">${s.v.toLocaleString('en-ZA')}</b>
          <span class="muted">· ${(s.v / max * 100).toFixed(1)}%</span>
        </span>
      </div>
      <div style="height:26px;background:var(--color-surface-muted);border-radius:6px;overflow:hidden">
        <div style="height:100%;width:${w}%;border-radius:6px;background:linear-gradient(90deg, ${COLORS.ink}, ${COLORS.copper});transition:width .9s cubic-bezier(.16,1,.3,1)"></div>
      </div>`;
    container.appendChild(row);
  });
}

/* ---------- Sparklines ---------- */
function renderSparks() {
  $$('[data-spark]').forEach(svg => {
    const vals = svg.dataset.spark.split(',').map(Number);
    const W = 200, H = 30;
    const max = Math.max(...vals), min = Math.min(...vals);
    const pts = vals.map((v, i) => [i / (vals.length - 1) * W, H - 3 - ((v - min) / (max - min)) * (H - 8)]);
    svg.innerHTML = '';
    const d = smoothPath(pts);
    const defs = el('defs', {}, svg);
    const lg = el('linearGradient', { id: 'sp' + Math.random().toString(36).slice(2, 7), x1: '0', y1: '0', x2: '0', y2: '1' }, defs);
    el('stop', { offset: '0%', 'stop-color': COLORS.copper, 'stop-opacity': .3 }, lg);
    el('stop', { offset: '100%', 'stop-color': COLORS.copper, 'stop-opacity': 0 }, lg);
    const gid = lg.id;
    el('path', { d: `${d} L${W},${H} L0,${H} Z`, fill: `url(#${gid})` }, svg);
    el('path', { d, fill: 'none', stroke: COLORS.copper, 'stroke-width': 1.8, 'stroke-linecap': 'round' }, svg);
  });
}
