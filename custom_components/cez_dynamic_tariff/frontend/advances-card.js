/* Monthly bookkeeping UI. All financial data stays in the user's Home Assistant. */
class CezAdvancesCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._drafts = new Map();
    this._busy = false;
  }

  setConfig(config) {
    this._config = { entity: "sensor.cez_dynamic_tariff_accounting_status", ...config };
    this._signature = null;
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._config) return;
    const a = hass.states[this._config.entity]?.attributes;
    const signature = JSON.stringify(a && [a.billing_start, a.billing_end,
      a.monthly_advances, a.advance_mode, a.automatic_advances,
      a.automatic_advances_from]);
    if (signature !== this._signature) {
      this._signature = signature;
      this._render();
    }
  }

  getCardSize() { return 12; }
  getGridOptions() { return { columns: 12, min_columns: 6, rows: 14 }; }

  _node(tag, text, cls) {
    const e = document.createElement(tag);
    if (text !== undefined) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  }

  async _call(service, data, month) {
    if (this._busy) return;
    this._busy = true;
    this._error = "";
    const buttons = this.shadowRoot.querySelectorAll("button,input");
    buttons.forEach(b => { b.disabled = true; });
    try {
      await this._hass.callService("cez_dynamic_tariff", service, {
        entry_id: this._hass.states[this._config.entity].attributes.entry_id,
        ...data,
      });
      if (month) this._drafts.delete(month);
      this._notice = "Uloženo do evidence záloh.";
    } catch (error) {
      this._error = error.message || "Změnu se nepodařilo uložit.";
    } finally {
      this._busy = false;
      this._render();
    }
  }

  _render() {
    const root = this.shadowRoot;
    root.replaceChildren();
    const style = this._node("style");
    style.textContent = `
      :host{display:block;color:var(--primary-text-color);font-family:var(--paper-font-body1_-_font-family,Roboto,Arial,sans-serif)}
      ha-card{display:block;padding:20px;border-radius:var(--ha-card-border-radius,16px);background:var(--card-background-color,#fff);border:1px solid var(--divider-color,#e1e5e8)}
      h2{font-size:24px;font-weight:500;margin:0 0 8px}p{line-height:1.45;margin:8px 0 16px;color:var(--secondary-text-color)}
      .settings{display:flex;gap:10px;align-items:flex-start;padding:12px;background:var(--secondary-background-color);border-radius:10px;margin:12px 0}
      .settings input{margin-top:4px;accent-color:var(--primary-color);width:18px;height:18px;flex:none}
      .settings small{display:block;color:var(--secondary-text-color);line-height:1.4;margin-top:4px}
      .row{border-top:1px solid var(--divider-color);padding:14px 0}
      .heading{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px;font-weight:500}
      .badge{font-size:12px;border-radius:20px;padding:4px 9px;background:var(--secondary-background-color);white-space:nowrap}
      .paid{color:#13743b;background:#dff1e5}.partial{color:#915c00;background:#fff0cf}.auto{color:#65509b;background:#eee8fb}
      .fields{display:grid;grid-template-columns:1fr 1fr;gap:10px}label{font-size:13px;color:var(--secondary-text-color)}
      input[type=number]{box-sizing:border-box;width:100%;min-width:0;margin-top:4px;padding:10px;border:1px solid var(--divider-color);border-radius:8px;background:var(--card-background-color);color:var(--primary-text-color);font:inherit;font-size:16px}
      .actions{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px}.remaining{margin-right:auto;font-size:13px;color:var(--secondary-text-color)}
      button{font:inherit;border:1px solid var(--primary-color);border-radius:8px;padding:8px 12px;background:transparent;color:var(--primary-color);cursor:pointer}
      .confirm{color:var(--text-primary-color,#fff);background:var(--primary-color,#007aa3)}button:disabled,input:disabled{opacity:.55;cursor:default}
      .error{color:var(--error-color,#b00020);margin:12px 0;line-height:1.4}.notice{color:var(--secondary-text-color);font-size:13px;margin-top:12px}
    `;
    root.append(style);
    const card = this._node("ha-card");
    root.append(card);
    card.append(this._node("h2", this._config?.title || "Zálohy"));
    const a = this._hass?.states[this._config?.entity]?.attributes;
    if (!a || !Array.isArray(a.monthly_advances)) {
      card.append(this._node("p", "Měsíční editor vyžaduje ČEZ Dynamic Tariff & Accounting 1.0.4 a zapnuté účetnictví."));
      return;
    }
    card.append(this._node("p", `${a.billing_start} → ${a.billing_end}`));
    const autoLabel = this._node("label", undefined, "settings");
    const auto = this._node("input");
    auto.type = "checkbox";
    auto.checked = !!a.automatic_advances;
    auto.addEventListener("change", () => this._call("set_automatic_advances", { enabled: auto.checked }));
    const autoText = this._node("span", "Automaticky potvrdit vždy k 1. dni v měsíci");
    autoText.append(this._node("small", a.automatic_advances_from
      ? `Od ${a.automatic_advances_from}. Automatická evidence neověřuje bankovní platbu. Ruční opravy a částečné úhrady zůstávají zachované.`
      : "Výchozí vypnuto. Zapnutí uprostřed měsíce začne příštím měsícem; nepotvrdí starou historii."));
    autoLabel.append(auto, autoText);
    card.append(autoLabel);

    const rows = new Map(a.monthly_advances.map(r => [r.month, r]));
    const first = /^([0-9]{4})-([0-9]{2})/.exec(a.billing_start);
    const last = /^([0-9]{4})-([0-9]{2})/.exec(a.billing_end);
    if (!first || !last) return;
    let year = Number(first[1]), m = Number(first[2]);
    const finish = Number(last[1]) * 12 + Number(last[2]);
    for (let count = 0; year * 12 + m <= finish && count < 24; count++) {
      const month = `${year}-${String(m).padStart(2, "0")}`;
      const row = rows.get(month);
      const paid = row ? Number(row.paid_amount ?? (row.paid ? row.amount : 0)) : 0;
      const block = this._node("div", undefined, "row");
      const heading = this._node("div", undefined, "heading");
      const name = new Date(year, m - 1, 1).toLocaleDateString("cs-CZ", { month: "long", year: "numeric" });
      heading.append(this._node("span", name));
      const status = !row ? "Nezadáno" : row.paid
        ? row.paid_source === "automatic" ? "Automaticky potvrzeno" : "Zaplaceno"
        : paid > 0 ? "Částečně zaplaceno" : "Nezaplaceno";
      heading.append(this._node("span", status, `badge ${row?.paid_source === "automatic" ? "auto" : row?.paid ? "paid" : paid > 0 ? "partial" : ""}`));
      block.append(heading);
      const fields = this._node("div", undefined, "fields");
      const inputs = {};
      for (const [key, label, value] of [["amount", "Záloha (Kč)", row?.amount], ["paid_amount", "Zaplaceno (Kč)", row ? paid : undefined]]) {
        const field = this._node("label", label);
        const input = this._node("input");
        input.type = "number"; input.min = "0"; input.step = "0.01"; input.inputMode = "decimal";
        input.setAttribute("aria-label", `${label} — ${name}`);
        input.value = this._drafts.get(month)?.[key] ?? (value ?? "");
        input.placeholder = "Nezadáno";
        input.addEventListener("input", () => {
          this._drafts.set(month, { amount: inputs.amount.value, paid_amount: inputs.paid_amount.value });
        });
        inputs[key] = input;
        field.append(input); fields.append(field);
      }
      block.append(fields);
      const actions = this._node("div", undefined, "actions");
      actions.append(this._node("span", row ? `Zbývá ${(row.amount - paid).toLocaleString("cs-CZ")} Kč` : "Částka není určená", "remaining"));
      const data = (confirm) => {
        const amount = Number(inputs.amount.value);
        const paidAmount = inputs.paid_amount.value === "" ? 0 : Number(inputs.paid_amount.value);
        if (inputs.amount.value === "" || !Number.isFinite(amount) || amount < 0 ||
          !Number.isFinite(paidAmount) || paidAmount < 0 || (!confirm && paidAmount > amount)) {
          this._error = "Zadejte zálohu a zaplacenou část mezi nulou a celkovou zálohou.";
          this._render();
          return null;
        }
        return { month, amount, ...(confirm ? { confirm: true } : { paid_amount: paidAmount }), use_monthly: true };
      };
      const save = this._node("button", "Uložit");
      save.addEventListener("click", () => { const d = data(false); if (d) this._call("update_advance", d, month); });
      const confirm = this._node("button", "Potvrdit", "confirm");
      confirm.addEventListener("click", () => { const d = data(true); if (d) this._call("update_advance", d, month); });
      actions.append(save, confirm);
      block.append(actions); card.append(block);
      if (++m > 12) { m = 1; year++; }
    }
    if (this._error) card.append(this._node("div", this._error, "error"));
    else if (this._notice) card.append(this._node("div", this._notice, "notice"));
    card.append(this._node("p", "Jde o evidenci záloh, bez ověřování bankovních plateb. Nezadaný měsíc není nulová záloha."));
  }
}

