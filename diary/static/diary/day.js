(function () {
  'use strict';
  const root = document.getElementById('day');
  const saveUrl = root.dataset.saveUrl;
  const csrf = root.dataset.csrf;
  const LS = 'pflege:' + root.dataset.day;
  const banner = document.getElementById('banner');
  const statusEl = document.getElementById('status');

  let pending = {};
  try { pending = JSON.parse(localStorage.getItem(LS) || '{}'); } catch (e) { pending = {}; }
  let reloadAfter = Object.keys(pending).length > 0;
  let inflight = false;
  let timer = null;
  let retryTimer = null;

  function persist() {
    try { localStorage.setItem(LS, JSON.stringify(pending)); } catch (e) { /* ignore */ }
  }

  function queue(field, value, immediate) {
    pending[field] = value;
    persist();
    statusEl.textContent = 'Speichert …';
    clearTimeout(timer);
    timer = setTimeout(flush, immediate ? 0 : 800);
  }

  async function flush() {
    clearTimeout(timer);
    clearTimeout(retryTimer);
    if (inflight || !Object.keys(pending).length) return;
    inflight = true;
    const snap = Object.assign({}, pending);
    const changes = Object.keys(snap).map(function (f) { return { field: f, value: snap[f] }; });
    try {
      const r = await fetch(saveUrl, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
        body: JSON.stringify({ changes: changes })
      });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const j = await r.json();
      Object.keys(snap).forEach(function (f) {
        if (JSON.stringify(pending[f]) === JSON.stringify(snap[f])) delete pending[f];
      });
      persist();
      banner.hidden = true;
      statusEl.textContent = 'Gespeichert ' + j.saved_at;
      const nt = document.querySelector('.nachtraege');
      if (nt && j.nachtraege) {
        nt.textContent = 'Nachträge: ' + (j.nachtraege.length ? j.nachtraege.join(', ') : '–');
      }
      inflight = false;
      if (Object.keys(pending).length) {
        flush();
      } else if (reloadAfter) {
        reloadAfter = false;
        location.reload();
      }
    } catch (e) {
      inflight = false;
      banner.hidden = false;
      statusEl.textContent = 'Nicht gespeichert';
      retryTimer = setTimeout(flush, 5000);
    }
  }

  function normTime(s) {
    s = s.trim();
    let m = /^(\d{1,2})[:.,]?(\d{2})$/.exec(s);
    let h, min;
    if (m) { h = +m[1]; min = +m[2]; } else {
      m = /^(\d{1,2})$/.exec(s);
      if (!m) return s;
      h = +m[1]; min = 0;
    }
    if (h > 23 || min > 59) return s;
    return String(h).padStart(2, '0') + ':' + String(min).padStart(2, '0');
  }

  function nowHHMM() {
    const d = new Date();
    return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
  }

  function uid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID().replace(/-/g, '');
    return Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
  }

  function readInput(el, scope) {
    const key = el.dataset.key;
    const w = el.dataset.widget;
    if (w === 'multi') {
      return Array.prototype.map.call(
        scope.querySelectorAll('input[type=checkbox]'),
        function (i) { return i.dataset.key === key && i.checked ? i.value : null; }
      ).filter(Boolean);
    }
    if (el.type === 'radio') {
      const c = Array.prototype.find.call(
        scope.querySelectorAll('input[type=radio]'),
        function (i) { return i.name === el.name && i.checked; }
      );
      return c ? c.value : '';
    }
    return el.value;
  }

  function rowsValue(container) {
    return Array.prototype.map.call(container.querySelectorAll('.row'), function (row) {
      const o = { uid: row.dataset.uid };
      row.querySelectorAll('[data-key]').forEach(function (el) {
        if (el.dataset.widget === 'counter') return;
        if (el.type === 'checkbox') {
          if (!Array.isArray(o[el.dataset.key])) o[el.dataset.key] = [];
          if (el.checked) o[el.dataset.key].push(el.value);
        } else if (el.type === 'radio') {
          if (el.checked) o[el.dataset.key] = el.value; else if (!(el.dataset.key in o)) o[el.dataset.key] = '';
        } else {
          o[el.dataset.key] = el.value;
        }
      });
      return o;
    });
  }

  function handle(el, immediate) {
    const rows = el.closest('[data-rows]');
    if (rows) {
      queue(rows.dataset.rows, rowsValue(rows), immediate);
    } else {
      const scope = el.closest('.field') || root;
      queue(el.dataset.key, readInput(el, scope), immediate);
    }
  }

  root.addEventListener('input', function (e) {
    const el = e.target;
    if (el.matches('input[type=text], textarea')) handle(el, false);
  });

  function applyClear(key, val) {
    root.querySelectorAll('.field[data-clear]').forEach(function (w) {
      const p = w.dataset.clear.split(':');
      if (p[0] !== key || p[1] !== val) return;
      const c = w.querySelector('.counter');
      if (c) {
        if (c.dataset.value !== '0') {
          c.dataset.value = 0;
          c.querySelector('output').textContent = 0;
          queue(c.dataset.key, 0, true);
        }
        return;
      }
      const t = w.querySelector('input[type=text]');
      if (t && t.value) { t.value = ''; queue(t.dataset.key, '', true); }
      w.querySelectorAll('input[type=radio]:checked').forEach(function (r) {
        r.checked = false;
        queue(r.dataset.key, '', true);
      });
    });
  }

  root.addEventListener('change', function (e) {
    const el = e.target;
    if (el.matches('input[type=radio], input[type=checkbox]')) {
      if (el.closest('.hours')) {
        const other = EXCL[el.dataset.key];
        if (el.checked && other) {
          const twin = root.querySelector('input[type=checkbox][data-key="' + other + '"][value="' + el.value + '"]');
          if (twin && twin.checked) { twin.checked = false; handle(twin, true); }
        }
      }
      handle(el, true);
      if (el.type === 'radio' && !el.closest('[data-rows]')) applyClear(el.dataset.key, el.value);
    }
  });

  root.addEventListener('focusout', function (e) {
    const el = e.target;
    if (!el.matches || !el.matches('input[type=text], textarea')) return;
    if (el.dataset.widget === 'time') el.value = normTime(el.value);
    handle(el, true);
  });

  const EXCL = { nacht_schlaf_h: 'nacht_wach_h', nacht_wach_h: 'nacht_schlaf_h' };
  let paint = null;

  function hourInput(label) { return label && label.querySelector('input[type=checkbox]'); }

  function setHour(input, state) {
    if (!input || input.checked === state) return;
    input.checked = state;
    handle(input, true);
    const other = EXCL[input.dataset.key];
    if (state && other) {
      const twin = root.querySelector('input[type=checkbox][data-key="' + other + '"][value="' + input.value + '"]');
      if (twin && twin.checked) { twin.checked = false; handle(twin, true); }
    }
  }

  function hourLabelAt(x, y) {
    const el = document.elementFromPoint(x, y);
    const l = el && el.closest('.hours label.opt');
    return l && hourInput(l) ? l : null;
  }

  root.addEventListener('pointerdown', function (e) {
    const l = e.target.closest('.hours label.opt');
    const inp = hourInput(l);
    if (!inp || (e.pointerType === 'mouse' && e.button !== 0)) return;
    e.preventDefault();
    if (l.releasePointerCapture) { try { l.releasePointerCapture(e.pointerId); } catch (x) { /* ignore */ } }
    paint = { key: inp.dataset.key, state: !inp.checked };
    setHour(inp, paint.state);
  });

  root.addEventListener('pointermove', function (e) {
    if (!paint) return;
    const l = hourLabelAt(e.clientX, e.clientY);
    const inp = hourInput(l);
    if (inp && inp.dataset.key === paint.key) setHour(inp, paint.state);
  });

  ['pointerup', 'pointercancel'].forEach(function (t) {
    window.addEventListener(t, function () { paint = null; });
  });

  root.addEventListener('click', function (e) {
    if (e.target.tagName !== 'INPUT' && e.target.closest('.hours label.opt')) e.preventDefault();
  }, true);

  root.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && e.target.matches('input')) e.preventDefault();
  });

  root.addEventListener('click', function (e) {
    const btn = e.target.closest('button[data-act]');
    if (!btn) return;
    const act = btn.dataset.act;

    if (act === 'inc' || act === 'dec') {
      const c = btn.closest('.counter');
      let v = parseInt(c.dataset.value || '0', 10) + (act === 'inc' ? 1 : -1);
      v = Math.max(0, Math.min(999, v));
      const fw = c.closest('.field[data-clear]');
      if (fw && act === 'inc') {
        const p = fw.dataset.clear.split(':');
        const radios = Array.prototype.slice.call(root.querySelectorAll('input[type=radio][data-key="' + p[0] + '"]'));
        const cur = radios.find(function (r) { return r.checked; });
        if ((cur ? cur.value : null) === p[1] || (!cur && radios.length && root.querySelector('.field[data-clear="' + fw.dataset.clear + '"]') && radios.some(function (r) { return r.value === p[1]; }))) {
          const other = radios.find(function (r) { return r.value !== p[1]; });
          if (other) other.click();
        }
      }
      c.dataset.value = v;
      c.querySelector('output').textContent = v;
      queue(c.dataset.key, v, true);
    } else if (act === 'now') {
      const input = btn.parentElement.querySelector('input');
      input.value = nowHHMM();
      handle(input, true);
    } else if (act === 'addrow') {
      const rows = btn.closest('[data-rows]');
      const html = rows.querySelector('template').innerHTML.replace(/__UID__/g, uid());
      const holder = document.createElement('div');
      holder.innerHTML = html.trim();
      const row = holder.firstElementChild;
      rows.querySelector('.rows-list').appendChild(row);
      const t = row.querySelector('input[data-widget=time]');
      if (t) t.value = nowHHMM();
      queue(rows.dataset.rows, rowsValue(rows), true);
      const first = row.querySelector('textarea, input[type=text]:not([data-widget=time])');
      if (first) first.focus();
    } else if (act === 'delrow') {
      const rows = btn.closest('[data-rows]');
      btn.closest('.row').remove();
      queue(rows.dataset.rows, rowsValue(rows), true);
    }
  });

  const doneBtn = document.getElementById('done-btn');
  doneBtn.addEventListener('click', async function () {
    await flush();
    if (Object.keys(pending).length) return;
    try {
      const r = await fetch(root.dataset.doneUrl, {
        method: 'POST', credentials: 'same-origin', headers: { 'X-CSRFToken': csrf }
      });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const j = await r.json();
      document.getElementById('done-info').textContent = 'Danke! Gespeichert um ' + j.done_at + ' Uhr.';
      banner.hidden = true;
    } catch (e) {
      banner.hidden = false;
    }
  });

  if (root.dataset.new === 'besonderes') {
    const b = document.querySelector('[data-rows=e_besonderes] [data-act=addrow]');
    if (b) {
      const sec = b.closest('details');
      if (sec) sec.open = true;
      b.click();
      history.replaceState(null, '', location.pathname);
    }
  }

  function grow(ta) {
    if (!ta.offsetParent) return;
    ta.style.height = 'auto';
    ta.style.height = ta.scrollHeight + 'px';
  }
  function growAll() { root.querySelectorAll('textarea').forEach(grow); }
  root.addEventListener('input', function (e) {
    if (e.target.matches('textarea')) grow(e.target);
  });
  root.addEventListener('toggle', growAll, true);
  root.addEventListener('click', function () { setTimeout(growAll, 0); });
  window.addEventListener('resize', growAll);
  growAll();

  window.addEventListener('beforeunload', function () { flush(); });
  window.addEventListener('online', flush);

  if (reloadAfter) flush();
})();
