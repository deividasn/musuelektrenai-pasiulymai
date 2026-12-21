# -*- coding: utf-8 -*-
"""Vienetiniai ir integraciniai musuelektrenai.lt naujienų boto testai."""
import datetime as dt
import json
import re
import tempfile
import unittest
from pathlib import Path

from botas.geokodas import ar_elektrenu_krastas, geokoduoti
from botas.rinkti import apdoroti_ir_issaugoti, kurti_id, paruosti_irasa
from botas.saltiniai import (
    apibendrinti_savaitgalio_orus,
    ar_atmestinas_irasas,
    ar_svarbu,
    istraukti_straipsnio_teksta,
    isvalyti_allevents_pavadinima,
    isvalyti_eku_pavadinima,
    isvalyti_esvb_pavadinima,
    isvalyti_spaudos_pavadinima,
    parse_html_sarasas,
    parse_meteo_perspejimai,
    parse_rss,
    parse_wp_json,
    rasti_data_tekste,
    rasti_laika_tekste,
)
from botas.savaitgalio_gidas import kurti_savaitgalio_gida


class TestGeokodas(unittest.TestCase):
    def test_konkretus_objektas_svarbesnis_uz_miesta(self):
        vieta, adr, koords = geokoduoti("Koncertas Elektrėnų kultūros centre", "", "", "Elektrėnai")
        self.assertEqual(vieta, "Elektrėnų kultūros centras")
        self.assertEqual(koords, [54.78287, 24.66016])

    def test_seniunijos_ir_bibliotekos(self):
        vieta, _, koords = geokoduoti("Kalėdinė edukacija", "Vievio kultūros centras")
        self.assertEqual(koords, [54.77451, 24.8111])
        self.assertEqual(vieta, "Vievio kultūros centras")

        _, _, sem = geokoduoti("Šventė Semeliškėse")
        self.assertEqual(sem, [54.66647, 24.65208])

    def test_krasto_filtras_policijai(self):
        self.assertTrue(ar_elektrenu_krastas("Eismo įvykis Vievyje, Trakų g."))
        self.assertTrue(ar_elektrenu_krastas("Gaisras Kazokiškių seniūnijoje"))
        self.assertFalse(ar_elektrenu_krastas("Eismo įvykis Šalčininkų rajone prie žemės pylimo"))


