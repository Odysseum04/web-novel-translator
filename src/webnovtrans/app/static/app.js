"use strict";
/* Web Novel Translator - single-page UI (vanilla JS, no build step).
   Security: data coming from the server (book titles, glossary...) is only ever
   inserted with textContent, never innerHTML. */

// ---------------------------------------------------------------- i18n
const I18N = {
  fr: {
    nav_library: "Mes livres", nav_settings: "Réglages", nav_help: "Aide", quit: "Quitter",
    quit_confirm: "Fermer l'application ?", closed: "L'application est fermée. Vous pouvez fermer cet onglet.",
    lost: "L'application ne répond plus. Relancez-la, puis rouvrez cette page.",
    no_token: "Ouvrez cette page depuis l'application Web Novel Translator (double-clic sur le programme).",
    step1_title: "Première étape : votre clé API",
    step1_text: "Pour traduire, l'application utilise l'IA Claude d'Anthropic. Il vous faut une clé API (payante à l'usage, quelques centimes pour plusieurs chapitres).",
    go_settings: "Configurer ma clé",
    drop_title: "Glissez votre livre (.epub) ici", drop_sub: "ou cliquez pour choisir un fichier", importing: "Import en cours…",
    books: "Mes livres", no_books: "Aucun livre pour l'instant. Ajoutez un fichier .epub ci-dessus.",
    chapters: "chapitres", open: "Ouvrir", delete: "Supprimer", delete_confirm: "Supprimer ce livre et toutes ses traductions ?",
    translated_file: "Traduction disponible", back: "← Mes livres",
    tab_translate: "Traduire", tab_glossary: "Glossaire", tab_files: "Fichiers",
    langs: "Langues", from_lang: "Langue du livre", to_lang: "Traduire vers", auto: "Détection automatique", other: "Autre…", other_ph: "Nom de la langue, ex. Swahili",
    range: "Quels chapitres ?", from: "De", to: "à", preset_test: "Test : 3 chapitres", preset_all: "Tout le livre", preset_rest: "Ce qui reste",
    selection: "Sélection", paragraphs: "paragraphes", requests: "requêtes", already: "déjà traduits", tokens_est: "≈ {n} tokens à envoyer, environ {m} à recevoir",
    cost_hint: "Le coût dépend du tarif Anthropic de votre modèle. Faites d'abord un test sur 3 chapitres.",
    force: "Retraduire même ce qui est déjà fait", start: "Lancer la traduction", nothing: "Tout est déjà traduit dans cette sélection.",
    running: "Traduction en cours…", elapsed: "Temps écoulé", stop: "Arrêter", stopping: "Arrêt en cours…",
    done_title: "Traduction terminée", done_text: "Le fichier est prêt.", download: "Télécharger l'EPUB", open_folder: "Ouvrir le dossier",
    failed_n: "{n} paragraphe(s) n'ont pas pu être traduits et sont restés en version originale. Relancez la traduction pour réessayer.",
    cancelled: "Traduction arrêtée. Rien n'est perdu : relancez pour reprendre là où vous en étiez.", failed: "La traduction s'est arrêtée",
    resume_hint: "Rien n'est perdu : relancez pour reprendre.", tokens_in: "tokens envoyés", tokens_out: "tokens reçus", requests_done: "requêtes",
    busy_other: "Une traduction est en cours pour un autre livre.",
    col_n: "N°", col_title: "Titre", col_par: "Paragraphes", col_state: "Avancement",
    glossary_title: "Glossaire du livre", glossary_help: "Les noms de personnages, lieux, techniques… traduits toujours de la même façon. Remplissez-le avant de lancer une longue traduction : c'est le meilleur moyen d'obtenir un résultat cohérent.",
    g_source: "Dans le livre", g_target: "Traduction", g_kind: "Type", g_note: "Note", g_add: "+ Ajouter un terme", g_save: "Enregistrer le glossaire", saved: "Enregistré",
    kind_: "—", kind_character: "Personnage", kind_place: "Lieu", kind_organization: "Organisation", kind_skill: "Technique", kind_item: "Objet", kind_other: "Autre",
    auto_title: "Découverts automatiquement", auto_help: "L'IA a proposé ces termes pendant la traduction. Adoptez ceux qui vous conviennent pour les rendre définitifs.",
    adopt: "Adopter", forget: "Oublier", none: "Aucun pour l'instant.",
    files_title: "Fichiers traduits", no_files: "Aucun fichier traduit pour l'instant.", folder_label: "Dossier de vos livres",
    settings_title: "Réglages", key_title: "Clé API Anthropic", key_ph: "Collez votre clé ici (sk-ant-…)",
    key_saved: "Clé enregistrée : {hint}", key_none: "Aucune clé enregistrée.",
    key_help: "Votre clé reste sur cet ordinateur (coffre du système) et n'est envoyée qu'à Anthropic. Obtenez-en une sur console.anthropic.com.",
    test_key: "Tester la clé", key_ok: "Clé valide. {n} modèles disponibles.", model_missing: "Attention : le modèle choisi n'est pas disponible avec cette clé.",
    remove_key: "Supprimer la clé", model: "Modèle de traduction", model_help: "Claude Haiku 5.5 est recommandé : rapide et économique.",
    advanced: "Options avancées", style: "Consignes de style", style_ph: "Ex. : tutoiement entre amis proches, garder les suffixes japonais (-san, -sama)…",
    budget: "Taille maximale d'une requête (tokens)", budget_help: "Plus c'est grand, moins les chapitres sont coupés. Un chapitre qui tient est toujours envoyé d'un bloc.",
    ui_lang: "Langue de l'interface", library: "Dossier de stockage des livres", save: "Enregistrer",
    help_title: "Comment ça marche", help_1: "Réglages : collez votre clé API Anthropic puis testez-la.", help_2: "Mes livres : ajoutez un fichier .epub (glisser-déposer).",
    help_3: "Ouvrez le livre, choisissez la langue et les chapitres. Commencez par « Test : 3 chapitres ».", help_4: "Lancez la traduction, puis téléchargez l'EPUB traduit.",
    faq_cost: "Combien ça coûte ?", faq_cost_a: "Vous payez directement Anthropic, selon la quantité de texte. L'application affiche le nombre de tokens avant de lancer. Faites un test sur quelques chapitres pour estimer le coût du livre complet.",
    faq_stop: "Que se passe-t-il si je ferme ou si ça plante ?", faq_stop_a: "Chaque paragraphe traduit est enregistré immédiatement. Relancez la traduction : ce qui est fait n'est pas retraduit ni refacturé.",
    faq_priv: "Mes livres sont-ils envoyés quelque part ?", faq_priv_a: "Le texte à traduire est envoyé à Anthropic via votre clé, rien d'autre. Les livres, traductions et glossaires restent sur votre ordinateur.",
    faq_cut: "Les phrases sont-elles coupées ?", faq_cut_a: "Non : un paragraphe n'est jamais coupé. Un chapitre est envoyé d'un seul bloc quand il tient dans la taille maximale.",
    err_prefix: "Erreur",
  },
  en: {
    nav_library: "My books", nav_settings: "Settings", nav_help: "Help", quit: "Quit",
    quit_confirm: "Close the application?", closed: "The application is closed. You can close this tab.",
    lost: "The application is not responding. Restart it, then reopen this page.",
    no_token: "Open this page from the Web Novel Translator application (double-click the program).",
    step1_title: "First step: your API key",
    step1_text: "To translate, the app uses Anthropic's Claude AI. You need an API key (pay-as-you-go, a few cents for several chapters).",
    go_settings: "Set up my key",
    drop_title: "Drop your book (.epub) here", drop_sub: "or click to choose a file", importing: "Importing…",
    books: "My books", no_books: "No book yet. Add an .epub file above.",
    chapters: "chapters", open: "Open", delete: "Delete", delete_confirm: "Delete this book and all its translations?",
    translated_file: "Translation available", back: "← My books",
    tab_translate: "Translate", tab_glossary: "Glossary", tab_files: "Files",
    langs: "Languages", from_lang: "Book language", to_lang: "Translate into", auto: "Auto-detect", other: "Other…", other_ph: "Language name, e.g. Swahili",
    range: "Which chapters?", from: "From", to: "to", preset_test: "Test: 3 chapters", preset_all: "Whole book", preset_rest: "What's left",
    selection: "Selection", paragraphs: "paragraphs", requests: "requests", already: "already translated", tokens_est: "≈ {n} tokens to send, about {m} to receive",
    cost_hint: "Cost depends on Anthropic's price for your model. Try 3 chapters first.",
    force: "Translate again even what is already done", start: "Start translating", nothing: "Everything in this selection is already translated.",
    running: "Translating…", elapsed: "Elapsed", stop: "Stop", stopping: "Stopping…",
    done_title: "Translation finished", done_text: "Your file is ready.", download: "Download EPUB", open_folder: "Open folder",
    failed_n: "{n} paragraph(s) could not be translated and kept their original text. Run again to retry.",
    cancelled: "Translation stopped. Nothing is lost: start again to resume.", failed: "The translation stopped",
    resume_hint: "Nothing is lost: start again to resume.", tokens_in: "tokens sent", tokens_out: "tokens received", requests_done: "requests",
    busy_other: "A translation is running for another book.",
    col_n: "No.", col_title: "Title", col_par: "Paragraphs", col_state: "Progress",
    glossary_title: "Book glossary", glossary_help: "Names of characters, places, skills… always translated the same way. Fill it in before a long translation: it is the best way to get a consistent result.",
    g_source: "In the book", g_target: "Translation", g_kind: "Type", g_note: "Note", g_add: "+ Add a term", g_save: "Save glossary", saved: "Saved",
    kind_: "—", kind_character: "Character", kind_place: "Place", kind_organization: "Organization", kind_skill: "Skill", kind_item: "Item", kind_other: "Other",
    auto_title: "Discovered automatically", auto_help: "The AI suggested these terms while translating. Adopt the ones you like to make them permanent.",
    adopt: "Adopt", forget: "Forget", none: "None yet.",
    files_title: "Translated files", no_files: "No translated file yet.", folder_label: "Your books folder",
    settings_title: "Settings", key_title: "Anthropic API key", key_ph: "Paste your key here (sk-ant-…)",
    key_saved: "Key saved: {hint}", key_none: "No key saved.",
    key_help: "Your key stays on this computer (system vault) and is only sent to Anthropic. Get one at console.anthropic.com.",
    test_key: "Test the key", key_ok: "Valid key. {n} models available.", model_missing: "Warning: the selected model is not available with this key.",
    remove_key: "Remove key", model: "Translation model", model_help: "Claude Haiku 5.5 is recommended: fast and economical.",
    advanced: "Advanced options", style: "Style instructions", style_ph: "E.g. informal 'tu' between close friends, keep Japanese suffixes (-san, -sama)…",
    budget: "Maximum request size (tokens)", budget_help: "The larger, the fewer chapters are split. A chapter that fits is always sent in one piece.",
    ui_lang: "Interface language", library: "Books storage folder", save: "Save",
    help_title: "How it works", help_1: "Settings: paste your Anthropic API key and test it.", help_2: "My books: add an .epub file (drag and drop).",
    help_3: "Open the book, choose the language and chapters. Start with “Test: 3 chapters”.", help_4: "Start the translation, then download the translated EPUB.",
    faq_cost: "How much does it cost?", faq_cost_a: "You pay Anthropic directly, based on the amount of text. The app shows the token count before starting. Try a few chapters to estimate the full book.",
    faq_stop: "What if I close it or it crashes?", faq_stop_a: "Every translated paragraph is saved immediately. Start again: what is done is neither translated nor billed twice.",
    faq_priv: "Are my books sent anywhere?", faq_priv_a: "The text to translate is sent to Anthropic with your key, nothing else. Books, translations and glossaries stay on your computer.",
    faq_cut: "Are sentences cut?", faq_cut_a: "No: a paragraph is never cut. A chapter is sent in one piece when it fits in the maximum size.",
    err_prefix: "Error",
  },
};
let LANG = "fr";
const t = (key, vars = {}) => {
  let s = (I18N[LANG] && I18N[LANG][key]) ?? I18N.en[key] ?? key;
  for (const [k, v] of Object.entries(vars)) s = s.replace(`{${k}}`, v);
  return s;
};
const LANGUAGES = [
  ["French", "Français", "French"], ["English", "Anglais", "English"], ["Spanish", "Espagnol", "Spanish"],
  ["German", "Allemand", "German"], ["Italian", "Italien", "Italian"], ["Portuguese", "Portugais", "Portuguese"],
  ["Dutch", "Néerlandais", "Dutch"], ["Russian", "Russe", "Russian"], ["Polish", "Polonais", "Polish"],
  ["Turkish", "Turc", "Turkish"], ["Arabic", "Arabe", "Arabic"], ["Chinese", "Chinois", "Chinese"],
  ["Japanese", "Japonais", "Japanese"], ["Korean", "Coréen", "Korean"], ["Vietnamese", "Vietnamien", "Vietnamese"],
  ["Indonesian", "Indonésien", "Indonesian"], ["Thai", "Thaï", "Thai"],
];
const KINDS = ["", "character", "place", "organization", "skill", "item", "other"];

