# -*- coding: utf-8 -*-
"""
Elektrėnų savivaldybės geokodavimo žodynas (be išorinių API užklausų).
Koordinatės suderintos su musuelektrenai.lt duomenų baze (vietos.json, renginiai.json, OSM).
Pirmiausia ieškoma konkrečių įstaigų ir objektų, paskui – gyvenviečių ir seniūnijų centrų.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

# (tikslus pavadinimas, adresas, [lat, lng], paieškos kamienai mažosiomis)
OBJEKTAI = [
    # --- Konkrečios įstaigos ir vietos (aukščiausias prioritetas) ---
    (
        "Elektrėnų kultūros centras",
        "Draugystės g. 2, Elektrėnai",
        [54.78287, 24.66016],
        ["elektrėnų kultūros centr", "elektrenu kulturos centr", "draugystės g. 2", "draugystes g. 2", "ekc"],
    ),
    (
        "Elektrėnų ledo rūmai",
        "Prano Noreikos g. 1, Elektrėnai",
        [54.78447, 24.66948],
        ["ledo rūm", "ledo rum", "ledo aren", "prano noreikos g. 1", "energija", "ledo ritul"],
    ),
    (
        "Elektrėnų baseinas",
        "Draugystės g. 22, Elektrėnai",
        [54.78415, 24.66695],
        ["elektrėnų basein", "elektrenu basein", "plaukimo basein", "draugystės g. 22"],
    ),
    (
        "Elektrėnų savivaldybės viešoji biblioteka",
        "Draugystės g. 2, Elektrėnai",
        [54.78295, 24.66045],
        ["elektrėnų bibliotek", "elektrenu bibliotek", "viešoji bibliotek", "viesoji bibliotek", "esvb"],
    ),
    (
        "Elektrėnų savivaldybė",
        "Rungos g. 5, Elektrėnai",
        [54.78594, 24.66255],
        ["rungos g. 5", "savivaldybės administracij", "savivaldybes administracij", "tarybos posėd"],
    ),
    (
        "Elektrėnų visuomenės sveikatos biuras",
        "Taikos g. 8, Elektrėnai",
        [54.78565, 24.66540],
        ["visuomenės sveikatos biur", "visuomenes sveikatos biur", "elektrenuvsb"],
    ),
    (
        "Elektrėnų ligoninė / poliklinika",
        "Taikos g. 8, Elektrėnai",
        [54.78520, 24.66620],
        ["elektrėnų ligonin", "elektrenu ligonin", "elektrėnų poliklinik", "gydymo įstaig"],
    ),
    (
        "UAB „Elektrėnų komunalinis ūkis“",
        "Elektrinės g. 8, Elektrėnai",
        [54.77790, 24.64580],
        ["komunalinis ūkis", "komunalinio ūkio", "eku.lt", "elektrinės g. 8"],
    ),
    (
        "Parkas „Vaikų pasaulis“",
        "Draugystės g. 30, Elektrėnai",
        [54.78363, 24.67457],
        ["vaikų pasaul", "vaiku pasaul", "draugystės g. 30"],
    ),
    (
        "Elektrėnų paplūdimys",
        "Elektrėnai, prie marių",
        [54.78180, 24.66332],
        ["paplūdim", "papludim", "pontonin", "prieplauk"],
    ),
    (
        "Elektrėnų marios",
        "Elektrėnai",
        [54.75556, 24.67472],
        ["elektrėnų mari", "elektrenu mari", "marių led", "mariu led"],
    ),
    (
        "Skulptūrų parkas",
        "Šalia Draugystės g. 5, Elektrėnai",
        [54.78448, 24.66195],
        ["skulptūrų park", "skulpturu park"],
    ),
    (
        "Elektrėnų bažnyčia",
        "Atgimimo a. 1, Elektrėnai",
        [54.78245, 24.67980],
        ["atgimimo a.", "kankinių karalienės", "elektrėnų bažnyč"],
    ),
    (
        "Abromiškių dvaro svirnas",
        "Sanatorijos g. 32, Abromiškės",
        [54.77879, 24.71714],
        ["abromiškių dvar", "abromiskiu dvar", "krašto muziej", "krasto muziej", "abromišk", "abromisk"],
    ),
    (
        "Vievio kultūros centras",
        "Trakų g. 7, Vievis",
        [54.77451, 24.81110],
        ["vievio kultūros centr", "vievio kulturos centr", "vievio kc", "trakų g. 7", "vieviokc"],
    ),
    (
        "Vievio miesto Lazdynų Pelėdos biblioteka",
        "Semeliškių g. 38, Vievis",
        [54.77210, 24.81560],
        ["vievio bibliotek", "lazdynų pelėdos bibliotek"],
    ),
    (
        "Vievio geležinkelio stotis",
        "Stoties g., Vievis",
        [54.77815, 24.82140],
        ["vievio stot", "vievio traukin", "vievio geležinkel"],
    ),
    (
        "Lietuvos kelių muziejus",
        "Kauno g. 14, Vievis",
        [54.77244, 24.81390],
        ["kelių muziej", "keliu muziej", "kauno g. 14"],
    ),
    (
        "Žemės gelmių informacijos centras",
        "Taikos g. 2, Vievis",
        [54.77454, 24.81549],
        ["žemės gelmių", "zemes gelmiu"],
    ),
    (
        "Vievio meno mokykla",
        "Vievis",
        [54.77390, 24.81420],
        ["vievio meno mokykl"],
    ),
    (
        "Semeliškių biblioteka",
        "Semeliškės, Elektrėnų sav.",
        [54.66690, 24.65520],
        ["semeliškių bibliotek", "semeliskiu bibliotek"],
    ),
    (
        "Kietaviškių biblioteka",
        "Kietaviškės, Elektrėnų sav.",
        [54.74950, 24.61190],
        ["kietaviškių bibliotek", "kietaviskiu bibliotek"],
    ),
    (
        "Kazokiškių biblioteka",
        "Kazokiškės, Elektrėnų sav.",
        [54.81710, 24.83980],
        ["kazokiškių bibliotek", "kazokiskiu bibliotek"],
    ),
    (
        "Pylimų biblioteka",
        "Pylimai, Elektrėnų sav.",
        [54.72890, 24.75680],
        ["pylimų bibliotek", "pylimu bibliotek", "pylim"],
    ),
    (
        "Žebertonių biblioteka",
        "Žebertonys, Elektrėnų sav.",
        [54.76540, 24.76950],
        ["žebertonių bibliotek", "zebertoniu bibliotek", "žeberton", "zeberton"],
    ),
    # --- 8 seniūnijos ir didesnės gyvenvietės (atsarginis tikslumas) ---
    ("Vievis", "Vievis, Elektrėnų sav.", [54.77350, 24.81550], ["vievis", "vievio", "vievyje", "vieviui", "vieviu"]),
    ("Semeliškės", "Semeliškės, Elektrėnų sav.", [54.66647, 24.65208], ["semelišk", "semelisk"]),
    ("Kietaviškės", "Kietaviškės, Elektrėnų sav.", [54.74920, 24.61140], ["kietavišk", "kietavisk"]),
    ("Kazokiškės", "Kazokiškės, Elektrėnų sav.", [54.81683, 24.84003], ["kazokišk", "kazokisk", "grabijol"]),
    ("Beižionys", "Beižionys, Elektrėnų sav.", [54.67760, 24.48120], ["beižion", "beizion"]),
    ("Gilučiai", "Gilučiai, Elektrėnų sav.", [54.79720, 24.59060], ["giluč", "giluc"]),
    ("Pastrėvys", "Pastrėvys, Elektrėnų sav.", [54.71690, 24.66610], ["pastrėv", "pastrev"]),
    ("Kloniniai Mijaugonys", "Kloniniai Mijaugonys, Elektrėnų sav.", [54.78240, 24.56810], ["mijaugon"]),
    ("Ausieniškės", "Ausieniškės, Elektrėnų sav.", [54.78050, 24.84220], ["ausienišk", "ausienisk"]),
    ("Ausiutiškės", "Ausiutiškės, Vievio sen.", [54.77644, 24.93642], ["ausiutišk", "ausiutisk"]),
    ("Elektrėnai", "Elektrėnai", [54.78500, 24.66300], ["elektrėn", "elektren"]),
]

# Elektrėnų savivaldybės atpažinimo kamienai (policijos, PAGD ir nacionalinių naujienų filtrui)
KRASTO_KAMIENAI = [
    "elektrėn", "elektren", "vievis", "vievio", "vievyje", "vieviui",
    "semelišk", "semelisk", "kietavišk", "kietavisk", "kazokišk", "kazokisk",
    "beižion", "beizion", "giluč", "giluc", "pastrėv", "pastrev",
    "abromišk", "abromisk", "grabijol", "pylim", "žeberton", "zeberton",
    "mijaugon", "ausienišk", "ausienisk", "sabališk", "sabalisk",
    "strėvos", "strevos",
]


def ar_elektrenu_krastas(tekstas: str) -> bool:
    """Patikrina, ar tekstas susijęs su Elektrėnų savivaldybe (8 seniūnijos)."""
    t = tekstas.lower()
    for kam in KRASTO_KAMIENAI:
        if kam in t:
            # Apsisaugoti nuo atsitiktinio „pylimas“ (žemės pylimas), jei nėra kitų požymių
            if kam == "pylim" and not re.search(r"pylim(?:ų|uose|ams|ai|us)\b", t):
                continue
            return True
    return False


def geokoduoti(
    pavadinimas: str = "",
    vieta: str = "",
    adresas: str = "",
    tekstas: str = "",
    numatyta_vieta: str = "Elektrėnai",
) -> Tuple[str, str, Optional[list]]:
    """
    Grąžina (vietos_pavadinimas, adresas, [lat, lng]) pagal tekstą.
    Koordinatės visada patikrinamos, kad atitiktų core/turinys.php ribas (Lietuva).
    """
    junginys = f"{vieta} {adresas} {pavadinimas} {tekstas}".lower()
    for obj_pav, obj_adr, koords, kamienai in OBJEKTAI:
        for kam in kamienai:
            if kam == "pylim" and not re.search(r"pylim(?:ų|uose|ams|ai|us)\b", junginys):
                continue
            if kam in junginys:
                lat, lng = round(float(koords[0]), 5), round(float(koords[1]), 5)
                if 53.8 < lat < 56.5 and 20.9 < lng < 26.9:
                    galutine_vieta = vieta.strip() if vieta.strip() else obj_pav
                    galutinis_adr = adresas.strip() if adresas.strip() else obj_adr
                    return galutine_vieta, galutinis_adr, [lat, lng]

    # Jei nieko konkretaus nerasta, bet nurodyta numatytoji vieta
    if numatyta_vieta:
        return numatyta_vieta, numatyta_vieta, [54.78500, 24.66300]
    return "", "", None
