/* ============================================================
   NEAT DESIGNS — STAFF DASHBOARD
   Behaviour layer for the Django templates.

   The reference UI shipped every table and chart as hardcoded data
   inside dashboard.js. Here the data comes from the server, so this
   file only does what the browser must do: shell toggles, toasts,
   confirm modals, and the product wizard's client-side helpers.
   Chart primitives live in charts.js.
   ============================================================ */

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const COLORS = {
  ink: '#171614',
  copper: '#b87961',
  copperLt: '#d5a58f',
  copperDk: '#81442e',
  green: '#347653',
  slate: '#5b6f7d',
  sand: '#d4ccc3',
  mute: '#b3a89e',
  red: '#b33b35'
};

/* ============================================================
   TOAST
   ============================================================ */
function toast(msg) {
  const host = $('#toastHost');
  if (!host) return;
  const node = document.createElement('div');
  node.className = 'toast';
  node.innerHTML =
    '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6L9 17l-5-5"/></svg><span></span>';
  node.querySelector('span').textContent = msg;
  host.appendChild(node);
  setTimeout(() => {
    node.style.opacity = '0';
    node.style.transform = 'translateY(8px)';
    setTimeout(() => node.remove(), 320);
  }, 2600);
}

window.dashToast = toast;

/* ============================================================
   CONFIRM MODAL
   A single dialog is included by base.html. Any form can ask for
   confirmation by adding data-confirm / data-confirm-title.
   ============================================================ */
const modal = {
  root: null,
  pending: null,

  open({ title, body, confirmLabel, tone, onConfirm }) {
    this.root = this.root || $('#dashModal');
    if (!this.root) return;
    $('#dashModalTitle').textContent = title || 'Confirm';
    $('#dashModalBody').textContent = body || '';
    const btn = $('#dashModalConfirm');
    btn.textContent = confirmLabel || 'Confirm';
    btn.className = 'btn btn--sm ' + (tone === 'danger' ? 'btn--danger' : 'btn--primary');
    this.pending = onConfirm || null;
    this.root.classList.add('is-open');
    this.root.setAttribute('aria-hidden', 'false');
    btn.focus();
  },

  close() {
    this.root = this.root || $('#dashModal');
    if (!this.root) return;
    this.root.classList.remove('is-open');
    this.root.setAttribute('aria-hidden', 'true');
    this.pending = null;
  },

  init() {
    const root = $('#dashModal');
    if (!root) return;

    root.addEventListener('click', (event) => {
      if (event.target.closest('[data-modal-close]')) this.close();
    });

    $('#dashModalConfirm').addEventListener('click', () => {
      const action = this.pending;
      this.close();
      if (action) action();
    });

    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && root.classList.contains('is-open')) this.close();
    });
  }
};

/* Forms carrying data-confirm open the dialog instead of submitting. */
function wireConfirms() {
  $$('form[data-confirm]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      if (form.dataset.confirmed === 'yes') return;
      event.preventDefault();
      modal.open({
        title: form.dataset.confirmTitle || 'Are you sure?',
        body: form.dataset.confirm,
        confirmLabel: form.dataset.confirmLabel || 'Confirm',
        tone: form.dataset.confirmTone || 'danger',
        onConfirm: () => {
          form.dataset.confirmed = 'yes';
          form.submit();
        }
      });
    });
  });

  $$('button[data-confirm-form]').forEach((button) => {
    button.addEventListener('click', () => {
      const form = document.getElementById(button.dataset.confirmForm);
      if (form) form.requestSubmit ? form.requestSubmit() : form.submit();
    });
  });
}

/* ============================================================
   SHELL — sidebar, flash dismissal, search shortcut
   ============================================================ */
function wireShell() {
  const side = $('#side');
  const backdrop = $('#sideBackdrop');
  const menu = $('#menuBtn');

  if (menu && side) {
    menu.addEventListener('click', () => {
      side.classList.toggle('is-open');
      if (backdrop) backdrop.classList.toggle('is-on', side.classList.contains('is-open'));
    });
  }
  if (backdrop) {
    backdrop.addEventListener('click', () => {
      side.classList.remove('is-open');
      backdrop.classList.remove('is-on');
    });
  }

  $$('.dash-flash__close').forEach((button) => {
    button.addEventListener('click', () => {
      const item = button.closest('.dash-flash__item');
      if (item) item.remove();
    });
  });

  const notif = $('#notifBtn');
  if (notif) {
    notif.addEventListener('click', () => {
      window.location.href = notif.dataset.href || '/dashboard/orders/?status=attention';
    });
  }

  document.addEventListener('keydown', (event) => {
    if (event.key === '/' && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)) {
      const search = $('.topbar__search input');
      if (search) {
        event.preventDefault();
        search.focus();
      }
    }
  });
}