class TestParseriai(unittest.TestCase):
    def test_rss_policija_filtruoja_krasta(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>Sulaikytas vairuotojas Elektrėnuose</title>
            <link>https://vilnius.policija.lrv.lt/lt/naujienos/elektrenai-1</link>
            <description><![CDATA[<p>Gruodžio 19 d. Elektrėnuose, Draugystės g., patikrintas automobilis.</p>]]></description>
            <pubDate>Sat, 19 Dec 2026 10:00:00 +0200</pubDate>
          </item>
          <item>
            <title>Įvykis Ukmergės rajone</title>
            <link>https://vilnius.policija.lrv.lt/lt/naujienos/ukmerge-2</link>
            <description>Įvykis Ukmergės rajone, kelyje link Anykščių.</description>
            <pubDate>Sat, 19 Dec 2026 09:00:00 +0200</pubDate>
          </item>
        </channel></rss>"""
        res = parse_rss(xml, "Policija", tik_krastas=True, siandien=dt.date(2026, 12, 20))
        self.assertEqual(len(res), 1)
        self.assertIn("Elektrėnuose", res[0]["pavadinimas"])

    def test_rss_kronika_spaudos_apzvalga_nekopijuoja(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>Kazokiškių bendruomenės šventė sukvietė kaimynus</title>
            <link>https://www.kronika.lt/kazokiskiu-svente/</link>
            <description>Ilgas straipsnis apie bendruomenės šventę Kazokiškėse ir apylinkėse.</description>
            <pubDate>Fri, 18 Dec 2026 12:00:00 +0200</pubDate>
          </item>
        </channel></rss>"""
        res = parse_rss(xml, "Elektrėnų kronika", spaudos_apzvalga=True, siandien=dt.date(2026, 12, 20))
        self.assertEqual(len(res), 1)
        tipas, par = paruosti_irasa(res[0], dt.date(2026, 12, 20))
        self.assertEqual(tipas, "naujienos")
        self.assertIn("originaliame šaltinyje", par["tekstas"])
        self.assertFalse(par["auto"])

    def test_html_eku_avarija_gauna_svarbu(self):
        html = """<html><body>
          <a href="/naujienos/vandens-tiekimo-sutrikimas-draugystes-g">
            Laikinas vandens tiekimo sutrikimas Draugystės g. 2026-12-20
          </a>
          <a href="/kontaktai">Kontaktai</a>
        </body></html>"""
        res = parse_html_sarasas(
            html,
            baze_url="https://www.eku.lt/naujienos",
            saltinio_pav="Elektrėnų komunalinis ūkis",
            nuorodos_regex=r"eku\.lt/naujienos/",
            siandien=dt.date(2026, 12, 20),
        )
        self.assertEqual(len(res), 1)
        self.assertTrue(res[0]["svarbu"])
        self.assertTrue(ar_svarbu(res[0]["pavadinimas"]))

    def test_wp_json_vievio_kc(self):
        payload = json.dumps(
            [
                {
                    "title": {"rendered": "Kalėdinis koncertas Vievyje"},
                    "link": "https://www.vieviokc.lt/renginys/kaledinis-koncertas/",
                    "date": "2026-12-19T09:00:00",
                    "content": {"rendered": "<p>Koncertas vyks 2026-12-27 18:00 Vievio kultūros centre. Įėjimas nemokamas.</p>"},
                }
            ]
        )
        res = parse_wp_json(payload, "Vievio kultūros centras", tipas="renginiai", siandien=dt.date(2026, 12, 20))
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["pradzia"], "2026-12-27T18:00")
        self.assertEqual(res[0]["kategorija"], "koncertas")

    def test_meteo_perspejimas_ir_savaitgalio_orai(self):
        meteo = json.dumps(
            {
                "forecastTimestamps": [
                    {"forecastTimeUtc": "2026-12-19 12:00:00", "airTemperature": -2.1, "windSpeed": 6.4, "windGust": 18.2, "conditionCode": "heavy-snow"},
                    {"forecastTimeUtc": "2026-12-20 12:00:00", "airTemperature": 1.3, "windSpeed": 4.2, "windGust": 9.0, "conditionCode": "cloudy"},
                ]
            }
        )
        persp = parse_meteo_perspejimai(meteo, siandien=dt.date(2026, 12, 18))
        self.assertEqual(len(persp), 1)
        self.assertTrue(persp[0]["svarbu"])
        self.assertIn("18 m/s", persp[0]["pavadinimas"])

        orai_txt = apibendrinti_savaitgalio_orus(meteo, penktadienis=dt.date(2026, 12, 18))
        self.assertIn("Šeštadienį", orai_txt)
        self.assertIn("Sekmadienį", orai_txt)

    def test_datos_ir_laiko_atpazinimas(self):
        self.assertEqual(rasti_data_tekste("Renginys vyks 2026 m. gruodžio 27 d."), "2026-12-27")
        self.assertEqual(rasti_laika_tekste("Pradžia 18.30 val."), "18:30")

    def test_esvb_ir_spaudos_antrasciu_valymas(self):
        pav, vieta = isvalyti_esvb_pavadinima(
            "Renginiai šeimai Žebertonių biblioteka 2026 Gruodžio 20 d. 12:00 val. Kalėdinis renginys šeimoms „Žiemos magija“"
        )
        self.assertEqual(pav, "Kalėdinis renginys šeimoms „Žiemos magija“")
        self.assertEqual(vieta, "Žebertonių biblioteka")

        sp_pav, sp_salt = isvalyti_spaudos_pavadinima(
            "OKT / Vilniaus miesto teatras: Šventoji | Elektrėnai - 77.lt"
        )
        self.assertEqual(sp_pav, "OKT / Vilniaus miesto teatras: Šventoji | Elektrėnai")
        self.assertEqual(sp_salt, "77.lt")

    def test_allevents_eku_ir_triuksmo_filtrai(self):
        raw_ae = "kakava \ue87d \ue8df2027 Vasaris 04 - 19:00 „ROMANTIC SAX“ – JUOZAS KURAITIS Elektrėnai, Elektrėnų kultūros centras"
        self.assertEqual(rasti_data_tekste(raw_ae, dt.date(2026, 12, 20)), "2027-02-04")
        ae_pav, ae_vieta = isvalyti_allevents_pavadinima(raw_ae)
        self.assertEqual(ae_pav, "„ROMANTIC SAX“ – JUOZAS KURAITIS")
        self.assertEqual(ae_vieta, "Elektrėnų kultūros centras")

        eku_pav = isvalyti_eku_pavadinima(
            "2026-12-17 2027 METŲ DIDELIŲ GABARITŲ ATLIEKŲ SURINKIMO GRAFIKAI UAB „Elektrėnų komunalinis ūkis“ skelbia"
        )
        self.assertEqual(eku_pav, "2027 METŲ DIDELIŲ GABARITŲ ATLIEKŲ SURINKIMO GRAFIKAI")

        self.assertTrue(ar_atmestinas_irasas("SKAIDRUMO PRANEŠIMAS", "", "https://www.kronika.lt/skaidrumo-pranesimas-29/"))
        self.assertTrue(ar_atmestinas_irasas("In Memoriam Vardas", "", "https://www.kronika.lt/in-memoriam/"))
        self.assertTrue(ar_atmestinas_irasas("Prevencinės programos", "", "https://www.elektrenuvsb.lt/prevencines-programos/"))
        self.assertTrue(ar_atmestinas_irasas("Visos naujienos", "", "https://www.elektrenuap.lt/naujienos/"))

        # Senesnė nei 14 d. naujiena turi būti atmesta
        sena = {
            "tipas": "naujienos",
            "pavadinimas": "Sena 2024 m. naujiena",
            "data": "2024-12-23",
            "tekstas": "Senas pranešimas.",
            "nuoroda": "https://www.elektrenuap.lt/naujienos/2024/senas/",
            "saltinio_pav": "EAP",
            "oficialus": True,
        }
        self.assertIsNone(paruosti_irasa(sena, dt.date(2026, 12, 20)))

    def test_elektrenai_lt_naujienos_ir_kalendorius(self):
        html_el = """<html><body>
          <a href="/l.php?tmpl_into[0]=index&tmpl_name[1]=m_article_view&article_id=12345">
            2026-12-16 Dėl UAB „VAATC“ Vilniaus regioninio nepavojingų atliekų sąvartyno
          </a>
          <a href="/go.php/lit/Klausimai-atsakymai/1">Klausimai-atsakymai</a>
          <a href="/go.php/lit/Kalendorius?eventid=2896">Kalėdinė vakaronė Beižionyse2026-12-26 - 2026-12-26</a>
        </body></html>"""
        n = parse_html_sarasas(
            html_el,
            "https://www.elektrenai.lt/",
            "Elektrėnų savivaldybė",
            r"elektrenai\.lt/l\.php.*m_article_view.*article_id=\d+",
            tipas="naujienos",
            siandien=dt.date(2026, 12, 20),
        )
        self.assertEqual(len(n), 1)
        self.assertEqual(n[0]["data"], "2026-12-16")
        self.assertTrue(n[0]["pavadinimas"].startswith("Dėl UAB"))

        r = parse_html_sarasas(
            html_el,
            "https://www.elektrenai.lt/",
            "Elektrėnų savivaldybės kalendorius",
            r"elektrenai\.lt/go\.php/lit/Kalendorius\?eventid=\d+",
            tipas="renginiai",
            siandien=dt.date(2026, 12, 20),
        )
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["pavadinimas"], "Kalėdinė vakaronė Beižionyse")
        self.assertTrue(r[0]["pradzia"].startswith("2026-12-26"))

    def test_istraukti_straipsnio_teksta_be_meniu(self):
        html_doc = """<html><head><title>Elektrėnų savivaldybė - straipsniai</title></head>
        <body>
          <nav><ul><li>Meniu</li><li>Gyventojams</li><li>Klausimai-atsakymai</li></ul></nav>
          <div class="article_a_text">
            <p>Pradžia Naujienos</p>
            <p>2026-12-16</p>
            <p>Pateikta UAB „VAATC“ Vilniaus regioninio sąvartyno patikslinta paraiška TIPK leidimui pakeisti.</p>
          </div>
          <footer>Kontaktai ir slapukai</footer>
        </body></html>"""
        txt = istraukti_straipsnio_teksta(html_doc)
        self.assertIn("Pateikta UAB", txt)
        self.assertNotIn("Klausimai-atsakymai", txt)
        self.assertNotIn("Pradžia Naujienos", txt)
        self.assertNotIn("Elektrėnų savivaldybė - straipsniai", txt)

    def test_vsb_pavadinimas_ir_klaidingi_svarbu_filtrai(self):
        html_vsb = """<html><body>
          <a href="/naujienos/vievio-lopselyje-egle-edukacija">
            2026-12-15 Vievio lopšelyje-darželyje „Eglutė“ vyko edukacinė veikla Plačiau
          </a>
        </body></html>"""
        res = parse_html_sarasas(
            html_vsb,
            "https://www.elektrenuvsb.lt/naujienos/",
            "Elektrėnų visuomenės sveikatos biuras",
            r"elektrenuvsb\.lt/naujienos/[a-z0-9-]+",
            siandien=dt.date(2026, 12, 20),
        )
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["pavadinimas"], "Vievio lopšelyje-darželyje „Eglutė“ vyko edukacinė veikla")
        self.assertEqual(res[0]["data"], "2026-12-15")
        self.assertFalse(ar_svarbu("Vievio lopšelyje-darželyje „Eglutė“ vyko edukacinė veikla", "pavojingi varvekliai"))
        self.assertFalse(ar_svarbu("Dėl UAB VAATC nepavojingų atliekų sąvartyno TIPK leidimo", "nepavojingų atliekų sąvartynas"))


