# -*- coding: utf-8 -*-
"""
Automatinis penktadienio „Savaitgalio gidas Elektrėnuose ir Vievyje“ generatorius.
Sukuria:
1. Paruoštą naujienos įrašą (pasiulymai/YYYY-MM-DD.json) – pasirodo musuelektrenai.lt.
2. Paruoštą įrašą Facebook grupei ir Telegram kanalui (su UTM žymomis pagal SOCIALINIAI-TINKLAI.md).
"""
from __future__ import annotations

import datetime as dt
from typing import Dict, List, Optional, Tuple

from .saltiniai import apibendrinti_savaitgalio_orus


def renginiai_savaitgaliui(renginiai: List[Dict[str, object]], penktadienis: dt.date) -> List[Dict[str, object]]:
    """Atrenka renginius, vykstančius nuo penktadienio iki sekmadienio imtinai."""
    sekmadienis = penktadienis + dt.timedelta(days=2)
    atrinkti: List[Dict[str, object]] = []
    for r in renginiai:
        pr = str(r.get("pradzia") or "")[:10]
        pab = str(r.get("pabaiga") or "")[:10] or pr
        try:
            d_pr = dt.date.fromisoformat(pr)
            d_pab = dt.date.fromisoformat(pab)
        except ValueError:
            continue
        if d_pr <= sekmadienis and d_pab >= penktadienis:
            atrinkti.append(r)
    atrinkti.sort(key=lambda x: str(x.get("pradzia") or ""))
    return atrinkti


def kurti_savaitgalio_gida(
    renginiai: List[Dict[str, object]],
    meteo_json: str = "",
    penktadienis: Optional[dt.date] = None,
) -> Optional[Tuple[Dict[str, object], str]]:
    """
    Grąžina (naujiena_dict, socialinio_iraso_tekstas) arba None, jei nėra nei renginių, nei orų.
    """
    penktadienis = penktadienis or dt.date.today()
    sest = penktadienis + dt.timedelta(days=1)
    sekm = penktadienis + dt.timedelta(days=2)
    sav_reng = renginiai_savaitgaliui(renginiai, penktadienis)
    orai = apibendrinti_savaitgalio_orus(meteo_json, penktadienis)

    if not sav_reng and not orai:
        return None

    data_riba = f"{penktadienis.strftime('%m.%d')}–{sekm.strftime('%m.%d')}"
    pavadinimas = f"Savaitgalio gidas Elektrėnuose ir Vievyje ({data_riba})"

    pastraipos: List[str] = [
        "Trumpa apžvalga, ką veikti Elektrėnų krašte šį savaitgalį – nuo Elektrėnų ir Vievio iki seniūnijų."
    ]

    if sav_reng:
        eilutes = []
        for r in sav_reng[:10]:
            pr = str(r.get("pradzia") or "")
            laik = pr[11:16] if len(pr) >= 16 and pr[11:16] != "00:00" else ""
            vieta = str(r.get("vieta") or "").strip()
            kaina = str(r.get("kaina") or "").strip()
            det = " · ".join(x for x in [pr[:10] + (" " + laik if laik else ""), vieta, kaina] if x)
            eilutes.append(f"• {r.get('pavadinimas')} ({det})")
        pastraipos.append("Artimiausi renginiai:\n" + "\n".join(eilutes))
    else:
        pastraipos.append(
            "Didesnių registruotų renginių šiam savaitgaliui sąraše nėra – puiki proga pasivaikščioti prie Elektrėnų marių, "
            "aplankyti lankytinas vietas ar patikrinti žemėlapį skiltyje „Ką veikti“."
        )

    if orai:
        pastraipos.append(f"Orų prognozė Elektrėnuose (LHMT): {orai}")

    pastraipos.append(
        "Visus renginius ir 20+ lankytinų vietų rasi žemėlapyje skiltyje „Ką veikti“. "
        "Žinai renginį savo seniūnijoje? Pridėk jį per „+ Pridėti“!"
    )

    naujiena = {
        "id": f"savaitgalio-gidas-{penktadienis.isoformat()}",
        "pavadinimas": pavadinimas,
        "data": penktadienis.isoformat(),
        "tekstas": "\n\n".join(pastraipos),
        "svarbu": False,
        "galioja": "",
        "vieta": "Elektrėnų savivaldybė",
        "taskas": [54.78500, 24.66300],
        "nuoroda": "https://musuelektrenai.lt/ka-veikti",
        "ivertinimas": 5,
        "kodel": "Automatinis penktadienio savaitgalio gidas – geriausias įrašas dalintis FB grupėse ir Telegram.",
        "auto": True,
    }

    utm_fb = (
        f"https://musuelektrenai.lt/ka-veikti"
        f"?utm_source=facebook&utm_medium=social&utm_campaign=savaitgalis-{penktadienis.isoformat()}"
    )
    fb_eilutes = [
        f"Ką veikti šį savaitgalį Elektrėnuose ir Vievyje? ({data_riba})",
        "",
    ]
    if sav_reng:
        for r in sav_reng[:6]:
            pr = str(r.get("pradzia") or "")
            vieta = str(r.get("vieta") or "")
            fb_eilutes.append(f"– {r.get('pavadinimas')} ({pr[:10]}, {vieta})")
        fb_eilutes.append("")
    if orai:
        fb_eilutes.append(f"Orai: {orai}")
        fb_eilutes.append("")
    fb_eilutes.extend(
        [
            f"Visas sąrašas ir vietos žemėlapyje (be reklamų): {utm_fb}",
            "Jei tavo seniūnijoje vyksta renginys, kurio nėra – parašyk komentaruose, įtrauksime!",
            "",
            "#Elektrėnai #Vievis #MūsųElektrėnai",
        ]
    )
    return naujiena, "\n".join(fb_eilutes)