/* ============================================================
   CHARTS
   Each page exposes its data through window.DASH_DATA, written by
   the template with json_script.
   ============================================================ */
function moneyTick(value, currency) {
  const symbol = { KES: 'KSh ', NGN: '\u20a6', ZAR: 'R', USD: '$' }[currency] || '';
  if (value >= 1000000) return symbol + (value / 1000000).toFixed(1) + 'M';
  if (value >= 1000) return symbol + Math.round(value / 1000) + 'k';
  return symbol + Math.round(value);
}

function sliceSeries(series, range) {
  const n = Math.min(range, series.labels.length);
  return {
    labels: series.labels.slice(-n),
    revenue: series.revenue.slice(-n),
    orders: series.orders.slice(-n)
  };
}

function drawRevenueChart(container, series, range, currency) {
  if (!container) return;
  const slice = sliceSeries(series, range);
  areaChart(
    container,
    slice.labels,
    [{ data: slice.revenue, color: COLORS.ink, fill: true, width: 2.6 }],
    { height: 252, fmt: (v) => moneyTick(v, currency) }
  );
}

function drawComboChart(container, series, range, currency) {
  if (!container) return;
  const slice = sliceSeries(series, range);
  const peak = Math.max(...slice.orders, 1);
  // Orders are a much smaller number than revenue; scale them onto the
  // same axis so both lines are readable, the way the reference did.
  const scaled = slice.orders.map((v) => (v / peak) * Math.max(...slice.revenue, 1) * 0.85);
  areaChart(
    container,
    slice.labels,
    [
      { data: slice.revenue, color: COLORS.ink, fill: true, width: 2.4 },
      { data: scaled, color: COLORS.copper, width: 2, dots: true }
    ],
    { height: 268, fmt: (v) => moneyTick(v, currency) }
  );
}

function drawDonut(container, legend, items, opts = {}) {
  if (!container || !items || !items.length) return;
  donut(container, items, {
    size: 148,
    center: opts.center || '',
    sub: opts.sub || ''
  });
  if (legend) {
    legend.innerHTML = items
      .map(
        (item) => `
      <div class="legend__row">
        <span class="legend__sw" style="background:${item.color}"></span>
        <span>${escapeHtml(item.name)}</span>
        <b>${item.pct}%</b>
      </div>`
      )
      .join('');
  }
}

function escapeHtml(value) {
  return String(value == null ? '' : value).replace(
    /[&<>"']/g,
    (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch])
  );
}

function wireSegmented(seg, redraw) {
  if (!seg) return;
  seg.addEventListener('click', (event) => {
    const button = event.target.closest('button[data-range]');
    if (!button) return;
    $$('button', seg).forEach((b) => b.classList.remove('is-active'));
    button.classList.add('is-active');
    redraw(Number(button.dataset.range));
  });
}

function initCharts() {
  const data = window.DASH_DATA || {};

  if (data.sparks) {
    $$('[data-spark]').forEach((svg, index) => {
      const values = data.sparks[index];
      if (Array.isArray(values) && values.length) svg.dataset.spark = values.join(',');
    });
  }
  if (typeof renderSparks === 'function') renderSparks();

  if (data.series) {
    const currency = data.currency || 'KES';
    const rev = $('#revChart');
    if (rev) {
      drawRevenueChart(rev, data.series, 12, currency);
      wireSegmented($('#chartSeg'), (range) => drawRevenueChart(rev, data.series, range, currency));
    }

    const combo = $('#comboChart');
    if (combo) {
      drawComboChart(combo, data.series, 12, currency);
      wireSegmented($('#anSeg'), (range) => drawComboChart(combo, data.series, range, currency));
    }
  }

  if (data.categories) {
    drawDonut($('#catDonut'), $('#catLegend'), data.categories, {
      center: data.category_center || '',
      sub: 'This month'
    });
  }

  if (data.funnel && $('#funnel') && typeof funnel === 'function') {
    funnel(
      $('#funnel'),
      data.funnel.map((step) => ({ label: step.label, v: step.value }))
    );
  }

  let timer;
  window.addEventListener('resize', () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (data.series && $('#revChart')) {
        const active = $('#chartSeg button.is-active');
        drawRevenueChart($('#revChart'), data.series, Number(active?.dataset.range || 12), data.currency || 'KES');
      }
      if (data.series && $('#comboChart')) {
        const active = $('#anSeg button.is-active');
        drawComboChart($('#comboChart'), data.series, Number(active?.dataset.range || 12), data.currency || 'KES');
      }
    }, 180);
  });
}