class TestIntegracijaIrSchema(unittest.TestCase):
    def test_pilnas_ciklas_deduplikacija_ir_php_schema(self):
        siandien = dt.date(2026, 12, 18)  # Penktadienis -> aktyvuoja savaitgalio gidą
        zali = [
            {
                "tipas": "naujienos",
                "pavadinimas": "Vandens tiekimo sutrikimas Draugystės g. Elektrėnuose",
                "data": "2026-12-18",
                "tekstas": "Dėl avarijos Draugystės g. 2 laikinai nutraukiamas vandens tiekimas nuo 10 iki 14 val.",
                "nuoroda": "https://www.eku.lt/naujienos/avarija-1218",
                "saltinio_pav": "Elektrėnų komunalinis ūkis",
                "svarbu": True,
                "oficialus": True,
                "spaudos_apzvalga": False,
            },
            {
                "tipas": "renginiai",
                "pavadinimas": "Ledo ritulys: Elektrėnų „Energija“ – svečiai",
                "pradzia": "2026-12-19T14:00",
                "pabaiga": "",
                "kategorija": "sportas",
                "vieta": "Elektrėnų ledo rūmai",
                "adresas": "Prano Noreikos g. 1, Elektrėnai",
                "aprasas": "OHL rungtynės Elektrėnų ledo arenoje.",
                "kaina": "nuo 3 €",
                "nuoroda": "https://allevents.lt/sportas/elektrenai/energija-1219",
                "saltinis": "https://www.lhf.lv/",
                "saltinio_pav": "LHF",
                "oficialus": True,
            },
            # Pasenęs renginys – turi būti atmestas automatiškai
            {
                "tipas": "renginiai",
                "pavadinimas": "Praėjęs renginys",
                "pradzia": "2026-12-10T18:00",
                "nuoroda": "https://www.vieviokc.lt/senas",
                "saltinio_pav": "Vievio KC",
                "oficialus": True,
            },
        ]

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            isv = tmp_p / "pasiulymai"
            bus = tmp_p / "duomenys" / "matyti.json"

            r1 = apdoroti_ir_issaugoti(zali, isv, bus, prideti_savaitgali=True, siusti_tg=False, siandien=siandien)
            self.assertEqual(r1["naujos_naujienos"], 2)  # EKU avarija + Savaitgalio gidas
            self.assertEqual(r1["nauji_renginiai"], 1)   # Tik būsimas renginys
            self.assertTrue(r1["savaitgalio_gidas"])

            # Pakartotinis paleidimas su tais pačiais duomenimis turi nieko nedubliuoti
            r2 = apdoroti_ir_issaugoti(zali, isv, bus, prideti_savaitgali=True, siusti_tg=False, siandien=siandien)
            self.assertEqual(r2["naujos_naujienos"], 0)
            self.assertEqual(r2["nauji_renginiai"], 0)

            # Griežta patikra pagal core/turinys.php ir core/pasiulymai.php taisykles
            data = json.loads((isv / "2026-12-18.json").read_text(encoding="utf-8"))
            self.assertEqual(data["sukurta"], "2026-12-18")
            for n in data["naujienos"]:
                self.assertRegex(n["id"], r"^[a-z0-9-]{3,60}$")
                self.assertRegex(n["data"], r"^\d{4}-\d{2}-\d{2}$")
                self.assertLessEqual(len(n["pavadinimas"]), 120)
                self.assertIsInstance(n["taskas"], list)
                self.assertTrue(53.8 < n["taskas"][0] < 56.5)
                self.assertTrue(20.9 < n["taskas"][1] < 26.9)
            for rg in data["renginiai"]:
                self.assertRegex(rg["id"], r"^[a-z0-9-]{3,60}$")
                self.assertRegex(rg["pradzia"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")
                self.assertIn(rg["kategorija"], {"koncertas", "vaikams", "sportas", "paroda", "sventes", "kita"})
                self.assertEqual(rg["taskas"], [54.78447, 24.66948])

            # Patikrinam, kad sukurtas FB savaitgalio ruošinys
            fb_failas = tmp_p / "socialiniai-ruosiniai" / "savaitgalis-2026-12-18.txt"
            self.assertTrue(fb_failas.is_file())
            self.assertIn("utm_source=facebook", fb_failas.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
