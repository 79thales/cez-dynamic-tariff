# Regulované ceny elektřiny

V Home Assistantu otevřete **Nastavení → Zařízení a služby → ČEZ Dynamic Tariff & Accounting → Konfigurovat → Regulované ceny**. Vyberte území z faktury a porovnejte sazbu, jistič a ceny včetně DPH. Nabídka používá nastavení celkové ceny. Sazbu nebo jistič opravíte ve formuláři cenového profilu.

Potvrzené ceny se použijí od půlnoci v pásmu Europe/Prague. Po začátku účinnosti můžete použít cenu od okamžiku uložení nebo povolit její použití při dopočtu otevřeného období od účinnosti výměru. U již zaznamenaných nákladů má přednost peněžní statistika. Potvrzení nesestavuje novou fakturu ani zpětně nepřepisuje Recorder. V otevřeném období lze zkontrolovat dopočty správcem účetnictví. [Správa účetnictví](accounting-administration.md)

**Připomenout za týden** odloží další oznámení. **Ponechat stávající ceny** nabídku uzavře pro zvolený profil a revizi. Náhled lze kdykoli otevřít ručně. **Návrat k vlastnímu ceníku** ukáže obnovené částky před potvrzením. U aktivního profilu zapíše novou revizi od okamžiku potvrzení a u dosud neúčinného profilu zruší čekající změnu.

Pro odhad ročního dopadu se používá poslední vhodná uložená faktura s úplnými 12 kalendářními měsíci, doloženou spotřebou VT/NT a souhlasem součtů s celkovým odběrem. Bez takových údajů uvidíte změnu jednotkových a měsíčních cen.

## Podklady pro rok 2027

Cenový výměr 12/2026 a jeho tabulka pokrývají distribuční sazby sítí nízkého napětí. Zahrnuty jsou zveřejněné běžné odběry podle jističe na území ČEZ Distribuce, EG.D, PREdistribuce, UCED a SV servisní. C60d se stanovuje podle dalších údajů o instalovaném příkonu a typu odběru a vyžaduje ruční ceník. Od 1. ledna 2027 přechází D56d na D45d a C35d na C45d. [Výměr a příloha ERÚ](https://eru.gov.cz/energeticky-regulacni-vestnik-142026)

Systémové služby činí 121,44 Kč/MWh, nesíťová infrastruktura 14,88 Kč za odběrné místo a měsíc a příspěvek POZE podle jističe je 0 Kč/A za měsíc. Uvedené částky jsou bez DPH. Částka 495 Kč/MWh je horní mez platby POZE. [Společné položky ERÚ](https://eru.gov.cz/energeticky-regulacni-vestnik-132026)

| ČEZ Distribuce D57d, 3×25 A | 2026 včetně DPH | 2027 včetně DPH |
|---|---:|---:|
| Distribuce VT (Kč/kWh) | 0,91327 | 1,06645 |
| Distribuce NT (Kč/kWh) | 0,14097 | 0,16615 |
| Systémové služby (Kč/kWh) | 0,19873 | 0,14694 |
| Jistič (Kč/měsíc) | 671,55 | 733,26 |
| Nesíťová infrastruktura (Kč/měsíc) | 15,57 | 18,00 |

## Doplnění dalšího výměru

Koncem listopadu stáhněte konečný výměr pro NN, výměr společných cen a přílohu. V prosinci a před vydáním ověřte změnové výměry. Stejný postup použijte u změny během roku. [Přehled výměrů ERÚ](https://eru.gov.cz/cenove-vymery)

1. Přidejte záznam do `custom_components/cez_dynamic_tariff/regulatory_rates.json` s novým ID a dobou platnosti. Pole `source`, `common_source` a `table` vedou přímo k podkladům.
2. Z přílohy přepište VT a NT v Kč/MWh bez DPH. Jednosazbu označte prázdnou hodnotou NT. Zapište stálou platbu v Kč/měsíc podle mezí jističe a samostatné sazby v Kč/A/měsíc nad 3×160 A nebo 1×25 A. Regulační ceny a DPH uložte jako desetinný text.
3. Porovnejte souhrnné položky a přechody sazeb s PDF výměru. U nenulového POZE podle jističe nejprve doplňte a ověřte výpočet plateb za zúčtovací období. Takový záznam současná verze přenechá ručnímu nastavení.
4. Ověřte příklad pro každého distributora, hranice jističe a přechod půlnocí. Zkontrolujte sestavený instalační balíček a přidejte stručné poznámky k vydání.

Od prosince integrace kontroluje dostupnost výměru pro leden. Při chybějících ověřených datech označí poslední ceny v upozornění jako provizorní. Potvrzené revize se ukládají do nastavení integrace a nejnovější data se přibalují s vydáním.

## Dynamický tarif na zkoušku

V konfiguraci otevřete **Dynamický tarif na zkoušku** a potvrďte produkt a váhu VT podle informací od dodavatele. NT se dopočítá do 100 %. Pro D57d je nabídka 14 % VT a 86 % NT doložena odpovědí ČEZ citovanou v issue. Váha se vztahuje k uvedené distribuční sazbě. Pokud se sazba změní a ručně potvrzená váha už nesedí, simulace s rozdílnými cenami čeká na nový údaj. [Issue #12](https://github.com/79thales/cez-dynamic-tariff/issues/12)

Procento pásma násobí váženou obchodní cenu. Distribuce používá skutečný stav HDO. Účetnictví v režimu zkoušky účtuje standardní tarif a zobrazuje srovnání samostatně. Vyplacenou slevu potvrzuje vyúčtování ČEZ. [Podmínky ČEZ](https://www.cez.cz/cs/nova-energetika/dynamicky-tarif)
