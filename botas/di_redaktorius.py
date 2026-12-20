# -*- coding: utf-8 -*-
"""
Pasirenkamas DI redaktorius (Gemini arba OpenAI-suderinamas API per stdlib urllib).
Jei API raktas nenurodytas arba užklausa nepavyksta – švariai veikia deterministinis
lietuviškas santraukų rengėjas be jokių išorinių priklausomybių.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Dict, Optional

SISTEMOS_NURODYMAI = (
    "Tu esi nepriklausomo bendruomenės portalo musuelektrenai.lt redaktorius. "
    "Rašyk lietuviškai, ramiu, bendruomenišku tonu, kreipiniu „tu“, trumpais aiškiais sakiniais. "
    "Jokių šauktukų serijų, jokios politikos, jokių reklamų, JOKIŲ išgalvotų faktų, datų, kainų ar skaičių. "
    "Jei šaltinyje ko nors nėra – to nerašyk. "
    "Naujieną pateik 2–4 trumpomis pastraipomis (atskirtomis tuščia eilute): "
    "Kas įvyko arba keičiasi? Ką tai reiškia Elektrėnų krašto gyventojui? Kada / kur ir kur rasti daugiau informacijos. "
    "Grąžink TIK galiojantį JSON objektą su raktais: "
    '{"pavadinimas": "... (iki 110 simb.)", "tekstas": "... (2-4 pastraipos)", "vieta": "... (trumpa vieta)", "ivertinimas": 1..5, "kodel": "... (1 sakinys administratoriui)"}'
)


_DI_KVIETIMU = 0
_DI_RIBA = int(os.environ.get("LLM_MAX_CALLS", "15") or "15")


def isvalyti_teksta(tekstas: str, max_ilgis: int = 1800) -> str:
    """Sutvarko pastraipas, pašalina perteklinius tarpus ir sutrumpina gražiai ties sakiniu."""
    tekstas = tekstas.replace("\r\n", "\n").replace("\r", "\n")
    pastraipos = [re.sub(r"[ \t]+", " ", p).strip() for p in re.split(r"\n\s*\n", tekstas)]
    pastraipos = [p for p in pastraipos if len(p) >= 2]
    sujungta = "\n\n".join(pastraipos)
    if len(sujungta) <= max_ilgis:
        return sujungta
    kirpta = sujungta[: max_ilgis - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return kirpta + "…"


def _call_gemini(promptas: str, raktas: str, modelis: str) -> Optional[str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelis}:generateContent?key={raktas}"
    duom = {
        "systemInstruction": {"parts": [{"text": SISTEMOS_NURODYMAI}]},
        "contents": [{"role": "user", "parts": [{"text": promptas}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(duom).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        ats = json.loads(resp.read().decode("utf-8"))
    return ats["candidates"][0]["content"]["parts"][0]["text"]


def _call_openai(promptas: str, raktas: str, modelis: str, base_url: str) -> Optional[str]:
    url = base_url.rstrip("/") + "/chat/completions"
    duom = {
        "model": modelis,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SISTEMOS_NURODYMAI},
            {"role": "user", "content": promptas},
        ],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(duom).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {raktas}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        ats = json.loads(resp.read().decode("utf-8"))
    return ats["choices"][0]["message"]["content"]


def redaguoti_naujiena(
    pavadinimas: str,
    tekstas: str,
    saltinio_pav: str,
    nuoroda: str,
    spaudos_apzvalga: bool = False,
) -> Dict[str, object]:
    """
    Paruošia švarią naujienos santrauką.
    Jei `spaudos_apzvalga=True` (pvz., kronika.lt ar nacionalinė spauda),
    NIEKADA nekopijuoja teksto – sukuria tik trumpą 1–2 sakinių anotaciją su nuoroda į originalą.
    """
    pav = re.sub(r"\s+", " ", pavadinimas).strip()[:118]
    if spaudos_apzvalga:
        anotacija = isvalyti_teksta(tekstas, 260)
        galutinis = (
            f"{saltinio_pav} praneša: „{pav}“.\n\n"
            + (f"{anotacija}\n\n" if anotacija and anotacija.lower() != pav.lower() else "")
            + f"Visą straipsnį skaityk originaliame šaltinyje ({saltinio_pav})."
        )
        return {
            "pavadinimas": pav,
            "tekstas": isvalyti_teksta(galutinis, 800),
            "vieta": "",
            "ivertinimas": 3,
            "kodel": f"Krašto spaudos apžvalga ({saltinio_pav}) – trumpa nuoroda į originalą.",
        }

    # Patikriname, ar konfigūruotas DI API raktas ir neviršyta vieno paleidimo riba
    global _DI_KVIETIMU
    gemini_raktas = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_raktas = os.environ.get("OPENAI_API_KEY", "").strip()
    if (gemini_raktas or openai_raktas) and _DI_KVIETIMU < _DI_RIBA:
        _DI_KVIETIMU += 1
        promptas = (
            f"Šaltinis: {saltinio_pav} ({nuoroda})\n"
            f"Originali antraštė: {pav}\n\n"
            f"Originalus tekstas:\n{isvalyti_teksta(tekstas, 4000)}"
        )
        try:
            if gemini_raktas:
                modelis = os.environ.get("LLM_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
                raw = _call_gemini(promptas, gemini_raktas, modelis)
            else:
                modelis = os.environ.get("LLM_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
                base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
                raw = _call_openai(promptas, openai_raktas, modelis, base)
            if raw:
                j = json.loads(raw)
                if isinstance(j, dict) and j.get("pavadinimas") and j.get("tekstas"):
                    iv = int(j.get("ivertinimas", 3))
                    return {
                        "pavadinimas": re.sub(r"\s+", " ", str(j["pavadinimas"])).strip()[:118],
                        "tekstas": isvalyti_teksta(str(j["tekstas"]), 2500),
                        "vieta": str(j.get("vieta", "")).strip()[:100],
                        "ivertinimas": max(1, min(5, iv)),
                        "kodel": str(j.get("kodel", f"Oficiali žinia iš {saltinio_pav}.")).strip()[:280],
                    }
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, json.JSONDecodeError):
            pass  # Saugiai grįžtame prie deterministinio apdorojimo

    # Deterministinis (nemokamas, 0 priklausomybių) režimas
    svarus_tekstas = isvalyti_teksta(tekstas, 1200)
    if not svarus_tekstas or len(svarus_tekstas) < 40:
        svarus_tekstas = f"{pav}.\n\nDaugiau informacijos ir pilną pranešimą rasi oficialiame šaltinyje ({saltinio_pav})."
    elif saltinio_pav.lower() not in svarus_tekstas.lower():
        svarus_tekstas += f"\n\nŠaltinis: {saltinio_pav}."

    return {
        "pavadinimas": pav,
        "tekstas": svarus_tekstas,
        "vieta": "",
        "ivertinimas": 3,
        "kodel": f"Surinkta iš {saltinio_pav}.",
    }
