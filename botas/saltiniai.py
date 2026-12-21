# -*- coding: utf-8 -*-
"""
Elektrėnų krašto naujienų ir renginių šaltinių surinkėjai.
Naudojama tik Python standartinė biblioteka (urllib, html.parser, xml.etree).
Kiekvienas parseris atskirtas nuo HTTP gavimo, todėl lengvai testuojamas be tinklo.
"""
from __future__ import annotations

import datetime as dt
import email.utils
import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple

from .geokodas import ar_elektrenu_krastas, geokoduoti

USER_AGENT = "musuelektrenai.lt-bot/1.0 (+https://musuelektrenai.lt/apie)"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Žodžiai, reiškiantys gyventojams skubų / svarbų pranešimą (rodoma raudonoje juostoje viršuje)
SVARBU_RAKTAZODZIAI = [
    "sutrikim", "avarij", "nutraukiam", "atjungiam", "nebus vandens",
    "nebus šilumos", "nebus elektros", "vandens tiekim", "šilumos tiekim",
    "uždaroma gatv", "eismo ribojim", "eismas uždar", "pavojingas reiškin",
    "orų perspėjim", "smarki audr", "audros perspėjim", "plikled",
    "ekstremal", "grafiko pakeitim",
]

NE_SVARBU_KONTEKSTAS = (
    "edukacin", "pamokėl", "lopšelyje", "darželyje", "nepavojingų atliekų",
)

# Kurių šaltinių įrašai laikomi A lygio (oficialūs Elektrėnų šaltiniai -> ateityje auto=True)
OFICIALUS_DOMENAI = {
    "elektrenai.lt",
    "eku.lt",
    "esvb.lt",
    "vieviokc.lt",
    "elektrenuvsb.lt",
    "esportocentras.lt",
    "elektrenubaseinas.lt",
    "elektrenuap.lt",
    "meteo.lt",
    "lhf.lv",
}

# Politinės reklamos, nekrologų ir techninių klaidų filtrai (pagal musuelektrenai.lt taisykles)
ATMETAMI_PAV_RAKTAZODZIAI = (
    "skaidrumo pranešimas",
    "politinė reklama",
    "politine reklama",
    "in memoriam",
    "cms made simple",
    "error console",
)

ATMETAMI_URL_FRAGM = (
    "/pagrindinis-meniu-",
    "/prevencines-programos",
    "ankstyvosios-diagnostikos",
    "-prevencine-programa",
    "dantu-dengimas-silantais",
    "-ataskaita-202",
)

IGNORUOTI_NUORODU_PAV = {
    "plačiau",
    "skaityti daugiau",
    "daugiau",
    "naujienos",
    "visos naujienos",
    "pamatyti daugiau",
    "renginiai",
    "visi renginiai",
    "pradžia",
    "prevencinės programos",
    "visuomenės sveikatos stiprinimas",
    "visuomenės sveikatos stebėsena",
    "daugiau naujienų",
}

LT_MENESIAI = {
    "saus": 1, "vasar": 2, "kov": 3, "baland": 4, "geguž": 5, "geguz": 5,
    "biržel": 6, "birzel": 6, "liep": 7, "rugpjū": 8, "rugpju": 8,
    "rugsėj": 9, "rugsej": 9, "spal": 10, "lapkri": 11, "gruod": 12,
}


def ar_svarbu(pavadinimas: str, tekstas: str = "") -> bool:
    t = f"{pavadinimas} {tekstas}".lower()
    if any(n in t for n in NE_SVARBU_KONTEKSTAS):
        return False
    return any(z in t for z in SVARBU_RAKTAZODZIAI)