// ---------------------------------------------------------------- helpers
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else if (k === "checked" || k === "disabled" || k === "selected") el[k] = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return el;
}
const $ = (sel, root = document) => root.querySelector(sel);
const fmt = new Intl.NumberFormat();
const num = (n) => fmt.format(Math.round(n));
function toast(message, bad = false) {
  const el = h("div", { class: "toast" + (bad ? " bad" : "") }, message);
  $("#toasts").append(el);
  setTimeout(() => el.remove(), bad ? 7000 : 3000);
}
function duration(seconds) {
  const s = Math.max(0, Math.round(seconds));
  return s >= 60 ? `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s` : `${s} s`;
}

// ---------------------------------------------------------------- API
let TOKEN = sessionStorage.getItem("wnt_token");
const fromHash = location.hash.match(/t=([\w-]+)/);
if (fromHash) { TOKEN = fromHash[1]; sessionStorage.setItem("wnt_token", TOKEN); history.replaceState(null, "", location.pathname); }

class ApiError extends Error { constructor(code, message) { super(message); this.code = code; } }
let connectionLost = false;
async function api(method, path, body, raw) {
  let response;
  try {
    response = await fetch(path, {
      method, headers: { "X-WNT-Token": TOKEN || "", ...(body && !raw ? { "Content-Type": "application/json" } : {}), ...(raw ? raw.headers : {}) },
      body: raw ? raw.body : body ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    if (!connectionLost) { connectionLost = true; showLost(); }
    throw new ApiError("lost", t("lost"));
  }
  if (!response.ok) {
    let err = { code: "http", message: `HTTP ${response.status}` };
    try { err = (await response.json()).error || err; } catch (_) { /* ignore */ }
    throw new ApiError(err.code, err.message);
  }
  return response;
}
const apiJson = async (m, p, b) => (await api(m, p, b)).json();
function showLost() { $("#app").replaceChildren(h("div", { class: "banner bad" }, t("lost"))); }

// ---------------------------------------------------------------- state
const S = { state: null, view: "library", bookId: null, book: null, tab: "translate", range: { from: 1, to: 1 },
  force: false, glossary: null, draft: [], models: [], importing: false, lastJobState: "idle", tick: 0 };

async function refreshState() { S.state = await apiJson("GET", "/api/state"); }
async function refreshBook() { S.book = await apiJson("GET", `/api/books/${S.bookId}`); }

function navigate(view, extra = {}) { Object.assign(S, { view }, extra); render(); window.scrollTo(0, 0); }

// ---------------------------------------------------------------- shell
function renderNav() {
  const items = [["library", "nav_library"], ["settings", "nav_settings"], ["help", "nav_help"]];
  $("#nav").replaceChildren(...items.map(([view, key]) => h("button", {
    type: "button", "aria-current": (S.view === view || (view === "library" && S.view === "book")) ? "page" : null,
    onclick: () => navigate(view, view === "library" ? { bookId: null, book: null } : {}),
  }, t(key))));
  $("#langBtn").textContent = LANG === "fr" ? "EN" : "FR";
  $("#quitBtn").textContent = t("quit");
  document.documentElement.lang = LANG;
}

function render() {
  renderNav();
  const root = $("#app");
  root.replaceChildren();
  if (!TOKEN) { root.append(h("div", { class: "banner warn" }, t("no_token"))); return; }
  if (!S.state) return;
  ({ library: renderLibrary, book: renderBook, settings: renderSettings, help: renderHelp })[S.view](root);
}

// ---------------------------------------------------------------- library
async function loadBooks() { S.books = (await apiJson("GET", "/api/books")).books; }

function renderLibrary(root) {
  if (!S.state.has_key) {
    root.append(h("div", { class: "banner info" },
      h("strong", {}, t("step1_title")), h("p", {}, t("step1_text")),
      h("button", { class: "primary", type: "button", onclick: () => navigate("settings") }, t("go_settings"))));
  }
  const input = h("input", { type: "file", accept: ".epub,application/epub+zip", onchange: (e) => e.target.files[0] && uploadBook(e.target.files[0]) });
  const drop = h("label", { class: "drop" + (S.importing ? " over" : ""), id: "drop" },
    h("div", {}, h("strong", {}, S.importing ? t("importing") : t("drop_title")), h("p", { class: "muted" }, t("drop_sub"))), input);
  for (const ev of ["dragover", "dragenter"]) drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); const f = e.dataTransfer.files[0]; if (f) uploadBook(f); });
  root.append(drop, h("h2", { style: "margin-top:1.4rem" }, t("books")));
  const list = h("div", { class: "books" });
  root.append(list);
  if (!S.books) { loadBooks().then(() => S.view === "library" && render()).catch((e) => toast(e.message, true)); return; }
  if (!S.books.length) { list.replaceWith(h("p", { class: "muted" }, t("no_books"))); return; }
  for (const b of S.books) {
    list.append(h("div", { class: "card book" },
      h("h3", {}, b.title), h("div", { class: "muted small" }, [b.author, `${b.chapters} ${t("chapters")}`].filter(Boolean).join(" · ")),
      b.has_output ? h("div", {}, h("span", { class: "badge ok" }, t("translated_file"))) : null,
      h("div", { class: "row", style: "margin-top:.5rem" },
        h("button", { class: "primary small", type: "button", onclick: () => openBook(b.id) }, t("open")),
        h("button", { class: "danger small", type: "button", onclick: () => removeBook(b) }, t("delete")))));
  }
}

