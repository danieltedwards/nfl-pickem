// Job progress polling + small UI helpers (no external libraries).
document.querySelectorAll('[data-job]').forEach(el => {
  const id = el.dataset.job;
  const tick = async () => {
    try {
      const r = await fetch('/api/jobs/' + id); const j = await r.json();
      const bar = el.querySelector('.bar i'); if (bar) bar.style.width = Math.round(100 * j.progress) + '%';
      const st = el.querySelector('.st'); if (st) st.textContent = j.status + (j.message ? ' — ' + j.message : '');
      if (['done', 'failed', 'cancelled', 'interrupted'].includes(j.status)) { if (el.dataset.reload) location.reload(); return; }
    } catch (e) {}
    setTimeout(tick, 1500);
  };
  tick();
});
const mb = document.querySelector('.menu-btn'); if (mb) mb.onclick = () => document.querySelector('.side').classList.toggle('open');
document.querySelectorAll('input[type=range][data-out]').forEach(r => { const o = document.getElementById(r.dataset.out); const f = () => o.textContent = r.value; r.oninput = f; f(); });
document.querySelectorAll('[data-check-all]').forEach(b => b.onclick = e => { e.preventDefault(); document.querySelectorAll(b.dataset.checkAll).forEach(c => c.checked = !c.checked); });