if (!customElements.get("cez-advances-card")) customElements.define("cez-advances-card", CezAdvancesCard);
window.customCards = window.customCards || [];
if (!window.customCards.some(c => c.type === "cez-advances-card")) window.customCards.push({
  type: "cez-advances-card", name: "ČEZ zálohy", description: "Měsíční zálohy, částečné úhrady a automatické potvrzení.",
});


// Peněžní výpočty pracují s čísly v Kč s DPH. Prázdný vstup není nula.
// Částka se zaokrouhluje až na konci, předpis se nikdy sám neukládá.
function cezSuggestedPayment(a, net, paid, reserve) {
  if (a.advance_mode !== "monthly" || a.forecast_stale || a.missing_advance_months?.length ||
      ![net, paid, reserve].every(Number.isFinite) || reserve < 0) return null;
  const count = a.monthly_advances?.filter(row =>
    (row.paid_amount ?? (row.paid ? row.amount : 0)) < row.amount).length;
  return count ? Math.ceil(Math.max(0, net + reserve - paid) / count) : null;
}

// Rozklad meziročního rozdílu: změnu objemu oceňujeme starší průměrnou
// sazbou. Zbytek zahrnuje i změnu rozložení odběru do pásem.
function cezYearChange(now, prior) {
  if (!now?.full || !prior?.full || !(prior.kwh > 0) ||
      ![now.kwh, prior.kwh, now.variable, prior.variable, now.fixed, prior.fixed].every(Number.isFinite)) return null;
  const volume = (now.kwh - prior.kwh) * prior.variable / prior.kwh;
  return [volume, now.variable - prior.variable - volume, now.fixed - prior.fixed];
}