async function uploadBook(file) {
  if (!file.name.toLowerCase().endsWith(".epub")) { toast(".epub only", true); return; }
  S.importing = true; render();
  try {
    const res = await api("POST", "/api/books", null, { body: file, headers: { "X-Filename": encodeURIComponent(file.name), "Content-Type": "application/epub+zip" } });
    const book = await res.json();
    S.books = null; S.importing = false;
    await openBook(book.id);
  } catch (e) { S.importing = false; toast(e.message, true); render(); }
}
async function removeBook(b) {
  if (!confirm(t("delete_confirm"))) return;
  try { await api("DELETE", `/api/books/${b.id}`); S.books = null; render(); } catch (e) { toast(e.message, true); }
}
async function openBook(id) {
  S.bookId = id; S.view = "book"; S.tab = "translate"; S.book = null; render();
  try {
    await refreshBook();
    const rows = S.book.chapters_detail;
    const firstTodo = rows.find((r) => r.units > 0 && r.cached_units < r.units);
    S.range = { from: firstTodo ? firstTodo.number : 1, to: rows.length ? rows[rows.length - 1].number : 1 };
    S.force = false; S.glossary = null;
    render();
  } catch (e) { toast(e.message, true); navigate("library", { bookId: null }); }
}

// ---------------------------------------------------------------- book view
function renderBook(root) {
  if (!S.book) { root.append(h("p", { class: "muted" }, "…")); return; }
  const b = S.book;
  root.append(
    h("button", { class: "link", type: "button", onclick: () => { S.books = null; navigate("library", { bookId: null, book: null }); } }, t("back")),
    h("h1", { style: "margin-top:.6rem" }, b.title),
    h("p", { class: "muted" }, [b.author, `${b.chapters} ${t("chapters")}`].filter(Boolean).join(" · ")));
  const tabs = [["translate", "tab_translate"], ["glossary", "tab_glossary"], ["files", "tab_files"]];
  root.append(h("div", { class: "tabs", role: "tablist" }, tabs.map(([id, key]) => h("button", {
    type: "button", role: "tab", "aria-selected": S.tab === id ? "true" : "false",
    onclick: () => { S.tab = id; render(); if (id === "glossary") loadGlossary(); },
  }, t(key)))));
  const body = h("div", { id: "tabBody" });
  root.append(body);
  ({ translate: renderTranslateTab, glossary: renderGlossaryTab, files: renderFilesTab })[S.tab](body);
}