def ar_oficialus(url: str) -> bool:
    host = urllib.parse.urlparse(url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return any(host == d or host.endswith("." + d) for d in OFICIALUS_DOMENAI)


def gauti_url(url: str, timeout: int = 18) -> Optional[str]:
    """Saugi HTTP GET užklausa. Jei svetainė atmeta boto User-Agent (403/406), bando įprastą naršyklės antraštę."""
    for ua in (USER_AGENT, BROWSER_UA):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": ua,
                "Accept": "text/html,application/xhtml+xml,application/xml,application/json;q=0.9,*/*;q=0.8",
                "Accept-Language": "lt-LT,lt;q=0.9,en;q=0.5",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read(2_500_000)
                charset = resp.headers.get_content_charset() or "utf-8"
                try:
                    return raw.decode(charset, errors="replace")
                except LookupError:
                    return raw.decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code in (403, 406, 429) and ua == USER_AGENT:
                continue
            return None
        except (urllib.error.URLError, TimeoutError, OSError):
            if ua == USER_AGENT:
                continue
            return None
    return None


class _PaprastasTekstas(HTMLParser):
    """Ištraukia švarų matomą tekstą ir nuorodas iš HTML (be script/style/head)."""

    PRALEISTI = {"script", "style", "noscript", "svg", "iframe", "head", "title"}

    def __init__(self, praleisti_nav: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self._gylis = 0
        self._praleisti = set(self.PRALEISTI)
        if praleisti_nav:
            self._praleisti.update({"header", "nav", "footer", "aside"})
        self.dalys: List[str] = []
        self.nuorodos: List[Tuple[str, str]] = []
        self._a_href: Optional[str] = None
        self._a_tekstas: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in self._praleisti:
            self._gylis += 1
            return
        if self._gylis > 0:
            return
        if t in {"p", "br", "div", "li", "h1", "h2", "h3", "h4", "article", "section", "tr"}:
            self.dalys.append("\n")
        if t == "a":
            attr_map = dict(attrs)
            href = (attr_map.get("href") or "").strip()
            if href and not href.startswith(("#", "javascript:", "mailto:", "tel:")):
                self._a_href = href
                self._a_tekstas = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self._praleisti and self._gylis > 0:
            self._gylis -= 1
            return
        if self._gylis > 0:
            return
        if t in {"p", "h1", "h2", "h3", "article", "section"}:
            self.dalys.append("\n\n")
        if t == "a" and self._a_href is not None:
            pav = re.sub(r"\s+", " ", "".join(self._a_tekstas)).strip()
            if pav:
                self.nuorodos.append((self._a_href, pav))
            self._a_href = None
            self._a_tekstas = []

    def handle_data(self, data: str) -> None:
        if self._gylis > 0:
            return
        self.dalys.append(data)
        if self._a_href is not None:
            self._a_tekstas.append(data)


def html_i_teksta(html_str: str, praleisti_nav: bool = False) -> str:
    """Paverčia HTML fragmentą į tvarkingą pastraipų tekstą."""
    p = _PaprastasTekstas(praleisti_nav=praleisti_nav)
    p.feed(html_str or "")
    s = "".join(p.dalys)
    s = html.unescape(s)
    pastraipos = [re.sub(r"[ \t]+", " ", x).strip() for x in re.split(r"\n\s*\n", s)]
    pastraipos = [x for x in pastraipos if len(x) >= 3]
    return "\n\n".join(pastraipos)


def _istraukti_div_klase(html_str: str, klases_regex: str) -> str:
    """Subalansuotai ištraukia <div class="...klase...">...</div> turinį (įskaitant vidinius div)."""
    m = re.search(r'<div\b[^>]*class="[^"]*(?:' + klases_regex + r')[^"]*"[^>]*>', html_str or "", re.IGNORECASE)
    if not m:
        return ""
    pradzia = m.end()
    gylis = 1
    for tag in re.finditer(r"<(/?)div\b", html_str[pradzia:], re.IGNORECASE):
        gylis += -1 if tag.group(1) else 1
        if gylis == 0:
            return html_str[pradzia : pradzia + tag.start()]
    return html_str[pradzia : pradzia + 8000]


def _isvalyti_navigacijos_likucius(tekstas: str) -> str:
    """Pašalina dažnus CMS kelio (breadcrumb) ir atgal-nuorodų likučius iš straipsnio teksto."""
    s = tekstas or ""
    s = re.sub(r"^(?:Pradžia|Titulinis)\s+Naujienos(?:\s+Atgal)?\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"«\s*Visos naujienos\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\b\[email&#160;protected\]|\b\[email\s+protected\]", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def istraukti_straipsnio_teksta(html_str: str) -> str:
    """Bando rasti pagrindinį straipsnio bloką (be svetainės meniu/header/footer) ir grąžina švarų tekstą."""
    # 1. Konkretūs straipsnių blokai (pvz., elektrenai.lt „article_a_text“, WP „entry-content“ ir kt.)
    bloko_html = _istraukti_div_klase(
        html_str,
        r"article_a_text|entry-content|article-body|post-content|news-content|content-text|article_text|news-view",
    )
    if bloko_html:
        txt = _isvalyti_navigacijos_likucius(html_i_teksta(bloko_html, praleisti_nav=True))
        if len(txt) >= 60:
            return txt
    # 2. Semantiniai <article> arba <main> blokai
    for pat in (
        r"<article\b[^>]*>(.*?)</article>",
        r"<main\b[^>]*>(.*?)</main>",
    ):
        m = re.search(pat, html_str or "", flags=re.IGNORECASE | re.DOTALL)
        if m:
            txt = _isvalyti_navigacijos_likucius(html_i_teksta(m.group(1), praleisti_nav=True))
            if len(txt) >= 80:
                return txt
    # 3. Atsarginis kelias: tik <p> pastraipos (išvengia šoninių <ul>/<li> meniu sąrašų!)
    be_nav = re.sub(r"<(?:header|nav|footer|aside|script|style)\b[^>]*>.*?</(?:header|nav|footer|aside|script|style)>", " ", html_str or "", flags=re.IGNORECASE | re.DOTALL)
    ps = [html_i_teksta(x) for x in re.findall(r"<p\b[^>]*>(.*?)</p>", be_nav, flags=re.IGNORECASE | re.DOTALL)]
    ps = [x for x in ps if len(x) >= 35 and "slapuk" not in x.lower() and "cookie" not in x.lower()]
    if ps:
        return _isvalyti_navigacijos_likucius("\n\n".join(ps[:12]))
    return ""


def rasti_data_tekste(tekstas: str, siandien: Optional[dt.date] = None) -> Optional[str]:
    """Ištraukia YYYY-MM-DD datą iš lietuviško arba ISO teksto."""
    siandien = siandien or dt.date.today()
    # 1. ISO / taškinis formatas: 2026-12-20 arba 2026.12.20
    m = re.search(r"\b(20\d{2})[-./](\d{1,2})[-./](\d{1,2})\b", tekstas)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return dt.date(y, mo, d).isoformat()
        except ValueError:
            pass
    # 2. Lietuviškas formatas: „2026 m. gruodžio 20 d.“ arba „2027 Vasaris 04“ arba „gruodžio 20 d.“
    m2 = re.search(
        r"(?:(20\d{2})\s*(?:m\.?\s*)?)?([a-ząčęėįšųūž]{4,12})\s+(\d{1,2})(?:\s*d\.?|\b)",
        tekstas.lower(),
    )
    if m2:
        y = int(m2.group(1)) if m2.group(1) else siandien.year
        men_zodis = m2.group(2)
        d = int(m2.group(3))
        for kam, men_nr in LT_MENESIAI.items():
            if men_zodis.startswith(kam):
                try:
                    return dt.date(y, men_nr, d).isoformat()
                except ValueError:
                    pass
    return None


def rasti_laika_tekste(tekstas: str) -> str:
    """Ištraukia HH:MM laiką (pvz., 18:00 arba 18.00 val.)."""
    m = re.search(r"\b([01]?\d|2[0-3])[:.]([0-5]\d)\s*(?:val\.?)?\b", tekstas)
    if m:
        return f"{int(m.group(1)):02d}:{int(m.group(2)):02d}"
    return "00:00"


def _parse_pubdate(raw: str, siandien: dt.date) -> str:
    if not raw:
        return siandien.isoformat()
    raw = raw.strip()
    iso = rasti_data_tekste(raw, siandien)
    if iso:
        return iso
    try:
        parsed = email.utils.parsedate_to_datetime(raw)
        if parsed:
            return parsed.date().isoformat()
    except (TypeError, ValueError):
        pass
    return siandien.isoformat()


def isvalyti_esvb_pavadinima(pav: str) -> Tuple[str, str]:
    """
    Iš esvb.lt kortelės teksto:
    'Renginiai šeimai Žebertonių biblioteka 2026 Gruodžio 20 d. 12:00 val. Kalėdinis renginys...'
    ištraukia švarų (pavadinimą, vietą).
    """
    s = re.sub(r"\s+", " ", pav).strip()
    vieta = ""
    m_v = re.search(r"([A-ZĄČĘĖĮŠŲŪŽ][a-ząčęėįšųūž]+(?:ų|io|ių)?\s+biblioteka)", s)
    if m_v:
        vieta = m_v.group(1).strip()
    # Pirmiausia kerpame po laiko („12:00 val.“), jei nėra – po datos („2026 Gruodžio 20 d.“)
    for pat in (
        r"\b\d{1,2}[:.]\d{2}\s*val\.?\s+(.+)$",
        r"\b20\d{2}\s+[A-ZĄČĘĖĮŠŲŪŽa-ząčęėįšųūž]+\s+\d{1,2}\s*d\.?\s+(.+)$",
    ):
        m_po = re.search(pat, s)
        if m_po and len(m_po.group(1).strip()) >= 8:
            s = m_po.group(1).strip()
            break
    return s, vieta


def isvalyti_allevents_pavadinima(pav: str) -> Tuple[str, str]:
    """
    Iš allevents.lt kortelės:
    'kakava  2027 Vasaris 04 - 19:00 „ROMANTIC SAX“ ... Elektrėnai, Elektrėnų kultūros centras'
    ištraukia švarų (pavadinimą, vietą).
    """
    s = re.sub(r"[\ue000-\uf8ff]", " ", pav)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^(?:bilietai|kakava|tiketa|paysera)\s+", "", s, flags=re.IGNORECASE)
    s = re.sub(
        r"^20\d{2}\s+[A-ZĄČĘĖĮŠŲŪŽa-ząčęėįšųūž]+\s+\d{1,2}\s*[-–]\s*\d{1,2}:\d{2}\s*",
        "",
        s,
    )
    vieta = ""
    m_v = re.search(r"\s+Elektrėnai,\s+(.+)$", s)
    if m_v:
        vieta = m_v.group(1).strip()
        s = s[: m_v.start()].strip()
    return s, vieta


def isvalyti_eku_pavadinima(pav: str) -> str:
    """Pašalina priekinę datą (2026-12-17) ir nutraukia per ilgą eku.lt anonso tęsinį."""
    s = re.sub(r"^\s*20\d{2}[-./]\d{2}[-./]\d{2}\s+", "", pav).strip()
    for riba in (" UAB „Elektrėnų komunalinis", " Informuojame,", " nformuojame,", " Bendrovė ", " Ieškome žmogaus"):
        idx = s.find(riba)
        if idx >= 18:
            s = s[:idx].strip(" .:-")
            break
    return s


def ar_atmestinas_irasas(pavadinimas: str, tekstas: str = "", url: str = "") -> bool:
    """Atfiltruoja politinę reklamą, nekrologus, CMS klaidas ir statinius meniu puslapius."""
    p_low = f"{pavadinimas} {tekstas[:300]}".lower()
    if any(k in p_low for k in ATMETAMI_PAV_RAKTAZODZIAI):
        return True
    u_low = url.lower()
    if any(f in u_low for f in ATMETAMI_URL_FRAGM):
        return True
    # Bare index/archive endpoints like /naujienos/ or /naujienos/536 or /naujienos-ir-aktualijos
    if re.search(r"/(?:naujienos|naujienos-ir-aktualijos|naujienos/\d+)/?$", u_low):
        return True
    return False


def isvalyti_spaudos_pavadinima(pav: str) -> Tuple[str, str]:
    """Pašalina Google News / portalų uodegą ' - 15min.lt' arba ' | 77.lt', grąžina (švarus_pav, šaltinis)."""
    s = re.sub(r"\s+", " ", pav).strip()
    m = re.match(r"^(.+)\s+[-–|]\s+([A-Za-z0-9ĄČĘĖĮŠŲŪŽąčęėįšųūž. ]{2,35})$", s)
    if m and len(m.group(1).strip()) >= 14:
        return m.group(1).strip(), m.group(2).strip()
    return s, ""


def atpazinti_renginio_kategorija(pavadinimas: str, aprasas: str = "") -> str:
    """Parenka vieną iš core/turinys.php renginiuKategorijos() reikšmių."""
    t = f"{pavadinimas} {aprasas}".lower()
    if any(k in t for k in ("koncert", "dain", "muzik", "saksofon", "grupė", "chor", "oper")):
        return "koncertas"
    if any(k in t for k in ("vaik", "šeim", "seim", "senel", "kalėdų sen", "pasak", "jaunim")):
        return "vaikams"
    if any(k in t for k in ("ledo ritul", "energija", "varžyb", "varzyb", "turnyr", "krepšin", "bėgim", "sport", "mankšt", "žyg")):
        return "sportas"
    if any(k in t for k in ("parod", "tapyb", "fotograf", "ekspozicij", "iliustracij")):
        return "paroda"
    if any(k in t for k in ("švent", "svent", "mugė", "muge", "festival", "minėjim", "minejim", "įžiebim", "vakarone", "vakaronė")):
        return "sventes"
    return "kita"


# ---------------------------------------------------------------------------
# 1. RSS / Atom parseris (policija, PAGD, kronika.lt, Google News)
# ---------------------------------------------------------------------------
def parse_rss(
    xml_str: str,
    saltinio_pav: str,
    tik_krastas: bool = False,
    spaudos_apzvalga: bool = False,
    max_dienu: int = 10,
    max_irasu: int = 15,
    siandien: Optional[dt.date] = None,
) -> List[Dict[str, object]]:
    siandien = siandien or dt.date.today()
    rez: List[Dict[str, object]] = []
    if not xml_str:
        return rez
    try:
        root = ET.fromstring(xml_str.strip())
    except ET.ParseError:
        return rez

    # Palaikome tiek RSS (<item>), tiek Atom (<entry>)
    items = root.findall(".//item")
    if not items:
        items = root.findall(".//{http://www.w3.org/2005/Atom}entry")

    for it in items:
        title = (
            it.findtext("title")
            or it.findtext("{http://www.w3.org/2005/Atom}title")
            or ""
        ).strip()
        link = (it.findtext("link") or "").strip()
        if not link:
            link_el = it.find("{http://www.w3.org/2005/Atom}link")
            if link_el is not None:
                link = (link_el.attrib.get("href") or "").strip()
        desc = (
            it.findtext("description")
            or it.findtext("{http://purl.org/rss/1.0/modules/content/}encoded")
            or it.findtext("{http://www.w3.org/2005/Atom}summary")
            or ""
        )
        pub = (
            it.findtext("pubDate")
            or it.findtext("{http://www.w3.org/2005/Atom}updated")
            or it.findtext("{http://www.w3.org/2005/Atom}published")
            or ""
        )
        if not title or not link.startswith(("http://", "https://")):
            continue

        tekstas = html_i_teksta(desc)
        if tik_krastas and not ar_elektrenu_krastas(f"{title} {tekstas}"):
            continue

        data_iso = _parse_pubdate(pub, siandien)
        try:
            d_obj = dt.date.fromisoformat(data_iso)
            if (siandien - d_obj).days > max_dienu:
                continue
        except ValueError:
            pass

        svarus_pav = html.unescape(title)
        if ar_atmestinas_irasas(svarus_pav, tekstas, link):
            continue
        galut_saltinis = saltinio_pav
        if spaudos_apzvalga:
            svarus_pav, rad_salt = isvalyti_spaudos_pavadinima(svarus_pav)
            if rad_salt and "google news" in saltinio_pav.lower():
                galut_saltinis = rad_salt

        rez.append(
            {
                "tipas": "naujienos",
                "pavadinimas": svarus_pav,
                "data": data_iso,
                "tekstas": tekstas,
                "nuoroda": link,
                "saltinio_pav": galut_saltinis,
                "spaudos_apzvalga": spaudos_apzvalga,
                "svarbu": (not spaudos_apzvalga) and ar_svarbu(svarus_pav, tekstas),
                "oficialus": (not spaudos_apzvalga) and ar_oficialus(link),
            }
        )
        if len(rez) >= max_irasu:
            break
    return rez


# ---------------------------------------------------------------------------
# 2. Bendras HTML sąrašo parseris oficialioms Elektrėnų įstaigoms
#    (elektrenai.lt, eku.lt, esvb.lt, elektrenuvsb.lt, esportocentras.lt,
#     elektrenubaseinas.lt, elektrenuap.lt, vieviokc.lt)
# ---------------------------------------------------------------------------
def parse_html_sarasas(
    html_str: str,
    baze_url: str,
    saltinio_pav: str,
    nuorodos_regex: str,
    tipas: str = "naujienos",
    max_irasu: int = 12,
    siandien: Optional[dt.date] = None,
) -> List[Dict[str, object]]:
    """
    Iš sąrašo puslapio ištraukia naujienų arba renginių nuorodas ir pavadinimus.
    Atfiltruoja meniu punktus, trumpus mygtukus („Plačiau“, „Skaityti“) ir dublikatus.
    """
    siandien = siandien or dt.date.today()
    if not html_str:
        return []
    p = _PaprastasTekstas()
    p.feed(html_str)
    pat = re.compile(nuorodos_regex, re.IGNORECASE)
    matyti_url = set()
    rez: List[Dict[str, object]] = []

    for href, pav in p.nuorodos:
        pilnas = urllib.parse.urljoin(baze_url, href)
        if not pilnas.startswith(("http://", "https://")):
            continue
        if not pat.search(pilnas):
            continue
        pav_svarus = re.sub(r"\s+", " ", html.unescape(pav)).strip()
        if len(pav_svarus) < 12 or pav_svarus.lower() in IGNORUOTI_NUORODU_PAV:
            continue
        if ar_atmestinas_irasas(pav_svarus, "", pilnas):
            continue
        if pilnas in matyti_url:
            continue
        matyti_url.add(pilnas)

        data_iso = rasti_data_tekste(pav_svarus, siandien)
        if not data_iso:
            m_url_y = re.search(r"/(20\d{2})/", pilnas)
            if m_url_y and int(m_url_y.group(1)) < siandien.year:
                continue
            data_iso = siandien.isoformat()
        laikas = rasti_laika_tekste(pav_svarus)
        vieta_is_pav = ""
        if "esvb.lt" in pilnas.lower():
            pav_svarus, vieta_is_pav = isvalyti_esvb_pavadinima(pav_svarus)
        elif "allevents.lt" in pilnas.lower():
            pav_svarus, vieta_is_pav = isvalyti_allevents_pavadinima(pav_svarus)
        elif "eku.lt" in pilnas.lower():
            pav_svarus = isvalyti_eku_pavadinima(pav_svarus)
        elif "elektrenai.lt" in pilnas.lower():
            pav_svarus = re.sub(r"^\s*20\d{2}-\d{2}-\d{2}\s+", "", pav_svarus).strip()
            pav_svarus = re.sub(r"\s*20\d{2}-\d{2}-\d{2}\s*[-–]\s*20\d{2}-\d{2}-\d{2}\s*$", "", pav_svarus).strip()
        elif "elektrenuvsb.lt" in pilnas.lower():
            pav_svarus = re.sub(r"^\s*20\d{2}[-./]\d{2}[-./]\d{2}\s+", "", pav_svarus).strip()
            pav_svarus = re.sub(r"\s+(?:Plačiau|Skaityti daugiau)\s*$", "", pav_svarus, flags=re.IGNORECASE).strip()
        irasas: Dict[str, object] = {
            "tipas": tipas,
            "pavadinimas": pav_svarus[:118],
            "nuoroda": pilnas,
            "saltinis": baze_url,
            "saltinio_pav": saltinio_pav,
            "spaudos_apzvalga": False,
            "oficialus": ar_oficialus(pilnas),
        }
        if vieta_is_pav:
            irasas["vieta"] = vieta_is_pav
        if tipas == "renginiai":
            irasas["pradzia"] = f"{data_iso}T{laikas}"
            irasas["pabaiga"] = ""
            irasas["aprasas"] = ""
            irasas["kategorija"] = atpazinti_renginio_kategorija(pav_svarus)
            irasas["kaina"] = ""
        else:
            irasas["data"] = data_iso
            irasas["tekstas"] = ""
            irasas["svarbu"] = ar_svarbu(pav_svarus)
        rez.append(irasas)
        if len(rez) >= max_irasu:
            break
    return rez


# ---------------------------------------------------------------------------
# 3. WordPress REST API parseris (pvz., vieviokc.lt/wp-json/wp/v2/posts)
# ---------------------------------------------------------------------------
def parse_wp_json(
    json_str: str,
    saltinio_pav: str,
    tipas: str = "naujienos",
    max_dienu: int = 14,
    siandien: Optional[dt.date] = None,
) -> List[Dict[str, object]]:
    siandien = siandien or dt.date.today()
    if not json_str:
        return []
    try:
        arr = json.loads(json_str)
    except json.JSONDecodeError:
        return []
    if not isinstance(arr, list):
        return []
    rez: List[Dict[str, object]] = []
    for x in arr:
        if not isinstance(x, dict):
            continue
        pav = html_i_teksta((x.get("title") or {}).get("rendered", ""))
        link = str(x.get("link") or "").strip()
        body = html_i_teksta((x.get("content") or {}).get("rendered", "") or (x.get("excerpt") or {}).get("rendered", ""))
        data_raw = str(x.get("date") or "")[:10]
        if not pav or not link.startswith("https://"):
            continue
        if data_raw:
            try:
                if (siandien - dt.date.fromisoformat(data_raw)).days > max_dienu and tipas == "naujienos":
                    continue
            except ValueError:
                data_raw = siandien.isoformat()
        else:
            data_raw = siandien.isoformat()

        irasas: Dict[str, object] = {
            "tipas": tipas,
            "pavadinimas": pav[:118],
            "nuoroda": link,
            "saltinio_pav": saltinio_pav,
            "spaudos_apzvalga": False,
            "oficialus": ar_oficialus(link),
        }
        if tipas == "renginiai":
            r_data = rasti_data_tekste(f"{pav} {body}", siandien) or data_raw
            r_laik = rasti_laika_tekste(f"{pav} {body}")
            irasas["pradzia"] = f"{r_data}T{r_laik}"
            irasas["pabaiga"] = ""
            irasas["aprasas"] = body
            irasas["kategorija"] = atpazinti_renginio_kategorija(pav, body)
            irasas["kaina"] = ""
        else:
            irasas["data"] = data_raw
            irasas["tekstas"] = body
            irasas["svarbu"] = ar_svarbu(pav, body)
        rez.append(irasas)
    return rez


# ---------------------------------------------------------------------------
# 4. LHMT Meteo.lt API – orų perspėjimai ir savaitgalio prognozė
# ---------------------------------------------------------------------------
PAVOJINGOS_SALYGOS = {
    "thunderstorm": "perkūnija ir audra",
    "heavy-rain": "smarkus lietus",
    "heavy-snow": "smarkus snygis",
    "freezing-rain": "lijundra ir plikledis",
    "hail": "kruša",
    "squall": "škvalas",
}


def parse_meteo_perspejimai(
    json_str: str,
    siandien: Optional[dt.date] = None,
) -> List[Dict[str, object]]:
    """Iš api.meteo.lt ilgalaikės Elektrėnų prognozės aptinka stiprų vėją (≥16 m/s) arba pavojingus reiškinius per 48 val."""
    siandien = siandien or dt.date.today()
    if not json_str:
        return []
    try:
        d = json.loads(json_str)
    except json.JSONDecodeError:
        return []
    ts = d.get("forecastTimestamps") or []
    pavojai: List[str] = []
    max_gusis = 0.0
    riba_iki = siandien + dt.timedelta(days=2)

    for t in ts:
        laikas = str(t.get("forecastTimeUtc") or "")
        if len(laikas) < 10:
            continue
        try:
            d_obj = dt.date.fromisoformat(laikas[:10])
        except ValueError:
            continue
        if d_obj < siandien or d_obj > riba_iki:
            continue
        gusis = float(t.get("windGust") or 0)
        if gusis > max_gusis:
            max_gusis = gusis
        cond = str(t.get("conditionCode") or "")
        if cond in PAVOJINGOS_SALYGOS and PAVOJINGOS_SALYGOS[cond] not in pavojai:
            pavojai.append(PAVOJINGOS_SALYGOS[cond])

    if max_gusis >= 16.0:
        pavojai.append(f"stiprūs vėjo gūsiai iki {round(max_gusis)} m/s")
    if not pavojai:
        return []

    sarasas = ", ".join(pavojai)
    return [
        {
            "tipas": "naujienos",
            "pavadinimas": f"Orų perspėjimas Elektrėnuose: {sarasas}"[:118],
            "data": siandien.isoformat(),
            "tekstas": (
                f"Artimiausiomis dienomis Elektrėnų krašte prognozuojami nepalankūs orai: {sarasas}.\n\n"
                "Planuodamas keliones, laiką prie Elektrėnų marių ar darbus lauke, pasitikrink naujausią LHMT prognozę."
            ),
            "nuoroda": "https://www.meteo.lt/prognozes/vietoves/elektrenai/",
            "saltinio_pav": "LHMT (meteo.lt)",
            "spaudos_apzvalga": False,
            "svarbu": True,
            "oficialus": True,
        }
    ]


def apibendrinti_savaitgalio_orus(json_str: str, penktadienis: dt.date) -> str:
    """Sugeneruoja trumpą 2 eilučių savaitgalio orų suvestinę penktadienio gidui."""
    if not json_str:
        return ""
    try:
        d = json.loads(json_str)
    except json.JSONDecodeError:
        return ""
    sest = (penktadienis + dt.timedelta(days=1)).isoformat()
    sekm = (penktadienis + dt.timedelta(days=2)).isoformat()
    dienos: Dict[str, List[float]] = {sest: [], sekm: []}
    vejas: Dict[str, List[float]] = {sest: [], sekm: []}

    for t in d.get("forecastTimestamps") or []:
        day = str(t.get("forecastTimeUtc") or "")[:10]
        if day in dienos:
            temp = t.get("airTemperature")
            spd = t.get("windSpeed")
            if temp is not None:
                dienos[day].append(float(temp))
            if spd is not None:
                vejas[day].append(float(spd))

    dalys = []
    for etikete, iso in (("Šeštadienį", sest), ("Sekmadienį", sekm)):
        if dienos[iso]:
            tmin, tmax = round(min(dienos[iso])), round(max(dienos[iso]))
            v_str = f", vėjas iki {round(max(vejas[iso]))} m/s" if vejas[iso] else ""
            dalys.append(f"{etikete} {tmin}…{tmax} °C{v_str}")
    return "; ".join(dalys) + "." if dalys else ""


# ---------------------------------------------------------------------------
# 5. Numatytasis Elektrėnų šaltinių sąrašas gyvam surinkimui
# ---------------------------------------------------------------------------
SALTINIU_KONFIG = [
    # Oficialūs HTML puslapiai
    {
        "pav": "Elektrėnų savivaldybė",
        "tipas": "html",
        "turinys": "naujienos",
        "url": "https://www.elektrenai.lt/",
        "fallback_urls": ["https://elektrenai.lt/"],
        "regex": r"elektrenai\.lt/l\.php.*m_article_view.*article_id=\d+",
        "gauti_teksta": True,
    },
    {
        "pav": "Elektrėnų savivaldybės kalendorius",
        "tipas": "html",
        "turinys": "renginiai",
        "url": "https://www.elektrenai.lt/",
        "fallback_urls": ["https://elektrenai.lt/"],
        "regex": r"elektrenai\.lt/go\.php/lit/Kalendorius\?eventid=\d+",
        "gauti_teksta": True,
    },
    {
        "pav": "Elektrėnų komunalinis ūkis",
        "tipas": "html",
        "turinys": "naujienos",
        "url": "https://www.eku.lt/",
        "regex": r"eku\.lt/(?:naujienos/|pranesim|aktualij)",
        "gauti_teksta": True,
    },
    {
        "pav": "Elektrėnų visuomenės sveikatos biuras",
        "tipas": "html",
        "turinys": "naujienos",
        "url": "https://www.elektrenuvsb.lt/naujienos/",
        "regex": r"elektrenuvsb\.lt/naujienos/[a-z0-9-]+",
        "gauti_teksta": True,
    },
    {
        "pav": "Elektrėnų viešoji biblioteka",
        "tipas": "html",
        "turinys": "renginiai",
        "url": "https://www.esvb.lt/visi-renginiai/",
        "regex": r"esvb\.lt/renginiai/[a-z0-9-]+",
        "gauti_teksta": True,
    },
    {
        "pav": "Vievio kultūros centras",
        "tipas": "wp_json",
        "turinys": "renginiai",
        "url": "https://www.vieviokc.lt/wp-json/wp/v2/posts?per_page=10",
    },
    {
        "pav": "Elektrėnų sporto centras",
        "tipas": "html",
        "turinys": "naujienos",
        "url": "https://www.esportocentras.lt/",
        "regex": r"esportocentras\.lt/(?:naujienos/|rengin|20\d{2}/)",
        "gauti_teksta": True,
    },
    {
        "pav": "Elektrėnų baseinas",
        "tipas": "html",
        "turinys": "naujienos",
        "url": "https://elektrenubaseinas.lt/",
        "regex": r"elektrenubaseinas\.lt/(?:naujien|akcij|pranesim)",
        "gauti_teksta": True,
    },
    {
        "pav": "Elektrėnų autobusų parkas",
        "tipas": "html",
        "turinys": "naujienos",
        "url": "https://www.elektrenuap.lt/",
        "regex": r"elektrenuap\.lt/(?:naujien|pranesim|tvarkarast)",
        "gauti_teksta": True,
    },
    # Renginiai bilietų platformose
    {
        "pav": "AllEvents Elektrėnai",
        "tipas": "html",
        "turinys": "renginiai",
        "url": "https://allevents.lt/koncertai/elektrenai",
        "regex": r"allevents\.lt/(?:koncertai|teatras|sportas)/elektrenai/",
        "gauti_teksta": False,
    },
    # RSS šaltiniai (policija, PAGD, spauda)
    {
        "pav": "Vilniaus apskrities policija",
        "tipas": "rss",
        "url": "https://vilnius.policija.lrv.lt/lt/naujienos/rss",
        "tik_krastas": True,
        "spaudos_apzvalga": False,
    },
    {
        "pav": "PAGD (ugniagesiai)",
        "tipas": "rss",
        "url": "https://pagd.lrv.lt/lt/naujienos/rss",
        "tik_krastas": True,
        "spaudos_apzvalga": False,
    },
    {
        "pav": "Elektrėnų kronika",
        "tipas": "rss",
        "url": "https://www.kronika.lt/feed/",
        "tik_krastas": False,
        "spaudos_apzvalga": True,
        "max_dienu": 7,
        "max_irasu": 8,
    },
    {
        "pav": "Google News (Elektrėnai)",
        "tipas": "rss",
        "url": "https://news.google.com/rss/search?q=Elektr%C4%97nai+OR+Vievis&hl=lt&gl=LT&ceid=LT:lt",
        "tik_krastas": True,
        "spaudos_apzvalga": True,
        "max_dienu": 5,
        "max_irasu": 8,
    },
]


def surinkti_visus_saltinius(siandien: Optional[dt.date] = None) -> Tuple[List[Dict[str, object]], str, List[str]]:
    """
    Surenka žalius įrašus iš visų šaltinių, gauna meteo.lt JSON ir grąžina (irasai, meteo_json, klaidos).
    """
    siandien = siandien or dt.date.today()
    visi: List[Dict[str, object]] = []
    klaidos: List[str] = []

    meteo_json = gauti_url("https://api.meteo.lt/v1/places/elektrenai/forecasts/long-term") or ""
    if meteo_json:
        visi.extend(parse_meteo_perspejimai(meteo_json, siandien))
    else:
        klaidos.append("meteo.lt: nepasiekiama")

    for cfg in SALTINIU_KONFIG:
        pav = cfg["pav"]
        raw = gauti_url(cfg["url"])
        if not raw:
            for fb in cfg.get("fallback_urls") or []:
                raw = gauti_url(fb)
                if raw:
                    break
        if not raw:
            klaidos.append(f"{pav}: nepasiekiama ({cfg['url']})")
            continue
        t = cfg["tipas"]
        if t == "rss":
            visi.extend(
                parse_rss(
                    raw,
                    saltinio_pav=pav,
                    tik_krastas=bool(cfg.get("tik_krastas")),
                    spaudos_apzvalga=bool(cfg.get("spaudos_apzvalga")),
                    max_dienu=int(cfg.get("max_dienu", 10)),
                    max_irasu=int(cfg.get("max_irasu", 15)),
                    siandien=siandien,
                )
            )
        elif t == "wp_json":
            visi.extend(parse_wp_json(raw, saltinio_pav=pav, tipas=cfg.get("turinys", "renginiai"), siandien=siandien))
        elif t == "html":
            rasti = parse_html_sarasas(
                raw,
                baze_url=cfg["url"],
                saltinio_pav=pav,
                nuorodos_regex=cfg["regex"],
                tipas=cfg.get("turinys", "naujienos"),
                siandien=siandien,
            )
            if cfg.get("gauti_teksta"):
                for item in rasti[:6]:  # Mandagiai ribojame užklausų skaičių per vieną paleidimą
                    sub = gauti_url(str(item["nuoroda"]))
                    if not sub:
                        continue
                    txt = istraukti_straipsnio_teksta(sub)
                    if item["tipas"] == "renginiai":
                        item["aprasas"] = txt[:1500]
                        d_r = rasti_data_tekste(txt, siandien)
                        if d_r:
                            item["pradzia"] = f"{d_r}T{rasti_laika_tekste(txt)}"
                    else:
                        item["tekstas"] = txt[:3000]
                        d_n = rasti_data_tekste(txt, siandien)
                        if d_n:
                            item["data"] = d_n
                        item["svarbu"] = ar_svarbu(str(item["pavadinimas"]), txt)
            visi.extend(rasti)

    # Automatinis geokodavimas visiems įrašams
    for item in visi:
        vieta, adr, koords = geokoduoti(
            pavadinimas=str(item.get("pavadinimas", "")),
            vieta=str(item.get("vieta", "")),
            adresas=str(item.get("adresas", "")),
            tekstas=str(item.get("tekstas") or item.get("aprasas") or item.get("saltinio_pav") or ""),
        )
        item["vieta"] = vieta
        item["adresas"] = adr
        item["taskas"] = koords

    return visi, meteo_json, klaidos
