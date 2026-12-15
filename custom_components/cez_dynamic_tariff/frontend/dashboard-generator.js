/* Uses the signed-in administrator's HA connection. No tokens or external assets. */
function cezSameConfig(left, right) {
  const canonical = value => Array.isArray(value) ? value.map(canonical)
    : value && typeof value === "object"
      ? Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])]))
      : value;
  return JSON.stringify(canonical(left)) === JSON.stringify(canonical(right));
}

function cezGuardHdoTemplates(value) {
  // Vstup/výstup: JSON podstrom pohledů. Pole a objekty vracíme jako nové kopie,
  // primitivní hodnoty zachováme. Běží synchronně při náhledu, bez I/O a bez
  // zápisu do HA; uložení dál podléhá původním kontrolám kolizí a souběhu.
  // Starší místní karta posílala atribut hdo_entity přímo do is_state(). Při
  // startu/reloadu cenový senzor nemusí existovat a atribut vrací None. Projdeme
  // pouze kopii pohledů; ostatní karty, ceny, odkazy a místní údaje zachováme.
  // Volání s proměnnou hdo změníme na čtení stavu až po kontrole typu a celého
  // entity_id. Neplatný vstup znamená false pro NT i VT, tedy „neznámé“.
  // Slug nepřipouští okrajová/dvojitá podtržítka. \Z je absolutní konec
  // řetězce (na rozdíl od $ odmítá i koncový nový řádek).
  // Výstup už neobsahuje původní volání, takže opakovaný náhled je idempotentní.
  if (typeof value === "string" && value.includes("hdo_entity")) {
    return value.replace(/is_state\(\s*hdo\s*,\s*(['"])(on|off)\1\s*\)/g,
      (_, quote, state) => `(hdo is string and hdo | regex_match('^[a-z0-9]+(?:_[a-z0-9]+)*[.][a-z0-9]+(?:_[a-z0-9]+)*\\\\Z') and states(hdo) == '${state}')`);
  }
  if (Array.isArray(value)) return value.map(cezGuardHdoTemplates);
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, cezGuardHdoTemplates(item)]));
  }
  return value;
}

function cezAddAccountingRecovery(view, generated) {
  // Vstupy jsou kopie místního detailu a nová šablona s registry entity_id.
  // Hledáme vlastní složenou kartu podle neměnného nadpisu jejího stavu.
  // Existující kartu zachováme, jinak přidáme právě jednu do poslední sekce.
  // Nedotýkáme se faktur, hlavního pohledu ani editoru záloh. Žádné I/O.
  const find = value => {
    if (!value || typeof value !== "object") return null;
    if (value.type === "vertical-stack" && value.cards?.some(card =>
      card.type === "markdown" && card.content?.includes("## Dotažení historie"))) return value;
    for (const item of Object.values(value)) {
      if (Array.isArray(item)) { for (const child of item) { const found = find(child); if (found) return found; } }
      else { const found = find(item); if (found) return found; }
    }
    return null;
  };
  const card = find(generated);
  if (!card || find(view)) return view;
  const copy = JSON.parse(JSON.stringify(card));
  if (view.sections?.length) {
    const section = view.sections[view.sections.length - 1];
    section.cards = [...(section.cards || []), copy];
  } else view.cards = [...(view.cards || []), copy];
  return view;
}

function cezNeutralCheckpoint(value) {
  // Starší bod mohl být obnovený výpočet HA. Jeho původ nelze odhadnout
  // jako fakturu ČEZ. Změníme pouze obecné označení, žádné místní částky.
  if (typeof value === "string") return value
    .replace("je převzatý z odečtu dodavatele.", "má původ **{{ {'manual_verified':'ručně ověřený základ','ha_recovery':'obnovený výpočet HA','supplier':'odečet dodavatele'}.get(state_attr(a,'reference_source'),'starší základ s neurčeným původem') }}**.")
    .replace("Celkový základ z ČEZ je k", "Uložený kontrolní základ je k")
    .replace("od součtu ČEZ lišit", "od kontrolního součtu lišit");
  if (Array.isArray(value)) return value.map(cezNeutralCheckpoint);
  if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, cezNeutralCheckpoint(v)]));
  return value;
}

