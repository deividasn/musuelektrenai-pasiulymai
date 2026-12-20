# -*- coding: utf-8 -*-
"""
Pasirenkamas Telegram pranešimas administratoriui (arba kanalui), kai atsiranda naujų pasiūlymų.
Reikalingi aplinkos kintamieji: TELEGRAM_BOT_TOKEN ir TELEGRAM_CHAT_ID.
Jei jų nėra – tyliai praleidžiama.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Dict, List


def siusti_telegram_suvestine(
    naujienos: List[Dict[str, object]],
    renginiai: List[Dict[str, object]],
    savaitgalio_fb: str = "",
) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id or (not naujienos and not renginiai):
        return False

    eilutes = [f"Mūsų Elektrėnai: rasta {len(naujienos)} naujienų ir {len(renginiai)} renginių."]
    svarbus = [n for n in naujienos if n.get("svarbu")]
    if svarbus:
        eilutes.append("")
        eilutes.append("SVARBU:")
        for n in svarbus[:5]:
            eilutes.append(f"• {n['pavadinimas']}")
    if naujienos:
        eilutes.append("")
        eilutes.append("Naujienos:")
        for n in naujienos[:6]:
            eilutes.append(f"• [{n.get('ivertinimas', 3)}★] {n['pavadinimas']}")
    if renginiai:
        eilutes.append("")
        eilutes.append("Renginiai:")
        for r in renginiai[:6]:
            eilutes.append(f"• {str(r.get('pradzia', ''))[:10]} – {r['pavadinimas']} ({r.get('vieta', '')})")

    eilutes.extend(["", "Patvirtinti 1 paspaudimu: https://musuelektrenai.lt/pasiulymai"])
    if savaitgalio_fb:
        eilutes.extend(["", "--- Paruoštas įrašas FB grupei ---", savaitgalio_fb[:900]])

    tekstas = "\n".join(eilutes)[:3900]
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    req = urllib.request.Request(
        url,
        data=json.dumps(
            {
                "chat_id": chat_id,
                "text": tekstas,
                "disable_web_page_preview": True,
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False
