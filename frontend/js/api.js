// Shared API client + UI helpers for the three interfaces.
// The token lives in sessionStorage (cleared when the tab closes).
const API = {
  base: "/api",

  token() { return sessionStorage.getItem("token"); },
  role() { return sessionStorage.getItem("role"); },
  username() { return sessionStorage.getItem("username"); },
  mustChange() { return sessionStorage.getItem("must_change") === "1"; },

  async request(path, { method = "GET", body } = {}) {
    const headers = { "Content-Type": "application/json" };
    if (this.token()) headers.Authorization = `Bearer ${this.token()}`;
    const res = await fetch(this.base + path, { method, headers, body: body ? JSON.stringify(body) : undefined });
    let data = null;
    try { data = await res.json(); } catch { /* empty body */ }
    if (res.status === 401 && path !== "/auth/login" && path !== "/auth/change-password") { this.logout(false); goToLogin("expired"); }
    if (res.status === 403 && data && data.detail === "Password change required") {
      sessionStorage.setItem("must_change", "1");
      if (!location.pathname.endsWith("index.html") && location.pathname !== "/") location.href = "index.html";
    }
    if (!res.ok) {
      const detail = data && data.detail;
      let msg = typeof detail === "string" ? detail : (detail && detail.message) || res.statusText;
      if (Array.isArray(detail)) msg = "Certains champs sont invalides. Vérifiez le formulaire.";
      msg = translateError(msg, res.status, res.headers.get("Retry-After"));
      const err = new Error(msg); err.status = res.status; err.data = data; throw err;
    }
    return data;
  },

  async login(username, password) {
    const data = await this.request("/auth/login", { method: "POST", body: { username, password } });
    sessionStorage.setItem("token", data.access_token);
    sessionStorage.setItem("role", data.role);
    sessionStorage.setItem("username", data.username);
    sessionStorage.setItem("must_change", data.must_change_password ? "1" : "0");
    return data;
  },

  async changePassword(current, next) {
    const data = await this.request("/auth/change-password", { method: "POST", body: { current_password: current, new_password: next } });
    sessionStorage.setItem("token", data.access_token);   // old tokens are now revoked
    sessionStorage.setItem("must_change", "0");
    return data;
  },

  logout(redirect = true) {
    sessionStorage.clear();
    if (redirect) location.href = "index.html";
  },
};

// ------------------------------------------------------------------ sign-in redirects
// Sends the user to the sign-in page and brings them back afterwards.
function currentPage() { return (location.pathname.split("/").pop() || "index.html") + location.search; }
function goToLogin(why) {
  if ((location.pathname.split("/").pop() || "index.html") === "index.html" && why !== "expired") return;
  location.href = `index.html?next=${encodeURIComponent(currentPage())}&why=${why}`;
}
function requireLogin(role) {
  if (!API.token()) { goToLogin("login"); return false; }
  if (role && API.role() !== role) { goToLogin("role"); return false; }
  return true;
}
function safeNext(next) {
  return next && /^(index|verify|admin)\.html(\?[^#]*)?$/.test(next) ? next : null;
}

// ------------------------------------------------------------------ French messages
// The API answers in English (used by the tests and the report); the interface shows French.
const CONTRACT_ERRORS = {
  AlreadyVoted: "Cette identité a déjà voté. Le smart contract refuse un second vote.",
  InvalidState: "Action impossible à cette étape de l'élection.",
  InvalidCandidate: "Ce candidat n'existe pas.",
  DuplicateBallot: "Ce bulletin a déjà été enregistré.",
  NotOwner: "Seul le serveur autorisé peut écrire dans le smart contract.",
};
const API_ERRORS = {
  "Invalid username or password": "Nom d'utilisateur ou mot de passe incorrect.",
  "Account temporarily locked": "Trop de tentatives échouées. Ce compte est bloqué pendant 15 minutes.",
  "Not authenticated": "Votre session a expiré. Reconnectez-vous.",
  "Insufficient permissions": "Vous n'avez pas les droits nécessaires pour cette action.",
  "This identity has already voted": "Cette identité a déjà voté. Le smart contract refuse un second vote.",
  "Username already exists": "Ce nom d'utilisateur existe déjà.",
  "Receipt not found": "Aucun reçu ne correspond à cet identifiant. Vérifiez qu'il n'y a pas de faute de frappe.",
  "Integrity violation": "Violation d'intégrité détectée.",
  "Password change required": "Vous devez d'abord changer votre mot de passe.",
  "Current password is incorrect": "Le mot de passe actuel est incorrect.",
  "New password must differ from the current one": "Le nouveau mot de passe doit être différent de l'actuel.",
  "Password must mix at least 3 of: lowercase, uppercase, digits, symbols": "Le mot de passe doit combiner au moins 3 types : minuscules, majuscules, chiffres, symboles.",
  "Password must not contain the username": "Le mot de passe ne doit pas contenir le nom d'utilisateur.",
};
function translateError(msg, status, retryAfter) {
  if (status === 429) {
    const min = Math.max(1, Math.ceil(Number(retryAfter || 60) / 60));
    return `Trop de tentatives depuis cette adresse. Réessayez dans ${min} minute${min > 1 ? "s" : ""}.`;
  }
  if (API_ERRORS[msg]) return API_ERRORS[msg];
  const len = /at least (\d+) characters/.exec(msg || "");
  if (len) return `Le mot de passe doit contenir au moins ${len[1]} caractères.`;
  const m = /smart contract: (\w+)/.exec(msg || "");
  if (m) return CONTRACT_ERRORS[m[1]] || `Refusé par le smart contract (${m[1]}).`;
  if (status >= 500) return "Le serveur a rencontré une erreur. Réessayez dans un instant.";
  return msg;
}

// ------------------------------------------------------------------ DOM helpers
function $(sel) { return document.querySelector(sel); }

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === false || v == null) continue;
    if (k === "class") node.className = v;
    else if (k === "style") Object.assign(node.style, v);
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  children.flat().forEach((c) => c != null && node.append(c instanceof Node ? c : document.createTextNode(String(c))));
  return node;
}