function langSelect(id, value, includeAuto, onChange) {
  const known = LANGUAGES.map((l) => l[0]);
  const isOther = value && value !== "auto" && !known.includes(value);
  const select = h("select", { id },
    includeAuto ? h("option", { value: "auto", selected: value === "auto" || !value }, t("auto")) : null,
    LANGUAGES.map(([val, fr, en]) => h("option", { value: val, selected: value === val }, LANG === "fr" ? fr : en)),
    h("option", { value: "__other__", selected: isOther }, t("other")));
  const other = h("input", { type: "text", placeholder: t("other_ph"), value: isOther ? value : "", style: "margin-top:.4rem;" + (isOther ? "" : "display:none"),
    "aria-label": t("other_ph"), onchange: () => other.value.trim() && onChange(other.value.trim()) });
  select.addEventListener("change", () => {
    if (select.value === "__other__") { other.style.display = ""; other.focus(); } else { other.style.display = "none"; onChange(select.value); }
  });
  return h("div", {}, select, other);
}

function selectionSummary() {
  const rows = S.book.chapters_detail.filter((r) => r.number >= S.range.from && r.number <= S.range.to);
  const sum = (k) => rows.reduce((a, r) => a + r[k], 0);
  return { rows, units: sum("units"), cached: sum("cached_units"), tokens: sum("tokens"), requests: sum("requests") };
}

