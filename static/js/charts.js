/**
 * charts.js — Dashboard and report chart initialisation
 * Uses Chart.js 4.x loaded from CDN
 */

Chart.defaults.font.family = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif";
Chart.defaults.font.size   = 12;
Chart.defaults.color       = '#64748b';

const COLORS = {
  green:  '#22c55e',
  greenD: '#16a34a',
  red:    '#ef4444',
  amber:  '#f59e0b',
  blue:   '#3b82f6',
  purple: '#8b5cf6',
  teal:   '#14b8a6',
  gridLine: 'rgba(0,0,0,.05)',
};

const PALETTE = [COLORS.green, COLORS.blue, COLORS.amber, COLORS.red, COLORS.purple, COLORS.teal];

async function initDashboardCharts() {
  // ── Cash Flow Chart ─────────────────────────────────────────────
  const cfEl = document.getElementById('chart-cashflow');
  if (cfEl) {
    try {
      const res  = await fetch('/api/cash-flow');
      const data = await res.json();
      new Chart(cfEl, {
        type: 'bar',
        data: {
          labels: data.labels.map(m => {
            const [y, mo] = m.split('-');
            return new Date(y, mo - 1).toLocaleString('default', {month:'short', year:'2-digit'});
          }),
          datasets: [
            {
              label: 'Income',
              data: data.income,
              backgroundColor: 'rgba(34,197,94,.75)',
              borderColor: COLORS.green,
              borderWidth: 1,
              borderRadius: 4,
            },
            {
              label: 'Expenses',
              data: data.expenses,
              backgroundColor: 'rgba(239,68,68,.65)',
              borderColor: COLORS.red,
              borderWidth: 1,
              borderRadius: 4,
            },
          ],
        },
        options: {
          responsive: true,
          plugins: {
            legend: { position: 'top' },
            tooltip: {
              callbacks: {
                label: ctx => ` Rs. ${Math.round(ctx.raw).toLocaleString('en-IN')}`,
              },
            },
          },
          scales: {
            x: { grid: { display: false } },
            y: {
              grid: { color: COLORS.gridLine },
              ticks: { callback: v => 'Rs. ' + (v >= 1000 ? (v/1000).toFixed(0)+'k' : v) },
            },
          },
        },
      });
    } catch(e) { console.warn('Cash flow chart: no data yet'); }
  }

  // ── Top Products Chart ──────────────────────────────────────────
  const tpEl = document.getElementById('chart-top-products');
  if (tpEl) {
    try {
      const res  = await fetch('/api/top-products');
      const data = await res.json();
      if (data.length === 0) {
        tpEl.parentElement.innerHTML += '<p class="text-muted" style="font-size:.82rem;padding:12px">No sales this month yet.</p>';
      } else {
        new Chart(tpEl, {
          type: 'bar',
          data: {
            labels: data.map(d => d.name),
            datasets: [{
              label: 'Revenue (Rs.)',
              data: data.map(d => d.revenue),
              backgroundColor: PALETTE.slice(0, data.length),
              borderRadius: 5,
            }],
          },
          options: {
            indexAxis: 'y',
            responsive: true,
            plugins: {
              legend: { display: false },
              tooltip: { callbacks: { label: ctx => ` Rs. ${Math.round(ctx.raw).toLocaleString('en-IN')}` } },
            },
            scales: {
              x: {
                grid: { color: COLORS.gridLine },
                ticks: { callback: v => 'Rs. ' + (v >= 1000 ? (v/1000).toFixed(0)+'k' : v) },
              },
              y: { grid: { display: false } },
            },
          },
        });
      }
    } catch(e) { console.warn('Top products chart: no data yet'); }
  }

  // ── Loss Pie Chart ──────────────────────────────────────────────
  const lossEl = document.getElementById('chart-loss');
  if (lossEl) {
    try {
      const res  = await fetch('/api/loss-chart');
      const data = await res.json();
      if (data.length === 0) {
        lossEl.parentElement.innerHTML += '<p class="text-muted" style="font-size:.82rem;padding:12px">No losses this month.</p>';
      } else {
        new Chart(lossEl, {
          type: 'doughnut',
          data: {
            labels: data.map(d => d.name),
            datasets: [{
              data: data.map(d => d.value),
              backgroundColor: [COLORS.red, COLORS.amber, COLORS.blue, COLORS.purple, COLORS.teal],
              borderWidth: 2,
              borderColor: '#fff',
            }],
          },
          options: {
            responsive: true,
            plugins: {
              legend: { position: 'bottom', labels: { boxWidth: 12, padding: 12 } },
              tooltip: { callbacks: { label: ctx => ` Rs. ${Math.round(ctx.raw).toLocaleString('en-IN')}` } },
            },
          },
        });
      }
    } catch(e) { console.warn('Loss chart: no data yet'); }
  }
}
