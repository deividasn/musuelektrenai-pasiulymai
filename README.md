# musuelektrenai.lt – Naujienų ir renginių automatizavimo botas

100 % suderinamas su jūsų jau veikiančia `musuelektrenai.lt` (`1.3.6–1.3.24`) pasiūlymų sistema (`core/pasiulymai.php` → `/pasiulymai`).
Nereikalauja jokių išorinių Python bibliotekų (`pip install` nereikia – tik standartinė Python 3.10+ biblioteka).

## Ką jis daro

1. **Kas 3 val. tikrina 13+ Elektrėnų krašto šaltinių:**
   - **Oficialūs:** `elektrenai.lt`, `eku.lt` (vanduo/šiluma/atliekos), `esvb.lt` (biblioteka), `vieviokc.lt` (WP REST API), `elektrenuvsb.lt`, `esportocentras.lt`, `elektrenubaseinas.lt`, `elektrenuap.lt`, `api.meteo.lt` (pavojingų orų perspėjimai).
   - **Operatyvūs RSS su 8 seniūnijų filtru:** `vilnius.policija.lrv.lt`, `pagd.lrv.lt`.
   - **Renginiai:** `allevents.lt` (Elektrėnai).
   - **Etiška krašto spaudos apžvalga (be teksto kopijavimo):** `kronika.lt/feed/`, Google News RSS – tik 1–2 sakinių nuoroda į originalą.
2. **Automatiškai geokoduoja (`taskas: [lat, lng]`):** naudoja jūsų patikrintą Elektrėnų objektų, bibliotekų, kultūros centrų ir 8 seniūnijų koordinačių žodyną (`botas/geokodas.py`) – įrašai iškart atsiranda žemėlapyje.
3. **Atpažįsta avarijas ir atjungimus:** `eku.lt` ar `meteo.lt` pranešimai su žodžiais *sutrikimas / avarija / nutraukiamas / audra / plikledis* automatiškai gauna `svarbu: true` ir `galioja: +2 d.`.
4. **Penktadieniais sukuria „Savaitgalio gidą“:** automatiškai surenka penktadienio–sekmadienio renginius + `api.meteo.lt` savaitgalio orus į naujieną **ir** paruošia įrašą Facebook grupei su UTM (`socialiniai-ruosiniai/savaitgalis-YYYY-MM-DD.txt`).
5. **Pasirenkamas DI redaktorius:** jei pridėsite `GEMINI_API_KEY` (nemokamas Google AI Studio raktas) arba `OPENAI_API_KEY`, tekstai bus gražiai perrašyti į trumpas 2–4 pastraipų santraukas „Mūsų Elektrėnų“ tonu. Be rakto veikia švarus deterministinis režimas.
6. **Pasirenkamas Telegram pranešimas:** jei pridėsite `TELEGRAM_BOT_TOKEN` ir `TELEGRAM_CHAT_ID`, radus naujų įrašų gausite trumpą žinutę su nuoroda į `https://musuelektrenai.lt/pasiulymai`.

---

## Paleidimas per 5 minutes (GitHub Actions – 100 % nemokamai)

Kadangi `musuelektrenai.lt` jau žiūri į GitHub saugyklą `deividasn/musuelektrenai-pasiulymai` (katalogą `pasiulymai/`):

1. Nukopijuokite šio aplanko failus (`botas/`, `tests/`, `.github/`, `.gitignore`, `README.md`) į savo GitHub saugyklą `deividasn/musuelektrenai-pasiulymai`.
2. GitHub saugykloje eikite į **Settings → Secrets and variables → Actions → New repository secret** ir (nebūtinai, bet labai rekomenduojama) pridėkite:
   - `GEMINI_API_KEY` – nemokamas raktas iš Google AI Studio (gražioms lietuviškoms santraukoms).
   - `TELEGRAM_BOT_TOKEN` ir `TELEGRAM_CHAT_ID` – jei norite gauti pranešimą į Telegram.
3. Eikite į **Actions → Rinkti Elektrėnų naujienas ir renginius → Run workflow** – išbandykite pirmą kartą ranka!
4. Po keliolikos sekundžių atsiras `pasiulymai/YYYY-MM-DD.json`. Atsidarykite `https://musuelektrenai.lt/pasiulymai` ir spauskite **„Tikrinti dabar“** → **`+ Pridėti`**!

---

## Paleidimas savo kompiuteryje arba VPS (`cron`)

```bash
# Testai (be tinklo):
python -m unittest discover -s tests -v

# Rankinis surinkimas:
python -m botas.rinkti --isvestis pasiulymai --busena duomenys/matyti.json

# Priverstinai sugeneruoti savaitgalio gidą ir FB įrašą:
python -m botas.rinkti --isvestis pasiulymai --busena duomenys/matyti.json --savaitgalis
```

VPS `crontab -e` pavyzdys (kas 3 val.):
```cron
15 */3 * * * cd /opt/musuelektrenai-botas && /usr/bin/python3 -m botas.rinkti --isvestis pasiulymai --busena duomenys/matyti.json && git add pasiulymai duomenys/matyti.json && git commit -m "auto" && git push
```