// Excel otevře XML Spreadsheet 2003 přímo. Text se nikdy neinterpretuje
// jako vzorec. Čísla zůstávají čísly, chybějící údaje mají prázdnou buňku.
function cezExcel(rows) {
  const escape = s => String(s).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  const body = rows.map(row => "<Row>" + row.map(v => v == null ? "<Cell/>" :
    '<Cell><Data ss:Type="' + (Number.isFinite(v) ? "Number" : "String") + '">' +
    escape(v) + "</Data></Cell>").join("") + "</Row>").join("");
  return '<?xml version="1.0" encoding="UTF-8"?><?mso-application progid="Excel.Sheet"?>' +
    '<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">' +
    '<Worksheet ss:Name="ČEZ"><Table><Column ss:Width="230"/><Column ss:Width="145"/>' + body + '</Table></Worksheet></Workbook>';
}

class CezAccountingInsights extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"});
    this.drafts = {};
  }
  setConfig(config) {
    this.config = config;
    this.signature = null;
    this.drafts = {};
    if (this.ha) this.hass = this.ha;
  }
  getGridOptions() { return {columns:12, rows:"auto"}; }
  getCardSize() { return this.config?.mode === "reports" ? 9 : 5; }

  // Změny jiných entit nesmí přerušit rozepsané srovnání. Stav formulářů
  // žije jen na kartě a při přepnutí období se nepřenáší na jinou fakturu.
  set hass(ha) {
    this.ha = ha;
    if (!this.config) return;
    const state = key => ha.states[this.config[key]];
    const a = state("entity")?.attributes;
    const signature = JSON.stringify([ha.user?.is_admin, ...Object.keys(this.config).map(k => state(k)?.last_updated)]);
    if (signature === this.signature) return;
    this.signature = signature;
    if (this.period !== a?.billing_start) this.drafts = {};
    this.period = a?.billing_start;
    const active = this.shadowRoot.activeElement?.id;
    const open = [...this.shadowRoot.querySelectorAll("details[open]")].map(d => d.id);
    this.shadowRoot.innerHTML = `<style>
      ha-card{display:block;padding:16px;line-height:1.55}
      h3{margin:0 0 8px;font-size:17px}p{margin:6px 0}
      .row{display:flex;justify-content:space-between;gap:12px;padding:4px 0}
      b{text-align:right;font-variant-numeric:tabular-nums}
      small{display:block;color:var(--secondary-text-color);font-size:13px}
      .warn{border-left:3px solid var(--warning-color,#ee9322);padding-left:9px}
      summary{cursor:pointer;color:var(--primary-color);font-weight:500}
      details{border-top:1px solid var(--divider-color);padding:10px 0;margin-top:8px}
      label{display:flex;gap:6px;align-items:center;justify-content:space-between;margin:6px 0}
      input,select,button{font:inherit;border:1px solid var(--divider-color);border-radius:8px;color:inherit;background:var(--card-background-color);padding:7px;max-width:100%;box-sizing:border-box}
      input{width:42%}button{cursor:pointer;margin:8px 6px 0 0;color:var(--primary-color)}
      .days{display:grid;grid-template-columns:repeat(7,1fr);gap:3px;margin:8px 0}
      .days span{text-align:center;border-radius:4px;padding:4px;background:var(--secondary-background-color)}
      .days .V{background:#228b7226}.days .O{background:#edab293d}.days .M,.days .C{background:#d64b4540}
    </style><ha-card></ha-card>`;
    this.box = this.shadowRoot.querySelector("ha-card");
    if (!a?.billing_start || ["unavailable","unknown"].includes(state("entity").state)) {
      this.add(this.box,"p","Čekám na účetní podklady."); return;
    }
    const value = k => {
      const s = state(k)?.state;
      return s && Number.isFinite(Number(s)) ? Number(s) : null;
    };
    if (this.config.mode === "summary") this.summary(a, value, state);
    else this.reports(a, state);
    for (const id of open) if (this.shadowRoot.getElementById(id)) this.shadowRoot.getElementById(id).open = true;
    if (active) this.shadowRoot.getElementById(active)?.focus({preventScroll:true});
  }
  // Veškerý obsah z HA a od uživatele ukládáme přes textContent.
  add(parent, tag, text, cls) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (cls) node.className = cls;
    parent.append(node); return node;
  }
  fmt(v, unit="Kč") {
    return Number.isFinite(v) ? v.toLocaleString("cs-CZ",{maximumFractionDigits:2})+" "+unit : "—";
  }
  row(parent, name, text) {
    const r = this.add(parent,"div",null,"row");
    this.add(r,"span",name); return this.add(r,"b",text);
  }
  fold(id, title) {
    const d = this.add(this.box,"details"); d.id = id;
    this.add(d,"summary",title); return d;
  }
  input(parent,id,title,update,initial="") {
    const label = this.add(parent,"label",title);
    const field = this.add(label,"input");
    field.id = id; field.type="number"; field.step="any"; field.min="0";
    field.value = this.drafts[id] ?? initial;
    field.oninput = () => {this.drafts[id] = field.value; update();};
    return () => field.validity.valid && Number.isFinite(field.valueAsNumber) ? field.valueAsNumber : null;
  }
  summary(a, value, state) {
    this.add(this.box,"h3","Výhled vyúčtování");
    this.row(this.box,"Náklady dosud",this.fmt(value("period_gross_cost")));
    this.row(this.box,"Zaplaceno",this.fmt(value("advance_payments_paid")));
    const balance = a.forecast_stale ? null : value("forecast_balance");
    this.row(this.box,balance == null ? "Saldo po zálohách" : balance < 0 ? "Odhad doplatku" : "Odhad přeplatku",
      this.fmt(balance == null ? null : Math.abs(balance)));
    if (balance != null && a.balance_scenarios?.length) {
      this.row(this.box,"Scénáře salda",this.fmt(a.balance_scenarios[0])+" až "+this.fmt(a.balance_scenarios.at(-1)));
      this.add(this.box,"small","− doplatek, + přeplatek. Čtyři týdenní ceny a krátký výhled při stejné spotřebě.");
    }
    this.add(this.box,"small",balance == null ? "Predikce není k dispozici." :
      (a.price_sample ? "Cena vážená odběrem za 28 dní" : "Krátký cenový výhled")+" · "+this.fmt(a.forecast_price_kwh,"Kč/kWh"));
    const warnings = [];
    if (a.forecast_stale || a.forecast_approximate) warnings.push("Výpočet je zastaralý nebo obsahuje odhad historie.");
    if (a.period_energy_coverage < 1 || a.daily_energy_complete === false || state("daily_savings")?.attributes.daily_meter_gaps?.length)
      warnings.push("V měření jsou mezery.");
    if (a.unpriced_period_kwh > 0 || a.daily_unpriced_kwh > 0 || state("price_forecast")?.state !== "complete")
      warnings.push("Neúplné ceny nebo HDO.");
    if (a.missing_fee_days) warnings.push("Chybí podklad stálých plateb.");
    // Importovaný ceník obsahuje datum účinnosti, nikoli vždy konec.
    // Ten lze zadat v konfiguraci karty, nesmí se odhadovat z data importu.
    const expiry = Date.parse(this.config.price_valid_until);
    if (Number.isFinite(expiry) && expiry < Date.now()+30*86400000)
      warnings.push("Ověřte platnost ceníku do "+this.config.price_valid_until+".");
    const until = Date.parse(state("valid_until")?.state);
    if (Number.isFinite(until) && until < Date.now()+86400000) warnings.push("Platnost rozvrhu HDO je kratší než den nebo již skončila.");
    for (const msg of warnings) this.add(this.box,"p",msg,"warn");
    const explain = this.fold("quality","Podklady a návrh záloh");
    this.row(explain,"Pokrytí uzavřených hodin",this.fmt(Number.isFinite(a.period_energy_coverage) ? 100*a.period_energy_coverage : null,"%"));
    this.row(explain,"Odhad historie",this.fmt(a.forecast_approximate ? a.estimated_history_kwh : a.historical_hdo_estimate_kwh,"kWh"));
    this.row(explain,"Neoceněno bez dneška",this.fmt(a.unpriced_period_kwh,"kWh"));
    this.row(explain,"Neoceněno dnes",this.fmt(a.daily_unpriced_kwh,"kWh"));
    const reserve = this.input(explain,"reserve","Rezerva na celé období (Kč)",update,"0");
    const suggestion = this.row(explain,"Na zbývající splátku","");
    const self = this;
    function update() {
      suggestion.textContent = self.fmt(cezSuggestedPayment(a,value("forecast_net_cost"),value("advance_payments_paid"),reserve()));
    }
    update();
    this.add(explain,"small","Pouze orientační rozdělení zbytku včetně rezervy mezi neuhrazené měsíce. Platby se nemění.");
  }
  reports(a, state) {
    this.add(this.box,"h3","Měsíční kontrola");
    const reports = a.monthly_reports ?? {};
    const keys = Object.keys(reports).sort().reverse();
    this.add(this.box,"small","Uzavřené dny po kontrolním odečtu. Souhrnný odečet ani dnešek se nerozpočítávají.");
    if (!keys.length) { this.add(this.box,"p","Chybí uzavřené dny."); return; }
    const select = this.add(this.add(this.box,"label","Měsíc"),"select");
    for (const key of keys) this.add(select,"option",key);
    select.value = keys.includes(this.month) ? this.month : keys[0];
    select.onchange = () => {
      this.month = select.value; this.drafts = {}; this.signature = null; this.hass = this.ha;
    };
    const key = this.month = select.value, r = reports[key];
    const [year,month] = key.split("-");
    const first = key+"-"+String(r.first).padStart(2,"0"), last = key+"-"+String(r.last).padStart(2,"0");
    const calendar = this.add(this.box,"div",null,"days");
    [...r.calendar].forEach((code,i) => {
      const day = this.add(calendar,"span",String(r.first+i)+" "+code,code);
      if (!i) day.style.gridColumn = (new Date(first+"T12:00:00Z").getUTCDay()+6)%7+1;
    });
    this.add(this.box,"small","Po–Ne · V ověřeno · O odhad HDO · C chybí cena · M chybí měření");
    const total = r.variable == null ? null : r.variable + r.fixed;
    const rows = [["Období",first+" – "+last],["Odběr (kWh)",r.kwh],["Proměnná cena (Kč)",r.variable],
      ["Stálé platby (Kč)",r.fixed],["Celkem před EDC (Kč)",total],["Úspora (Kč)",r.savings],["Příjem EDC (Kč)",r.income]];
    for (const [label,v] of rows.slice(1)) this.row(this.box,label,this.fmt(v,""));
    this.add(this.box,"small","Pomlčka označuje chybějící nebo neúplná data."+(!a.include_standing_fees ? " Stálé platby jsou vypnuté." : ""));
    const priorKey = (Number(year)-1)+"-"+month;
    const old = a.history_months?.[priorKey];
    if (r.full && old?.complete && r.kwh != null) this.row(this.box,"Změna odběru od "+priorKey,this.fmt(r.kwh-old.kwh,"kWh"));
    const yearChange = cezYearChange(r,reports[priorKey]);
    if (yearChange) ["Vliv spotřeby","Vliv ceny a pásem","Vliv paušálu"].forEach((s,i) => this.row(this.box,s,this.fmt(yearChange[i])));
    if (!yearChange && r.full && r.kwh != null && old?.complete && old.kwh > 0 && a.include_standing_fees) {
      // Starší faktura často uvádí měsíční kWh, ale jen celoroční částku.
      // Měsíční částky chybějící v archivu lze doplnit pro místní simulaci.
      const compare = this.fold("year","Meziroční rozklad · "+priorKey);
      const variable = this.input(compare,"priorVariable","Loňská spotřeba (Kč)",recalculate);
      const fixed = this.input(compare,"priorFixed","Loňský paušál (Kč)",recalculate);
      const lines = ["Vliv spotřeby","Vliv ceny a pásem","Vliv paušálu"].map(s=>this.row(compare,s,""));
      const self = this;
      function recalculate() {
        const breakdown = cezYearChange(r,{full:true,kwh:old.kwh,variable:variable(),fixed:fixed()});
        lines.forEach((line,i)=>{line.textContent = self.fmt(breakdown?.[i]);});
      }
      recalculate();
    }
    if (total != null) {
      // Porovnání je místní, faktura a nabídka musejí mít stejné období a DPH.
      const d = this.fold("invoice","Kontrola faktury");
      this.add(d,"small","Zadejte částky za "+first+" až "+last+" včetně DPH před zálohami. Rozdíl je faktura minus výpočet.");
      for (const [label,base] of rows.slice(1,5)) {
        const input = this.input(d,"bill"+rows.findIndex(x=>x[0]===label),label,show);
        const diff = this.row(d,"Rozdíl","");
        const self = this;
        function show() { diff.textContent = self.fmt(input()==null ? null : input()-base,label.includes("kWh") ? "kWh" : "Kč"); }
        show();
      }
      this.add(d,"small","Při rozdílu kWh ověřte odečet a datum. U ceny zkontrolujte pásma, u paušálu jistič a počet dní.");
      if (r.full && a.include_standing_fees) {
        const sim = this.fold("offer","Porovnat jinou nabídku");
        const price = this.input(sim,"price","Celkem za kWh (Kč)",showOffer);
        const fee = this.input(sim,"fee","Paušál za měsíc (Kč)",showOffer);
        const sum = this.row(sim,"Cena nabídky","");
        const saving = this.row(sim,"Možná úspora","");
        const self = this;
        function showOffer() {
          const cost = price()==null || fee()==null ? null : price()*r.kwh + fee();
          sum.textContent = self.fmt(cost); saving.textContent = self.fmt(cost==null ? null : total-cost);
        }
        showOffer();
        this.add(sim,"small","Jedna celková sazba včetně distribuce a DPH při stejném odběru, bez EDC.");
      }
    }
    const xls = this.add(this.box,"button","Excel · XML");
    xls.onclick = () => {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([cezExcel(rows)],{type:"application/xml"}));
      link.download = "cez-"+key+".xml"; link.click();
      setTimeout(()=>URL.revokeObjectURL(link.href),30000);
    };
    const pdf = this.add(this.box,"button","Tisk / PDF");
    pdf.onclick = () => {
      const popup = window.open("","_blank");
      if (!popup) { this.add(this.box,"p","Povolte vyskakovací okna pro tisk."); return; }
      popup.opener = null; popup.document.title = "ČEZ "+key;
      const body = popup.document.body;
      body.style.cssText="font:16px/1.6 sans-serif;margin:12%;color:#17334b";
      this.add(body,"h1","ČEZ · měsíční přehled");
      for (const [label,v] of rows) this.add(body,"p",label+"  "+(typeof v==="string"?v:this.fmt(v,"")));
      this.add(body,"small","Pomlčka označuje nedostupný údaj. Přehled nenahrazuje fakturu.");
      popup.print();
    };
    // Opravu spouští pouze správce po potvrzení. Existující služba hlídá
    // zámek i pokračování po restartu. Přijetí požadavku není dokončení.
    if (!this.ha.user?.is_admin || !a.entry_id) return;
    const fix = this.fold("repair","Opravit historii");
    this.add(fix,"p","1. Ověřte zdroj měření a ceník. Pro chybějící HDO můžete vybrat soubor z export_historical_hdo.py.");
    const file = this.add(fix,"input"); file.type="file"; file.accept=".json";
    this.add(fix,"p","2. Bez souboru se přepočítá zobrazený rozsah. Import použije rozsah ze souboru.");
    const run = this.add(fix,"button","Zkontrolovat rozsah");
    this.add(fix,"p","Stav přepočtu · "+(state("accounting_backfill_status")?.state ?? "—"));
    this.add(fix,"p",this.message);
    run.disabled = Boolean(this.running);
    run.onclick = async () => {
      if (this.running) return;
      this.running = run.disabled = true;
      try {
        const source = file.files[0];
        let payload = {start:first,end:last};
        if (source) {
          const {source_entity,reference,start,end,snapshots} = JSON.parse(await source.text());
          if (!source_entity || !reference || !Array.isArray(snapshots) || !snapshots.length ||
              ![start,end].every(s=>/^\d{4}-\d{2}-\d{2}$/.test(s)) || start>end) throw Error();
          payload = {source_entity,reference,start,end,snapshots};
        }
        if (!window.confirm((source ? "Uložit rozvrhy HDO z "+payload.source_entity+" a přepočítat " : "Přepočítat ")+payload.start+" až "+payload.end+"?")) return;
        await this.ha.callService("cez_dynamic_tariff",source?"import_historical_hdo":"backfill_accounting",{...payload,entry_id:a.entry_id});
        this.message = "Požadavek přijat. Výsledek ověřte ve stavu přepočtu.";
      } catch { this.message = "Požadavek se nepodařilo potvrdit. Zkontrolujte soubor a stav přepočtu."; }
      finally { this.running = false; this.signature = null; this.hass = this.ha; }
    };
  }
}
if (!customElements.get("cez-accounting-insights")) customElements.define("cez-accounting-insights", CezAccountingInsights);
