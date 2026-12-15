"""Discover recruitment notices from official Indian government portals.

This collector is intentionally conservative: it records a notice only when its
link is on an allow-listed official domain and its text looks recruitment-related.
Dates are extracted only when explicitly printed on the page; unknown dates stay null.
"""
from __future__ import annotations
import json, re, time
from io import BytesIO
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pypdf import PdfReader
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "exams.json"
TODAY = datetime.now(ZoneInfo("Asia/Kolkata")).date()
HEADERS = {"User-Agent": "ExamAlertIndiaBot/1.0 (+https://github.com/abhisci1234/examalert-server)"}
TIMEOUT = 15
KEYWORDS = re.compile(r"recruit|vacanc|advertisement|notification|application|apply online|exam|招|ಭರ್ತಿ", re.I)
IGNORE = re.compile(r"result|answer key|admit card|syllabus|tender|corrigendum|press release|annual report|duplicate\s+(?:certificate|marksheet|mark\s+sheet)", re.I)
SOURCES = [
    # National recruitment and examination authorities.
    ("UPSC", "UPSC examinations", "https://upsc.gov.in/recruitment", "upsc.gov.in"),
    ("UPSC", "UPSC examination notices", "https://upsc.gov.in/examinations", "upsc.gov.in"),
    ("UPSC", "UPSC recruitment", "https://upsc.gov.in/recruitment/recruitment-advertisements", "upsc.gov.in"),
    ("SSC", "Staff Selection Commission", "https://ssc.gov.in/for-candidates", "ssc.gov.in"),
    ("Railway", "Railway Recruitment Boards", "https://www.rrbcdg.gov.in/", "rrbcdg.gov.in"),
    ("Railway", "Railway Recruitment Board Mumbai", "https://www.rrbmumbai.gov.in/", "rrbmumbai.gov.in"),
    ("Railway", "Railway Recruitment Board Chennai", "https://www.rrbchennai.gov.in/", "rrbchennai.gov.in"),
    ("Banking", "IBPS", "https://www.ibps.in/", "ibps.in"),
    ("Banking", "State Bank of India Careers", "https://sbi.co.in/web/careers/current-openings", "sbi.co.in"),
    ("Banking", "Reserve Bank of India", "https://opportunities.rbi.org.in/", "rbi.org.in"),
    ("Gujarat", "GPSC", "https://gpsc.gujarat.gov.in/Advertisement", "gpsc.gujarat.gov.in"),
    ("Gujarat", "OJAS Gujarat", "https://ojas.gujarat.gov.in/AdvtList.aspx?type=curr", "ojas.gujarat.gov.in"),
    ("Other", "National Testing Agency", "https://www.nta.ac.in/", "nta.ac.in"),
    ("Teaching", "CTET", "https://ctet.nic.in/", "ctet.nic.in"),
    ("Teaching", "CBSE recruitment", "https://www.cbse.gov.in/cbsenew/recruitment.html", "cbse.gov.in"),
    ("Defence", "Join Indian Army", "https://joinindianarmy.nic.in/", "joinindianarmy.nic.in"),
    ("Defence", "Indian Navy", "https://www.joinindiannavy.gov.in/en/careers.html", "joinindiannavy.gov.in"),
    ("Defence", "Indian Air Force", "https://agnipathvayu.cdac.in/", "agnipathvayu.cdac.in"),
    ("Defence", "DRDO RAC", "https://rac.gov.in/", "rac.gov.in"),
    ("Defence", "DRDO CEPTAM", "https://drdo.gov.in/drdo/careers", "drdo.gov.in"),
    ("Central Govt", "India Post GDS", "https://indiapostgdsonline.gov.in/", "indiapost.gov.in"),
    ("Central Govt", "Food Corporation of India", "https://fci.gov.in/", "fci.gov.in"),
    ("Central Govt", "EPFO", "https://www.epfindia.gov.in/site_en/Recruitments.php", "epfindia.gov.in"),
    ("Central Govt", "ESIC", "https://www.esic.gov.in/recruitments", "esic.gov.in"),
    ("Central Govt", "ISRO Careers", "https://www.isro.gov.in/Careers.html", "isro.gov.in"),
    ("Central Govt", "BARC Careers", "https://www.barc.gov.in/careers.html", "barc.gov.in"),
    ("Central Govt", "NPCIL Careers", "https://www.npcil.nic.in/content/306_1_Careers.aspx", "npcil.nic.in"),
    ("Police", "DSSSB", "https://dsssb.delhi.gov.in/", "dsssb.delhi.gov.in"),
    ("State PSC", "Rajasthan Public Service Commission", "https://rpsc.rajasthan.gov.in/RecruitmentAds", "rpsc.rajasthan.gov.in"),
    ("State PSC", "Bihar Public Service Commission", "https://bpsc.bih.nic.in/", "bpsc.bih.nic.in"),
    ("State PSC", "Uttar Pradesh Public Service Commission", "https://uppsc.up.nic.in/", "uppsc.up.nic.in"),
    ("State PSC", "Madhya Pradesh Public Service Commission", "https://mppsc.mp.gov.in/", "mppsc.mp.gov.in"),
    ("State PSC", "Maharashtra Public Service Commission", "https://mpsc.gov.in/adv_notification", "mpsc.gov.in"),
    ("State PSC", "Uttarakhand Public Service Commission", "https://psc.uk.gov.in/", "psc.uk.gov.in"),
    ("State PSC", "Tamil Nadu Public Service Commission", "https://www.tnpsc.gov.in/", "tnpsc.gov.in"),
    ("State PSC", "Kerala Public Service Commission", "https://www.keralapsc.gov.in/", "keralapsc.gov.in"),
    ("State PSC", "West Bengal Public Service Commission", "https://psc.wb.gov.in/", "psc.wb.gov.in"),
    ("State PSC", "Odisha Public Service Commission", "https://opsc.gov.in/", "opsc.gov.in"),
    ("State PSC", "Chhattisgarh Public Service Commission", "https://psc.cg.gov.in/", "psc.cg.gov.in"),
    ("State PSC", "Jharkhand Public Service Commission", "https://www.jpsc.gov.in/", "jpsc.gov.in"),
    ("State SSB", "Haryana Staff Selection Commission", "https://www.hssc.gov.in/", "hssc.gov.in"),
    ("State SSB", "Odisha Staff Selection Commission", "https://ossc.gov.in/", "ossc.gov.in"),
    ("State SSB", "Odisha Sub-ordinate Staff Selection Commission", "https://www.osssc.gov.in/", "osssc.gov.in"),
]

