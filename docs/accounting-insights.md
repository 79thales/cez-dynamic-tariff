# Přehled vyúčtování od verze 1.2.0

V hlavním pohledu otevřete **Podklady a návrh záloh**. V detailu ve skupině
**Podrobnosti vyúčtování** vyberte měsíc. Údaje zůstávají v Home Assistantu
a formuláře v paměti stránky. Obnovení stránky zahodí rozepsané simulace.
Zápis do archivu vyžaduje samostatné potvrzení opravy.

## Jak číst výsledek

Sezónní denní odběr ze sítě už zahrnuje dosavadní vliv vlastní výroby.
Samostatnou budoucí výrobu FVE nebo počasí model nepředpovídá.
Při běžném dynamickém režimu se cena odvodí z posledních 28 uzavřených
místních dní. Proměnné Kč se vydělí odběrem v kWh za celý vzorek.
Tím mají hodiny velkého odběru větší vliv než hodiny s malým odběrem.
Každý ze čtyř týdnů musí mít kladný odběr. Den se změnou času má 23 nebo
25 hodin. Neúplný či odhadnutý den, kontrolní odečet uvnitř vzorku,
změna ceníku ve vzorku nebo plánovaná v období, neznámý počátek,
externí nákladová statistika a smlouva na zkoušku vedou ke krátkému
výhledu. Neúplný budoucí výhled nadále blokuje predikci.

Saldo je plán záloh minus predikované čisté náklady. Kladné saldo znamená
přeplatek. Rozpětí mění výhradně cenu zbývající energie podle čtyř týdnů
a původního krátkého výhledu. Není to interval spolehlivosti. Stálé platby
se účtují zvlášť. Při výpadku podkladů zkontrolujte důvody v účetním senzoru.
V měsíčním režimu se od čistých nákladů s jednorázovou rezervou odečtou
zaplacené částky. Nezáporný zbytek se rozdělí rovnoměrně mezi neuhrazené
a částečně uhrazené měsíce a zaokrouhlí nahoru na Kč. Návrh nic neplatí
ani nemění nastavení automatického potvrzování.

## Kontrola a export

Kalendář začíná až za kontrolním odečtem. Písmeno V značí plně oceněný den,
O odhad HDO, C chybějící cenu a M mezeru měření. Dnešek se ještě neuzavřel.
Při neúplném dni se součty za vybraný rozsah nezobrazí. Starší souhrnné
faktury nelze rozložit na doložené dny. Příjem EDC a úspory jsou dostupné
jen při úplném pokrytí jejich vlastních hodinových statistik.
Při kontrole zadávejte souhrnné položky za zobrazené dny se stejnou DPH,
stálými platbami a před odečtením záloh i EDC. Rozdíl je faktura minus HA.
Porovnání jiné nabídky podporuje jednu koncovou sazbu za kWh a měsíční
paušál pro celý měsíc. Meziroční rozklad vyžaduje dva celé měsíce,
kladnou loňskou spotřebu a obě částky. Chybějící loňské ceny lze doplnit
ručně, pokud existuje úplný měsíční odběr. Vliv objemu se oceňuje loňskou
jednotkovou cenou. Vliv ceny zahrnuje i změnu rozložení odběru do pásem.

Excel otevře soubor XML Spreadsheet 2003. Pro PDF zvolte v tiskovém dialogu
uložení do PDF. Upozornění jsou přímo na kartě. Volitelné pole
`price_valid_until` v konfiguraci hlavní karty přijímá datum YYYY-MM-DD
a varuje 30 dní před koncem. Z data začátku účinnosti konec nelze určit.

## Oprava a aktualizace

Správce může přepočítat vybraný rozsah nebo vybrat soubor z exportéru
popsaného v [účetnictví](accounting.md). Import rozvrhů vyžaduje záložní
Recorder a přípravu souboru mimo HA. Před potvrzením ověřte zdroj a rozsah.
Každý stisk předá jeden požadavek stávající službě se zámkem a uloženým
postupem. Výsledek potvrzuje až stav přepočtu. Při odpojení nejprve ověřte
jeho stav. Samotné otevření karty nic nezapisuje.

V Generate dashboard použijte stejnou adresu pohledu. Rozbalte návrh změny,
porovnejte obě konfigurace a zaškrtněte jen požadované karty. Uložení nahradí
celý obsah vybraných karet. Nespárované a nejednoznačné původní karty zůstanou.
Při souběžné editaci vytvořte čerstvý náhled. Před aktualizací uschovejte
kopii původního dashboardu a zálohu Home Assistantu.
