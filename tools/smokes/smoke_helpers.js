// Shared polling helpers injected by browser smokes (`{"inject": "smoke_helpers.js"}`).
window.__when = async (fn, ms = 10000) => {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try { if (await fn()) return true; } catch { /* not drawn yet */ }
    await new Promise((r) => setTimeout(r, 50));
  }
  return !!(await fn());
};

window.__until = async (fn, ms = 30000) => {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try { if (await fn()) return true; } catch { /* not yet */ }
    await new Promise((r) => setTimeout(r, 50));
  }
  return false;
};