function cezFindCards(node, predicate) {
  // Projde uložené i vnořené karty ve stromu Lovelace bez změny konfigurace.
  if (!node || typeof node !== "object") return [];
  const matches = predicate(node) ? [node] : [];
  for (const item of Object.values(node)) matches.push(...cezFindCards(item, predicate));
  return matches;
}

function cezRepairChartTooltips(value, generated) {
  // Vstup: kopie místního pohledu a aktuální přibalené pohledy s entity_id.
  // Výstup: stejná sestava, pouze tooltip známých účetních Apex grafů je nový.
  // Šablona je jediný zdroj formatteru; žádný výpočet, série ani rozsah času se
  // nepřebírá. Párujeme typ a přesný nadpis, jiné uživatelovy grafy neměníme.
  // Probíhá synchronně při náhledu, bez zápisu do HA. Chybějící protějšek se
  // ponechá; opakované volání je idempotentní. Komentáře uvnitř EVAL funkce
  // zůstanou součástí JSON/YAML exportu i konfigurace uložené přes websocket.
  const tooltips = new Map();
  const isChart = node => node.type === "custom:apexcharts-card";
  for (const card of cezFindCards(generated, isChart)) {
    if (card.apex_config?.tooltip?.custom) tooltips.set(card.header?.title, card.apex_config.tooltip);
  }
  for (const card of cezFindCards(value, isChart)) {
    const tooltip = tooltips.get(card.header?.title);
    if (tooltip) card.apex_config = { ...card.apex_config, tooltip: JSON.parse(JSON.stringify(tooltip)) };
  }
  return value;
}