function renderTranslateTab(body) {
  const b = S.book, job = S.state.job, mine = job.book_id === b.id, running = job.state === "running";
  const total = b.chapters_detail.length ? b.chapters_detail[b.chapters_detail.length - 1].number : 1;
  const firstTodo = b.chapters_detail.find((r) => r.units > 0 && r.cached_units < r.units);
  const setRange = (from, to) => { S.range = { from, to }; refreshSummary(); highlight(); fromIn.value = from; toIn.value = to; };

  const fromIn = h("input", { id: "rangeFrom", type: "number", min: 1, max: total, value: S.range.from, "aria-label": t("from"),
    onchange: () => { S.range.from = Math.max(1, +fromIn.value || 1); refreshSummary(); highlight(); } });
  const toIn = h("input", { id: "rangeTo", type: "number", min: 1, max: total, value: S.range.to, "aria-label": t("to"),
    onchange: () => { S.range.to = Math.min(total, Math.max(S.range.from, +toIn.value || total)); refreshSummary(); highlight(); } });

  body.append(h("div", { class: "card" },
    h("h2", {}, t("langs")),
    h("div", { class: "grid cols-2" },
      h("div", {}, h("label", { for: "srcLang" }, t("from_lang")), langSelect("srcLang", b.source_lang, true, (v) => saveLangs({ source_lang: v }))),
      h("div", {}, h("label", { for: "tgtLang" }, t("to_lang")), langSelect("tgtLang", b.target_lang, false, (v) => saveLangs({ target_lang: v }))))));

  const summary = h("div", { id: "summary", class: "stack" });
  const startBtn = h("button", { class: "primary", id: "startBtn", type: "button", onclick: startTranslation }, t("start"));
  body.append(h("div", { class: "card" },
    h("h2", {}, t("range")),
    h("div", { class: "row" }, h("span", {}, t("from")), fromIn, h("span", {}, t("to")), toIn, h("span", { class: "muted small" }, `/ ${total}`)),
    h("div", { class: "row", style: "margin-top:.6rem" },
      h("button", { class: "small", type: "button", onclick: () => { const f = firstTodo ? firstTodo.number : 1; setRange(f, Math.min(total, f + 2)); } }, t("preset_test")),
      h("button", { class: "small", type: "button", onclick: () => setRange(1, total) }, t("preset_all")),
      h("button", { class: "small", type: "button", onclick: () => setRange(firstTodo ? firstTodo.number : 1, total) }, t("preset_rest"))),
    summary,
    h("div", { class: "row", style: "margin-top:.8rem" }, startBtn,
      h("label", { class: "small", style: "font-weight:400;margin:0" },
        h("input", { type: "checkbox", checked: S.force, onchange: (e) => { S.force = e.target.checked; } }), " " + t("force")))));
  startBtn.disabled = running || !S.state.has_key;
  if (!S.state.has_key) body.prepend(h("div", { class: "banner warn" }, t("step1_text"), " ", h("button", { class: "link", type: "button", onclick: () => navigate("settings") }, t("go_settings"))));
  if (running && !mine) body.prepend(h("div", { class: "banner info" }, t("busy_other")));

  const panel = h("div", { id: "jobPanel" });
  body.append(panel);

  const table = h("table", {},
    h("thead", {}, h("tr", {}, h("th", {}, t("col_n")), h("th", {}, t("col_title")), h("th", {}, t("col_par")), h("th", {}, t("col_state")))),
    h("tbody", {}, b.chapters_detail.map((r) => {
      const pct = r.units ? Math.round((100 * r.cached_units) / r.units) : 100;
      return h("tr", { "data-n": r.number }, h("td", {}, r.number), h("td", {}, r.title || r.path.split("/").pop()), h("td", {}, r.units),
        h("td", {}, h("span", { class: "minibar", role: "img", "aria-label": `${pct}%` }, h("i", { style: `width:${pct}%` })), " ", `${pct}%`));
    })));
  body.append(h("div", { class: "card" }, h("div", { class: "table-wrap" }, table)));

  function refreshSummary() {
    const s = selectionSummary();
    const todo = s.units - s.cached;
    summary.replaceChildren(...[
      h("div", {}, h("strong", {}, `${t("selection")} : `), `${s.rows.length} ${t("chapters")} · ${num(s.units)} ${t("paragraphs")} · ${num(s.requests)} ${t("requests")}`,
        s.cached ? ` · ${num(s.cached)} ${t("already")}` : ""),
      h("div", { class: "muted small" }, t("tokens_est", { n: num(s.tokens), m: num(s.tokens * 1.5) })),
      h("div", { class: "hint" }, t("cost_hint")),
      todo === 0 && s.units > 0 ? h("div", { class: "banner ok" }, t("nothing")) : null].filter(Boolean));
  }
  function highlight() {
    body.querySelectorAll("tbody tr").forEach((tr) => { const n = +tr.dataset.n; tr.classList.toggle("inrange", n >= S.range.from && n <= S.range.to); });
  }
  refreshSummary(); highlight(); updateJobPanel();
}

