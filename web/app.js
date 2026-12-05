// Shared helpers for the Alfie web pages. No dependencies.
(function () {
  const TOKEN_KEY = "alfie.token";
  const USER_KEY = "alfie.user";

  // A link like /app/dashboard.html?key=...&as=usr_fiona signs you in once: the key is saved and removed from the address bar.
  (function signInFromLink() {
    const q = new URLSearchParams(location.search);
    const key = q.get("key"), as = q.get("as");
    if (!key && !as) return;
    if (key) localStorage.setItem(TOKEN_KEY, key.trim());
    if (as) localStorage.setItem(USER_KEY, as);
    q.delete("key"); q.delete("as");
    history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q : "") + location.hash);
  })();
  function getToken() { return localStorage.getItem(TOKEN_KEY) || ""; }
  function setToken(t) { localStorage.setItem(TOKEN_KEY, (t || "").trim()); }
  function getUser() { return localStorage.getItem(USER_KEY) || ""; }
  function setUser(u) { localStorage.setItem(USER_KEY, u || ""); }

  async function api(path, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    const token = getToken();
    if (token) headers["Authorization"] = "Bearer " + token;
    let body = opts.body;
    if (body && typeof body === "object" && !(body instanceof FormData)) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(body);
    }
    const res = await fetch(path, { method: opts.method || "GET", headers, body });
    if (res.status === 404 && opts.optional) return null;
    let data = null;
    const text = await res.text();
    try { data = text ? JSON.parse(text) : null; } catch (_) { data = text; }
    if (!res.ok) {
      const msg = (data && data.detail) ? (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail)) : res.statusText;
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  // Integer pence -> "£1,234.56" (negative "-£12.40")
  function money(p) {
    if (p === null || p === undefined || p === "") return "";
    const n = Math.trunc(Number(p));
    if (!Number.isFinite(n)) return String(p);
    const sign = n < 0 ? "-" : "";
    const a = Math.abs(n);
    const pounds = Math.floor(a / 100).toLocaleString("en-GB");
    return sign + "£" + pounds + "." + String(a % 100).padStart(2, "0");
  }

  function when(ts) {
    if (!ts) return "";
    const d = new Date(Number(ts) * 1000);
    return d.toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  }

  function sevChip(sev) {
    const s = (sev || "low").toLowerCase();
    const label = { critical: "Call", normal: "Message", low: "Auto" }[s] || s;
    return `<span class="chip sev-${esc(s)}" title="severity: ${esc(s)}">${esc(label)}</span>`;
  }

  function certIds(ev) {
    const p = (ev && ev.payload) || {};
    return Array.isArray(p.certificate_ids) ? p.certificate_ids : [];
  }

  function leanBadge(ids) {
    if (!ids || !ids.length) return "";
    return `<span class="lean" title="${esc(ids.join(", "))}">Verified by Lean</span>`;
  }

  function list(data) {
    if (Array.isArray(data)) return data;
    if (data && Array.isArray(data.items)) return data.items;
    if (data && Array.isArray(data.certificates)) return data.certificates;
    if (data && Array.isArray(data.outbox)) return data.outbox;
    return [];
  }

  function param(name) { return new URLSearchParams(location.search).get(name) || ""; }

  // Token bar: render into an element; calls onChange after saving.
  function tokenBar(el, onChange) {
    if (!el) return;
    el.innerHTML = `
      <form class="tokenbar" aria-label="Operator token">
        <label for="tok" class="small muted" style="margin:0">API token</label>
        <input id="tok" type="password" autocomplete="off" placeholder="paste once" value="${esc(getToken())}">
        <button class="small secondary" type="submit">Save</button>
      </form>`;
    el.querySelector("form").addEventListener("submit", (e) => {
      e.preventDefault();
      setToken(el.querySelector("#tok").value);
      if (onChange) onChange();
    });
  }

  window.Alfie = { api, esc, money, when, sevChip, leanBadge, certIds, list, param, getToken, setToken, getUser, setUser, tokenBar };
})();
