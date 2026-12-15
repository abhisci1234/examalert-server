"""Discover recruitment notices from official Indian government portals.

This collector is intentionally conservative: it records a notice only when its
link is on an allow-listed official domain and its text looks recruitment-related.
Dates are extracted only when explicitly printed on the page; unknown dates stay null.
"""
from __future__ import annotations
import json, re, time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "exams.json"
TODAY = date.today()
HEADERS = {"User-Agent": "ExamAlertIndiaBot/1.0 (+https://github.com/abhisci1234/examalert-server)"}
TIMEOUT = 25
KEYWORDS = re.compile(r"recruit|vacanc|advertisement|notification|application|apply online|exam|招|ಭರ್ತಿ", re.I)
IGNORE = re.compile(r"result|answer key|admit card|syllabus|tender|corrigendum|press release|annual report|duplicate\s+(?:certificate|marksheet|mark\s+sheet)", re.I)
SOURCES = [
    # Dedicated examination and recruitment pages are more useful than generic homepages.
    ("UPSC", "UPSC", "https://cms.upsc.gov.in/exam-notification/", "cms.upsc.gov.in"),
    ("UPSC", "UPSC Recruitment", "https://cms.upsc.gov.in/advertisements/", "cms.upsc.gov.in"),
    ("SSC", "SSC", "https://ssc.gov.in/home/notice-board", "ssc.gov.in"),
    ("Railway", "Railway Recruitment Boards", "https://www.rrbcdg.gov.in/", "rrbcdg.gov.in"),
    ("Banking", "IBPS PO/MT", "https://www.ibps.in/index.php/management-trainees-xvi/", "ibps.in"),
    ("Banking", "IBPS Clerk", "https://www.ibps.in/index.php/clerical-cadre-xvi/", "ibps.in"),
    ("Banking", "IBPS RRB", "https://www.ibps.in/index.php/rural-bank-xv/", "ibps.in"),
    ("Banking", "SBI Careers", "https://sbi.co.in/web/careers/current-openings", "sbi.co.in"),
    ("Gujarat", "GPSC", "https://gpsc.gujarat.gov.in/Advertisement", "gpsc.gujarat.gov.in"),
    ("Gujarat", "OJAS Gujarat", "https://ojas.gujarat.gov.in/AdvtList.aspx?type=curr", "ojas.gujarat.gov.in"),
    ("Other", "NTA", "https://www.nta.ac.in/", "nta.ac.in"),
    ("Teaching", "CTET", "https://ctet.nic.in/", "ctet.nic.in"),
    ("Defence", "Join Indian Army", "https://joinindianarmy.nic.in/", "joinindianarmy.nic.in"),
    ("Defence", "Indian Navy", "https://www.joinindiannavy.gov.in/en/careers.html", "joinindiannavy.gov.in"),
    ("Defence", "Indian Air Force", "https://agnipathvayu.cdac.in/", "agnipathvayu.cdac.in"),
    ("Teaching", "CBSE", "https://www.cbse.gov.in/cbsenew/recruitment.html", "cbse.gov.in"),
]

DATE_PATTERNS = [
    # Only extract a closing date when the page explicitly labels it as such.
    re.compile(r"(?:last date|closing date|apply(?:ing)? till|applications? close(?:s)?(?: on)?|closing on)\\D{0,35}(\\d{1,2}[./ -](?:\\d{1,2}|[A-Za-z]{3,9})[./ ,-]\\d{2,4})", re.I),
]
FORMATS = ["%d %B %Y", "%d %b %Y", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %B, %Y"]

def parse_date(text):
    for pat in DATE_PATTERNS:
        for m in pat.finditer(text or ""):
            raw = re.sub(r"\s+", " ", m.group(1)).strip().replace(",", "")
            for fmt in FORMATS:
                try:
                    dt = datetime.strptime(raw, fmt).date()
                    if date(2024, 1, 1) <= dt <= date(2032, 12, 31):
                        return dt.isoformat()
                except ValueError:
                    pass
    return None

def category_for(base, title):
    t = title.lower()
    if base == "Other" and any(x in t for x in ("ctet", "teacher", "teaching", "tet", "tat")): return "Teaching"
    if base == "Other" and any(x in t for x in ("police", "constable", "sub inspector")): return "Police"
    if base == "Other" and any(x in t for x in ("army", "navy", "air force", "agniveer", "capf", "defence")): return "Defence"
    if base == "Other" and any(x in t for x in ("railway", "rrb", "ntpc", "alp", "group d")): return "Railway"
    if base == "Other" and any(x in t for x in ("bank", "ibps", "sbi po", "clerk")): return "Banking"
    if base == "Other" and "ssc" in t: return "SSC"
    if base == "Other" and "upsc" in t: return "UPSC"
    return base

def safe_url(url, domain):
    p = urlparse(url)
    return p.scheme == "https" and (p.hostname == domain or (p.hostname or "").endswith("." + domain))

def main():
    old = {}
    if OUT.exists():
        try:
            old = {x.get("url"): x for x in json.loads(OUT.read_text()).get("exams", []) if x.get("url")}
        except Exception:
            old = {}
    # Keep recent notices briefly when a portal omits dates, but never preserve
    # known non-recruitment pages or stale links indefinitely.
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    found = {}
    for url, item in old.items():
        title = str(item.get("name", ""))
        verified = item.get("verifiedAt")
        try:
            fresh = verified and datetime.fromisoformat(verified.replace("Z", "+00:00")) >= cutoff
        except (TypeError, ValueError):
            fresh = False
        if fresh and not IGNORE.search(title) and safe_url(url, urlparse(url).hostname or ""):
            found[url] = item
    session = requests.Session()
    session.headers.update(HEADERS)
    scanned = 0
    for category, org, page_url, domain in SOURCES:
        try:
            response = session.get(page_url, timeout=TIMEOUT)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            page_text = soup.get_text(" ", strip=True)
            scanned += 1
            for a in soup.find_all("a", href=True):
                title = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
                if len(title) < 12 or len(title) > 180 or not KEYWORDS.search(title) or IGNORE.search(title):
                    continue
                url = urljoin(response.url, a["href"].strip())
                if not safe_url(url, domain):
                    continue
                context = title
                parent = a.parent
                if parent:
                    context += " " + parent.get_text(" ", strip=True)
                if not re.search(r"recruit|vacanc|advertisement|application|apply online|exam|selection", context, re.I):
                    continue
                last_date = parse_date(context)
                if last_date and date.fromisoformat(last_date) < TODAY:
                    continue
                # Only explicitly observed information is populated; do not infer vacancy counts or eligibility.
                item = {
                    "name": title[:180],
                    "org": org,
                    "category": category_for(category, title),
                    "startDate": None,
                    "lastDate": last_date,
                    "examDate": None,
                    "vacancies": "",
                    "qualification": "",
                    "url": url,
                    "source": page_url,
                    "verifiedAt": datetime.now(timezone.utc).isoformat()
                }
                found[url] = item
            time.sleep(1)
        except Exception as exc:
            print(f"Source unavailable: {page_url}: {exc}")
    # Keep the most recently discovered official links; remove duplicate URLs and stale expired notices.
    exams = list(found.values())
    exams = [e for e in exams if not e.get("lastDate") or date.fromisoformat(e["lastDate"]) >= TODAY]
    exams.sort(key=lambda e: (e.get("lastDate") or "9999-12-31", e.get("name", "").lower()))
    payload = {
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "sourceCount": scanned,
        "exams": exams[:250]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Scanned {scanned}/{len(SOURCES)} official portals; saved {len(payload['exams'])} notices.")

if __name__ == "__main__":
    main()