async function saveLangs(changes) {
  try { await apiJson("POST", `/api/books/${S.bookId}/languages`, changes); await refreshBook(); await refreshState(); S.books = null; }
  catch (e) { toast(e.message, true); }
}

async function startTranslation() {
  try {
    S.state.job = await apiJson("POST", `/api/books/${S.bookId}/translate`, { from_chapter: S.range.from, to_chapter: S.range.to, force: S.force });
    S.lastJobState = "running"; render();
  } catch (e) {
    toast(e.code === "no_key" ? t("step1_text") : e.message, true);
    if (e.code === "no_key") navigate("settings");
  }
}

function updateJobPanel() {
  const panel = $("#jobPanel");
  if (!panel) return;
  const job = S.state.job;
  if (job.state === "idle" || job.book_id !== S.bookId) { panel.replaceChildren(); return; }
  const pct = job.docs_total ? Math.round((100 * job.docs_done) / job.docs_total) : 0;
  const elapsed = ((job.finished_at || Date.now() / 1000) - job.started_at);
  const parts = [];
  if (job.state === "running") {
    parts.push(h("h2", {}, t("running")),
      h("div", { class: "progress", role: "progressbar", "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": pct }, h("div", { style: `width:${pct}%` })),
      h("p", { class: "muted small", "aria-live": "polite" }, `${job.docs_done}/${job.docs_total} · ${job.label || ""}`));
  } else if (job.state === "done") {
    const failedN = job.report ? job.report.units_failed : 0;
    parts.push(h("div", { class: "banner " + (failedN ? "warn" : "ok") },
      h("strong", {}, t("done_title")), h("p", {}, t("done_text")), failedN ? h("p", {}, t("failed_n", { n: failedN })) : null,
      h("div", { class: "row" },
        h("button", { class: "primary", type: "button", onclick: () => downloadOutput(job.output_name) }, t("download")),
        h("button", { type: "button", onclick: openFolder }, t("open_folder")))));
  } else if (job.state === "cancelled") {
    parts.push(h("div", { class: "banner info" }, t("cancelled")));
  } else {
    parts.push(h("div", { class: "banner bad" }, h("strong", {}, t("failed")), h("p", {}, job.error || ""), h("p", { class: "small" }, t("resume_hint"))));
  }
  parts.push(h("div", { class: "stats" },
    h("div", {}, h("b", {}, num(job.requests)), h("span", { class: "muted small" }, t("requests_done"))),
    h("div", {}, h("b", {}, num(job.tokens_in)), h("span", { class: "muted small" }, t("tokens_in"))),
    h("div", {}, h("b", {}, num(job.tokens_out)), h("span", { class: "muted small" }, t("tokens_out"))),
    h("div", {}, h("b", {}, duration(elapsed)), h("span", { class: "muted small" }, t("elapsed")))));
  if (job.state === "running") {
    parts.push(h("div", { class: "row", style: "margin-top:.8rem" },
      h("button", { type: "button", onclick: cancelJob, disabled: /Stopping/.test(job.label) }, /Stopping/.test(job.label) ? t("stopping") : t("stop"))));
  }
  if (job.notices && job.notices.length) {
    parts.push(h("ul", { class: "notices" }, job.notices.slice(-8).map((n) => h("li", {}, n.message))));
  }
  panel.replaceChildren(h("div", { class: "card" }, parts));
}

async function cancelJob() { try { S.state.job = await apiJson("POST", "/api/job/cancel"); updateJobPanel(); } catch (e) { toast(e.message, true); } }
async function openFolder() { try { await apiJson("POST", `/api/books/${S.bookId}/open-folder`); } catch (e) { toast(e.message, true); } }
async function downloadOutput(name) {
  try {
    const res = await api("GET", `/api/books/${S.bookId}/download${name ? "?name=" + encodeURIComponent(name) : ""}`);
    const url = URL.createObjectURL(await res.blob());
    const a = h("a", { href: url, download: name || "translation.epub" });
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 10000);
  } catch (e) { toast(e.message, true); }
}

