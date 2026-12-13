/**
 * bs-datepicker.js — Nepali Bikram Sambat calendar picker
 *
 * Replaces every <input type="date"> with a BS-native date picker when
 * USE_BS_CALENDAR is true.  The native input is kept hidden and always
 * holds the AD ISO value so forms submit correctly.
 *
 * Requires NepaliCal from bs-utils.js (must be loaded first).
 *
 * Public API:
 *   BsPicker.init()         — call once on DOMContentLoaded
 *   BsPicker.attach(input)  — attach picker to a specific input later
 */
const BsPicker = (() => {
  'use strict';

  let popup       = null;  // single shared popup element (reused)
  let activeInput = null;  // the hidden <input type=date> currently open
  let viewYear    = 2083;
  let viewMonth   = 1;     // 1–12

  // ── Build the popup DOM once ────────────────────────────────────────────────

  function buildPopup() {
    const el = document.createElement('div');
    el.id = 'bsp-popup';
    el.setAttribute('role', 'dialog');
    el.setAttribute('aria-label', 'Nepali BS Date Picker');
    el.innerHTML = `
      <div class="bsp-head">
        <button type="button" class="bsp-nav" id="bsp-py" title="Previous year">«</button>
        <button type="button" class="bsp-nav" id="bsp-pm" title="Previous month">‹</button>
        <span class="bsp-title" id="bsp-title"></span>
        <button type="button" class="bsp-nav" id="bsp-nm" title="Next month">›</button>
        <button type="button" class="bsp-nav" id="bsp-ny" title="Next year">»</button>
      </div>
      <div class="bsp-dow">
        <span>Su</span><span>Mo</span><span>Tu</span><span>We</span>
        <span>Th</span><span>Fr</span><span>Sa</span>
      </div>
      <div class="bsp-grid" id="bsp-grid"></div>
      <div class="bsp-foot">
        <button type="button" class="bsp-today-btn" id="bsp-goToday">Today</button>
      </div>`;
    document.body.appendChild(el);
    return el;
  }

  // ── Render the grid for the current viewYear / viewMonth ───────────────────

  function render() {
    const yr = NepaliCal.BS_DATA[viewYear];
    if (!yr) return;

    const daysInMonth = yr[viewMonth - 1];

    // Which weekday does the 1st fall on?
    const firstAdIso = NepaliCal.bsToAD(viewYear, viewMonth, 1);
    const firstDow   = firstAdIso
      ? new Date(firstAdIso + 'T00:00:00Z').getUTCDay()   // 0 = Sun
      : 0;

    // Currently selected date in BS (from active input)
    let selY = null, selM = null, selD = null;
    if (activeInput && activeInput.value) {
      const bs = NepaliCal.adToBS(activeInput.value);
      if (bs) { selY = bs.year; selM = bs.month; selD = bs.day; }
    }

    // Today in BS
    const todayBs = NepaliCal.adToBS(new Date().toISOString().split('T')[0]);

    // Header label
    document.getElementById('bsp-title').textContent =
      `${NepaliCal.MONTHS_EN[viewMonth - 1]} ${viewYear} BS`;

    // Fill day grid
    const grid = document.getElementById('bsp-grid');
    grid.innerHTML = '';

    // Leading blank cells so day 1 lands on the right column
    for (let i = 0; i < firstDow; i++) {
      const blank = document.createElement('span');
      blank.className = 'bsp-cell bsp-empty';
      grid.appendChild(blank);
    }

    for (let day = 1; day <= daysInMonth; day++) {
      const btn = document.createElement('button');
      btn.type      = 'button';
      btn.className = 'bsp-cell bsp-day';
      btn.textContent = day;

      if (selY === viewYear && selM === viewMonth && selD === day)
        btn.classList.add('bsp-sel');    // currently selected
      if (todayBs && todayBs.year === viewYear && todayBs.month === viewMonth && todayBs.day === day)
        btn.classList.add('bsp-today'); // today highlight

      const d = day;  // capture for closure
      btn.addEventListener('click', () => pick(d));
      grid.appendChild(btn);
    }
  }

  // ── User clicks a day ──────────────────────────────────────────────────────

  function pick(day) {
    if (!activeInput) return;
    const adIso = NepaliCal.bsToAD(viewYear, viewMonth, day);
    if (!adIso) return;

    // Write the AD value into the real (hidden) input
    activeInput.value = adIso;

    // Fire events so inline onchange / oninput handlers run
    activeInput.dispatchEvent(new Event('input',  { bubbles: true }));
    activeInput.dispatchEvent(new Event('change', { bubbles: true }));

    closePopup();
  }

  // ── Open / position / close popup ─────────────────────────────────────────

  function openPopup(nativeInput) {
    activeInput = nativeInput;

    // Start the calendar view at the input's current BS date, or today
    const refIso = nativeInput.value || new Date().toISOString().split('T')[0];
    const bs = NepaliCal.adToBS(refIso);
    if (bs) { viewYear = bs.year; viewMonth = bs.month; }

    render();
    popup.classList.add('bsp-open');

    // Position below the fake button
    const wrap   = nativeInput.closest('.bs-picker-wrap') || nativeInput.parentElement;
    const fake   = wrap ? wrap.querySelector('.bsp-fake') : null;
    const anchor = fake || wrap || nativeInput;
    const rect   = anchor.getBoundingClientRect();
    const sY     = window.scrollY || 0;
    const sX     = window.scrollX || 0;

    popup.style.top  = (rect.bottom + sY + 4) + 'px';
    popup.style.left = (rect.left   + sX)     + 'px';

    // Clamp to viewport right edge
    requestAnimationFrame(() => {
      const pw = popup.offsetWidth;
      const vw = window.innerWidth;
      if (parseFloat(popup.style.left) + pw > vw - 8)
        popup.style.left = Math.max(8, sX + vw - pw - 8) + 'px';
    });
  }

  function closePopup() {
    popup.classList.remove('bsp-open');
    activeInput = null;
  }

  // ── Wire up one <input type=date> ─────────────────────────────────────────

  function attach(inp) {
    if (inp._bsPicker) return;   // already wired
    inp._bsPicker = true;

    // Remove old badge hint if the previous (hint-only) approach left one
    if (inp._bsHint) { inp._bsHint.remove(); inp._bsHint = null; }

    // Hide the native date input (keep it in the DOM so FormData still works)
    inp.classList.add('bsp-native-hidden');

    // Wrap in a container div for positioning
    if (!inp.closest('.bs-picker-wrap')) {
      const wrap = document.createElement('div');
      wrap.className = 'bs-picker-wrap';
      inp.parentNode.insertBefore(wrap, inp);
      wrap.appendChild(inp);
    }
    const wrap = inp.closest('.bs-picker-wrap');

    // Create the visible fake "button" that shows the selected BS date
    const fake = document.createElement('div');
    fake.className = 'bsp-fake';
    fake.setAttribute('tabindex', '0');
    fake.setAttribute('role', 'button');
    fake.setAttribute('aria-haspopup', 'true');
    wrap.appendChild(fake);

    // Sync fake display to the real input value
    function syncFake() {
      if (inp.value) {
        const bs = NepaliCal.adToBS(inp.value);
        fake.textContent = bs ? NepaliCal.format(bs) : inp.value;
        fake.classList.remove('bsp-placeholder');
      } else {
        fake.textContent = 'Select BS date';
        fake.classList.add('bsp-placeholder');
      }
    }

    syncFake(); // initial render

    // Keep in sync when the hidden input changes (programmatic set + dispatch)
    inp.addEventListener('change', syncFake);
    inp.addEventListener('input',  syncFake);

    // Open the picker on click or keyboard
    fake.addEventListener('click',   () => openPopup(inp));
    fake.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openPopup(inp); }
    });
  }

  // ── Public init ────────────────────────────────────────────────────────────

  function init() {
    popup = buildPopup();

    // Navigation wiring
    document.getElementById('bsp-py').addEventListener('click', () => {
      if (viewYear > 2000) { viewYear--; render(); }
    });
    document.getElementById('bsp-ny').addEventListener('click', () => {
      if (viewYear < 2090) { viewYear++; render(); }
    });
    document.getElementById('bsp-pm').addEventListener('click', () => {
      if (--viewMonth < 1)  { viewMonth = 12; viewYear--; }
      render();
    });
    document.getElementById('bsp-nm').addEventListener('click', () => {
      if (++viewMonth > 12) { viewMonth = 1;  viewYear++; }
      render();
    });
    document.getElementById('bsp-goToday').addEventListener('click', () => {
      const bs = NepaliCal.adToBS(new Date().toISOString().split('T')[0]);
      if (bs) { viewYear = bs.year; viewMonth = bs.month; render(); }
    });

    // Close on outside click
    document.addEventListener('click', e => {
      if (!popup.classList.contains('bsp-open')) return;
      if (popup.contains(e.target)) return;
      if (e.target.classList.contains('bsp-fake')) return;
      closePopup();
    });

    // Attach to every date input currently on the page
    document.querySelectorAll('input[type=date]').forEach(attach);
  }

  return { init, attach };
})();
