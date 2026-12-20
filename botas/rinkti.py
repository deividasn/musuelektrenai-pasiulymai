# -*- coding: utf-8 -*-
"""
Pagrindinis musuelektrenai.lt naujienų ir renginių surinkėjas.

Paleidimas:
    python -m botas.rinkti --isvestis pasiulymai --busena duomenys/matyti.json

Išveda 100 % su musuelektrenai.lt core/pasiulymai.php suderinamą JSON failą:
    pasiulymai/YYYY-MM-DD.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .di_redaktorius import isvalyti_teksta, redaguoti_naujiena
from .geokodas import geokoduoti
from .saltiniai import ar_atmestinas_irasas, atpazinti_renginio_kategorija, surinkti_visus_saltinius
from .savaitgalio_gidas import kurti_savaitgalio_gida
from .telegram_pranesimas import siusti_telegram_suvestine

LT_MAP = str.maketrans(
    "ąčęėįšųūžĄČĘĖĮŠŲŪŽ",
    "aceeisuuzaceeisuuz",
)
GALIMOS_RENG_KAT = {"koncertas", "vaikams", "sportas", "paroda", "sventes", "kita"}


def kurti_id(pavadinimas: str, data_iso: str, nuoroda: str = "") -> str:
    """Sukuria ID, atitinkantį core/turinys.php idGeras(): ^[a-z0-9-]{3,60}$."""
    slug = pavadinimas.translate(LT_MAP).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", slug).strip("-")
    trumpas = slug[:38].strip("-") or "irasas"
    h = hashlib.sha1(f"{pavadinimas}|{data_iso}|{nuoroda}".encode("utf-8")).hexdigest()[:6]
    data_dalis = re.sub(r"[^0-9-]", "", data_iso[:10])
    galutinis = f"{trumpas}-{data_dalis}-{h}" if data_dalis else f"{trumpas}-{h}"
    return galutinis[:60].strip("-")


def normalizuoti_rakta(url: str, pavadinimas: str, data_iso: str) -> str:
    """Unikalus deduplikacijos raktas per visas dienas."""
    u = url.strip().lower().rstrip("/")
    p = re.sub(r"\s+", " ", pavadinimas.translate(LT_MAP).lower()).strip()
    return hashlib.sha256(f"{u}|{p}|{data_iso[:10]}".encode("utf-8")).hexdigest()[:20]


def ikelti_matytus(kelias: Path) -> Dict[str, str]:
    if not kelias.is_file():
        return {}
    try:
        d = json.loads(kelias.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def issaugoti_matytus(kelias: Path, matyti: Dict[str, str], max_dienu: int = 120) -> None:
    kelias.parent.mkdir(parents=True, exist_ok=True)
    riba = (dt.date.today() - dt.timedelta(days=max_dienu)).isoformat()
    svarus = {k: v for k, v in matyti.items() if str(v) >= riba}
    kelias.write_text(json.dumps(svarus, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def paruosti_irasa(zalias: Dict[str, object], siandien: dt.date) -> Optional[Tuple[str, Dict[str, object]]]:
    """
    Paverčia surinktą žalią įrašą į griežtai validuotą core/pasiulymai.php įrašą.
    Grąžina (tipas, irasas) arba None, jei įrašas netinkamas.
    """
    tipas = str(zalias.get("tipas") or "naujienos")
    pav = re.sub(r"\s+", " ", str(zalias.get("pavadinimas") or "")).strip()
    nuoroda = str(zalias.get("nuoroda") or "").strip()
    if len(pav) < 6 or not nuoroda.startswith(("http://", "https://")):
        return None
    if nuoroda.startswith("http://"):
        # core/turinys.php priima http/https, bet pirmenybę teikiame https jei įmanoma
        pass

    saltinio_pav = str(zalias.get("saltinio_pav") or "Šaltinis")
    spaudos = bool(zalias.get("spaudos_apzvalga"))
    oficialus = bool(zalias.get("oficialus"))

    if tipas == "renginiai":
        pradzia = str(zalias.get("pradzia") or f"{siandien.isoformat()}T00:00")
        if not re.match(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$", pradzia):
            pradzia = f"{siandien.isoformat()}T00:00"
        pabaiga = str(zalias.get("pabaiga") or "")
        if pabaiga and not re.match(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$", pabaiga):
            pabaiga = ""
        # Praleidžiame jau praėjusius renginius
        pab_d = (pabaiga or pradzia)[:10]
        try:
            if dt.date.fromisoformat(pab_d) < siandien:
                return None
        except ValueError:
            return None

        aprasas = isvalyti_teksta(str(zalias.get("aprasas") or ""), 2400)
        kat = str(zalias.get("kategorija") or atpazinti_renginio_kategorija(pav, aprasas))
        if kat not in GALIMOS_RENG_KAT:
            kat = "kita"
        vieta, adresas, taskas = geokoduoti(
            pavadinimas=pav,
            vieta=str(zalias.get("vieta") or ""),
            adresas=str(zalias.get("adresas") or ""),
            tekstas=f"{aprasas} {saltinio_pav}",
        )
        iv = 4 if oficialus and not pradzia.endswith("T00:00") else 3
        irasas = {
            "id": kurti_id(pav, pradzia[:10], nuoroda),
            "pavadinimas": pav[:120],
            "pradzia": pradzia,
            "pabaiga": pabaiga,
            "kategorija": kat,
            "vieta": (vieta or "Elektrėnai")[:120],
            "adresas": adresas[:160],
            "taskas": taskas,
            "aprasas": aprasas,
            "kaina": str(zalias.get("kaina") or "")[:60],
            "nuoroda": nuoroda,
            "saltinis": str(zalias.get("saltinis") or nuoroda),
            "ivertinimas": iv,
            "kodel": f"Renginys iš {saltinio_pav}."[:300],
            "auto": bool(oficialus and iv >= 4),
        }
        return "renginiai", irasas

    # Naujienos
    data_iso = str(zalias.get("data") or siandien.isoformat())[:10]
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", data_iso):
        data_iso = siandien.isoformat()
    # Praleidžiame senesnes nei 14 dienų naujienas ir atmestinus (reklama/klaidos) įrašus
    try:
        if (siandien - dt.date.fromisoformat(data_iso)).days > 14:
            return None
    except ValueError:
        pass
    if ar_atmestinas_irasas(pav, str(zalias.get("tekstas") or ""), nuoroda):
        return None

    red = redaguoti_naujiena(
        pavadinimas=pav,
        tekstas=str(zalias.get("tekstas") or ""),
        saltinio_pav=saltinio_pav,
        nuoroda=nuoroda,
        spaudos_apzvalga=spaudos,
    )
    galut_pav = str(red["pavadinimas"])[:120]
    galut_txt = str(red["tekstas"])[:7900]
    svarbu = bool(zalias.get("svarbu"))
    galioja = (siandien + dt.timedelta(days=2)).isoformat() if svarbu else ""

    vieta, _, taskas = geokoduoti(
        pavadinimas=galut_pav,
        vieta=str(red.get("vieta") or zalias.get("vieta") or ""),
        tekstas=f"{galut_txt} {saltinio_pav}",
    )
    iv = int(red.get("ivertinimas", 3))
    if svarbu:
        iv = 5
    elif oficialus and iv < 4:
        iv = 4

    irasas = {
        "id": kurti_id(galut_pav, data_iso, nuoroda),
        "pavadinimas": galut_pav,
        "data": data_iso,
        "tekstas": galut_txt,
        "svarbu": svarbu,
        "galioja": galioja,
        "vieta": vieta[:120],
        "taskas": taskas,
        "nuoroda": nuoroda,
        "ivertinimas": max(1, min(5, iv)),
        "kodel": str(red.get("kodel") or f"Žinia iš {saltinio_pav}.")[:300],
        "auto": bool(oficialus and (svarbu or iv >= 4) and not spaudos),
    }
    return "naujienos", irasas


def apdoroti_ir_issaugoti(
    zali: List[Dict[str, object]],
    isvesties_dir: Path,
    busenos_failas: Path,
    meteo_json: str = "",
    prideti_savaitgali: bool = False,
    siusti_tg: bool = True,
    siandien: Optional[dt.date] = None,
) -> Dict[str, object]:
    """Apdoroja surinktus įrašus, atfiltruoja dublikatus ir sujungia į dienos JSON failą."""
    siandien = siandien or dt.date.today()
    matyti = ikelti_matytus(busenos_failas)

    failas = isvesties_dir / f"{siandien.isoformat()}.json"
    esamas = {"sukurta": siandien.isoformat(), "naujienos": [], "renginiai": [], "vietos": []}
    if failas.is_file():
        try:
            d = json.loads(failas.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                esamas["naujienos"] = list(d.get("naujienos") or [])
                esamas["renginiai"] = list(d.get("renginiai") or [])
                esamas["vietos"] = list(d.get("vietos") or [])
        except (OSError, json.JSONDecodeError):
            pass

    esami_id = {x.get("id") for x in esamas["naujienos"] + esamas["renginiai"]}
    naujos_naujienos: List[Dict[str, object]] = []
    nauji_renginiai: List[Dict[str, object]] = []

    for z in zali:
        par = paruosti_irasa(z, siandien)
        if not par:
            continue
        tipas, ir = par
        data_r = str(ir.get("pradzia") or ir.get("data") or siandien.isoformat())
        raktas = normalizuoti_rakta(str(ir.get("nuoroda") or ""), str(ir.get("pavadinimas") or ""), data_r)
        if raktas in matyti or ir["id"] in esami_id:
            continue
        matyti[raktas] = siandien.isoformat()
        esami_id.add(ir["id"])
        if tipas == "renginiai":
            nauji_renginiai.append(ir)
            esamas["renginiai"].append(ir)
        else:
            naujos_naujienos.append(ir)
            esamas["naujienos"].append(ir)

    # Penktadieniais (arba su --savaitgalis) pridedame automatinį „Savaitgalio gidą“
    savaitgalio_fb = ""
    if prideti_savaitgali or siandien.weekday() == 4:
        gido_id = f"savaitgalio-gidas-{siandien.isoformat()}"
        if gido_id not in esami_id:
            # Surenkame renginius iš paskutinių 7 dienų pasiūlymų failų + šiandienos
            visi_reng = list(esamas["renginiai"])
            if isvesties_dir.is_dir():
                for p in sorted(isvesties_dir.glob("*.json"))[-7:]:
                    if p == failas:
                        continue
                    try:
                        pd = json.loads(p.read_text(encoding="utf-8"))
                        visi_reng.extend(pd.get("renginiai") or [])
                    except (OSError, json.JSONDecodeError):
                        pass
            gidas = kurti_savaitgalio_gida(visi_reng, meteo_json=meteo_json, penktadienis=siandien)
            if gidas:
                g_naujiena, savaitgalio_fb = gidas
                esamas["naujienos"].insert(0, g_naujiena)
                naujos_naujienos.insert(0, g_naujiena)
                fb_dir = isvesties_dir.parent / "socialiniai-ruosiniai"
                fb_dir.mkdir(parents=True, exist_ok=True)
                (fb_dir / f"savaitgalis-{siandien.isoformat()}.txt").write_text(
                    savaitgalio_fb + "\n", encoding="utf-8"
                )

    if naujos_naujienos or nauji_renginiai:
        isvesties_dir.mkdir(parents=True, exist_ok=True)
        esamas["naujienos"].sort(key=lambda x: (bool(x.get("svarbu")), int(x.get("ivertinimas", 0)), str(x.get("data", ""))), reverse=True)
        esamas["renginiai"].sort(key=lambda x: str(x.get("pradzia", "")))
        failas.write_text(json.dumps(esamas, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        issaugoti_matytus(busenos_failas, matyti)
        if siusti_tg:
            siusti_telegram_suvestine(naujos_naujienos, nauji_renginiai, savaitgalio_fb)

    return {
        "failas": str(failas),
        "naujos_naujienos": len(naujos_naujienos),
        "nauji_renginiai": len(nauji_renginiai),
        "savaitgalio_gidas": bool(savaitgalio_fb),
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="musuelektrenai.lt naujienų ir renginių surinkėjas")
    ap.add_argument("--isvestis", default="pasiulymai", help="Katalogas pasiūlymų JSON failams")
    ap.add_argument("--busena", default="duomenys/matyti.json", help="Matytų įrašų būsenos failas")
    ap.add_argument("--savaitgalis", action="store_true", help="Priverstinai sugeneruoti savaitgalio gidą")
    ap.add_argument("--be-telegram", action="store_true", help="Nesiųsti Telegram pranešimo")
    args = ap.parse_args(argv)

    siandien = dt.date.today()
    zali, meteo_json, klaidos = surinkti_visus_saltinius(siandien)
    rez = apdoroti_ir_issaugoti(
        zali=zali,
        isvesties_dir=Path(args.isvestis),
        busenos_failas=Path(args.busena),
        meteo_json=meteo_json,
        prideti_savaitgali=args.savaitgalis,
        siusti_tg=not args.be_telegram,
        siandien=siandien,
    )
    print(
        f"Baigta ({siandien.isoformat()}): +{rez['naujos_naujienos']} naujienų, "
        f"+{rez['nauji_renginiai']} renginių -> {rez['failas']}"
    )
    if klaidos:
        print("Nepasiekti šaltiniai:", "; ".join(klaidos), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