// ---------------------------------------------------------------- glossary tab
async function loadGlossary() {
  try {
    S.glossary = await apiJson("GET", `/api/books/${S.bookId}/glossary`);
    S.draft = S.glossary.manual.map((x) => ({ ...x }));
    if (S.view === "book" && S.tab === "glossary") render();
  } catch (e) { toast(e.message, true); }
}

function renderGlossaryTab(body) {
  if (!S.glossary) { loadGlossary(); body.append(h("p", { class: "muted" }, "…")); return; }
  const tbody = h("tbody");
  const rowFor = (term, i) => h("tr", {},
    h("td", {}, h("input", { type: "text", value: term.source, "aria-label": t("g_source"), oninput: (e) => { term.source = e.target.value; } })),
    h("td", {}, h("input", { type: "text", value: term.target, "aria-label": t("g_target"), oninput: (e) => { term.target = e.target.value; } })),
    h("td", {}, h("select", { "aria-label": t("g_kind"), onchange: (e) => { term.kind = e.target.value; } },
      KINDS.map((k) => h("option", { value: k, selected: term.kind === k }, t("kind_" + k))))),
    h("td", {}, h("input", { type: "text", value: term.note || "", "aria-label": t("g_note"), oninput: (e) => { term.note = e.target.value; } })),
    h("td", {}, h("button", { class: "danger small", type: "button", "aria-label": t("delete"), onclick: () => { S.draft.splice(i, 1); render(); } }, "✕")));
  S.draft.forEach((term, i) => tbody.append(rowFor(term, i)));
  body.append(h("div", { class: "card" },
    h("h2", {}, t("glossary_title")), h("p", { class: "muted" }, t("glossary_help")),
    h("div", { class: "table-wrap" }, h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, t("g_source")), h("th", {}, t("g_target")), h("th", {}, t("g_kind")), h("th", {}, t("g_note")), h("th", {}))), tbody)),
    h("div", { class: "row", style: "margin-top:.8rem" },
      h("button", { type: "button", onclick: () => { S.draft.push({ source: "", target: "", kind: "", note: "" }); render(); } }, t("g_add")),
      h("button", { class: "primary", type: "button", onclick: () => saveGlossary() }, t("g_save")))));
  body.append(h("div", { class: "card" }, h("h2", {}, t("auto_title")), h("p", { class: "muted" }, t("auto_help")),
    S.glossary.auto.length ? h("div", { class: "table-wrap" }, h("table", {}, h("tbody", {}, S.glossary.auto.map((term) => h("tr", {},
      h("td", {}, term.source), h("td", {}, term.target), h("td", { class: "muted small" }, term.kind ? t("kind_" + term.kind) : ""),
      h("td", {}, h("div", { class: "row" },
        h("button", { class: "small", type: "button", onclick: () => { S.draft.push({ ...term }); saveGlossary(); } }, t("adopt")),
        h("button", { class: "small ghost", type: "button", onclick: () => forgetAuto(term.source) }, t("forget"))))))))) : h("p", { class: "muted" }, t("none"))));
}
async function saveGlossary() {
  try { S.glossary = await apiJson("PUT", `/api/books/${S.bookId}/glossary`, { terms: S.draft }); S.draft = S.glossary.manual.map((x) => ({ ...x })); toast(t("saved")); render(); }
  catch (e) { toast(e.message, true); }
}
async function forgetAuto(source) {
  try { S.glossary = await apiJson("POST", `/api/books/${S.bookId}/glossary/remove-auto`, { source }); render(); } catch (e) { toast(e.message, true); }
}

// ---------------------------------------------------------------- files tab
function renderFilesTab(body) {
  const b = S.book;
  body.append(h("div", { class: "card" }, h("h2", {}, t("files_title")),
    b.outputs.length ? h("div", { class: "stack" }, b.outputs.map((name) => h("div", { class: "row spread" }, h("span", {}, name),
      h("button", { class: "primary small", type: "button", onclick: () => downloadOutput(name) }, t("download")))))
      : h("p", { class: "muted" }, t("no_files")),
    h("div", { class: "row", style: "margin-top:1rem" }, h("button", { type: "button", onclick: openFolder }, t("open_folder"))),
    h("p", { class: "muted small" }, `${t("folder_label")} : ${S.state.library_dir}`)));
}

