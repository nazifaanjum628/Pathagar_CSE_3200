"use strict";

/* ================= helpers ================= */
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtDate = (iso) =>
  iso ? new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "";
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const initials = (name) =>
  String(name || "?").trim().split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase();

/* ---- tiny icon set (stroke icons, 24x24) ---- */
const ICONS = {
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5M21 12H9"/>',
  book: '<path d="M4 19.5V5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 19.5A2 2 0 0 0 6 21.5h13"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  alert: '<path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4M12 17.5v.1"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5 9-5z"/><path d="m3 13 9 5 9-5"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2 20a7 7 0 0 1 14 0"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M22 20a7 7 0 0 0-4-6.3"/>',
  zap: '<path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/>',
  library: '<path d="M4 21V8l8-5 8 5v13"/><path d="M9 21v-6h6v6M2 21h20"/>',
  shield: '<path d="M12 3 4 6v6c0 4.6 3.2 8 8 9 4.8-1 8-4.4 8-9V6l-8-3z"/><path d="m9 12 2.2 2.2L15.5 10"/>',
  tag: '<path d="M3 12V4a1 1 0 0 1 1-1h8l9 9-9 9-9-9z"/><circle cx="7.5" cy="7.5" r="1.3"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  edit: '<path d="M4 20h4L19 9a2.1 2.1 0 0 0-4-4L4 16v4z"/><path d="m14 6 4 4"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  up: '<path d="m6 15 6-6 6 6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  left: '<path d="m15 5-7 7 7 7"/>',
  right: '<path d="m9 5 7 7-7 7"/>',
  database: '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v6c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  repeat: '<path d="M17 2l4 4-4 4"/><path d="M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4"/><path d="M21 13v2a3 3 0 0 1-3 3H3"/>',
};
const ic = (name) =>
  `<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;

/* ---- deterministic colours so every title keeps its own cover tint ---- */
const hash = (s) => {
  let h = 2166136261;
  for (const ch of String(s)) { h ^= ch.charCodeAt(0); h = Math.imul(h, 16777619); }
  return h >>> 0;
};
const HUES = [158, 205, 24, 342, 262, 38, 182, 8];
const spineHue = (title) => HUES[hash(title) % HUES.length];
const GENRE_HUES = [158, 205, 182, 262, 38, 24, 342, 8, 95, 300];

/* A book cover: the uploaded / generated image if there is one, otherwise a tinted
   placeholder showing the title (also used underneath while the image loads). */
function cover(r, size = "") {
  const hue = r.genre_hue ?? spineHue(r.title);
  const img = r.cover ? `<img src="${esc(r.cover)}" alt="" loading="lazy" decoding="async" onerror="this.remove()">` : "";
  return `<div class="cover ${size}" style="--h:${hue}" aria-hidden="true"><span class="ct">${esc(r.title)}</span>${img}</div>`;
}

function shelfSvg() {
  const colors = ["#f6c667", "#e9e3d0", "#7fd1b5", "#ef9f8a", "#9db8f0", "#d3b2ef"];
  let x = 6, i = 0, out = "";
  while (x < 1200) {
    const w = 14 + (hash("w" + i) % 14);
    const h = 44 + (hash("h" + i) % 44);
    const c = colors[hash("c" + i) % colors.length];
    const lean = i % 11 === 7;
    const book = `<rect x="${x}" y="${100 - h}" width="${w}" height="${h}" rx="2" fill="${c}" opacity=".5"/>` +
      `<rect x="${x}" y="${100 - h + 9}" width="${w}" height="3" fill="#fff" opacity=".35"/>` +
      `<rect x="${x}" y="${100 - 14}" width="${w}" height="3" fill="#fff" opacity=".25"/>`;
    out += lean ? `<g transform="rotate(-13 ${x + w} 100)">${book}</g>` : book;
    x += w + 2 + (lean ? 24 : 0);
    i++;
  }
  out += '<rect x="0" y="98" width="1200" height="6" fill="#05221b" opacity=".6"/>';
  return `<svg viewBox="0 0 1200 100" preserveAspectRatio="xMidYMax slice" aria-hidden="true">${out}</svg>`;
}

function emptyArt() {
  return `<svg viewBox="0 0 160 110" fill="none" aria-hidden="true">
    <rect x="14" y="88" width="132" height="5" rx="2.5" fill="currentColor" opacity=".25"/>
    <rect x="30" y="44" width="16" height="44" rx="3" fill="currentColor" opacity=".18"/>
    <rect x="50" y="54" width="14" height="34" rx="3" fill="currentColor" opacity=".28"/>
    <g transform="rotate(-14 84 88)"><rect x="70" y="50" width="15" height="38" rx="3" fill="currentColor" opacity=".18"/></g>
    <rect x="108" y="40" width="16" height="48" rx="3" fill="currentColor" opacity=".22"/>
    <circle cx="96" cy="46" r="17" stroke="#d99a2b" stroke-width="4"/>
    <path d="m108.5 58.5 14 14" stroke="#d99a2b" stroke-width="5" stroke-linecap="round"/>
  </svg>`;
}

const state = {
  user: null, view: "search", tab: "overview",
  q: "", type: "", avail: false, page: 1, genre: 0, genres: [], resultTotal: null,
  loanFilter: "",
  aQ: "", aPage: 1, aGenre: 0,
  memQ: "", memRole: "", memPage: 1, memCache: {},
};
const isLibrarian = () => state.user && state.user.role === "librarian";

/* ================= toast ================= */
let toastTimer;
function toast(message, isError = false) {
  const el = $("#toast");
  el.innerHTML = ic(isError ? "alert" : "check") + `<span>${esc(message)}</span>`;
  el.className = "show" + (isError ? " error" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.className = ""), isError ? 5200 : 2800);
}

/* ================= api ================= */
async function api(path, { method = "GET", body, form } = {}) {
  const opts = { method, headers: {}, credentials: "same-origin" };
  if (form) opts.body = form;
  else if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch("/api" + path, opts);
  } catch (_e) {
    throw new Error("Cannot reach the server. Check the connection and try again.");
  }
  let data = {};
  try { data = await res.json(); } catch (_e) { /* non-JSON error body */ }
  if (!res.ok) {
    const err = new Error(data.error || "Request failed (" + res.status + ")");
    err.status = res.status;
    err.details = data.details;
    throw err;
  }
  return data;
}
const detailsText = (err) => (err.details ? Object.values(err.details).join(" ") : err.message);

async function loadGenres() {
  try { state.genres = (await api("/genres")).items; } catch (_e) { /* keep the previous list */ }
  return state.genres;
}

/* ================= theme ================= */
const currentTheme = () => document.documentElement.dataset.theme || "light";
function toggleTheme() {
  const next = currentTheme() === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem("lib-theme", next); } catch (_e) { /* storage blocked */ }
  renderNav();
}

/* ================= dialogs ================= */
function ask({ title, text = "", label = "", confirm = "Confirm", danger = false, placeholder = "" }) {
  return new Promise((resolve) => {
    const dlg = $("#ask-dialog");
    const input = $("#ask-input");
    $("#ask-title").textContent = title;
    $("#ask-text").textContent = text;
    $("#ask-field").hidden = !label;
    $("#ask-label").textContent = label;
    input.value = "";
    input.required = !!label;
    input.placeholder = placeholder;
    const ok = $("#ask-ok");
    ok.textContent = confirm;
    ok.className = "btn " + (danger ? "danger-solid" : "primary");
    dlg.returnValue = "";
    dlg.addEventListener("close", () => {
      resolve(dlg.returnValue === "ok" ? (label ? input.value.trim() : true) : null);
    }, { once: true });
    dlg.showModal();
    if (label) input.focus();
  });
}

/* A generic form dialog used by every admin "add / edit" action. */
let formHandler = null;
let formInput = null; // optional live-preview callback for the open form
function formDialog({ title, sub = "", body, submit = "Save", wide = false, onSubmit, onOpen }) {
  const dlg = $("#form-dialog");
  dlg.classList.toggle("wide", wide);
  $("#fd-title").textContent = title;
  $("#fd-sub").textContent = sub;
  $("#fd-body").innerHTML = body;
  $("#fd-error").textContent = "";
  const btn = $("#fd-submit");
  btn.textContent = submit;
  btn.disabled = false;
  formHandler = onSubmit;
  formInput = null;
  dlg.showModal();
  if (onOpen) onOpen($("#fd-form"));
  const first = $("#fd-body input:not([type=hidden]), #fd-body select, #fd-body textarea");
  if (first) first.focus();
}

/* ================= routing ================= */
const ADMIN_TABS = [
  ["overview", "Overview", "chart"], ["catalog", "Catalog", "book"], ["genres", "Genres", "tag"],
  ["members", "Members", "users"], ["loans", "Loans", "repeat"], ["index", "Search index", "database"],
];

function routeFromHash() {
  const [view, tab] = location.hash.replace(/^#\/?/, "").split("/");
  if (["search", "loans", "admin"].includes(view)) state.view = view;
  if (view === "admin" && ADMIN_TABS.some(([id]) => id === tab)) state.tab = tab;
}

function go(view, tab) {
  state.view = view;
  if (tab) state.tab = tab;
  const hash = "#" + view + (view === "admin" ? "/" + state.tab : "");
  if (location.hash !== hash) history.pushState(null, "", hash);
  render();
  window.scrollTo({ top: 0 });
  $("#view").focus({ preventScroll: true });
}

function renderNav() {
  const items = [["search", "Search"]];
  if (state.user) items.push(["loans", "My loans"]);
  if (isLibrarian()) items.push(["admin", "Admin portal"]);
  $("#nav").innerHTML = items
    .map(([id, label]) => `<button data-act="nav" data-view="${id}" ${state.view === id ? 'aria-current="page"' : ""}>${id === "admin" ? ic("shield") : ""}${label}</button>`)
    .join("");
  const themeBtn = `<button class="icon-btn" data-act="theme" aria-label="Switch to ${currentTheme() === "dark" ? "light" : "dark"} mode" title="Toggle dark mode">${ic(currentTheme() === "dark" ? "sun" : "moon")}</button>`;
  $("#account").innerHTML = themeBtn + (state.user
    ? `<div class="me"><span class="avatar" aria-hidden="true">${esc(initials(state.user.full_name))}</span>
         <span class="me-text"><b>${esc(state.user.full_name)}</b><small>${esc(state.user.role)}</small></span></div>
       <button class="icon-btn" data-act="logout" aria-label="Log out" title="Log out">${ic("logout")}</button>`
    : `<button class="btn primary small" data-act="open-auth">Log in</button>`);
}

function render() {
  if (["loans", "admin"].includes(state.view) && !state.user) state.view = "search";
  if (state.view === "admin" && !isLibrarian()) state.view = "search";
  renderNav();
  clearInterval(hintTimer);
  ({ search: viewSearch, loans: viewMyLoans, admin: viewAdmin }[state.view])();
}

const pageHead = (title, sub = "", extra = "") =>
  `<div class="page-head"><div><h2>${title}</h2>${sub ? `<p class="sub">${sub}</p>` : ""}</div>${extra}</div>`;

/* ================= genre strip (sideways scroll) ================= */
function genreCards(list, { selected = 0, preview = false, withAll = true } = {}) {
  const all = withAll ? [{ id: 0, name: "All genres", name_bn: "সব ধরন", hue: 42, count: null }] : [];
  return all.concat(list).map((g) => {
    const count = g.count === null ? "" : `<small>${plural(g.count, "book")}</small>`;
    const inner = `<span class="gtile">${ic(g.id === 0 ? "grid" : "book")}</span>
      <span class="gtext"><b class="bn">${esc(g.name_bn || g.name)}</b><span>${esc(g.name)}</span>${count}</span>`;
    const style = `--h:${g.hue}`;
    return preview
      ? `<div class="gcard" role="listitem" style="${style}">${inner}</div>`
      : `<button type="button" class="gcard" role="listitem" data-act="genre" data-id="${g.id}" style="${style}" aria-pressed="${selected === g.id}">${inner}</button>`;
  }).join("");
}

function scrollerEdges(el) {
  const wrap = el.parentElement;
  const max = el.scrollWidth - el.clientWidth;
  wrap.classList.toggle("can-left", el.scrollLeft > 4);
  wrap.classList.toggle("can-right", el.scrollLeft < max - 4);
}
function initScroller(el) {
  if (!el) return;
  el.addEventListener("scroll", () => scrollerEdges(el), { passive: true });
  requestAnimationFrame(() => scrollerEdges(el));
}
function scrollerBy(el, dir) { el.scrollBy({ left: dir * Math.max(240, el.clientWidth * 0.8), behavior: "smooth" }); }

/* mouse drag-to-scroll (touch and trackpad already scroll natively) */
const drag = { el: null, startX: 0, startLeft: 0, moved: false };
document.addEventListener("pointerdown", (e) => {
  const el = e.target.closest(".gscroller");
  if (!el || e.pointerType !== "mouse" || e.button !== 0) return;
  Object.assign(drag, { el, startX: e.clientX, startLeft: el.scrollLeft, moved: false });
});
document.addEventListener("pointermove", (e) => {
  if (!drag.el) return;
  const dx = e.clientX - drag.startX;
  if (!drag.moved && Math.abs(dx) > 5) { drag.moved = true; drag.el.classList.add("dragging"); }
  if (drag.moved) drag.el.scrollLeft = drag.startLeft - dx;
});
document.addEventListener("pointerup", () => {
  if (drag.el) drag.el.classList.remove("dragging");
  if (drag.moved) { const m = drag; setTimeout(() => (m.moved = false), 0); }
  drag.el = null;
});
document.addEventListener("click", (e) => { if (drag.moved) { e.stopPropagation(); e.preventDefault(); } }, true);

/* ================= search ================= */
const HINTS = ["oper sys", "পথের পাঁচালী", "machine learning", "iot sensors thesis", "database transactions", "computer networks", "compilers"];
let hintTimer;

function viewSearch() {
  const types = [["", "All"], ["book", "Books"], ["thesis", "Theses"], ["journal", "Journals"], ["report", "Reports"]];
  $("#view").innerHTML = `
    <section class="hero">
      <div class="hero-copy">
        <p class="eyebrow">RUET Central Library</p>
        <h1>Heaven’s Light<br>Is Our <em>Guide</em></h1>
        <p class="lede">Search books, theses and journals by title, author or topic. Partial words work — try
          <button class="link" type="button" data-act="try" data-q="oper sys">oper sys</button>.</p>
        <form class="finder" id="search-form" role="search">
          ${ic("search")}
          <input type="search" id="q" placeholder="Try “${HINTS[0]}”" aria-label="Search the library" value="${esc(state.q)}" autocomplete="off">
          <kbd title="Press / to search">/</kbd>
          <button class="btn primary" type="submit">Search</button>
        </form>
        <div class="chips" role="group" aria-label="Filters">
          ${types.map(([v, l]) => `<button type="button" class="chip" data-act="type" data-type="${v}" aria-pressed="${state.type === v}">${l}</button>`).join("")}
          <label class="switch"><input type="checkbox" id="avail" ${state.avail ? "checked" : ""}><span class="track"></span><span>Available now</span></label>
        </div>
      </div>
      <div class="shelf">${shelfSvg()}</div>
    </section>

    <section class="genres" aria-labelledby="genres-h">
      <div class="genres-head">
        <div><h2 id="genres-h">Browse by genre</h2><p class="sub"><span class="bn">ধরন অনুযায়ী দেখুন</span> · swipe or drag sideways</p></div>
        <div class="scroll-btns">
          <button class="icon-btn" data-act="gscroll" data-dir="-1" aria-label="Scroll genres left">${ic("left")}</button>
          <button class="icon-btn" data-act="gscroll" data-dir="1" aria-label="Scroll genres right">${ic("right")}</button>
        </div>
      </div>
      <div class="gscroll-wrap"><div class="gscroller" id="gscroller" role="list" tabindex="0" aria-label="Genres, scroll sideways">
        ${'<span class="gcard skeleton"></span>'.repeat(6)}</div></div>
    </section>
    <div id="results" aria-live="polite"></div>`;

  let timer;
  $("#q").addEventListener("input", (e) => {
    state.q = e.target.value; state.page = 1;
    clearTimeout(timer); timer = setTimeout(runSearch, 250);
  });
  $("#search-form").addEventListener("submit", (e) => { e.preventDefault(); state.page = 1; runSearch(); });
  $("#avail").addEventListener("change", (e) => { state.avail = e.target.checked; state.page = 1; runSearch(); });

  let n = 0;
  hintTimer = setInterval(() => {
    const q = $("#q");
    if (!q) return clearInterval(hintTimer);
    if (document.activeElement !== q && !q.value) { n = (n + 1) % HINTS.length; q.placeholder = `Try “${HINTS[n]}”`; }
  }, 2600);
  runSearch();
  paintGenres();
}

async function paintGenres() {
  await loadGenres();
  const el = $("#gscroller");
  if (!el) return;
  if (state.genre && !state.genres.some((g) => g.id === state.genre)) state.genre = 0;
  el.innerHTML = genreCards(state.genres, { selected: state.genre });
  initScroller(el);
  const sel = $(".gcard[aria-pressed='true']", el);
  if (sel && state.genre) el.scrollLeft = Math.max(0, sel.offsetLeft - 24);
}

let searchSeq = 0;
async function runSearch() {
  const seq = ++searchSeq;
  const box = $("#results");
  if (!box) return;
  if (!box.firstChild) box.innerHTML = '<div class="results">' + '<div class="skel"></div>'.repeat(4) + "</div>";
  const params = new URLSearchParams({ page: state.page, per_page: 8 });
  if (state.q.trim()) params.set("q", state.q.trim());
  if (state.type) params.set("type", state.type);
  if (state.avail) params.set("available", "1");
  if (state.genre) params.set("genre", state.genre);
  try {
    const data = await api("/resources?" + params);
    if (seq !== searchSeq || !$("#results")) return; // a newer search superseded this one
    const mode = data.mode === "degraded"
      ? '<span class="badge warn" title="The search index is unavailable; using basic matching">Basic search mode</span>' : "";
    const q = state.q.trim();
    const g = state.genres.find((x) => x.id === state.genre);
    const where = g ? ` in <em class="where">${esc(g.name)}</em>` : "";
    const headline = q
      ? `<strong>${plural(data.total, "result")}</strong> for “${esc(q)}”${where}`
      : `<strong>${plural(data.total, "item")}</strong>${g ? where : " in the catalog"}`;
    box.innerHTML = `<div class="meta"><span>${headline}</span><span class="badge plain">${ic("zap")} ${data.elapsed_ms} ms</span>${mode}</div>` +
      (data.items.length
        ? `<div class="results">${data.items.map(resultCard).join("")}</div>${pager(data)}`
        : `<div class="card empty">${emptyArt()}<strong>Nothing found</strong>Try fewer or shorter words, or clear the filters.</div>`);
  } catch (err) {
    if ($("#results")) $("#results").innerHTML = `<div class="card empty"><strong>Something went wrong</strong>${esc(err.message)}</div>`;
  }
}

function resultCard(r, i) {
  const dept = (r.department || "GEN").toUpperCase().slice(0, 4);
  const call = `${dept} · ${String(r.id).padStart(4, "0")}`;
  const dots = r.copies_total <= 10
    ? `<span class="dots" aria-hidden="true">${Array.from({ length: r.copies_total }, (_, k) => `<i class="${k < r.copies_available ? "on" : ""}"></i>`).join("")}</span>` : "";
  const availText = r.available ? `${r.copies_available} of ${r.copies_total} available` : "All copies on loan";
  const genre = r.genre ? `<span class="badge g" style="--h:${r.genre_hue}" title="${esc(r.genre_bn)}">${esc(r.genre)}</span>` : "";
  return `<article class="book" style="--i:${i}">
    ${cover(r)}
    <div class="book-main">
      <div class="call">${esc(call)}</div>
      <h3>${esc(r.title)}</h3>
      <div class="by">${esc(r.author)}${r.year ? " · " + esc(r.year) : ""}</div>
      ${r.description ? `<p class="desc">${esc(r.description)}</p>` : ""}
      <div class="tags">${genre}<span class="badge">${esc(r.type)}</span>${r.isbn ? `<span class="badge plain">ISBN ${esc(r.isbn)}</span>` : ""}</div>
    </div>
    <div class="book-side">
      <div class="avail ${r.available ? "ok" : "out"}">${dots}<span>${availText}</span></div>
      <button class="btn primary small" data-act="borrow" data-id="${r.id}" ${r.available ? "" : "disabled"}>${isLibrarian() ? "Issue to member" : "Borrow"}</button>
    </div></article>`;
}

function pager(data, act = "page") {
  if (data.pages <= 1) return "";
  return `<div class="pager">
    <button class="btn small" data-act="${act}" data-page="${data.page - 1}" ${data.page <= 1 ? "disabled" : ""}>← Previous</button>
    <span>Page ${data.page} of ${data.pages}</span>
    <button class="btn small" data-act="${act}" data-page="${data.page + 1}" ${data.page >= data.pages ? "disabled" : ""}>Next →</button></div>`;
}

/* ================= loans ================= */
function dueInfo(l) {
  if (l.status === "returned") return { text: "Returned " + fmtDate(l.returned_at), cls: "done", icon: "check", pct: 100 };
  const now = Date.now(), due = new Date(l.due_at).getTime(), start = new Date(l.borrowed_at).getTime();
  const days = Math.ceil((due - now) / 864e5);
  const pct = Math.round(Math.max(0, Math.min(100, ((now - start) / (due - start)) * 100)));
  if (l.status === "overdue" || days < 0) {
    return { text: days < 0 ? `${plural(Math.abs(days), "day")} overdue` : "Overdue", cls: "late", icon: "alert", pct: 100 };
  }
  if (days === 0) return { text: "Due today", cls: "soon", icon: "clock", pct };
  if (days <= 3) return { text: `Due in ${plural(days, "day")}`, cls: "soon", icon: "clock", pct };
  return { text: `Due in ${days} days`, cls: "ok", icon: "clock", pct };
}

function loanCard(l, i, { admin }) {
  const d = dueInfo(l), open = l.status !== "returned";
  const actions = open
    ? `<button class="btn small" data-act="return" data-id="${l.id}">Return</button>` +
      (l.status === "active" && l.renewals < 1 ? `<button class="btn small" data-act="renew" data-id="${l.id}">Renew</button>` : "")
    : "";
  return `<article class="loan ${d.cls}" style="--i:${i}">
    ${cover(l, "sm")}
    <div class="loan-main">
      <h3>${esc(l.title)}</h3>
      ${admin ? `<div class="who">${ic("user")} ${esc(l.full_name)} <small>@${esc(l.username)}</small></div>` : ""}
      <div class="dates">Borrowed ${fmtDate(l.borrowed_at)}${open ? " · Due " + fmtDate(l.due_at) : ""}</div>
      ${open ? `<div class="meter" role="img" aria-label="${d.pct}% of the loan period used"><i style="width:${d.pct}%"></i></div>` : ""}
    </div>
    <div class="loan-side"><span class="due ${d.cls}">${ic(d.icon)}${esc(d.text)}</span><div class="row">${actions}</div></div>
  </article>`;
}

function loansHtml(items, opts, emptyTitle, emptyText) {
  if (!items.length) return `<div class="card empty">${emptyArt()}<strong>${emptyTitle}</strong>${emptyText}</div>`;
  const current = items.filter((l) => l.status !== "returned");
  const past = items.filter((l) => l.status === "returned");
  let n = 0;
  const list = (arr) => `<div class="loans">${arr.map((l) => loanCard(l, n++, opts)).join("")}</div>`;
  return (current.length ? list(current) : "") +
    (past.length ? `<div class="section-title">History</div>${list(past)}` : "");
}

async function viewMyLoans() {
  $("#view").innerHTML = pageHead("My loans", "Loans last 14 days and can be renewed once. You can hold up to 3 items at a time.", '<div class="summary" id="summary"></div>') + '<div id="loans"><div class="skel"></div></div>';
  try {
    const data = await api("/loans/mine");
    const open = data.items.filter((l) => l.status !== "returned");
    const late = open.filter((l) => l.status === "overdue").length;
    $("#summary").innerHTML = `<span class="stat">${ic("book")}<b>${open.length}</b> on loan</span>` +
      (late ? `<span class="stat late">${ic("alert")}<b>${late}</b> overdue</span>` : "");
    $("#loans").innerHTML = loansHtml(data.items, { admin: false }, "No loans yet", "Find something you like and press Borrow.");
  } catch (err) { $("#loans").innerHTML = `<div class="card empty">${esc(err.message)}</div>`; }
}

/* ================= ADMIN PORTAL (librarian) ================= */
function viewAdmin() {
  $("#view").innerHTML = `
    <div class="admin">
      <aside class="admin-nav" aria-label="Admin sections">
        <div class="admin-title"><span class="atic">${ic("shield")}</span><div><b>Admin portal</b><small class="bn">পাঠাগার</small></div></div>
        <div class="admin-tabs" role="tablist">
          ${ADMIN_TABS.map(([id, label, icon]) => `<button role="tab" data-act="tab" data-tab="${id}" ${state.tab === id ? 'aria-current="page"' : ""}>${ic(icon)}<span>${label}</span></button>`).join("")}
        </div>
        <button class="btn small ghost back" data-act="nav" data-view="search">${ic("left")} Back to library</button>
      </aside>
      <section class="admin-main" id="admin-main" aria-live="polite"></section>
    </div>`;
  adminRefresh();
}

function adminRefresh() {
  if (state.view !== "admin" || !$("#admin-main")) return;
  $$(".admin-tabs [data-tab]").forEach((b) => { if (b.dataset.tab === state.tab) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
  ({ overview: adminOverview, catalog: adminCatalog, genres: adminGenres, members: adminMembers, loans: adminLoans, index: adminIndex }[state.tab])();
}

const bars = (items, key, val, empty) => {
  if (!items.length) return `<p class="sub" style="margin-top:10px">${empty}</p>`;
  const max = Math.max(...items.map((i) => i[val])) || 1;
  return `<ul class="bars">${items.map((i) =>
    `<li><span class="lbl" title="${esc(i[key])}">${esc(i[key])}</span><span class="bar"><i style="width:${Math.max(6, (i[val] / max) * 100)}%"></i></span><b>${i[val]}</b></li>`).join("")}</ul>`;
};

/* ---- overview ---- */
async function adminOverview() {
  const main = $("#admin-main");
  main.innerHTML = pageHead("Overview", "What members search for, borrow and miss.",
    `<div class="row">
       <button class="btn small primary" data-act="res-add">${ic("plus")} Add resource</button>
       <button class="btn small" data-act="genre-add">${ic("plus")} Add genre</button>
       <button class="btn small" data-act="member-add">${ic("plus")} Add member</button></div>`) +
    '<div id="an"><div class="skel"></div></div>';
  try {
    const a = await api("/analytics");
    if (state.tab !== "overview" || !$("#an")) return;
    const t = a.totals;
    const pct = t.copies ? Math.round((t.available_copies / t.copies) * 100) : 0;
    const tile = (icon, n, l, cls = "") => `<div class="card tile ${cls}"><span class="tic">${ic(icon)}</span><div class="num">${n}</div><div class="lbl">${l}</div></div>`;
    $("#an").innerHTML = `
      <div class="dash">
        <section class="card donut-card"><div class="donut" style="--p:${pct}"><div><b>${pct}%</b><span>on the shelf</span></div></div>
          <div><h3>Collection</h3><p class="sub">${t.available_copies} of ${t.copies} copies available across ${plural(t.resources, "title")}</p></div></section>
        <div class="tiles">
          ${tile("book", t.active_loans, "On loan")}${tile("alert", t.overdue_loans, "Overdue", t.overdue_loans ? "warn" : "")}
          ${tile("users", t.members, "Members")}${tile("search", t.searches, "Searches")}
          ${tile("zap", t.avg_search_ms + " ms", "Avg search time")}${tile("layers", t.resources, "Titles")}
        </div>
      </div>
      <div class="cols">
        <section class="card"><h3>Catalog by genre</h3>${bars(a.by_genre, "genre", "count", "No genres yet.")}</section>
        <section class="card"><h3>Most borrowed</h3>${bars(a.most_borrowed, "title", "loans", "No loans yet.")}</section>
        <section class="card"><h3>Most searched</h3>${bars(a.top_searches, "query", "count", "No searches yet.")}</section>
        <section class="card"><h3>Searches with no results</h3><p class="sub">Ideas for new acquisitions.</p>${bars(a.zero_result_searches, "query", "count", "None — every search found something.")}</section>
        <section class="card"><h3>Catalog by type</h3>${bars(a.by_type, "type", "count", "Empty catalog.")}</section>
      </div>`;
  } catch (err) { if ($("#an")) $("#an").innerHTML = `<div class="card empty">${esc(err.message)}</div>`; }
}

/* ---- catalog ---- */
function adminCatalog() {
  $("#admin-main").innerHTML = pageHead("Catalog", "Add, edit and remove what the library holds.",
    `<button class="btn primary" data-act="res-add">${ic("plus")} Add resource</button>`) + `
    <div class="toolbar">
      <input type="search" class="plain-input" id="a-q" placeholder="Filter the catalog…" aria-label="Filter catalog" value="${esc(state.aQ)}">
      <select class="plain-input" id="a-genre" aria-label="Filter by genre">
        <option value="0">All genres</option>
        ${state.genres.map((g) => `<option value="${g.id}" ${state.aGenre === g.id ? "selected" : ""}>${esc(g.name)}</option>`).join("")}
      </select>
    </div>
    <div id="a-list"></div>
    <details class="card import"><summary>Bulk import from CSV</summary>
      <p class="sub" style="margin:10px 0">Header row: <code>title,author,type,genre,isbn,year,department,keywords,description,copies</code>.
        <code>genre</code> is optional and must match an existing genre (English or Bangla name). Duplicates (same title and author) are skipped.</p>
      <input type="file" id="csv-file" accept=".csv,text/csv">
      <div class="row end" style="margin-top:12px"><button class="btn primary small" data-act="import">Import</button></div>
      <p id="import-result" class="sub" style="margin-top:8px"></p></details>`;
  let timer;
  $("#a-q").addEventListener("input", (e) => { state.aQ = e.target.value; state.aPage = 1; clearTimeout(timer); timer = setTimeout(loadAdminList, 250); });
  $("#a-genre").addEventListener("change", (e) => { state.aGenre = +e.target.value; state.aPage = 1; loadAdminList(); });
  (async () => { if (!state.genres.length) { await loadGenres(); const s = $("#a-genre"); if (s) s.innerHTML = '<option value="0">All genres</option>' + state.genres.map((g) => `<option value="${g.id}">${esc(g.name)}</option>`).join(""); } })();
  loadAdminList();
}

async function loadAdminList() {
  const params = new URLSearchParams({ page: state.aPage, per_page: 10 });
  if (state.aQ.trim()) params.set("q", state.aQ.trim());
  if (state.aGenre) params.set("genre", state.aGenre);
  try {
    const data = await api("/resources?" + params);
    if (!$("#a-list")) return;
    $("#a-list").innerHTML = `<div class="card list">` +
      (data.items.map((r, i) => `<div class="item" style="--i:${i}">${cover(r, "xs")}
        <div class="grow"><strong>${esc(r.title)}</strong>
          <small>${esc(r.author)} · ${esc(r.type)} · ${r.copies_available}/${r.copies_total} in</small></div>
        ${r.genre ? `<span class="badge g hide-sm" style="--h:${r.genre_hue}">${esc(r.genre)}</span>` : '<span class="badge plain hide-sm">No genre</span>'}
        <button class="btn small" data-act="res-edit" data-id="${r.id}">${ic("edit")} Edit</button>
        <button class="btn small danger" data-act="remove" data-id="${r.id}">${ic("trash")}<span class="sr">Remove</span></button></div>`).join("")
        || `<div class="empty">${emptyArt()}<strong>Nothing found</strong></div>`) + `</div>${pager(data, "apage")}`;
  } catch (err) { if ($("#a-list")) $("#a-list").innerHTML = `<div class="card empty">${esc(err.message)}</div>`; }
}

const RES_FIELDS = ["title", "author", "type", "genre_id", "year", "isbn", "copies", "department", "keywords", "description"];

function resourceFormBody(r) {
  const editing = !!r;
  r = r || { type: "book", copies_total: 1 };
  const gOpts = '<option value="">— No genre —</option>' + state.genres.map((g) =>
    `<option value="${g.id}" ${r.genre_id === g.id ? "selected" : ""}>${esc(g.name)}${g.name_bn ? " · " + esc(g.name_bn) : ""}</option>`).join("");
  return `
    <label class="field">Title *<input name="title" required maxlength="200" value="${esc(r.title || "")}"></label>
    <label class="field">Author *<input name="author" required maxlength="120" value="${esc(r.author || "")}"></label>
    <div class="grid3">
      <label class="field">Type<select name="type">${["book", "thesis", "journal", "report"].map((t) => `<option ${r.type === t ? "selected" : ""}>${t}</option>`).join("")}</select></label>
      <label class="field">Genre<select name="genre_id">${gOpts}</select></label>
      <label class="field">Copies<input name="copies" inputmode="numeric" value="${esc(r.copies_total ?? 1)}"></label>
    </div>
    <div class="grid3">
      <label class="field">Year<input name="year" inputmode="numeric" value="${esc(r.year ?? "")}"></label>
      <label class="field">ISBN<input name="isbn" value="${esc(r.isbn || "")}"></label>
      <label class="field">Department<input name="department" maxlength="80" value="${esc(r.department || "")}"></label>
    </div>
    <label class="field">Keywords<input name="keywords" maxlength="300" placeholder="space separated — Bangla words work too" value="${esc(r.keywords || "")}"></label>
    <label class="field">Description<textarea name="description" rows="2" maxlength="2000">${esc(r.description || "")}</textarea></label>
    <div class="cover-edit">
      ${editing ? cover(r, "sm") : ""}
      <div class="grow">
        <label class="field" style="margin:0">Cover image <small>PNG, JPG or WebP, up to 1 MB</small>
          <input type="file" name="cover_file" accept="image/png,image/jpeg,image/webp"></label>
        ${editing && r.cover ? '<label class="check"><input type="checkbox" name="remove_cover"> Remove current cover</label>' : ""}
      </div>
    </div>`;
}

async function openResourceForm(id) {
  await loadGenres();
  const editing = id ? await api("/resources/" + id) : null;
  formDialog({
    title: editing ? "Edit resource" : "Add a resource", wide: true,
    sub: editing ? "Update the details and save." : "It becomes searchable immediately.",
    submit: editing ? "Save changes" : "Add resource",
    body: resourceFormBody(editing),
    onSubmit: async (form) => {
      const body = Object.fromEntries(RES_FIELDS.map((f) => [f, form.elements[f].value]));
      const file = form.elements.cover_file.files[0];
      if (file && file.size > 1048576) throw new Error("Cover image must be 1 MB or smaller.");
      const saved = await api(editing ? "/resources/" + editing.id : "/resources", { method: editing ? "PUT" : "POST", body });
      let coverNote = "";
      try {
        if (file) { const fd = new FormData(); fd.append("file", file); await api(`/resources/${saved.id}/cover`, { method: "POST", form: fd }); }
        else if (editing && form.elements.remove_cover?.checked) await api(`/resources/${saved.id}/cover`, { method: "DELETE" });
      } catch (err) { coverNote = " The cover could not be saved: " + err.message; }
      toast((editing ? "Resource updated." : "Resource added.") + coverNote, !!coverNote);
      refreshAdminData();
    },
  });
}

/* ---- genres ---- */
async function adminGenres() {
  const main = $("#admin-main");
  main.innerHTML = pageHead("Genres", "Genres appear as the sideways-scrolling strip on the search page, in this order.",
    `<button class="btn primary" data-act="genre-add">${ic("plus")} Add genre</button>`) + '<div id="g-body"><div class="skel"></div></div>';
  await loadGenres();
  if (state.tab !== "genres" || !$("#g-body")) return;
  const list = state.genres;
  $("#g-body").innerHTML = `
    <section class="card preview"><h3>Preview <small>as visitors see it</small></h3>
      <div class="gscroll-wrap"><div class="gscroller" id="g-preview" role="list">${genreCards(list, { preview: true })}</div></div></section>
    <div class="card list" style="margin-top:16px">${list.map((g, i) => `
      <div class="item" style="--i:${i}">
        <span class="gdot" style="--h:${g.hue}"></span>
        <div class="grow"><strong>${esc(g.name)} ${g.name_bn ? `<span class="bn sub">· ${esc(g.name_bn)}</span>` : ""}</strong>
          <small>${plural(g.count, "book")}</small></div>
        <div class="row">
          <button class="icon-btn sm" data-act="genre-move" data-id="${g.id}" data-dir="up" ${i === 0 ? "disabled" : ""} aria-label="Move ${esc(g.name)} earlier" title="Move earlier">${ic("up")}</button>
          <button class="icon-btn sm" data-act="genre-move" data-id="${g.id}" data-dir="down" ${i === list.length - 1 ? "disabled" : ""} aria-label="Move ${esc(g.name)} later" title="Move later">${ic("down")}</button>
          <button class="btn small" data-act="genre-edit" data-id="${g.id}">${ic("edit")} Edit</button>
          <button class="btn small danger" data-act="genre-del" data-id="${g.id}">${ic("trash")}<span class="sr">Delete</span></button>
        </div>
      </div>`).join("") || `<div class="empty">${emptyArt()}<strong>No genres yet</strong>Add your first genre to start the strip.</div>`}</div>`;
  initScroller($("#g-preview"));
}

function genreFormBody(g) {
  g = g || { name: "", name_bn: "", hue: GENRE_HUES[state.genres.length % GENRE_HUES.length] };
  return `
    <label class="field">Name (English) *<input name="name" required maxlength="40" value="${esc(g.name)}" placeholder="e.g. Bangla Literature"></label>
    <label class="field">নাম (Bangla)<input name="name_bn" class="bn" maxlength="40" value="${esc(g.name_bn)}" placeholder="যেমন: বাংলা সাহিত্য"></label>
    <div class="field">Colour
      <div class="swatches">${GENRE_HUES.map((h) => `<button type="button" class="swatch" data-act="pick-hue" data-h="${h}" style="--h:${h}" aria-label="Colour ${h}"></button>`).join("")}</div>
      <input type="range" name="hue" min="0" max="359" value="${g.hue}" class="hue-range" aria-label="Colour hue">
    </div>
    <div class="field">Preview<div class="gscroller static" id="g-live"></div></div>`;
}
function bindGenrePreview(form) {
  const paint = () => {
    $("#g-live").innerHTML = genreCards([{ id: -1, name: form.elements.name.value || "Genre name", name_bn: form.elements.name_bn.value, hue: +form.elements.hue.value, count: 12 }], { preview: true, withAll: false });
  };
  formInput = paint;
  paint();
}
function openGenreForm(id) {
  const g = id ? state.genres.find((x) => x.id === +id) : null;
  formDialog({
    title: g ? "Edit genre" : "Add a genre", submit: g ? "Save changes" : "Add genre",
    sub: "Shown in the sideways-scrolling genre strip.",
    body: genreFormBody(g), onOpen: bindGenrePreview,
    onSubmit: async (form) => {
      const body = { name: form.elements.name.value, name_bn: form.elements.name_bn.value, hue: form.elements.hue.value };
      await api(g ? "/genres/" + g.id : "/genres", { method: g ? "PUT" : "POST", body });
      toast(g ? "Genre updated." : "Genre added.");
      refreshAdminData();
    },
  });
}

/* ---- members ---- */
async function adminMembers() {
  const roles = [["", "All"], ["member", "Members"], ["librarian", "Librarians"]];
  $("#admin-main").innerHTML = pageHead("Members", "Create accounts, change roles, reset passwords or disable an account.",
    `<button class="btn primary" data-act="member-add">${ic("plus")} Add member</button>`) + `
    <div class="toolbar">
      <input type="search" class="plain-input" id="mem-q" placeholder="Search by name or username…" aria-label="Search members" value="${esc(state.memQ)}">
      <div class="chips" role="group" aria-label="Filter by role">${roles.map(([v, l]) => `<button class="chip" data-act="memrole" data-v="${v}" aria-pressed="${state.memRole === v}">${l}</button>`).join("")}</div>
    </div><div id="mem-list"></div>`;
  let timer;
  $("#mem-q").addEventListener("input", (e) => { state.memQ = e.target.value; state.memPage = 1; clearTimeout(timer); timer = setTimeout(loadMembers, 250); });
  loadMembers();
}

async function loadMembers() {
  const params = new URLSearchParams({ page: state.memPage, per_page: 10 });
  if (state.memQ.trim()) params.set("q", state.memQ.trim());
  if (state.memRole) params.set("role", state.memRole);
  try {
    const data = await api("/admin/members?" + params);
    if (!$("#mem-list")) return;
    data.items.forEach((m) => (state.memCache[m.id] = m));
    $("#mem-list").innerHTML = `<div class="card list">` + (data.items.map((m, i) => `
      <div class="item ${m.active ? "" : "off"}" style="--i:${i}">
        <span class="avatar lg" aria-hidden="true">${esc(initials(m.full_name))}</span>
        <div class="grow"><strong>${esc(m.full_name)}</strong>
          <small>@${esc(m.username)} · ${plural(m.active_loans, "loan")} out${m.overdue_loans ? ` · <b class="late-text">${m.overdue_loans} overdue</b>` : ""}</small></div>
        <span class="badge ${m.role === "librarian" ? "" : "plain"} hide-sm">${esc(m.role)}</span>
        <span class="badge ${m.active ? "" : "bad"} hide-sm">${m.active ? "Active" : "Disabled"}</span>
        <button class="btn small" data-act="member-edit" data-id="${m.id}">${ic("edit")} Edit</button>
      </div>`).join("") || `<div class="empty">${emptyArt()}<strong>No members found</strong></div>`) + `</div>${pager(data, "mempage")}`;
  } catch (err) { if ($("#mem-list")) $("#mem-list").innerHTML = `<div class="card empty">${esc(err.message)}</div>`; }
}

function openMemberForm(id) {
  const m = id ? state.memCache[+id] : null;
  formDialog({
    title: m ? "Edit member" : "Add a member", submit: m ? "Save changes" : "Create account",
    sub: m ? `@${m.username}` : "They can log in straight away with this password.",
    body: `
      ${m ? "" : '<label class="field">Username *<input name="username" required minlength="3" maxlength="30" autocomplete="off"></label>'}
      <label class="field">Full name *<input name="full_name" required maxlength="80" value="${esc(m?.full_name || "")}"></label>
      <div class="grid2">
        <label class="field">Role<select name="role"><option value="member" ${m?.role !== "librarian" ? "selected" : ""}>Member</option><option value="librarian" ${m?.role === "librarian" ? "selected" : ""}>Librarian</option></select></label>
        ${m ? `<label class="field">Status<select name="active"><option value="1" ${m.active ? "selected" : ""}>Active</option><option value="0" ${m.active ? "" : "selected"}>Disabled</option></select></label>` : ""}
      </div>
      <label class="field">${m ? "New password <small>(leave blank to keep the current one)</small>" : "Password *"}
        <input name="password" type="password" autocomplete="new-password" minlength="6" ${m ? "" : "required"}></label>`,
    onSubmit: async (form) => {
      const f = form.elements;
      const body = { full_name: f.full_name.value, role: f.role.value };
      if (f.password.value) body.password = f.password.value;
      if (m) body.active = f.active.value === "1";
      else body.username = f.username.value;
      await api(m ? "/admin/members/" + m.id : "/admin/members", { method: m ? "PUT" : "POST", body });
      toast(m ? "Member updated." : "Member created.");
      refreshAdminData();
    },
  });
}

/* ---- loans ---- */
async function adminLoans() {
  const filters = [["", "All"], ["active", "On loan"], ["overdue", "Overdue"], ["returned", "Returned"]];
  $("#admin-main").innerHTML = pageHead("Loans", "Everything currently out, late or returned.",
    `<div class="chips" role="group" aria-label="Filter loans">${filters.map(([v, l]) => `<button class="chip" data-act="loanfilter" data-v="${v}" aria-pressed="${state.loanFilter === v}">${l}</button>`).join("")}</div>`) +
    '<div id="loans"><div class="skel"></div></div>';
  try {
    const data = await api("/loans" + (state.loanFilter ? "?status=" + state.loanFilter : ""));
    if ($("#loans")) $("#loans").innerHTML = loansHtml(data.items, { admin: true }, "No loans here", "Nothing matches this filter.");
  } catch (err) { if ($("#loans")) $("#loans").innerHTML = `<div class="card empty">${esc(err.message)}</div>`; }
}

/* ---- search index ---- */
async function adminIndex() {
  $("#admin-main").innerHTML = pageHead("Search index", "The full-text index is a separate database kept in step with the catalog.") + '<div id="ix"><div class="skel"></div></div>';
  try {
    const c = await api("/admin/consistency");
    if (!$("#ix")) return;
    $("#ix").innerHTML = `<section class="card" style="max-width:560px"><h3>Index health</h3>
      <p style="margin-top:8px">${c.consistent ? '<span class="badge">In sync</span>' : '<span class="badge bad">Out of sync</span>'}</p>
      <ul class="kv"><li><span>Catalog records</span><b>${c.db_count}</b></li><li><span>Indexed records</span><b>${c.index_count}</b></li>
      <li><span>Pending updates</span><b>${c.pending_outbox}</b></li>
      <li><span>Missing / orphaned / stale</span><b>${c.missing_in_index.length} / ${c.orphans_in_index.length} / ${c.stale_in_index.length}</b></li></ul>
      <div class="row" style="margin-top:14px"><button class="btn small" data-act="sync">Run sync now</button><button class="btn small" data-act="reindex">Rebuild index</button></div></section>`;
  } catch (err) { if ($("#ix")) $("#ix").innerHTML = `<div class="card empty"><strong>Search index unavailable</strong>${esc(err.message)}</div>`; }
}

async function refreshAdminData() { await loadGenres(); adminRefresh(); }

/* ================= auth dialog ================= */
let authMode = "login";
function setAuthMode(mode) {
  authMode = mode;
  $$("[data-auth]").forEach((b) => b.classList.toggle("active", b.dataset.auth === mode));
  $(".reg-only").hidden = mode !== "register";
  $("#auth-title").textContent = mode === "login" ? "Welcome back" : "Join the library";
  $("#auth-sub").textContent = mode === "login" ? "Log in to borrow, renew and track your books." : "Create a free member account in seconds.";
  $("#auth-submit").textContent = mode === "login" ? "Log in" : "Create account";
  $("#auth-form").elements.password.autocomplete = mode === "login" ? "current-password" : "new-password";
  $("#auth-error").textContent = "";
}

async function submitAuth(e) {
  e.preventDefault();
  const f = e.target.elements;
  const body = { username: f.username.value, password: f.password.value };
  if (authMode === "register") body.full_name = f.full_name.value;
  try {
    const data = await api(authMode === "login" ? "/auth/login" : "/auth/register", { method: "POST", body });
    state.user = data;
    $("#auth-dialog").close();
    e.target.reset();
    toast("Welcome, " + data.full_name + ".");
    render();
  } catch (err) { $("#auth-error").textContent = detailsText(err); }
}

/* ================= click actions ================= */
const setPressed = (sel, test) => $$(sel).forEach((b) => b.setAttribute("aria-pressed", String(test(b))));

const actions = {
  nav: (el) => go(el.dataset.view),
  tab: (el) => { state.tab = el.dataset.tab; history.pushState(null, "", "#admin/" + state.tab); adminRefresh(); },
  theme: toggleTheme,
  "open-auth": () => { setAuthMode("login"); $("#auth-dialog").showModal(); },
  logout: async () => { await api("/auth/logout", { method: "POST" }); state.user = null; toast("Logged out."); go("search"); },
  try: (el) => { state.q = el.dataset.q; state.page = 1; $("#q").value = state.q; runSearch(); $("#q").focus(); },
  type: (el) => { state.type = el.dataset.type; state.page = 1; setPressed('[data-act="type"]', (b) => b.dataset.type === state.type); runSearch(); },
  genre: (el) => {
    state.genre = +el.dataset.id; state.page = 1;
    setPressed('[data-act="genre"]', (b) => +b.dataset.id === state.genre);
    el.scrollIntoView({ behavior: "smooth", inline: "nearest", block: "nearest" });
    runSearch();
  },
  gscroll: (el) => scrollerBy($("#gscroller"), +el.dataset.dir),
  loanfilter: (el) => { state.loanFilter = el.dataset.v; adminLoans(); },
  page: (el) => { state.page = +el.dataset.page; runSearch(); $("#results").scrollIntoView({ behavior: "smooth", block: "start" }); },
  apage: (el) => { state.aPage = +el.dataset.page; loadAdminList(); },
  mempage: (el) => { state.memPage = +el.dataset.page; loadMembers(); },
  memrole: (el) => { state.memRole = el.dataset.v; state.memPage = 1; setPressed('[data-act="memrole"]', (b) => b.dataset.v === state.memRole); loadMembers(); },
  borrow: async (el) => {
    if (!state.user) return actions["open-auth"]();
    let body = {};
    if (isLibrarian()) {
      const username = await ask({ title: "Issue to member", text: "Enter the member's username to record this loan.", label: "Member username", confirm: "Issue", placeholder: "e.g. student1" });
      if (!username) return;
      body = { username };
    }
    await api(`/resources/${el.dataset.id}/borrow`, { method: "POST", body });
    toast("Borrowed. Due in 14 days.");
    runSearch();
  },
  return: async (el) => { await api(`/loans/${el.dataset.id}/return`, { method: "POST" }); toast("Returned. Thank you."); render(); },
  renew: async (el) => { await api(`/loans/${el.dataset.id}/renew`, { method: "POST" }); toast("Renewed for another 14 days."); render(); },
  "res-add": () => openResourceForm(),
  "res-edit": (el) => openResourceForm(el.dataset.id),
  remove: async (el) => {
    const yes = await ask({ title: "Remove this resource?", text: "It will disappear from the catalog and from search. This can't be undone from the app.", confirm: "Remove", danger: true });
    if (!yes) return;
    await api("/resources/" + el.dataset.id, { method: "DELETE" });
    toast("Resource removed."); loadAdminList(); loadGenres();
  },
  "genre-add": () => openGenreForm(),
  "genre-edit": (el) => openGenreForm(el.dataset.id),
  "genre-del": async (el) => {
    const g = state.genres.find((x) => x.id === +el.dataset.id);
    const yes = await ask({ title: `Delete “${g.name}”?`, text: g.count ? `${plural(g.count, "book")} will stay in the catalog but have no genre.` : "No books use this genre.", confirm: "Delete genre", danger: true });
    if (!yes) return;
    await api("/genres/" + g.id, { method: "DELETE" });
    toast("Genre deleted."); refreshAdminData();
  },
  "genre-move": async (el) => {
    const r = await api(`/genres/${el.dataset.id}/move`, { method: "POST", body: { direction: el.dataset.dir } });
    state.genres = r.items; adminGenres();
  },
  "pick-hue": (el) => { const f = $("#fd-form"); f.elements.hue.value = el.dataset.h; f.dispatchEvent(new Event("input")); },
  "member-add": () => openMemberForm(),
  "member-edit": (el) => openMemberForm(el.dataset.id),
  import: async () => {
    const file = $("#csv-file").files[0];
    if (!file) return toast("Choose a CSV file first.", true);
    const form = new FormData(); form.append("file", file);
    const r = await api("/resources/import", { method: "POST", form });
    $("#import-result").textContent = `Imported ${r.imported}, skipped ${r.skipped_duplicates} duplicates, ${r.errors.length} rows with errors` +
      (r.errors.length ? ` (first: row ${r.errors[0].row}: ${Object.values(r.errors[0].errors).join(" ")})` : ".");
    loadAdminList(); loadGenres();
  },
  sync: async () => { const r = await api("/admin/sync", { method: "POST" }); toast(`Sync complete: ${r.processed} update(s) applied.`); adminIndex(); },
  reindex: async () => { const r = await api("/admin/reindex", { method: "POST" }); toast(`Index rebuilt: ${r.reindexed} records.`); adminIndex(); },
};

document.addEventListener("click", async (e) => {
  const authTab = e.target.closest("[data-auth]");
  if (authTab) return setAuthMode(authTab.dataset.auth);
  const el = e.target.closest("[data-act]");
  if (!el || el.disabled) return;
  try { await actions[el.dataset.act](el); }
  catch (err) {
    if (err.status === 401) { state.user = null; toast("Please log in again.", true); render(); }
    else toast(err.message, true);
  }
});

/* "/" focuses the search box (like most search sites) */
document.addEventListener("keydown", (e) => {
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "");
  if (e.key === "/" && !typing && state.view === "search" && $("#q")) { e.preventDefault(); $("#q").focus(); }
});

$("#auth-form").addEventListener("submit", submitAuth);
$("#auth-cancel").addEventListener("click", () => $("#auth-dialog").close());
$("#ask-cancel").addEventListener("click", () => $("#ask-dialog").close("cancel"));
$("#ask-form").addEventListener("submit", (e) => { e.preventDefault(); $("#ask-dialog").close("ok"); });
$("#fd-form").addEventListener("input", () => { if (formInput) formInput(); });
$("#fd-cancel").addEventListener("click", () => $("#form-dialog").close());
$("#fd-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!formHandler) return;
  const btn = $("#fd-submit");
  btn.disabled = true;
  try { await formHandler(e.target); $("#form-dialog").close(); }
  catch (err) {
    if (err.status === 401) { $("#form-dialog").close(); state.user = null; toast("Please log in again.", true); render(); }
    else $("#fd-error").textContent = detailsText(err);
  } finally { btn.disabled = false; }
});
window.addEventListener("popstate", () => { routeFromHash(); render(); });

/* ================= start ================= */
(async function init() {
  try { state.user = (await api("/auth/me")).user; } catch (_e) { state.user = null; }
  routeFromHash();
  render();
})();