function cezUpdateMeterGaps(view, generated) {
  // Z náhledu serveru přeneseme jen označený blok s aktuálním ID senzoru
  // a jazykem. Zachováme vlastní obsah, umístění i další nastavení karty.
  const isSavings = card => card.type === "markdown" && typeof card.content === "string"
    && (card.title === "Jak číst úspory" || card.content.includes("## Dnes od půlnoci")
      || card.content.includes("{# cez_meter_gaps:"));
  const block = /\{# cez_meter_gaps:[\s\S]*?\{# \/cez_meter_gaps #\}/;
  const source = cezFindCards(generated, isSavings)[0]?.content.match(block)?.[0];
  if (!source) return;
  for (const card of cezFindCards(view, isSavings)) {
    card.content = block.test(card.content) ? card.content.replace(block, () => source)
      : card.content.trimEnd() + "\n\n" + source;
  }
}

function cezUpdatePriceStrategy(view, generated) {
  // Synchronizujeme pouze známé cenové karty s novou šablonou. Registry ID
  // už vyřešil server. Ostatní místní karty, navigaci, grafy a data zachováme.
  // Kopírujeme obsah, nikoli celé pohledy; opakovaný náhled nic neduplikuje.
  const titles = new Set(["Pásmo obchodní ceny", "Aktuální HDO a cenové pásmo",
    "Nejbližší levnější odběr", "Ceník odběrného místa", "Celková cena dnes",
    "Celková cena zítra", "Procentní pásma dnes", "Procentní pásma zítra"]);
  const managed = new Map();
  let selector = null, present = false;
  const walk = (value, fn) => {
    if (!value || typeof value !== "object") return;
    fn(value);
    for (const child of Object.values(value)) {
      if (Array.isArray(child)) child.forEach(item => walk(item, fn));
      else if (child && typeof child === "object") walk(child, fn);
    }
  };
  walk(generated, card => {
    if (card.type === "markdown" && titles.has(card.title)) managed.set(card.title, card.content);
    if (card.type === "entities" && card.title === "Způsob výpočtu dynamického tarifu") selector = card;
  });
  walk(view, card => {
    if (card.type === "markdown" && managed.has(card.title)) card.content = managed.get(card.title);
    if (card.type === "entities" && card.title === "Způsob výpočtu dynamického tarifu") present = true;
  });
  if (selector && !present) {
    const cards = view.sections?.[0]?.cards || view.cards;
    if (Array.isArray(cards)) cards.push(JSON.parse(JSON.stringify(selector)));
  }
  return view;
}

function cezUpdateAccountingDocuments(view, generated) {
  // Doplníme stejné upozornění do místních účetních souhrnů. Ostatní obsah,
  // registry entity_id, složení a subviews zůstávají z místního dashboardu.
  // Zdroj je aktuální šablona po překladu ID. Značka zaručuje idempotenci.
  const marker = "{# cez_accounting_estimate #}";
  let status = "", admin = null, costDisplay = "", costRow = "";
  const walk = (node, callback) => {
    if (!node || typeof node !== "object") return;
    callback(node);
    Object.values(node).forEach(value => {
      if (Array.isArray(value)) value.forEach(child => walk(child, callback));
      else if (value && typeof value === "object") walk(value, callback);
    });
  };
  walk(generated, card => {
    if (card.type === "markdown" && card.content?.includes(marker)) {
      status = card.content.slice(card.content.indexOf(marker));
      // Sdílíme stejný výpočet i text s přibalenou šablonou. V místní
      // sestavě měníme jen řádek nákladů, žádné faktury nebo ostatní karty.
      const start = card.content.indexOf("{# cez_period_cost_display:");
      const endMarker = "{# /cez_period_cost_display #}";
      const end = card.content.indexOf(endMarker, start);
      if (start >= 0 && end >= 0) {
        costDisplay = card.content.slice(start, end + endMarker.length);
        costRow = card.content.split("\n").find(line => line.startsWith("| {{ 'Náklady dosud – orientačně'")) || "";
      }
    }
    if (card.type === "button" && card.name === "Vyúčtování a ceníky – nastavení integrace") admin = card;
  });
  let hasAdmin = false;
  walk(view, card => {
    if (card.type === "markdown" && card.content?.includes("## Vyúčtování")) {
      if (costDisplay && costRow) {
        // Odstranění pouze našeho označeného bloku zajistí idempotenci.
        // Bez známé peněžní částky šablona dál přizná chybějící údaje.
        card.content = card.content.replace(/\{# cez_period_cost_display:[\s\S]*?\{# \/cez_period_cost_display #\}\n?/, "");
        card.content = costDisplay + "\n" + card.content.replace(/^\| (?:Náklady dosud|\{\{ 'Náklady dosud – orientačně')[^\n]*$/m, costRow);
      }
      const old = card.content.indexOf(marker);
      if (old >= 0) card.content = card.content.slice(0, old).trimEnd();
      // Blok ze šablony zahrnuje i samostatnou část odhadu HDO.
      if (status) card.content = card.content.trimEnd() + "\n\n" + status;
      card.content = card.content.replaceAll("Chybí historická cena pro", "Chybí přesné historické ocenění pro");
    }
    if (card.type === "button" && card.name === admin?.name) hasAdmin = true;
  });
  if (admin && !hasAdmin) {
    const target = view.sections?.at(-1) || view;
    target.cards = [...(target.cards || []), JSON.parse(JSON.stringify(admin))];
  }
  return view;
}

// Aktualizujeme pouze jednoznačně identifikované karty v příslušném
// pohledu. Náhled drží původní konfiguraci pro kontrolu souběžné editace.
function cezCardUpdates(current, generated) {
  const changes = [];
  for (const [index, template] of generated.views.entries()) {
    const view = current.views.find(v => v.path === template.path);
    if (!view?.sections || !template.sections) continue;
    for (const [section, group] of template.sections.entries()) {
      for (const card of group.cards || []) {
        const match = other => other.type === card.type && (
          card.type === "custom:cez-accounting-insights" ? other.mode === card.mode :
          card.title && other.title === card.title);
        const matches = [];
        view.sections.forEach((s,i) => (s.cards || []).forEach((other,j) => {
          if (match(other)) matches.push([i,j,other]);
        }));
        if (matches.length > 1) continue;
        const [i,j,previous] = matches[0] || [section,null,null];
        if (!previous && (card.type !== "custom:cez-accounting-insights" ||
            !view.sections[i]?.cards || group.cards[0]?.heading !== view.sections[i].cards[0]?.heading)) continue;
        if (cezSameConfig(previous,card)) continue;
        changes.push({path:view.path,i,j,previous,card,index});
      }
    }
  }
  return changes;
}

async function cezApplyCards(ws, original, changes) {
  // Zápis je jednorázový a až po kontrole celé konfigurace. Neúspěšné
  // potvrzení nevyvolá slepý druhý zápis ani přepsání změny jiného správce.
  if (!changes.length) return;
  const config = JSON.parse(JSON.stringify(original));
  for (const change of changes) {
    const cards = config.views.find(v => v.path === change.path).sections[change.i].cards;
    if (change.j === null) cards.push(change.card);
    else cards[change.j] = change.card;
  }
  if (!cezSameConfig(original,await ws({type:"lovelace/config"}))) throw Error("overview_changed");
  await ws({type:"lovelace/config/save",config});
  if (!cezSameConfig(config,await ws({type:"lovelace/config"}))) throw Error("verify_failed");
}

function reuseCurrentCezViews(generated, current) {
  // Převzaté místní složení včetně všech detailů zachováme; opravíme pouze
  // čtení HDO a tooltipy účetních grafů. Nové instalace používají tutéž šablonu.
  const base = "cez-dynamic-tariff";
  const main = current?.views?.find(view => view.path === base);
  if (!main) return generated;
  const path = generated.views[0].path;
  const suffixes = ["", "-detaily", "-zalohy"];
  const views = generated.views.map((fallback, index) => {
    const source = current.views.find(view => view.path === base + suffixes[index]);
    if (!source) return fallback;
    const cloned = cezNeutralCheckpoint(cezGuardHdoTemplates(JSON.parse(JSON.stringify(source).replaceAll(`/lovelace/${base}`, `/lovelace/${path}`))));
    cezRepairChartTooltips(cloned, generated);
    cezUpdatePriceStrategy(cloned, fallback);
    cezUpdateAccountingDocuments(cloned, fallback);
    cezUpdateMeterGaps(cloned, fallback);
    // Starším pohledům doplníme jen chybějící přehled. Přesunutou kartu
    // nekopírujeme podruhé a existující nastavení uživatele zachováme.
    for (const [i,section] of (fallback.sections || []).entries()) {
      const card = section.cards?.find(c => c.type === "custom:cez-accounting-insights");
      if (!card || !cloned.sections?.[i]?.cards) continue;
      const previous = cloned.sections.flatMap(s=>s.cards || [])
        .find(c=>c.type === card.type && c.mode === card.mode);
      if (!previous) cloned.sections[i].cards.push(JSON.parse(JSON.stringify(card)));
      // Opravit jen zástupný odkaz starší šablony. Ruční výběr ponechat.
      else if (previous.valid_until === "sensor.cez_dynamic_tariff_hdo_valid_until_unavailable" && card.valid_until)
        previous.valid_until = card.valid_until;
    }
    if (index === 1) cezAddAccountingRecovery(cloned, fallback);
    cloned.path = path + suffixes[index];
    cloned.subview = index > 0;
    if (!index) cloned.title = generated.views[0].title;
    return cloned;
  });
  return { views };
}

async function appendCezViews(callWS, config) {
  const views = config?.views;
  if (!Array.isArray(views) || views.length !== 3
      || views.some(view => !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(view.path))
      || new Set(views.map(view => view.path)).size !== views.length
      || views[0].subview || !views[1].subview || !views[2].subview) {
    throw new Error("invalid_views");
  }
  const panels = await callWS({ type: "get_panels" });
  if (panels.lovelace?.config?.mode === "yaml") throw new Error("yaml_dashboard");
  let current;
  try { current = await callWS({ type: "lovelace/config" }); }
  catch { throw new Error("overview_not_editable"); }
  if (!Array.isArray(current?.views)) throw new Error("overview_not_editable");
  const collision = views.find(view => current.views.some(existing => existing.path === view.path));
  if (collision) {
    const error = new Error("view_exists"); error.view_path = collision.path; throw error;
  }
  const merged = { ...current, views: [...current.views, ...views] };
  // Recheck after the async read. Refuse to save a stale configuration.
  const latest = await callWS({ type: "lovelace/config" });
  if (!cezSameConfig(current, latest)) throw new Error("overview_changed");
  try { await callWS({ type: "lovelace/config/save", config: merged }); }
  catch {
    // A disconnected response does not prove the save failed. Never roll back
    // or delete views: that could discard an edit the user made in the meantime.
    try {
      const saved = await callWS({ type: "lovelace/config" });
      if (cezSameConfig(saved, merged)) return { view_path: views[0].path };
    } catch { /* report an unconfirmed save */ }
    throw new Error("save_unconfirmed");
  }
  return { view_path: views[0].path };
}

class CezDashboardGenerator extends HTMLElement {
  constructor() {
    super(); this.attachShadow({ mode: "open" }); this._busy = false;
  }
  set hass(value) {
    this._hass = value;
    if (this.isConnected && !this._initialized) this._initialize();
    const menu = this.shadowRoot.querySelector("ha-menu-button"); if (menu) menu.hass = value;
  }
  set narrow(value) { this._narrow = value; }
  connectedCallback() {
    if (this._hass && !this._initialized) this._initialize();
    if (this._preview) this._checkApexCharts(this._preview.config);
  }
  disconnectedCallback() { clearTimeout(this._apexTimer); }
  _get(id) { return this.shadowRoot.getElementById(id); }
  _initialize() {
    this._initialized = true;
    this._cs = (this._hass.language || "cs").startsWith("cs");
    const t = (cs, en) => this._cs ? cs : en;
    this.shadowRoot.innerHTML = `<style>
      :host{display:block;height:100%;overflow:auto;color:var(--primary-text-color);background:var(--primary-background-color);font-family:Roboto,Arial,sans-serif}
      header{display:flex;align-items:center;gap:12px;padding:12px 16px;background:var(--app-header-background-color,var(--primary-color));color:var(--app-header-text-color,#fff)}
      h1{font-size:20px;margin:0}main{max-width:900px;margin:auto;padding:20px}.card{padding:20px;margin-bottom:20px;border:1px solid var(--divider-color);border-radius:16px;background:var(--card-background-color,#fff)}
      .fields{display:grid;grid-template-columns:1fr 1fr;gap:16px}label{display:flex;flex-direction:column;gap:6px}input,textarea{box-sizing:border-box;width:100%;padding:12px;font:inherit;border:1px solid var(--divider-color,#aaa);border-radius:8px;background:var(--card-background-color,#fff);color:var(--primary-text-color)}
      textarea{min-height:250px;font-family:monospace;font-size:12px}.actions{display:flex;gap:12px;flex-wrap:wrap;margin-top:16px}button{padding:12px 18px;border:0;border-radius:10px;color:var(--text-primary-color,#fff);background:var(--primary-color,#03a9f4);font:inherit;cursor:pointer}button:disabled{opacity:.5;cursor:default}a{color:var(--primary-color,#0288d1)}p{line-height:1.5}[hidden]{display:none!important}
      @media(max-width:600px){main{padding:12px}.fields{grid-template-columns:1fr}}
    </style><header><ha-menu-button></ha-menu-button><h1>ČEZ – Generate dashboard</h1></header>
    <main><a href="/config/integrations/integration/cez_dynamic_tariff">${t("Zpět do integrace","Back to integration")}</a>
    <div class="card"><h2>${t("Vygenerovat současný přehled","Generate the current overview")}</h2>
      <p>${t("Stejné složení hlavní stránky, detailů a pomocného editoru záloh. Hlavní pohled se přidá do horní lišty Overview (/lovelace).","The current main view, details and auxiliary advances editor. Adds the main view to the top tab bar of Overview (/lovelace).")}</p>
      <div class="fields"><label>${t("Název v horní liště","Top tab title")}<input id="title" maxlength="120" value="ČEZ – cena a vyúčtování"></label>
      <label>${t("Adresa pohledu","View path")}<input id="path" maxlength="60" value="cez-dynamic-tariff" spellcheck="false"></label></div>
      <p>${t("Grafy vyžadují ApexCharts Card (stejně jako současný dashboard). Generátor ji neinstaluje. Chybějící senzory se označí; nejsou nulová spotřeba.","Charts require ApexCharts Card, as in the current dashboard. It is not installed by the generator. Missing sensors are flagged; they do not represent zero consumption.")}</p>
      <button id="preview" disabled>${t("Generate dashboard · náhled","Generate dashboard · preview")}</button>
    </div><div class="card" id="result" hidden><h2>${t("Připravené pohledy","Prepared views")}</h2>
      <p>${t("Hlavní přehled · Detaily · Pomocný editor záloh. Existující pohledy se zachovají.","Main overview · Details · Auxiliary advances editor. Existing views are preserved.")}</p>
      <div id="updates"></div>
      <p id="warning" hidden></p><p id="apex-warning" role="status" hidden></p>
      <label>${t("YAML tří pohledů (views)","YAML for three views")}<textarea id="yaml" readonly spellcheck="false"></textarea></label>
      <div class="actions"><button id="create">${t("Přidat do horní lišty","Add to the top tab bar")}</button><button id="copy">${t("Kopírovat YAML","Copy YAML")}</button><button id="download">${t("Stáhnout YAML","Download YAML")}</button></div>
    </div><div class="card" id="status-box" hidden><p id="status" role="status" aria-live="polite"></p><a id="open" hidden>${t("Otevřít pohled","Open view")}</a></div></main>`;
    const menu = this.shadowRoot.querySelector("ha-menu-button"); menu.hass = this._hass; menu.narrow = this._narrow;
    for (const id of ["title", "path"]) this._get(id).addEventListener("input", () => {
      this._preview = null; this._get("result").hidden = true;
    });
    this._get("preview").addEventListener("click", () => this._generate());
    this._get("create").addEventListener("click", () => this._create());
    this._get("copy").addEventListener("click", () => this._copy());
    this._get("download").addEventListener("click", () => this._download());
    this._loadEntry();
  }
  _status(message, path = null) {
    this._get("status-box").hidden = false; this._get("status").textContent = message;
    this._get("open").hidden = !path;
    if (path) this._get("open").href = `/lovelace/${encodeURIComponent(path)}`;
  }
  _setBusy(value) {
    this._busy = value;
    for (const id of ["title", "path", "preview", "create"]) this._get(id).disabled = value;
  }
  async _loadEntry() {
    if (!this._hass.user?.is_admin) {
      this._status(this._cs ? "Generátor je dostupný pouze správci HA." : "The generator requires an HA administrator."); return;
    }
    try {
      const entries = await this._hass.callWS({ type: "cez_dynamic_tariff/dashboard/entries" });
      const selected = new URLSearchParams(window.location.search).get("entry_id");
      this._entryId = entries.find(entry => entry.entry_id === selected)?.entry_id
        || (entries.length === 1 ? entries[0].entry_id : null);
      if (!this._entryId) throw new Error("entry_not_found");
      this._get("preview").disabled = false;
    } catch { this._status(this._cs ? "Integrace ČEZ není dostupná." : "The ČEZ integration is unavailable."); }
  }
  _offerUpdates(current, generated) {
    const area = this._get("updates");
    area.replaceChildren();
    const changes = cezCardUpdates(current, generated);
    if (!changes.length) return;
    const boxes = changes.map(change => {
      const row = document.createElement("details");
      const title = document.createElement("summary");
      title.textContent = change.path+" · "+(change.card.title || change.card.mode);
      const diff = document.createElement("pre");
      diff.style.cssText = "white-space:pre-wrap;overflow-wrap:anywhere";
      diff.textContent = (this._cs?"Původní":"Before")+"\n"+JSON.stringify(change.previous,null,2)+
        "\n"+(this._cs?"Nová":"After")+"\n"+JSON.stringify(change.card,null,2);
      const choice = document.createElement("input"); choice.type = "checkbox"; choice.style.width = "auto";
      const label = document.createElement("label");
      label.append(choice,this._cs?"Převzít tuto kartu":"Use this card");
      row.append(title,diff,label); area.append(row); return choice;
    });
    const button = document.createElement("button");
    button.textContent = this._cs?"Uložit vybrané karty":"Save selected cards";
    area.append(button);
    button.onclick = async () => {
      const selected = changes.filter((_,i)=>boxes[i].checked);
      if (!selected.length || this._busy) return;
      this._setBusy(true); button.disabled = true;
      try {
        await cezApplyCards(m=>this._hass.callWS(m),current,selected);
        this._status(this._cs?"Vybrané karty byly uloženy a ověřeny.":"Saved and verified.");
      } catch {
        this._status(this._cs?"Uložení nebylo potvrzeno. Obnovte náhled a ověřte stav.":"Save not confirmed. Refresh the preview.");
      } finally { this._setBusy(false); }
    };
  }

  async _generate() {
    if (this._busy || !this._entryId) return;
    this._get("updates").replaceChildren();
    this._setBusy(true); this._preview = null; this._get("result").hidden = true;
    try {
      const result = await this._hass.callWS({type:"cez_dynamic_tariff/dashboard/preview",entry_id:this._entryId,
        title:this._get("title").value.trim(),view_path:this._get("path").value.trim(),
        language:this._cs ? "cs" : "en"});
      try {
        const current = await this._hass.callWS({ type: "lovelace/config" });
        this._offerUpdates(current, result.config);
        const config = reuseCurrentCezViews(result.config, current);
        if (config !== result.config) {
          result.config = config;
          // JSON is valid YAML too; no extra parser or network resource needed.
          result.yaml = JSON.stringify(config, null, 2);
        }
      } catch { /* No manual Overview: use the bundled template for export. */ }
      this._preview = result; this._get("yaml").value = result.yaml;
      const missing = [...result.missing_entities, ...result.missing_hdo_sources];
      this._get("warning").hidden = !missing.length;
      this._get("warning").textContent = `${this._cs ? "Zatím nedostupné entity:" : "Currently unavailable entities:"} ${missing.join(", ")}`;
      this._get("result").hidden = false;
      this._checkApexCharts(result.config);
      this._status(this._cs ? "Náhled připraven. Do dashboardu se zatím nic nezapsalo." : "Preview ready. No dashboard changes have been saved.");
    } catch { this._status(this._cs ? "Náhled se nepodařilo vytvořit. Ověřte název, adresu a připojení." : "Preview failed. Check the title, path and connection."); }
    finally { this._setBusy(false); }
  }
  _checkApexCharts(config) {
    // Kontrola běží vedle náhledu. Po třech sekundách ukáže stav modulu,
    // registrace po tomto čase varování také skryje. Nový náhled ruší starý
    // časovač a pozdní výsledek se nepromítne do jiné konfigurace.
    clearTimeout(this._apexTimer);
    const warning = this._get("apex-warning");
    warning.hidden = true;
    const tag = "apexcharts-card";
    if (customElements.get(tag)
        || !cezFindCards(config, card => card.type === "custom:" + tag).length) return;
    if (!this._watchingApex) {
      this._watchingApex = true;
      customElements.whenDefined(tag).then(() => {
        clearTimeout(this._apexTimer);
        warning.hidden = true;
      });
    }
    this._apexTimer = setTimeout(() => {
      if (this._preview?.config !== config || customElements.get(tag)) return;
      warning.textContent = this._cs
        ? "ApexCharts Card se v náhledu zatím nenačetla. Zkontrolujte její zdroj v nastavení dashboardů."
        : "ApexCharts Card has not loaded in the preview yet. Check its resource in dashboard settings.";
      warning.hidden = false;
    }, 3000);
    this._loadApexCharts(config);
  }
  async _loadApexCharts(config) {
    // HA načítá Lovelace moduly při otevření dashboardu; generátor může být
    // první otevřený panel. Zkusíme pouze existující modul ApexCharts uvedený
    // mezi zdroji HA. Jinak čekáme na registraci a případně zobrazíme radu.
    try {
      const resources = await this._hass.callWS({ type: "lovelace/resources" });
      if (!this.isConnected || this._preview?.config !== config || customElements.get("apexcharts-card")) return;
      for (const resource of resources) {
        if (resource.type !== "module") continue;
        const url = new URL(resource.url, this._hass.auth.data.hassUrl);
        if (/\/apexcharts-card(?:\.min)?\.js$/i.test(url.pathname)) await import(url.href);
        if (customElements.get("apexcharts-card")) break;
      }
    } catch { /* Nedostupný zdroj zaznamená kontrola registrace. */ }
  }
  async _create() {
    if (this._busy || !this._preview) return;
    this._setBusy(true);
    try {
      const result = await appendCezViews(message => this._hass.callWS(message), this._preview.config);
      this._status(this._cs ? "Přehled byl přidán do horní lišty Overview." : "The view was added to Overview's top tab bar.", result.view_path);
    } catch (error) {
      const messages = {
        view_exists: ["Pohled s touto adresou už existuje. Nevytváří se další kopie. Můžete jej otevřít nebo zadat jinou adresu.", "A view with this path already exists. No duplicate was created. Open it or choose another path."],
        yaml_dashboard: ["Overview je spravovaný v YAML. Vložte vygenerované views do jeho konfigurace ručně.", "Overview is managed in YAML. Add the generated views to its configuration manually."],
        overview_not_editable: ["Overview nemá ručně spravovanou konfiguraci. Nejdříve jej převezměte do ruční správy v HA.", "Overview has no manually managed configuration. Take control of it in HA first."],
        overview_changed: ["Dashboard se mezitím změnil. Klikněte znovu na přidání; nové změny se zachovají.", "The dashboard changed in the meantime. Retry adding the view; existing edits will be preserved."],
        save_unconfirmed: ["Uložení není potvrzené. Ověřte horní lištu; YAML můžete stáhnout. Žádný pohled se nemaže.", "The save is unconfirmed. Check the top tab bar; YAML can be downloaded. No views are deleted."],
      };
      this._status(messages[error.message]?.[this._cs ? 0 : 1] || (this._cs ? "Pohled se nepodařilo přidat." : "The view could not be added."), error.view_path);
    } finally { this._setBusy(false); }
  }
  async _copy() {
    try { await navigator.clipboard.writeText(this._get("yaml").value); }
    catch { this._get("yaml").focus(); this._get("yaml").select(); }
  }
  _download() {
    if (!this._preview) return;
    const url = URL.createObjectURL(new Blob([this._get("yaml").value], {type:"application/yaml;charset=utf-8"}));
    const link = document.createElement("a"); link.href = url; link.download = "cez-dashboard-views.yaml"; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
if (!customElements.get("cez-dynamic-tariff-dashboard-generator")) {
  customElements.define("cez-dynamic-tariff-dashboard-generator", CezDashboardGenerator);
}