// ---------------------------------------------------------------- settings
function renderSettings(root) {
  const st = S.state, cfg = st.settings;
  const keyIn = h("input", { id: "apiKey", type: "password", placeholder: t("key_ph"), autocomplete: "off", spellcheck: "false" });
  const result = h("div", { id: "keyResult", "aria-live": "polite" });
  const modelSel = h("select", { id: "model" });
  const fillModels = () => {
    const ids = [...new Set([cfg.model, ...S.models])];
    modelSel.replaceChildren(...ids.map((m) => h("option", { value: m, selected: m === cfg.model }, m)));
  };
  fillModels();
  const style = h("textarea", { id: "style", placeholder: t("style_ph") }); style.value = cfg.style_notes;
  const budget = h("input", { id: "budget", type: "number", min: 2000, max: 200000, step: 1000, value: cfg.max_input_tokens });
  const uiLang = h("select", { id: "uiLang" }, h("option", { value: "fr", selected: cfg.ui_language === "fr" }, "Français"), h("option", { value: "en", selected: cfg.ui_language === "en" }, "English"));
  const library = h("input", { id: "libDir", type: "text", value: cfg.library_dir || st.library_dir });

  async function testKey() {
    result.replaceChildren(h("span", { class: "muted" }, "…"));
    try {
      const r = await apiJson("POST", "/api/settings/test-key", { api_key: keyIn.value });
      S.models = r.models; fillModels();
      result.replaceChildren(h("div", { class: "banner " + (r.model_available ? "ok" : "warn") }, t("key_ok", { n: r.models.length }), r.model_available ? "" : " " + t("model_missing")));
    } catch (e) { result.replaceChildren(h("div", { class: "banner bad" }, e.message)); }
  }
  async function save() {
    const body = { model: modelSel.value, style_notes: style.value, max_input_tokens: +budget.value, ui_language: uiLang.value, library_dir: library.value.trim() === st.library_dir ? cfg.library_dir : library.value.trim() };
    if (keyIn.value.trim()) body.api_key = keyIn.value.trim();
    try { S.state = await apiJson("POST", "/api/settings", body); LANG = S.state.settings.ui_language; keyIn.value = ""; S.books = null; toast(t("saved")); render(); }
    catch (e) { toast(e.message, true); }
  }
  async function removeKey() { try { S.state = await apiJson("POST", "/api/settings", { clear_key: true }); render(); } catch (e) { toast(e.message, true); } }

  root.append(h("h1", {}, t("settings_title")),
    h("div", { class: "card" }, h("h2", {}, t("key_title")),
      h("p", { class: st.has_key ? "" : "muted" }, st.has_key ? t("key_saved", { hint: st.key_hint }) : t("key_none")),
      h("label", { for: "apiKey" }, t("key_title")), keyIn, h("p", { class: "hint" }, t("key_help")),
      h("div", { class: "row", style: "margin-top:.6rem" }, h("button", { type: "button", onclick: testKey }, t("test_key")),
        st.has_key ? h("button", { class: "danger", type: "button", onclick: removeKey }, t("remove_key")) : null), result),
    h("div", { class: "card" }, h("label", { for: "model" }, t("model")), modelSel, h("p", { class: "hint" }, t("model_help")),
      h("details", { style: "margin-top:1rem" }, h("summary", {}, t("advanced")),
        h("div", { class: "stack", style: "margin-top:.8rem" },
          h("div", {}, h("label", { for: "style" }, t("style")), style),
          h("div", {}, h("label", { for: "budget" }, t("budget")), budget, h("p", { class: "hint" }, t("budget_help"))),
          h("div", {}, h("label", { for: "uiLang" }, t("ui_lang")), uiLang),
          h("div", {}, h("label", { for: "libDir" }, t("library")), library)))),
    h("div", { class: "row" }, h("button", { class: "primary", type: "button", onclick: save }, t("save"))));
}

// ---------------------------------------------------------------- help
function renderHelp(root) {
  root.append(h("h1", {}, t("help_title")),
    h("div", { class: "card" }, h("ol", { class: "steps" }, ["help_1", "help_2", "help_3", "help_4"].map((k) => h("li", {}, t(k))))),
    h("div", { class: "card" }, ["cost", "stop", "priv", "cut"].map((k) => h("details", { style: "margin:.5rem 0" }, h("summary", {}, t("faq_" + k)), h("p", {}, t("faq_" + k + "_a"))))));
}

// ---------------------------------------------------------------- polling & boot
async function tick() {
  if (!TOKEN || connectionLost || !S.state) return;
  S.tick++;
  try {
    const wasRunning = S.state.job.state === "running";
    if (wasRunning || S.tick % 10 === 0) {
      const job = await apiJson("GET", "/api/job");
      S.state.job = job;
      if (S.view === "book" && S.tab === "translate") updateJobPanel();
      if (wasRunning && job.state !== "running") {
        await refreshState();
        S.books = null;
        if (S.view === "book") { await refreshBook(); render(); }
      }
    }
    if (S.tick % 15 === 0) S.state = await apiJson("GET", "/api/state");
  } catch (_) { /* connection errors are surfaced by api() */ }
}

async function boot() {
  $("#langBtn").addEventListener("click", async () => {
    LANG = LANG === "fr" ? "en" : "fr";
    try { S.state = await apiJson("POST", "/api/settings", { ui_language: LANG }); } catch (_) { /* keep local */ }
    render();
  });
  $("#quitBtn").addEventListener("click", async () => {
    if (!confirm(t("quit_confirm"))) return;
    try { await api("POST", "/api/quit"); $("#app").replaceChildren(h("div", { class: "banner ok" }, t("closed"))); connectionLost = true; }
    catch (e) { toast(e.message, true); }
  });
  if (!TOKEN) { render(); return; }
  try {
    await refreshState();
    LANG = S.state.settings.ui_language || "fr";
    if (!S.state.has_key) S.view = "settings";
    render();
    setInterval(tick, 1000);
  } catch (e) { if (!connectionLost) { $("#app").replaceChildren(h("div", { class: "banner bad" }, `${t("err_prefix")}: ${e.message}`)); } }
}
boot();