START_DATE_RE = re.compile(
    r"(?:application(?:s)? (?:open|start|commence)(?:s|d)?|opening date|start date|registration (?:start|opens?)|apply online from)\D{0,40}("
    r"\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s*,?\s*\d{4}|"
    r"\d{1,2}[./-]\d{1,2}[./-]\d{4})", re.I
)
END_DATE_RE = re.compile(
    r"(?:last date(?: for (?:submission|application))?|closing date|apply(?:ing)? till|applications? close(?:s)?(?: on)?|closing on|last date to apply)\D{0,40}("
    r"\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s*,?\s*\d{4}|"
    r"\d{1,2}[./-]\d{1,2}[./-]\d{4})", re.I
)
DATE_FORMATS = ["%d %B %Y", "%d %b %Y", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y"]
FORMATS = ["%d %B %Y", "%d %b %Y", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %B, %Y"]

def parse_labeled_date(pattern, text):
    match = pattern.search(text or "")
    if not match:
        return None
    raw = re.sub(r"\s+", " ", match.group(1)).strip().replace(",", "")
    for fmt in DATE_FORMATS:
        try:
            parsed = datetime.strptime(raw, fmt).date()
            if date(2024, 1, 1) <= parsed <= date(2035, 12, 31):
                return parsed.isoformat()
        except ValueError:
            continue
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
        if (fresh and item.get("startDate") and item.get("lastDate")
                and not IGNORE.search(title)
                and safe_url(url, urlparse(url).hostname or "")
                and date.fromisoformat(item["startDate"]) <= TODAY <= date.fromisoformat(item["lastDate"])):
            found[url] = item
    session = requests.Session()
    session.headers.update(HEADERS)
    scanned = 0
    attempted = 0
    failures = 0
    for category, org, page_url, domain in SOURCES:
        attempted += 1
        try:
            response = session.get(page_url, timeout=TIMEOUT)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            page_text = soup.get_text(" ", strip=True)
            scanned += 1
            print(f"OK source: {org} ({page_url})")
            for a in soup.find_all("a", href=True):
                title = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
                if len(title) < 3 or len(title) > 180 or IGNORE.search(title):
                    continue
                url = urljoin(response.url, a["href"].strip())
                if not safe_url(url, domain):
                    continue
                # Read the containing table row/list item where dates are printed.
                node = a
                context = title
                for _ in range(5):
                    if node.parent is None:
                        break
                    node = node.parent
                    context = node.get_text(" ", strip=True)
                    if node.name in ("tr", "li"):
                        break
                link_hint = (title + " " + a.get("href", "")).lower()
                context_hint = context.lower()
                if not re.search(r"recruit|vacanc|advertisement|application|apply online|exam|selection|post code|notification|cen[- /]|advt|career|engagement|apprentice|hiring", link_hint + " " + context_hint, re.I):
                    continue
                start_date = parse_labeled_date(START_DATE_RE, context)
                last_date = parse_labeled_date(END_DATE_RE, context)
                notice_text = context
                # Recruitment dates are often on a linked notice page or in its PDF attachment.
                try:
                    if not url.lower().split("?")[0].endswith(".pdf") and (not start_date or not last_date):
                        detail_response = session.get(url, timeout=TIMEOUT)
                        detail_response.raise_for_status()
                        content_type = detail_response.headers.get("Content-Type", "").lower()
                        if "pdf" in content_type or url.lower().split("?")[0].endswith(".pdf"):
                            pdf_bytes = detail_response.content[:8 * 1024 * 1024]
                            notice_text += " " + " ".join((page.extract_text() or "") for page in PdfReader(BytesIO(pdf_bytes)).pages[:15])
                        elif "html" in content_type or "<html" in detail_response.text[:500].lower():
                            detail_soup = BeautifulSoup(detail_response.text, "html.parser")
                            detail_text = detail_soup.get_text(" ", strip=True)
                            notice_text += " " + detail_text
                            for attachment in detail_soup.find_all("a", href=True):
                                pdf_url = urljoin(detail_response.url, attachment["href"])
                                if safe_url(pdf_url, domain) and pdf_url.lower().split("?")[0].endswith(".pdf"):
                                    pdf_response = session.get(pdf_url, timeout=TIMEOUT)
                                    pdf_response.raise_for_status()
                                    pdf_bytes = pdf_response.content[:8 * 1024 * 1024]
                                    pdf_text = " ".join((page.extract_text() or "") for page in PdfReader(BytesIO(pdf_bytes)).pages[:15])
                                    notice_text += " " + pdf_text
                                    if parse_labeled_date(START_DATE_RE, pdf_text) and parse_labeled_date(END_DATE_RE, pdf_text):
                                        break
                        start_date = start_date or parse_labeled_date(START_DATE_RE, notice_text)
                        last_date = last_date or parse_labeled_date(END_DATE_RE, notice_text)
                except Exception as exc:
                    print(f"Notice detail read failed ({url}): {type(exc).__name__}: {exc}")
                start_date = start_date or parse_labeled_date(START_DATE_RE, notice_text)
                last_date = last_date or parse_labeled_date(END_DATE_RE, notice_text)
                if not start_date or not last_date:
                    continue
                if not (date.fromisoformat(start_date) <= TODAY <= date.fromisoformat(last_date)):
                    continue
                # Only explicitly observed information is populated; do not infer vacancy counts or eligibility.
                item = {
                    "name": title[:180],
                    "org": org,
                    "category": category_for(category, title),
                    "startDate": start_date,
                    "lastDate": last_date,
                    "examDate": None,
                    "vacancies": "",
                    "qualification": "",
                    "url": url,
                    "source": page_url,
                    "verifiedAt": datetime.now(timezone.utc).isoformat()
                }
                found[url] = item
            time.sleep(0.15)
        except Exception as exc:
            failures += 1
            print(f"Source unavailable: {page_url}: {type(exc).__name__}: {exc}")
    # Keep the most recently discovered official links; remove duplicate URLs and stale expired notices.
    exams = list(found.values())
    exams = [e for e in exams if e.get("startDate") and e.get("lastDate") and date.fromisoformat(e["startDate"]) <= TODAY <= date.fromisoformat(e["lastDate"])]
    exams.sort(key=lambda e: (e.get("lastDate") or "9999-12-31", e.get("name", "").lower()))
    payload = {
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "sourceCount": scanned,
        "attemptedSourceCount": attempted,
        "failedSourceCount": failures,
        "verifiedOpenCount": len(exams),
        "exams": exams[:250]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Scanned {scanned}/{attempted} official portals ({failures} failed); saved {len(payload['exams'])} verified open notices.")

if __name__ == "__main__":
    main()