function notice(target, message, kind = "info") {
  const box = typeof target === "string" ? $(target) : target;
  box.className = `notice ${kind}`;
  box.textContent = message;
  box.hidden = false;
}

let toastTimer;
function toast(message, kind = "") {
  let t = $(".toast");
  if (!t) { t = el("div", { class: "toast", role: "status", "aria-live": "polite" }); document.body.append(t); }
  t.textContent = message;
  t.className = `toast show ${kind}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), 3200);
}

// A message that survives one page change (shown by the next page that loads)
function flashNext(message) { sessionStorage.setItem("flash", message); }
function showFlash() {
  const m = sessionStorage.getItem("flash");
  if (m) { sessionStorage.removeItem("flash"); toast(m); }
}

function short(hex, head = 10, tail = 6) {
  return hex && hex.length > head + tail + 1 ? `${hex.slice(0, head)}…${hex.slice(-tail)}` : hex;
}

function when(iso) {
  if (!iso) return "—";
  if (!/(Z|[+-]\d\d:?\d\d)$/.test(iso)) iso += "Z"; // server times are UTC
  return new Date(iso).toLocaleString("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

async function copyText(text, btn) {
  try { await navigator.clipboard.writeText(text); } catch { /* clipboard unavailable */ }
  if (btn) { const old = btn.textContent; btn.textContent = "Copié"; setTimeout(() => (btn.textContent = old), 1500); }
}

// ------------------------------------------------------------------ hash fingerprint
// Draws a hash as a strip of colours (a "visual hash", like SSH randomart).
// The whole hash seeds a pseudo-random generator, so identical hashes give
// identical strips and changing even one character gives a completely different strip.
function fnv1a(str) {
  let h = 0x811c9dc5;
  for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
  return h;
}
function mulberry32(seed) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function fingerprint(hex, { small = false } = {}) {
  const box = el("div", { class: `fp${small ? " small" : ""}`, role: "img",
    "aria-label": hex ? `Empreinte de ${short(hex)}` : "Aucune valeur" });
  if (!hex) { box.classList.add("empty"); return box; }
  const rand = mulberry32(fnv1a(String(hex).toLowerCase()));
  const n = small ? 16 : 32;
  for (let i = 0; i < n; i++) {
    const hue = Math.round(rand() * 360);
    const light = 38 + Math.round(rand() * 24);
    box.append(el("span", { style: { background: `hsl(${hue} 64% ${light}%)` } }));
  }
  return box;
}

// ------------------------------------------------------------------ header
const LOGO = `<svg viewBox="0 0 32 32" aria-hidden="true">
  <rect x="10.5" y="3" width="11" height="15" rx="1.5" style="fill:var(--accent)"/>
  <path d="M13.2 10.2l2 2 3.7-4" style="fill:none;stroke:var(--accent-ink);stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round"/>
  <rect x="3.5" y="14" width="25" height="14.5" rx="2.5" style="fill:var(--sheet);stroke:var(--ink);stroke-width:2.4"/>
  <path d="M10.5 14h11" style="stroke:var(--ink);stroke-width:2.4;stroke-linecap:round"/>
</svg>`;

function renderHeader() {
  const host = $("#site-header");
  if (!host) return;
  const page = location.pathname.split("/").pop() || "index.html";
  const links = [["index.html", "Voter"], ["verify.html", "Vérifier"]];
  if (API.role() === "admin") links.splice(0, 1, ["admin.html", "Administration"]);
  links.push(["simulation/", "Simulation 3D"]); // explains the five test scenarios, no account needed

  const brand = el("a", { class: "brand", href: "index.html" }, "Scrutin", el("small", {}, "prototype"));
  brand.insertAdjacentHTML("afterbegin", LOGO);
  const nav = el("nav", { id: "nav", "aria-label": "Navigation principale" },
    links.map(([href, label]) => el("a", { href, "aria-current": page === href ? "page" : false }, label)));
  const who = el("div", { class: "who" });
  if (API.token()) {
    who.append(
      el("span", { class: "avatar", "aria-hidden": "true" }, (API.username() || "?").slice(0, 2)),
      el("span", { class: "name" }, API.username(), " ", el("span", { class: "role" }, `(${API.role() === "admin" ? "admin" : "électeur"})`)),
      el("a", { href: "index.html?view=password", class: "small" }, "Mot de passe"),
      el("button", { class: "linkish", onclick: () => API.logout() }, "Se déconnecter"));
  }
  host.replaceChildren(el("div", { class: "inner" }, brand, nav, who));
}
document.addEventListener("DOMContentLoaded", () => { renderHeader(); showFlash(); });