/* ============================================================
   PRODUCT WIZARD — step 1 live slug preview
   ============================================================ */
function wireProductForm() {
  const name = $('#id_name');
  const slugOut = $('#slugPreview');
  if (!name || !slugOut) return;
  const update = () => {
    const slug = name.value
      .toLowerCase()
      .normalize('NFKD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '');
    slugOut.textContent = slug ? '/shop/product/' + slug + '/' : '\u2014';
  };
  name.addEventListener('input', update);
  update();
}

/* ============================================================
   PRODUCT WIZARD — step 3 image picker
   ============================================================ */
function wireImagePicker() {
  const input = $('[data-image-input]');
  const preview = $('#previewRow');
  const dropzone = $('#dropzone');
  if (!input || !preview) return;

  const render = () => {
    preview.innerHTML = '';
    const files = Array.from(input.files || []);
    files.forEach((file) => {
      const chip = document.createElement('div');
      chip.className = 'preview-chip';
      const img = document.createElement('img');
      img.alt = file.name;
      img.src = URL.createObjectURL(file);
      const label = document.createElement('span');
      label.textContent = file.name;
      chip.appendChild(img);
      chip.appendChild(label);
      preview.appendChild(chip);
    });
    const note = $('#uploadCount');
    if (note) note.textContent = files.length ? files.length + ' selected' : '';
  };

  input.addEventListener('change', render);

  if (dropzone) {
    ['dragenter', 'dragover'].forEach((type) =>
      dropzone.addEventListener(type, (event) => {
        event.preventDefault();
        dropzone.classList.add('is-over');
      })
    );
    ['dragleave', 'drop'].forEach((type) =>
      dropzone.addEventListener(type, (event) => {
        event.preventDefault();
        dropzone.classList.remove('is-over');
      })
    );
    dropzone.addEventListener('drop', (event) => {
      if (event.dataTransfer && event.dataTransfer.files.length) {
        input.files = event.dataTransfer.files;
        render();
      }
    });
    dropzone.addEventListener('click', (event) => {
      if (!event.target.closest('button')) input.click();
    });
  }
}

/* ============================================================
   PRODUCT WIZARD — step 4 options & variants
   ============================================================ */
function wireOptionsStep() {
  /* Ticking an option reveals its value chips. */
  $$('[data-option-toggle]').forEach((checkbox) => {
    const card = checkbox.closest('.option-card');
    if (!card) return;
    const sync = () => card.classList.toggle('is-on', checkbox.checked);
    checkbox.addEventListener('change', sync);
    sync();
  });

  /* "New option value" — preview the values an option already has. */
  const valueSelect = $('#id_option');
  const valuesPreview = $('#optionValuesPreview');
  if (valueSelect && valuesPreview) {
    let map = {};
    try {
      const node = $('#option-values-map');
      map = node ? JSON.parse(node.textContent) : {};
    } catch (err) {
      map = {};
    }
    const renderPreview = () => {
      const values = map[valueSelect.value];
      if (!valueSelect.value || !values) {
        valuesPreview.innerHTML =
          '<span class="small muted">Pick an option to see its current values.</span>';
        return;
      }
      if (!values.length) {
        valuesPreview.innerHTML = '<span class="small muted">This option has no values yet.</span>';
        return;
      }
      valuesPreview.innerHTML = values
        .map((value) => '<span class="value-chip is-static">' + escapeHtml(value) + '</span>')
        .join('');
    };
    valueSelect.addEventListener('change', renderPreview);
    renderPreview();
  }

  /* Variant image pickers — show a hint + the chosen file name. */
  $$('[data-variant-image]').forEach((input) => {
    const cell = input.closest('.variant-image');
    const label = cell ? cell.querySelector('[data-image-label]') : null;
    input.addEventListener('change', () => {
      if (label) {
        const file = input.files && input.files[0];
        label.textContent = file ? file.name : 'Add image';
        const pick = input.closest('.variant-image__pick');
        if (pick) pick.classList.toggle('is-dirty', Boolean(file));
      }
    });
  });

  /* "Select all" helpers inside an option card. */
  $$('[data-select-all]').forEach((button) => {
    button.addEventListener('click', () => {
      const card = button.closest('.option-card');
      const boxes = $$('input[type="checkbox"][data-value]', card);
      const allOn = boxes.every((box) => box.checked);
      boxes.forEach((box) => (box.checked = !allOn));
      button.textContent = allOn ? 'Select all' : 'Clear all';
    });
  });

  /* Bulk-fill every SKU row with a stock number or price. */
  const bulkStock = $('#bulkStock');
  if (bulkStock) {
    $('#applyBulkStock')?.addEventListener('click', () => {
      const value = bulkStock.value || '0';
      $$('input[data-stock]').forEach((input) => {
        if (!input.value || input.value === '0') input.value = value;
      });
      toast('Stock applied to empty rows.');
    });
  }

  /* Live count of rows that will actually be created. */
  const rows = $$('input[data-sku]');
  const counter = $('#variantCount');
  const syncCount = () => {
    if (!counter) return;
    const filled = rows.filter((input) => input.value.trim()).length;
    counter.textContent = filled + ' of ' + rows.length + ' rows have a SKU';
  };
  rows.forEach((input) => input.addEventListener('input', syncCount));
  syncCount();
}

/* ============================================================
   ORDERS — client-side filtering mirrors the server but avoids a
   round trip while typing.
   ============================================================ */
function wireOrderTable() {
  const search = $('#orderSearch');
  const sort = $('#orderSort');
  const body = $('#ordersBody');
  if (!body) return;

  const applySearch = () => {
    const q = (search?.value || '').trim().toLowerCase();
    let shown = 0;
    $$('tr[data-row]', body).forEach((row) => {
      const haystack = row.dataset.search || '';
      const match = !q || haystack.includes(q);
      row.style.display = match ? '' : 'none';
      if (match) shown += 1;
    });
    const note = $('#ordersCount');
    if (note && q) note.textContent = shown + ' matching order(s)';
  };

  if (search) search.addEventListener('input', applySearch);

  if (sort) {
    sort.addEventListener('change', () => {
      const value = sort.value;
      const rows = $$('tr[data-row]', body);
      rows.sort((a, b) => {
        const ta = Number(a.dataset.total || 0);
        const tb = Number(b.dataset.total || 0);
        const da = Number(a.dataset.ts || 0);
        const db = Number(b.dataset.ts || 0);
        if (value === 'high') return tb - ta;
        if (value === 'low') return ta - tb;
        if (value === 'old') return da - db;
        return db - da;
      });
      rows.forEach((row) => body.appendChild(row));
    });
  }
}

/* ============================================================
   CUSTOMERS — same pattern as orders
   ============================================================ */
function wireCustomerGrid() {
  const search = $('#custSearch');
  const filter = $('#custFilter');
  const grid = $('#customerGrid');
  if (!grid) return;

  const apply = () => {
    const q = (search?.value || '').trim().toLowerCase();
    const segment = filter?.value || 'all';
    let shown = 0;
    $$('[data-card]', grid).forEach((card) => {
      const matchQuery = !q || (card.dataset.search || '').includes(q);
      const matchSegment = segment === 'all' || card.dataset.segment === segment;
      const visible = matchQuery && matchSegment;
      card.style.display = visible ? '' : 'none';
      if (visible) shown += 1;
    });
    const empty = $('#customerEmpty');
    if (empty) empty.style.display = shown ? 'none' : '';
    const note = $('#customerCount');
    if (note) note.textContent = shown + ' shown';
  };

  if (search) search.addEventListener('input', apply);
  if (filter) filter.addEventListener('change', apply);
}

/* ============================================================
   REVIEWS — reply button has no backend yet, so it only reports.
   ============================================================ */
function wireReviewReply() {
  $$('[data-reply]').forEach((button) => {
    button.addEventListener('click', () => {
      toast('Replying to reviews is not connected to the backend yet.');
    });
  });
}

/* ============================================================
   INIT
   ============================================================ */
document.addEventListener('DOMContentLoaded', () => {
  wireShell();
  modal.init();
  wireConfirms();
  initCharts();
  wireProductForm();
  wireImagePicker();
  wireOptionsStep();
  wireOrderTable();
  wireCustomerGrid();
  wireReviewReply();
});
