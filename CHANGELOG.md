# Changelog

## 1.3.0

### Čeština

- V možnostech integrace otevřete **Regulované ceny**, vyberte distribuční
  území a zkontrolujte sazbu a jistič. Náhled ukáže rozdíl mezi vašimi poplatky
  a výměrem ERÚ pro rok 2027, včetně převodů D56d na D45d a C35d na C45d.
  Potvrzené ceny se použijí od 1. ledna v českém časovém pásmu. Nabídku lze
  odložit, ponechat vlastní nastavení nebo se k němu vrátit.
- V možnostech **Dynamický tarif na zkoušku** vyberte smluvní produkt a ověřte
  váhu VT. Integrace nejprve zprůměruje obchodní ceny VT a NT a potom použije
  procento pásma. Pro D57d nabídne váhu 14 % VT a 86 % NT. (#12)
- Po instalaci restartujte Home Assistant a otevřete konfiguraci integrace.

[Regulované ceny a platnost výměrů](https://github.com/79thales/cez-dynamic-tariff/blob/v1.3.0/docs/regulatory-prices.md) · [Nastavení cen](https://github.com/79thales/cez-dynamic-tariff/blob/v1.3.0/docs/full-electricity-price.md)

## 1.2.1 – 2026-12-15

### Čeština

- Generate dashboard rozpozná rovněž identifikátory ČEZ HDO bez podtržítek.
  Starší zástupný odkaz na platnost rozvrhu v přehledu lze opravit z náhledu.
- Pokud se po startu zpřístupní peněžní statistika EDC, následující
  aktualizace ji použije bez čekání na konec pětiminutové mezipaměti.

## 1.2.0 – 2026-12-15

### Čeština

- Predikce pro běžný dynamický tarif zohledňuje skutečný odběr za čtyři
  úplné týdny. Při nedostatku dat zůstává krátký výhled.
- Hlavní přehled ukazuje scénáře salda, upozornění a orientační návrh
  záloh. V detailu přibyl měsíční kalendář, kontrola faktury, srovnání
  jednotné nabídky a meziroční rozklad, export pro Excel a tisk do PDF.
- Správce může přepočítat měsíc nebo načíst připravený soubor HDO.
  V Generate dashboard lze převzít jen vybrané karty. Po instalaci
  restartujte HA a otevřete náhled se stávající adresou pohledu.
  Aktualizace sama nemění dashboard ani nastavení záloh.

## 1.1.7 – 2026-12-03

### Čeština

- Vygenerovaný dashboard zobrazuje ceník odběrného místa jako souvislou tabulku
  v procentním režimu i při pevných pásmech. Opravu připravil @zajdee v PR #8.
- Stávající uložený dashboard lze opravit převzetím karty „Ceník odběrného místa“
  z náhledu **Generate dashboard**. Aktualizace integrace sama uložené pohledy
  nepřepíše.

## 1.1.6 – 2026-11-29

### Čeština

- Správce může obnovit původní rozvrhy VT/NT ze záložního Recorderu a spustit
  dávkový přepočet zvolených dní. Účetní archiv si uchová původ revizí.
- Přepočet zvoleného rozsahu rozlišuje chybějící podklady v daných dnech od
  neúplnosti zbytku zúčtovacího období.

## 1.1.5 – 2026-11-28

### Čeština

- Historické účetnictví umí dopočítat chybějící VT/NT z 14 úplných a shodných
  dní stejného typu. Pro cílový den používá jeho měření a tehdy platné ceny.
  Přehled vykazuje odhad odděleně a pozdější doložený rozvrh jej nahradí.

## 1.1.4 – nevydaný tag

Balicí kontrola zastavila vydání. Obsah změny je vydán ve verzi 1.1.5.

## 1.1.3 – 2026-11-28

### Čeština

- Validační sada pro HA 2026.11.3 používá oficiální pytest-homeassistant se shodnou verzí core.

### English

- Validation for HA 2026.11.3 uses the official pytest-homeassistant package at the matching core version.

## 1.1.2 – 2026-11-18

### Čeština

- Denní přehled úspor ukazuje mezery živého měření a časy jejich hranic.
  Probíhající výpadek se obnoví po restartu Home Assistantu.
- Náhled Generate dashboard ověřuje načtení ApexCharts Card. Upozornění
  zmizí po načtení karty a náhled lze mezitím uložit.

## 1.1.1 – 2026-11-07

### Čeština

- Opravena chyba, která při úplném cenovém pokrytí mohla po opakovaných
  aktualizacích cen zobrazit úspory jako `unknown` (issue #3). Pokrytí se nyní
  počítá přesnými časovými úseky; skutečná neoceněná mezera zůstane zachována
  i při délce jediné mikrosekundy.
- Dříve uložený zaokrouhlovací artefakt se automaticky nemaže. Bez ověřených
  historických podkladů jej nelze bezpečně odlišit od skutečné mezery, a může
  proto ponechat úspory ve stavu `unknown` i po aktualizaci.
- CI nově správně hlásí chybu při nedostupném testovacím pluginu pro nejnovější
  Home Assistant; pevně podporované verze se testují nezávisle na tomto kroku.

- Při úplném náhradním ocenění se v hlavním přehledu a detailech zobrazují
  **Náklady dosud – orientačně** se symbolem ≈. Přesná částka má přednost;
  chybějící podklady zůstávají přiznané. Generátor zachová stejné zobrazení
  i při převzetí místních karet.

## 1.1.0 – 2026-10-22

### Čeština

- Nový nadřazený výběr umožňuje používat dosavadní procenta ze standardního
  ceníku, nebo přímé ceny obchodních časových pásem z dynamického ceníku ČEZ.
  Oba profily zůstávají uložené samostatně. Na pevné pásmové ceny se procenta
  znovu neuplatňují.
- Nahrávání PDF podporuje Dynamický tarif na dobu neurčitou i Dynamický tarif
  na 2 roky. Před uložením zobrazí čtyři sezónní rozvrhy, ceny včetně DPH,
  distribuční sazbu, jistič a poplatky. Nahrání samo nový produkt neaktivuje.
- Ceník lze připravit předem a zvolit okamžik jeho aktivace. Plán zůstane
  uložený i po restartu; změny cen mají vlastní časové revize.
- Semafory zůstávají zachované. Přehled rozlišuje obchodní pásmo a úplnou
  cenu odebrané kWh podle HDO. Předpověď zahrnuje oba cenové režimy.
- Aktualizovaná šablona i generátor dashboardu zobrazují výběr cenového režimu.
  Hlavní přehled, detailní podstránky a editor záloh zůstávají zachované.
- Původní procentní senzory a jejich význam se nemění. Dosavadní nastavení
  se zachová; existující automatizace se samy nepřepojují na nové výstupy.
- Účetní archiv a obnovení historie uchovávají ověřené podklady a náklady.
  Modelované úspory jsou oddělené od potvrzené vratky ČEZ; chybějící cena
  nebo neplatné HDO se nenahrazují nulou ani odhadem vysokého tarifu.

- Zachována administrace **Vyúčtování a ceníky**, měsíční rozpis faktur a
  volitelné označené náhradní ocenění neznámého VT/NT z místní verze 1.0.12.

**Po aktualizaci:** restartujte Home Assistant a obnovte prohlížeč. Pro nový
produkt nejprve nahrajte PDF v nastavení integrace a potom otevřete
**Způsob výpočtu dynamického tarifu**, vyberte profil a začátek jeho používání.
Zkontrolujte také dosavadní volbu skutečného ocenění versus simulace na zkoušku.
Již uložený dashboard se sám nepřepíše; nové cenové karty převezměte z náhledu
generátoru. Předpovědi úplné ceny vyžadují platná data nakonfigurovaného HDO.

## 1.0.12 – nasazeno místně, zahrnuto ve vydání 1.1.0

### Čeština
- Přidána nativní administrace **Vyúčtování a ceníky**: přehled, přidání,
  úprava a odstranění historických faktur a cenových období bez editace JSON.
- Měsíční rozpis VT/NT, validace součtů, časových překryvů a jednotek.
  Historický import PDF má náhled a nemění aktivní sazby.
- Volitelné náhradní ocenění neznámého VT/NT používá výslovně vybranou
  starší fakturu a ceník platný v době spotřeby. Výhled je označený jako
  orientační; přesné účetnictví i ověřený archiv zůstávají oddělené.
- Kontrola podkladů ukazuje neoceněné intervaly a důvody blokace. Přepočet
  využívá existující službu a zámek. Generátor i šablona dashboardu
  obsahují upozornění na odhad a odkaz na nastavení.
- Denní zkrácení rozvrhu HDO při stejném last_update již není falešný
  konflikt. Kompatibilní pokrytí se sjednocuje, skutečný rozpor tarifu
  ve stejném čase dál blokuje ocenění.
- Dokumentace: [správa podkladů](docs/accounting-administration.md).

### English
- Native historical bill and dated price-list administration, including
  monthly NT/VT data, validation, atomic edits and historical PDF review.
- Optional, explicitly selected bill-ratio valuation of unpriced energy.
  Forecasts remain visibly approximate; exact accounting and verified
  archives are not replaced by estimated data.
- Concrete interval diagnostics and the existing locked recalculation action;
  matching updates to generated and bundled dashboards.



## 1.0.11 – 2026-10-21

### Čeština

- Ověřené hodinové energie, variabilní náklady a historické rozvrhy HDO
  ukládá vlastní atomický archiv. Restart ani zkrácení historie Recorderu
  nesmažou již ověřené ocenění. Různé elektroměry a cenové revize se nesčítají.
- Tlačítko **Dotáhnout a přepočítat data**, stavový senzor a akce
  `backfill_accounting` kontrolují dostupnou minulost po blocích; opakovaný
  stisk nevytváří souběžný úkol ani duplicitní náklady. Po přerušení lze pokračovat.
- Automatická historie zachovává kontrolní odečet. Jeho vypnutí vyžaduje
  výslovnou volbu. Diagnostika rozlišuje mezery spotřeby, HDO, cen a úložiště;
  předchozí úplná predikce má při poruše označení zastarání a čas výpočtu.
- Generátor i přibalená šablona zachovávají hlavní přehled, detaily a editor,
  doplňují právě jednu kartu dotažení, ověřují HDO před čtením stavu a opravují
  sdílené tooltipy grafů. Chybějící údaje se nevydávají za nulu.
- Editor záloh se registruje také mezi zdroji Lovelace. Reload doplní
  chybějící zdroj; opakovaný setup zachová jeho ID i cizí zdroje. Verzování
  URL z manifestu zavedené v 1.0.10 zůstává zachované pro oba frontendové moduly.
- Archiv chrání podklady ověřené touto verzí. Již ztracené historické HDO
  nebo náklady bez dalšího důkazu neumí obnovit; dotažení přizná zbývající mezery.
  Zálohy, kontrolní hodnoty, cizí statistiky a nasazené dashboardy se nepřepisují.

### English

- Persist verified hourly energy, variable costs and historical HDO schedules
  in an atomic archive scoped to meter identity and price revision. Retention
  and restarts preserve previously verified costs.
- Add a resumable accounting backfill button, status sensor and service with
  duplicate detection, bounded batches and explicit gap and storage diagnostics.
- Preserve checkpoints unless explicitly disabled; retain the last complete
  forecast only as a dated, stale diagnostic when current inputs are incomplete.
- Synchronize the dashboard template and generator: preserve main/detail/editor
  views, add one backfill card, guard HDO inputs and repair shared chart tooltips.
- Register the advances editor as a Lovelace resource without duplicate setup
  or changes to unrelated resources. Keep manifest-based frontend versioning
  introduced in 1.0.10.
- The archive protects newly verified inputs; it cannot invent already lost
  historical schedules or costs. Backfill reports unresolved gaps and preserves
  advances, checkpoints, external statistics and existing dashboards.

## 1.0.10 – 2026-10-19

### Čeština

- URL přibaleného editoru záloh přebírá verzi integrace z manifestu přes
  loader Home Assistantu místo pevného `?v=1.0.8`. Aktualizace a restart HA
  tak automaticky změní URL pro obnovení cache prohlížeče.
- Regresní testy ověřují verzi manifestu, budoucí vydání, opakovaný setup,
  registraci po startu a HTTP dostupnost editoru i generátoru dashboardu.
- Entity, konfigurace, výpočty tarifů a složení dashboardů se nemění.

### English

- Use the integration manifest version from the Home Assistant loader in the
  bundled advances editor URL instead of the hard-coded `?v=1.0.8`.
  Updating and restarting HA automatically changes the browser cache URL.
- Add regression coverage for the manifest version, future releases, repeated
  setup, startup registration and HTTP access to both bundled frontend modules.
- Entities, configuration, tariff calculations and dashboard layouts are unchanged.

## 1.0.9 – 2026-10-12

### Čeština

- Licence projektu změněna z MIT na GNU GPL v3.0 (GPL-3.0-only). Dříve vydané verze zůstávají dostupné pod licencí, pod kterou byly původně zveřejněny.
- Plný text licence a oznámení jsou také součástí instalačního ZIPu HACS.

### English

- Changed project license from MIT to GNU GPL v3.0 (GPL-3.0-only). Previously released versions remain available under the license under which they were originally published.
- The full license text and notices are also included in the HACS installer ZIP.

## 1.0.8 – 2026-10-10

**Vyžaduje nainstalovanou a nakonfigurovanou integraci [ČEZ HDO od Cmajda](https://github.com/Cmajda/ha_cez_distribuce).**

### Čeština

- Další doplnění výrazného updatu: konfigurační tlačítko **Generate dashboard** a stejná volba v nastavení integrace otevírají generátor s náhledem a exportem YAML, podobně jako EDC Share.
- Generátor zachovává současné složení hlavního přehledu, detailů a pomocného editoru záloh. Přidává hlavní pohled do **horní lišty existujícího Overview (`/lovelace`)**, detaily jako podstránky. Nezakládá samostatný dashboard v postranním panelu.
- Používá aktuální ID entit z registru, včetně přejmenovaných senzorů a zvoleného HDO zařízení. Chybějící entity se označí; grafy stejně jako současný přehled vyžadují ApexCharts Card. Generátor ji neinstaluje.
- Zachovává ostatní pohledy a nastavení dashboardu. Kolize adres zabrání přepsání i duplicitním kopiím; před uložením kontroluje změnu konfigurace. Náhled a YAML nic nemění. Přímé přidání je dostupné pouze správci; YAML spravovaný nebo automatický Overview se nepřepisuje.
- Pokud současné pohledy ČEZ již existují, náhled přebírá přesně jejich místní složení i vlastní úpravy. Pro novou instalaci používá stejnou dodanou šablonu bez osobních faktur, částek záloh a ID konkrétního elektroměru; srovnání s fakturou čte uložené měsíční údaje instalace. Původní entity, výpočty a statistiky zůstávají zachované.

### English

Requires the installed and configured [ČEZ HDO integration by Cmajda](https://github.com/Cmajda/ha_cez_distribuce).

- Continues the substantial Accounting update with a **Generate dashboard** configuration button and settings-menu link. Opens a preview/YAML generator following the EDC Share workflow.
- Preserves the current main-view, detail and auxiliary advances-editor composition. Adds the main view to the **top tab bar of the existing Overview (`/lovelace`)**, with detail subviews, rather than creating a separate sidebar dashboard.
- Resolves current registry entity IDs, including renamed sensors and the selected HDO device. Missing entities are flagged. Charts require ApexCharts Card, as in the current overview; the generator does not install it.
- Preserves other views and dashboard settings. Path collisions prevent overwrites and duplicates; the configuration is rechecked before saving. Preview/YAML is read-only. Direct addition requires an administrator and does not replace YAML-managed or automatically generated Overview configurations.
- Existing ČEZ views supply the exact local layout and user edits for the preview. Fresh installations use the current bundled template without customer invoices, advances or site-specific meter IDs; invoice comparisons read that installation's stored monthly readings. Existing entities, calculations and statistics are preserved.

## 1.0.7 – 2026-10-09

**Vyžaduje nainstalovanou a nakonfigurovanou integraci [ČEZ HDO od Cmajda](https://github.com/Cmajda/ha_cez_distribuce).**

### Čeština

- Další doplnění výrazného updatu účetnictví: nastavení zdroje příjmu upozorní, když stejná peněžní statistika už slouží jako kompenzace v základním panelu Energie. Porovnává skutečné ID statistiky i při jiném názvu entity, podporuje staré i nové uspořádání konfigurace Energie.
- Upozornění vysvětluje správné zapojení: do Energie patří náklady před odečtením sdílení, protože kompenzace se odečítá samostatně. Přepínač v ČEZ ovládá jeho vlastní účetnictví; příjem v obou oddělených přehledech je v pořádku. Upozornění neblokuje uložení a nemění výběr zdroje, platby ani konfiguraci Energie.
- Nedostupné nastavení Energie se hlásí jako neověřené. Původní entity a jejich význam zůstávají stejné, již vypočtený příjem EDC se nepřepočítává.

### English

Requires the installed and configured [ČEZ HDO integration by Cmajda](https://github.com/Cmajda/ha_cez_distribuce).

- Continues the substantial Accounting update with a notice when the selected revenue statistic is already used as compensation in the standard Energy dashboard. Compares statistic identity across differently named entities and supports both legacy grid flows and unified grid preferences.
- Explains that Energy import costs must be before sharing to avoid a second deduction. ČEZ's deduction switch controls its separate accounting; using revenue in both separate views is valid. The informational notice allows saving and does not change sources, payments or Energy settings.
- Unavailable preferences are reported as unverified. Original entities and their meaning stay unchanged; existing EDC revenue is reused.

## 1.0.6 – 2026-10-09

**Vyžaduje nainstalovanou a nakonfigurovanou integraci [ČEZ HDO od Cmajda](https://github.com/Cmajda/ha_cez_distribuce).**

### Čeština

- Další zjednodušení výrazného updatu **ČEZ Dynamic Tariff & Accounting**: jediná stránka záloh přímo v nastavení. Jedna společná částka pro všechny měsíce nebo částky po měsících; zaplacené částky, ruční potvrzení plné úhrady a automatické potvrzení k prvnímu dni měsíce na stejné stránce. Bez rolovacího výběru měsíce a bez mezikroku.
- Odstraněno samostatné zadávání ročních součtů z nabídky. Plán i úhrady se sčítají z měsíců. Vše se uloží jednou; neplatný řádek neuloží část přehledu. Změna plánované částky nevytváří nové úhrady a zachovává původ platby i datum.
- Automatický návrh existujícího souhrnného peněžního zdroje EDC Share. Využije jeho již vypočtenou statistiku příjmů v Kč, preferuje souhrn před jednotlivými příjemci, nepřičítá duplicitní statistiky a nepřepočítává kWh podruhé. Více odlišných souhrnů vyžaduje výběr; uložený zdroj a ruční zapnutí odečítání zůstávají zachované.
- Dokumentace vysvětluje přímý vstup příjmu EDC do základního panelu Energie jako celkovou kompenzaci. Výběr dne nebo období používá existující časovou statistiku; denní souhrnný senzor se nepoužívá jako její náhrada a sdílení se neodečítá dvakrát.
- Pomocná karta jednotlivých záloh zůstává dostupná pro podstránku. Její uložení nevyžaduje další přepínač režimu. Původní entity, jejich ID, dříve uložené údaje a načtená historie se zachovávají.

### English

Requires the installed and configured [ČEZ HDO integration by Cmajda](https://github.com/Cmajda/ha_cez_distribuce).

- Continues the substantial Accounting update with one native settings page: a common amount or individual monthly amounts, partial payments, manual full-payment confirmation and optional first-of-month confirmation. No month dropdown or intermediate step.
- Removes annual-total entry from the menu. Planned and paid totals come from monthly rows. Atomic saves reject the entire edit on an invalid row; planned changes preserve real payments, their source and dates.
- Suggests an existing aggregate EDC monetary revenue source, preferring the aggregate over its recipients. Reuses calculated CZK statistics without duplicate sources or recalculating shared kWh. Multiple distinct aggregates require selection; saved sources and manual deduction choices are preserved.
- Documents the direct EDC revenue statistic as total compensation in the standard Energy dashboard. Date selection uses existing timestamped statistics, not a daily summary or a second deduction from net costs.
- The optional individual-payment card remains suitable for a subview and no longer needs a second mode switch. Original entities, IDs, stored data and cached history are preserved.

## 1.0.5 – 2026-10-09

**Vyžaduje nainstalovanou a nakonfigurovanou integraci [ČEZ HDO od Cmajda](https://github.com/Cmajda/ha_cez_distribuce).**

### Čeština

- Semafor tarifních pásem podle [návrhu v diskusi #2](https://github.com/79thales/cez-dynamic-tariff/discussions/2): při výchozích prazích 🟢 −50 %, ⚪ −10 %, 🟠 +10 %, 🔴 +25 %. Neutrální pásmo je šedé, vlastní prahy se respektují. Procento zůstává uvedené; barva popisuje obchodní složku, NT/VT a celková cena zůstávají samostatně. Nové prezentační atributy a vzorové karty zachovávají původní tokeny, stavy a ID.
- Zjednodušení výrazného updatu **ČEZ Dynamic Tariff & Accounting**: měsíční zálohy lze zadávat přímo v nastavení integrace. Vyberte měsíc, částku, dosud zaplacenou část a potvrzení plné úhrady; zde je také volitelné automatické potvrzení k prvnímu dni měsíce.
- Nastavení otevírá přímou nabídku úloh. Uložení jedné zálohy nevyžaduje zadání ročních součtů ani průchod historií. Souhrnné roční zadání zůstává samostatnou alternativou; oba režimy se nesčítají.
- Zpětný dopočet používá existující statistiky a již spočtené náklady. Volitelný počáteční stav má pouze datum, odběr a ověřené náklady od začátku stejného období, které lze opsat z PDF nebo aplikace ČEZ. Součet se převezme jednou a naváže na něj novější historie. Neznámé částky nemají předvyplněné nuly; běžné formuláře nevyžadují JSON.
- Dříve uložené zálohy, vyúčtování a cenové profily se zachovávají. Nastavení a karta používají stejné ukládání záloh bez opakovaného výpočtu. Původní entity, ID a význam se nemění.

### English

- Traffic-light tariff presentation from [discussion #2](https://github.com/79thales/cez-dynamic-tariff/discussions/2): default thresholds show green −50%, white −10%, orange +10%, red +25%; neutral bands are gray and custom thresholds are respected. Explicit percentages remain visible. Trading modifiers, NT/VT and total kWh prices stay separate; new presentation attributes preserve legacy tokens, states and IDs.
Requires the installed and configured [ČEZ HDO integration by Cmajda](https://github.com/Cmajda/ha_cez_distribuce).

- Simplifies the substantial Accounting update with monthly advance entry directly in integration settings: choose a month, edit its amount and partial payment, confirm full payment and optionally enable first-of-month confirmation.
- Direct task menu and independent saves replace the chained financial forms. Monthly entries do not require annual totals or history. Annual aggregates remain a separate alternative, without double counting.
- Historical backfill reuses existing statistics and monetary costs. An optional verified starting total requires only a date, energy and costs for the same billing period, copied from an invoice PDF or CEZ app. Reused once, followed by newer history; no default zeros for unknown values and no JSON in routine forms.
- Existing advances, settled bills, historical profiles and original entities are preserved. Settings and the bundled card share the same payment update logic.

## 1.0.4 – 2026-10-09

**Vyžaduje nainstalovanou a nakonfigurovanou integraci [ČEZ HDO od Cmajda](https://github.com/Cmajda/ha_cez_distribuce).**

### Čeština

- Rozšíření výrazného updatu **ČEZ Dynamic Tariff & Accounting**: přehledná karta záloh po měsících, editace částky, částečně zaplacené částky, zbývajícího doplatku a jednotlivé potvrzení plné zálohy. Součást integrace; nevyžaduje další instalaci karty přes HACS.
- Volitelné automatické potvrzení vždy k prvnímu dni měsíce, výchozí vypnuté. Zapnutí uprostřed měsíce začne příštím měsícem. Nepotvrzuje starou historii ani nezadané zálohy, nepřepisuje ruční opravy a částečné úhrady; opakování a restart nezapočtou platbu dvakrát. Automatické označení je odlišitelné od ručního potvrzení a neověřuje bankovní platbu.
- Samostatná volba správného elektroměru pro účetnictví. Přebírá existující statistiky a náklady jen ze shodného zdroje; původní entity a zdroj původního monitoringu zůstávají zachované.
- Editace záloh aktualizuje výpočet bez zbytečného načítání historie Recorderu a bez restartu integrace. Dosavadní roční součet se nerozpočítává na vymyšlené měsíce. Soukromá finanční data nejsou obsahem instalačního balíčku.
- Nový volitelný diagnostický příznak dostupnosti editoru umožní připravit podmíněnou kartu v dashboardu už před instalací; zobrazí se až po aktualizaci a zapnutí účetnictví.

### English

Requires the installed and configured [ČEZ HDO integration by Cmajda](https://github.com/Cmajda/ha_cez_distribuce).

- Extends the substantial **ČEZ Dynamic Tariff & Accounting** update with a bundled monthly advances card: edit amounts, partial payments, remaining balances and confirm each payment.
- Optional first-of-month automatic confirmation, disabled by default. Mid-month opt-in starts next month. No retroactive history confirmation, unknown amounts or duplicate payments; manual corrections and partial payments are retained. Automatic bookkeeping is labeled and does not verify bank transactions.
- Independent accounting import-meter selection reuses existing statistics, without changing original entities or their source. Monetary costs from a different meter are not reused.
- Payment edits refresh calculations without rereading Recorder history or reloading the integration. Annual aggregates are never distributed to invented months; installers contain no private financial data.

## 1.0.3 – 2026-10-09

**Vyžaduje nainstalovanou a nakonfigurovanou integraci [ČEZ HDO od Cmajda](https://github.com/Cmajda/ha_cez_distribuce).**

### Čeština

- Oprava ukládání měsíčních záloh v nové části Accounting. Home Assistant nyní správně otevře i odešle měsíční formulář; chyba „Unknown error occurred“ bránila zapnutí účetnictví a zpětného dopočtu.
- Regresní ověření celého průchodu pomocí skutečného správce konfiguračních kroků Home Assistantu. Zachovává původní nastavení a rozlišuje nezadané, zaplacené a plánované měsíce.
- Navazuje na výrazný update **ČEZ Dynamic Tariff & Accounting** ve verzi 1.0.2. Původní entity a jejich ID zůstávají zachovány.

### English

Requires the installed and configured [ČEZ HDO integration by Cmajda](https://github.com/Cmajda/ha_cez_distribuce).

- Fix monthly advance setup in Accounting: dispatch the monthly form through Home Assistant's flow manager. The previous “Unknown error occurred” prevented enabling accounting and historical backfill.
- Regression coverage exercises the complete managed options flow, preserving existing settings and missing, paid and planned months.
- Continues the substantial **ČEZ Dynamic Tariff & Accounting** update in 1.0.2 without changing original entities or their IDs.

## 1.0.2 – 2026-10-09

**Vyžaduje nainstalovanou a nakonfigurovanou integraci [ČEZ HDO od Cmajda](https://github.com/Cmajda/ha_cez_distribuce).** Plná cena, zpětné ocenění a cenový výhled používají její veřejné údaje NT/VT, rozvrh a platnost. Původní samostatné procentní senzory tuto závislost nemají.

### Čeština

**Výrazné rozšíření aktualizace 1.0.0: ČEZ Dynamic Tariff & Accounting.** Doména a všech 39 původních entit, jejich ID, unique ID a význam zůstávají zachovány. Účetnictví přidává 18 volitelných senzorů.

- Nastavitelné zúčtovací období, výchozí 1. duben až 31. březen; zálohy jako úplný součet nebo jednotlivé měsíce se skutečným označením zaplacení.
- Zpětný odběr používá existující opravené statistiky Recorderu. Již spočítané náklady se převezmou; chybějící se ocení jen při dostupném historickém HDO, cenách a smluvním datu aktivace. Dnešek se doplňuje od půlnoci pomocí existujících pětiminutových statistik, s veřejně uvedeným časem pokrytí. Žádné nové statistiky se do Recorderu neimportují a původní náklady se nepřepisují.
- Rozpis odběru, denního podílu jističe a dalších stálých plateb, známých příjmů ze sdílení a čistých nákladů. Zahrnutí stálých plateb zůstává volitelné.
- Ruční odečtení již vypočtené finanční statistiky EDC, včetně `energy_revenue_statistic_id`; bez druhého násobení sdílených kWh cenou a bez přičítání stejného příjmu vícekrát. Zpožděná data se nepřiřazují k dnešku.
- Převzetí ověřeného odečtu dodavatele a předchozích vyúčtování bez přeocenění. Měsíční profil spotřeby používá úplné historické dny; chybějící měsíce mohou doplnit údaje ověřené faktury. Nastavení a soukromé finanční údaje se nezveřejňují v diagnostice.
- Odhad celého období a přeplatku/nedoplatku odděluje zaplacené zálohy od plánovaných. Chybějící historie, ceníky a zálohy se nepovažují za nulu. Odhad budoucích nákladů používá sezónní odběr a průměr nynějšího dvoudenního výhledu; budoucí sdílení ani změny cen tím nejsou předpovězené.
- Rozlišení finálního tarifu a tarifu na zkoušku. Na zkoušku účetnictví používá standardní fakturované NT/VT ceny a nezapočítává neověřenou budoucí vratku. ČEZ pro ni používá váženou obchodní cenu a celé zkušební období. Dynamická procenta se nikdy neaplikují na distribuci, daně ani stálé platby.
- [Nastavení, formát historie a omezení odhadu](docs/accounting.md). ČEZ HDO se nemění ani neforkuje; původní integrace a účetnictví EDC se používají jako zdroje.

### English

**A substantial extension of the 1.0.0 update: ČEZ Dynamic Tariff & Accounting.** Requires the installed and configured [ČEZ HDO integration by Cmajda](https://github.com/Cmajda/ha_cez_distribuce) for public NT/VT schedules and validity. All 39 existing entities retain their IDs, unique IDs and meaning; accounting adds 18 optional sensors.

- Configurable billing periods (default April–March), annual advance aggregates or individually recorded monthly planned/paid payments.
- Reuses corrected Recorder import increments and existing monetary costs. Only missing costs are reconstructed where historical HDO, prices and contractual dates are available. Today is backfilled from midnight using existing five-minute statistics; coverage timestamps and gaps are explicit. Does not rewrite or import energy statistics.
- Separate import costs, optional calendar-day standing fees, existing EDC monetary sharing income and net costs. No duplicate energy-to-revenue calculation; delayed income is not assigned to today.
- Verified provider checkpoints and settled bills are reused without repricing. Seasonal demand comes from complete historic days or verified monthly invoice readings. Private financial settings are redacted from diagnostics.
- Full-period demand/cost and surplus/deficit estimates distinguish paid from planned advances. Missing inputs are not zero. Future costs use seasonal demand and the current two-day mean price; future income and price changes are not predicted.
- Separate final and trial contract accounting. Trials retain standard invoiced NT/VT prices and exclude unverified future refunds, whose supplier calculation uses a weighted trading price over the trial period. Modifiers never apply to distribution, taxes or standing fees.
- See [accounting setup and limitations](docs/accounting.md). Reuses existing ČEZ HDO and EDC data without modifying or forking either integration.

## 1.0.1 – 2026-10-09

### Čeština

**Rozšíření výrazné aktualizace 1.0.0 o načítání ceníků ČEZ.**

- Nová volba **Importovat ceník ČEZ z PDF** v nastavení integrace: nahrání souboru nebo přímý HTTPS odkaz na PDF na `www.cez.cz`.
- Rozpoznání sloupce distribuční sazby a platby pro zvolený jistič, obchodních cen VT/NT, distribuce, daně, systémových služeb, stálých plateb a POZE. Částky s DPH se převádějí z Kč/MWh na Kč/kWh.
- Před uložením se zobrazí editovatelná kontrola všech částek, zdroj a účinnost. Uloží se také otisk PDF. Import zachovává původní entity, základní obchodní cenu, rozvrhy a nastavení HDO. Historické náklady se nepřepočítávají.
- Podporovaný je standardní textový ceník domácností ČEZ Prodej / ČEZ Distribuce s jedním cenovým obdobím a 21 % DPH. Skeny, nejednoznačné tabulky, chybějící položky, neshodné součty a ceníky s budoucí účinností se odmítají bez změny cen. Při nenulovém POZE podle jističe je nutný roční odběr pro odhad efektivní sazby a následné roční vyrovnání.
- Závislost nového cenového profilu na [ČEZ HDO od Cmajda](https://github.com/Cmajda/ha_cez_distribuce): používá existující stav NT/VT, rozvrh a platnost. ČEZ HDO se nemění ani neforkuje. Původní funkce Dynamického tarifu zůstávají samostatné.
- Import se zpracovává lokálně v Home Assistantu, bez odesílání PDF do externích AI služeb. Nové závislosti: `file_upload` a `pypdf==6.19.0`.
- Testy ověřují rozpoznání cen a jističe, DPH a jednotky, kontrolu součtů, potvrzení před uložením, zachování starých nastavení a omezení stahování.

### English

**Extends the major 1.0.0 update with ČEZ PDF price-list imports.**

- Integration options can now import an uploaded PDF or a direct HTTPS PDF URL on `www.cez.cz`.
- Reads the selected distribution-rate column and breaker fee, VT/NT trading and distribution prices, tax, system services, standing charges and POZE. VAT-inclusive CZK/MWh is converted to CZK/kWh.
- Editable review of every rate, source and effective dates before saving; the PDF digest is retained. Original entities, base trading price, schedules and HDO settings are preserved. Historical costs are not recalculated.
- Supports the standard single-period text-based ČEZ Prodej / ČEZ Distribuce household table with 21% VAT. Scans, ambiguous tables, missing cells, inconsistent totals and future-effective lists are rejected without changing rates. Nonzero capacity POZE requires an annual-import estimate for an effective rate, with annual reconciliation.
- Full pricing depends on the installed [ČEZ HDO integration by Cmajda](https://github.com/Cmajda/ha_cez_distribuce), reusing public NT/VT, schedule and validity states without modifying or forking it. Original Dynamic Tariff functions remain independent.
- PDF parsing is local to Home Assistant; no PDF is sent to external AI services. Added dependencies: `file_upload` and `pypdf==6.19.0`.
- Tests cover rate/breaker recognition, VAT and units, totals, confirmation before saving, preservation of existing settings and restricted downloads.

## 1.0.0 – 2026-10-09

### Čeština

**Výrazná hlavní aktualizace:** plná cena elektřiny, náklady a úspory. Nový cenový profil vyžaduje nainstalovanou a nakonfigurovanou integraci [ČEZ HDO od Cmajda](https://github.com/Cmajda/ha_cez_distribuce) pro stav NT/VT, rozvrh a platnost dat. Původní funkce Dynamického tarifu fungují samostatně.

- Volitelný profil D57d / 3×25 A pro celkovou cenu včetně DPH, distribuce a regulovaných složek.
- Napojení na veřejné entity existující integrace ČEZ HDO bez jejího forku nebo změn.
- Výběr skutečné ceny s Dynamickým tarifem nebo bez něj a souběžné porovnání obou variant.
- Denní náklady a volitelné zahrnutí poměrné části jističe a ostatních stálých poplatků.
- Cenový výhled do konce zítřka, nejlevnější čas a další změna celkové ceny.
- Uložené odhady nákladů, dosažené a teoretické úspory ze skutečného importu.
- Původních 21 entit zachováno; cenový profil přidává 18 nových senzorů.

### English

**Major update:** full electricity pricing, costs and savings. The new price profile requires an installed and configured [ČEZ HDO integration by Cmajda](https://github.com/Cmajda/ha_cez_distribuce) for NT/VT state, schedule and data validity. Original Dynamic Tariff functions remain independent.

- Optional VAT-inclusive full electricity pricing with distribution, tax and regulated charges; a D57d / 3×25 A preset from the 30 January 2026 ČEZ two-year promotion price list.
- Reuses public state, validity and schedule entities of the installed ČEZ HDO integration, without forking or modifying it.
- Select actual pricing with or without Dynamic Tariff, with both variants always available for comparison.
- Daily import costs with optional calendar-day allocation of breaker and other standing fees.
- Today/tomorrow price forecast, cheapest known time and next total-price transition.
- Persisted meter-based estimates of costs, signed achieved savings and separately labelled theoretical shifting potential. Missing prices remain unpriced; historical lifetime readings are never charged on setup.
- Preserves all 21 original entities, IDs and their meaning; the optional profile adds 18 sensors.
- Enable the new price profile in integration options after updating; existing configurations keep their behavior by default.

## 0.5.1 – 2026-10-07

### Čeština

- Instalační příloha `cez_dynamic_tariff.zip` pro HACS a odznaky celkových stažení i posledního vydání v README. Počítání začíná touto verzí; zahrnuje stažení balíčku a aktualizace, nikoli unikátní uživatele.
- Horní počet v HACS patří vybranému vydání. Zdrojové archivy, instalace výchozí větve a ukázkové blueprinty se do odznaků nezapočítávají; starší stažení bez přílohy nelze zpětně dopočítat.
- Automatické balíčkování z přesného Git commitu nejdříve vytvoří koncept release s ZIPem a českými i anglickými poznámkami. Kontroluje verzi, strukturu archivu a nepřepisuje zveřejněné přílohy.
- Závislost `holidays>=0.106` odstraňuje konflikt hlášený aktuálním Hassfestem a umožňuje následovat aktualizace této knihovny v Home Assistantu. CI ověřuje minimální podporovanou verzi `0.106`.
- Regresní testy ověřují české svátky v letech 2025–2027, Velikonoce, přechod přes Nový rok a volbu tarifu se skutečnou knihovnou. Testy kalendáře prošly s původní i novou verzí.
- CI při každém běhu doplní test skutečně nejnovější stabilní verze Home Assistantu z PyPI, s odpovídajícím testovacím pluginem; vedle dosavadních testovaných verzí. Nesoulad testovacího pluginu skončí chybou, nikoli tichým návratem ke staršímu nebo beta HA.
- Sjednocené pořadí a vzhled odznaků s ostatními integracemi; souhrnný odznak Validation a absolutní odkaz na logo pro správné zobrazení v HACS. Odznak Home Assistant uvádí minimální podporovanou verzi.
- Bez změn tarifních výpočtů, rozvrhů, entit nebo konfigurace; bez telemetrie. Starší vydání si zachovávají původní způsob instalace.

### English

- A HACS installer asset, `cez_dynamic_tariff.zip`, and README badges for total and latest-release installer downloads. Counting starts with this version and includes downloads and updates, not unique users.
- HACS's download indicator covers the selected release. Source-code archives, default-branch installations and example blueprints are excluded from the badges; earlier downloads without an installer asset cannot be recovered.
- The packaging workflow builds from the exact Git commit and first creates a draft with the installer and Czech/English release notes. It validates the manifest version and archive layout and never overwrites published assets.
- Changed the dependency to `holidays>=0.106` to resolve the conflict reported by current Hassfest validation and allow it to follow Home Assistant's library updates. CI verifies the minimum supported version, `0.106`.
- Added regressions for Czech public holidays in 2025–2027, Easter, year boundaries and tariff selection using the real library. Calendar tests passed with both the previous and updated dependency.
- Each CI run also tests the actual latest stable Home Assistant from PyPI with a matching test plugin, alongside the existing pinned environments. A missing matching plugin fails clearly instead of silently testing an older or beta HA release.
- Unified badge order and styling across the integrations, an aggregate Validation badge and an absolute logo URL for HACS rendering. The Home Assistant badge states the minimum supported version.
- No changes to tariff calculations, schedules, entities or configuration, and no added telemetry. Older releases retain their original installation method.

## 0.5.0

- nový timestamp senzor `current_cheap_end` ukazuje konec aktuálního souvislého levného období včetně navazujících pásem a půlnoci; mimo levné období nebo bez konce v osmiden­ním výhledu vrací neznámou hodnotu,
- opravený původ tarifních dat při návratu k vestavěnému rozvrhu po neplatném uloženém rozvrhu,
- DST testy vyžadují skutečná IANA data i na Windows; doplněné testy konfigurace a resetu přes skutečné Home Assistant rozhraní,
- zachovaná stávající ID entit, konfigurace, formát rozvrhů, cenové výpočty a chování dosavadních senzorů.

### English

- Added the `current_cheap_end` timestamp sensor for the end of the active continuous cheap period, including adjacent bands and midnight. It returns unknown when inactive or when no end is found within eight days.
- Corrected schedule provenance when invalid saved schedules fall back to bundled data.
- Required real IANA timezone data for DST tests on Windows and added configuration/reset tests through Home Assistant's flow APIs.
- Preserved existing entity IDs, configuration, schedule format, price calculations, and existing sensor behavior.

## 0.4.4

- přidané regresní testy pro podzimní přechod na standardní čas, přesné hranice tarifního rozvrhu, záporný modifier, nulovou základní cenu a stabilní čtyřmístné zaokrouhlení,
- potvrzená kompatibilita lifecycle testů s Home Assistant 2025.1.4 a 2026.8.3,
- beze změn runtime logiky, ID entit, konfigurace, formátu rozvrhů a automatizačního chování.

## 0.4.3

- anglický přehled přesně rozlišuje tarifní rozvrh, tarifní období, procentní modifier, vypočtenou obchodní cenu a skutečnou smluvní nebo tržní cenu,
- zpřesněné anglické názvy entit a texty konfiguračního flow pro mezinárodní HACS review,
- výslovně uvedené, že integrace nestahuje živé ceny ani smluvní data,
- beze změn runtime logiky, ID entit, konfigurace, formátu rozvrhů a automatizačního chování.

## 0.4.2

- přidaný profesionální anglický přehled funkcí, zdrojů tarifních dat, omezení, instalace a konfigurace pro HACS review,
- opravený neplatný odkaz na My Home Assistant badge a nahrazené natvrdo uvedené číslo verze dynamickým odkazem na aktuální release,
- odstraněný zavádějící konceptuální obrázek s funkcemi, které integrace neposkytuje,
- zpřesněná anglická metadata repozitáře a poznámky k vydání.

## 0.4.1

- lifecycle testy ověřují bezpečné obnovení stavů entit po odpojení a opětovném načtení integrace,
- opravená importní cesta pro testy spouštěné s Home Assistantem,
- GitHub Actions používají aktuální Node.js 24.

## 0.4.0

- reload po změně nastavení nyní používá plný lifecycle config entry v Home Assistantu a nehromadí update listenery,
- vestavěný rozvrh má dohledatelnou revizi, oficiální zdroj ČEZ a odpovídající atributy entit,
- CI ověřuje skutečný setup, opakovaný reload a unload na nejstarší podporované i aktuální stabilní verzi Home Assistantu a publikuje coverage,
- přidané blueprinty pro levné a super levné pásmo a pro reakci na drahé pásmo,
- prezentační obrázek je začleněný jako jasně označený koncept rozšířeného energetického dashboardu,
- opravené číslo aktuální verze v README.

## 0.3.1

- doporučený Lovelace dashboard je převedený na responzivní pohled Sections s hustým rozmístěním sekcí,
- dnešní a zítřejší mapa zobrazuje každé tarifní okno na samostatném řádku přímo z dynamického atributu `schedule`,
- právě aktivní tarifní okno je v dnešní mapě zvýrazněné,
- aktuální kategorie tarifu se odvozuje ze všech čtyř binárních senzorů a doplňuje praktické doporučení,
- další změna tarifu, další levné okno a všechny nastavitelné prahy mají samostatné přehledné karty,
- dokumentace a hotový příklad dashboardu jsou vzájemně synchronizované.

## 0.3.0

- přidané senzory nejbližší skutečné změny tarifu a procentní změny, která po ní začne,
- přidaná dynamická mapa tarifu na zítřek včetně rozvrhu, legendy, sezóny a typu dne,
- přidané binární senzory levného a super levného pásma,
- sezóna a typ dne nyní obsahují stabilní strojové kódy v atributech bez změny dosavadních českých stavů,
- možnosti integrace jsou rozdělené na základní nastavení, prahy a časové rozvrhy; obnovení výchozích rozvrhů vyžaduje samostatné potvrzení,
- přidané stažení diagnostiky integrace a použití typovaného `ConfigEntry.runtime_data`,
- prahové senzory jsou označené jako diagnostické entity,
- rozšířené regresní testy pokrývají veřejné entity, překlady, svátky, půlnoc, přechod sezóny, časové pásmo a nové výpočty,
- aktualizovaný doporučený dashboard zobrazuje další změnu, levná pásma a zítřejší mapu.

## 0.2.3

- výchozí ID všech senzorů a binárních senzorů se nyní explicitně odvozují z interních stabilních klíčů, nikoli z přeloženého názvu entity,
- senzor aktuální změny ceny se při nové registraci vytvoří jako `sensor.cez_dynamic_tariff_current_modifier`, nikoli jako `sensor.cez_dynamic_tariff_price_change`.

## 0.2.2

- všechny senzory a binární senzory jsou přiřazené ke společnému zařízení ČEZ Dynamic Tariff, takže nové výchozí ID jednotně používá prefix `cez_dynamic_tariff_`.

## 0.2.1

- přidaný hotový dynamický dashboard v `examples/dashboard.yaml`; mapa a legenda se přizpůsobují upraveným časům, procentům i novým pásmům.

## 0.2.0

- časová pásma lze přidávat, odebírat a měnit ve formátu `HH:MM=změna_v_%`,
- všechny čtyři výchozí rozvrhy jsou ověřené proti zveřejněné tabulce časových pásem a chráněné regresním testem,
- zachovaná kompatibilita se starším uloženým formátem obsahujícím pouze začátky oken,
- nápověda v Home Assistantu i README vysvětluje pásma, prahy, validaci a obnovení výchozího rozvrhu,
- doporučený dashboard dynamicky zobrazuje mapu, legendu, všechny čtyři prahy a stav drahého i velmi drahého pásma,
- mapa a legenda tarifu se automaticky přizpůsobí libovolným procentním změnám a novým pásmům,
- doplněný samostatný práh velmi drahého pásma `+25 %`, jeho senzor a binární senzor,
- chybové hlášky možností integrace mají vlastní české a anglické překlady,
- při chybě ve formuláři zůstane zachovaný rozepsaný uživatelský vstup.

## 0.1.9

- integrace je správně klasifikovaná jako služba a zobrazuje se v **Nastavení → Zařízení a služby → Integrace**,
- opravené lokalizované názvy entit bez textu `UndefinedType._singleton`,
- doplněný překlad hlášky při pokusu přidat druhou konfiguraci.

## 0.1.8

- načtení českých svátků probíhá mimo hlavní event loop Home Assistantu.

## 0.1.7

- rozvrhy časových oken lze upravit přímo v možnostech integrace v Home Assistantu,
- přidané obnovení výchozích rozvrhů vestavěných v projektu.

## 0.1.6

- opravené odkazy na repozitář, dokumentaci, issue tracker a HACS workflow.

## 0.1.5

- lokalizované názvy entit v češtině a angličtině,
- bezpečnější práce s lokálním časem Home Assistantu,
- validace základní ceny v konfiguračním flow,
- přidaná kontrola Ruff a kompilace Pythonu v CI,
- aktualizovaná dokumentace instalace přes HACS.

## 0.1.4

- předchozí vydání integrace.

