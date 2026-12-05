// Alfie setup guide: a small help chat for the website. Self-contained (injects its own styles), no dependencies.
(function () {
  if (window.__alfieHelp) return;
  window.__alfieHelp = true;

  const css = `
  .ah-btn{position:fixed;left:20px;bottom:20px;z-index:60;display:flex;align-items:center;gap:8px;padding:12px 16px;border:0;border-radius:999px;
    background:#0E1320;color:#fff;font:600 14px/1 Inter,system-ui,-apple-system,Segoe UI,sans-serif;cursor:pointer;
    box-shadow:0 10px 30px rgba(14,19,32,.25);transition:transform .15s ease,box-shadow .15s ease}
  .ah-btn:hover{transform:translateY(-1px);box-shadow:0 14px 36px rgba(14,19,32,.3)}
  .ah-btn:focus-visible,.ah-send:focus-visible,.ah-chip:focus-visible,.ah-x:focus-visible{outline:3px solid #9DB5F5;outline-offset:2px}
  .ah-dot{width:8px;height:8px;border-radius:50%;background:#4ADE80}
  .ah-panel{position:fixed;left:20px;bottom:76px;z-index:61;width:min(380px,calc(100vw - 32px));max-height:min(560px,calc(100vh - 110px));
    display:none;flex-direction:column;background:#fff;border:1px solid #E3E7F0;border-radius:20px;overflow:hidden;
    box-shadow:0 24px 60px rgba(14,19,32,.22);font:14px/1.5 Inter,system-ui,-apple-system,Segoe UI,sans-serif;color:#0E1320}
  .ah-panel.open{display:flex}
  .ah-head{display:flex;align-items:center;justify-content:space-between;padding:14px 16px;background:#F7F8FB;border-bottom:1px solid #E3E7F0}
  .ah-head b{font-size:15px}.ah-head span{display:block;font-size:12px;color:#5B6478}
  .ah-x{border:0;background:transparent;font-size:20px;line-height:1;color:#5B6478;cursor:pointer;padding:4px 8px;border-radius:8px}
  .ah-body{flex:1;overflow:auto;padding:14px 14px 6px;display:flex;flex-direction:column;gap:10px}
  .ah-msg{max-width:88%;padding:10px 12px;border-radius:14px;white-space:pre-wrap;word-wrap:break-word}
  .ah-bot{align-self:flex-start;background:#F1F3F9;border-bottom-left-radius:4px}
  .ah-me{align-self:flex-end;background:#2F5BD3;color:#fff;border-bottom-right-radius:4px}
  .ah-act{align-self:flex-start;display:inline-block;margin-top:-4px;padding:8px 14px;border-radius:999px;background:#2F5BD3;color:#fff;
    text-decoration:none;font-weight:600;font-size:13px}
  .ah-chips{display:flex;flex-wrap:wrap;gap:6px;padding:4px 14px 10px}
  .ah-chip{border:1px solid #D5DBEA;background:#fff;border-radius:999px;padding:6px 10px;font-size:12.5px;color:#22304F;cursor:pointer;
    transition:background .15s ease,border-color .15s ease}
  .ah-chip:hover{background:#EEF2FD;border-color:#2F5BD3}
  .ah-form{display:flex;gap:8px;padding:10px 12px;border-top:1px solid #E3E7F0;background:#fff}
  .ah-in{flex:1;border:1px solid #D5DBEA;border-radius:999px;padding:10px 14px;font:inherit;outline:none}
  .ah-in:focus{border-color:#2F5BD3;box-shadow:0 0 0 3px rgba(47,91,211,.15)}
  .ah-send{border:0;border-radius:999px;background:#2F5BD3;color:#fff;font-weight:600;padding:0 16px;cursor:pointer}
  @media (max-width:520px){.ah-btn{left:12px;bottom:12px}.ah-panel{left:8px;bottom:66px}}
  @media (prefers-reduced-motion:reduce){.ah-btn{transition:none}}`;
  const style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);

  const btn = document.createElement("button");
  btn.className = "ah-btn";
  btn.type = "button";
  btn.setAttribute("aria-expanded", "false");
  btn.innerHTML = '<span class="ah-dot" aria-hidden="true"></span>Need help getting started?';

  const panel = document.createElement("section");
  panel.className = "ah-panel";
  panel.setAttribute("aria-label", "Alfie setup guide");
  panel.innerHTML = `
    <div class="ah-head"><div><b>Setup guide</b><span>How to sign up, message Alfie and get a call</span></div>
      <button class="ah-x" type="button" aria-label="Close help">×</button></div>
    <div class="ah-body" role="log" aria-live="polite"></div>
    <div class="ah-chips"></div>
    <form class="ah-form"><input class="ah-in" type="text" placeholder="Ask how to…" aria-label="Your question" maxlength="300">
      <button class="ah-send" type="submit">Ask</button></form>`;
  document.body.appendChild(btn);
  document.body.appendChild(panel);

  const body = panel.querySelector(".ah-body");
  const chips = panel.querySelector(".ah-chips");
  const input = panel.querySelector(".ah-in");
  let loaded = false;

  function add(text, who) {
    const el = document.createElement("div");
    el.className = "ah-msg " + (who === "me" ? "ah-me" : "ah-bot");
    el.textContent = text;
    body.appendChild(el);
    body.scrollTop = body.scrollHeight;
  }
  function action(a) {
    if (!a || !a.href) return;
    const el = document.createElement("a");
    el.className = "ah-act";
    el.textContent = a.label || "Open";
    let href = a.href;
    if (href === "./#signup" && localStorage.getItem("alfie.ukey")) { href = "./chat.html"; el.textContent = "Open my chat"; }
    el.href = href;
    if (/^https?:/.test(href)) { el.target = "_blank"; el.rel = "noopener"; }
    el.addEventListener("click", () => { if (href.startsWith("./#")) toggle(false); });
    body.appendChild(el);
    body.scrollTop = body.scrollHeight;
  }
  function setChips(list) {
    chips.innerHTML = "";
    (list || []).forEach((t) => {
      const c = document.createElement("button");
      c.type = "button"; c.className = "ah-chip"; c.textContent = t.title;
      c.addEventListener("click", () => ask(t.title));
      chips.appendChild(c);
    });
  }
  async function ask(q) {
    q = (q || "").trim();
    if (!q) return;
    add(q, "me");
    input.value = "";
    try {
      const r = await fetch("/api/public/help", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q }) });
      const d = await r.json();
      add(d.answer || "Sorry, I couldn't find that.", "bot");
      action(d.action);
      setChips(d.suggestions);
    } catch (e) {
      add("I couldn't reach the server just now. Please try again in a moment.", "bot");
    }
  }
  async function load() {
    if (loaded) return;
    loaded = true;
    try {
      const d = await (await fetch("/api/public/help")).json();
      add(d.greeting, "bot");
      setChips((d.topics || []).slice(0, 6));
    } catch (e) {
      add("Hi, I'm the Alfie setup guide. Ask me how to get started.", "bot");
    }
  }
  function toggle(open) {
    const want = open === undefined ? !panel.classList.contains("open") : open;
    panel.classList.toggle("open", want);
    btn.setAttribute("aria-expanded", String(want));
    if (want) { load(); setTimeout(() => input.focus(), 50); }
  }
  btn.addEventListener("click", () => toggle());
  panel.querySelector(".ah-x").addEventListener("click", () => toggle(false));
  panel.querySelector(".ah-form").addEventListener("submit", (e) => { e.preventDefault(); ask(input.value); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggle(false); });
  window.AlfieHelp = { open: () => toggle(true), ask };
})();
