"""Bounded CourtListener discovery for Montréal consular-delay counsel."""
import argparse
import csv
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

SEARCH = "https://www.courtlistener.com/api/rest/v4/search/"
ROOT = "https://www.courtlistener.com"
# CourtListener IDs for the 94 U.S. district courts.
DISTRICT_COURTS = "akd almd alnd alsd ared arwd azd cacd caed cand casd cod ctd dcd ded flmd flnd flsd gamd gand gasd gud hid iand iasd idd ilcd ilnd ilsd innd insd ksd kyed kywd laed lamd lawd mad mdd med mied miwd mnd moed mowd msnd mssd mtd nced ncmd ncwd ndd ned nhd njd nmd nmid nvd nyed nynd nysd nywd ohnd ohsd oked oknd okwd ord paed pamd pawd prd rid scd sdd tned tnmd tnwd txed txnd txsd txwd utd vaed vawd vid vtd waed wawd wied wiwd wvnd wvsd wyd"
QUERIES = {
    "FIRST_INTERVIEW_LEAD": '("Montreal" OR "Montréal") AND ("schedule an interview" OR "schedule the interview" OR "interview has not been scheduled" OR "awaiting an interview" OR "waiting for an interview" OR "interview scheduling" OR "interview appointment" OR "documentarily qualified") AND ("mandamus" OR "unreasonable delay")',
    "SPOUSAL_LEAD": '("Montreal" OR "Montréal") AND ("CR-1" OR "IR-1" OR "spousal visa" OR "husband" OR "wife") AND ("immigrant visa" OR "visa interview") AND ("mandamus" OR "unreasonable delay")',
    "POST_INTERVIEW_LEAD": '("Montreal" OR "Montréal") AND ("221(g)" OR "administrative processing" OR "DS-5535") AND ("mandamus" OR "unreasonable delay")',
    "OTHER_CONSULAR_LEAD": '("consulate in Montreal" OR "Consulate General Montreal") AND ("immigrant visa" OR "consular") AND ("mandamus" OR "unreasonable delay")',
}
FIELDS = ("court", "docket", "case", "filed", "docket_url", "stage", "visa", "outcome", "plaintiff_counsel", "counsel_source", "evidence_url", "reviewed_on", "notes", "search_cohorts", "filing_counsel_hint", "filing_hint_url")
STAGES = {"PRE_FIRST_INTERVIEW", "POST_INTERVIEW_221G", "OTHER_CONSULAR", "UNKNOWN"}
OUTCOMES = {"DISMISSED_BY_COURT", "RELIEF_ORDERED", "AGENCY_ACTION_DOCUMENTED", "VOLUNTARY_DISMISSAL_UNKNOWN", "PROCEDURAL_ONLY", "SUMMARY_JUDGMENT_FOR_GOVERNMENT", "UNKNOWN"}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def safe_url(url, courtlistener_only=False):
    p = urlsplit(url)
    if p.scheme != "https" or p.username or p.password or p.port or not p.hostname:
        raise ValueError("Expected an HTTPS public source without credentials")
    if courtlistener_only and (p.hostname != "www.courtlistener.com" or p.path != "/api/rest/v4/search/"):
        raise ValueError("Unexpected search pagination host or path")
    return url

def public_docket(path):
    if isinstance(path, str) and re.fullmatch(r"/docket/\d+/[A-Za-z0-9_-]+/", path):
        return ROOT + path
    return ""

def counsel_hint(item, docket_url):
    # "attorney" arrays may mix plaintiff and government counsel.
    # A name on the first initiating entry is a lead, never verified counsel.
    for doc in item.get("recap_documents") or []:
        if doc.get("document_number") not in (1, "1") or doc.get("attachment_number") is not None:
            continue
        description = re.sub(r"\s+", " ", doc.get("description") or "")
        if not re.search(r"\b(complaint|petition for writ of mandamus)\b",description,re.I):
            continue
        matches=re.findall(r"\(([A-Za-z][A-Za-z .'-]+,\s*[A-Za-z][A-Za-z .'-]+)\)\s*(?:\(Entered:.*)?$",description)
        if matches:
            path=doc.get("absolute_url","")
            docket_id=urlsplit(docket_url).path.split("/")[2]
            if re.fullmatch(r"/docket/"+re.escape(docket_id)+r"/1/[A-Za-z0-9_-]+/",path):
                return matches[-1],ROOT+path
    return "", ""

def fetch(url, token):
    request = Request(safe_url(url, True), headers={"Authorization": "Token " + token, "Accept": "application/json"})
    for attempt in range(3):
        try:
            with build_opener(NoRedirect()).open(request, timeout=35) as response:
                return json.load(response)
        except HTTPError as exc:
            if exc.code in {500, 502, 503, 504} and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            hint = {401: "check the configured CourtListener token", 403: "check access for the configured account", 429: "rate limit reached; no automatic retry"}.get(exc.code, "search did not complete")
            raise RuntimeError(f"CourtListener HTTP {exc.code}: {hint}") from None
        except (URLError, TimeoutError, ValueError):
            raise RuntimeError("CourtListener search failed; no response body or secrets logged") from None


def discover(token, max_pages, get=fetch):
    from urllib.parse import urlencode
    data, coverage = {}, []
    for name, q in QUERIES.items():
        url = SEARCH + "?" + urlencode({"type": "r", "q": q})
        count, seen, err = None, set(), ""
        for _ in range(max_pages):
            if not url or url in seen:
                break
            seen.add(url)
            try:
                batch = get(safe_url(url, True), token)
                results = batch["results"]
                if not isinstance(results, list):
                    raise ValueError("Invalid search results")
            except (RuntimeError, TypeError, KeyError, ValueError) as exc:
                err = str(exc) if isinstance(exc, RuntimeError) else "unexpected response"
                break
            count = batch.get("count", count)
            for item in results:
                if not isinstance(item, dict):
                    continue
                # API v4 adds Supreme Court records alongside PACER. Scope searches to federal district courts.
                if item.get("court_id") == "scotus" or item.get("source") == "scotus" or not item.get("docketNumber"):
                    continue
                c = item.get("court_id", "")
                d = item["docketNumber"]
                url_docket = public_docket(item.get("docket_absolute_url", ""))
                if c not in DISTRICT_COURTS.split() or not url_docket:
                    continue
                row = data.setdefault((c,d), dict(court=c, docket=d, case=item.get("caseName",""), filed=item.get("dateFiled",""), docket_url=url_docket, stage="UNKNOWN", visa="UNKNOWN", outcome="UNKNOWN", search_cohorts=set()))
                row["search_cohorts"].add(name)
                if not row.get("filing_counsel_hint"):
                    row["filing_counsel_hint"],row["filing_hint_url"]=counsel_hint(item,url_docket)
            url = batch.get("next")
        coverage.append(dict(cohort=name, reported_count=count, pages_attempted=len(seen), complete=not url and not err, error=err))
        if err and ("HTTP 401" in err or "HTTP 403" in err or "HTTP 429" in err):
            break
    return data, coverage

def load_reviews(path):
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    checked = {}
    for row in rows:
        key = (row["court"],row["docket"])
        if key in checked or row["stage"] not in STAGES or row["outcome"] not in OUTCOMES:
            raise ValueError("Invalid or duplicate review")
        safe_url(row["docket_url"])
        safe_url(row["evidence_url"])
        if row.get("plaintiff_counsel"):
            safe_url(row["counsel_source"])
        if not row.get("reviewed_on"):
            raise ValueError("Reviewer date is required")
        checked[key] = row
    return checked

def combine(found, reviewed):
    rows = []
    for key in found.keys() | reviewed.keys():
        hit = found.get(key, {})
        row = {**hit, **reviewed.get(key,{})}
        row["search_cohorts"] = "; ".join(sorted(hit.get("search_cohorts",set())))
        rows.append(row)
    return sorted(rows,key=lambda r: (
        0 if r["stage"]=="PRE_FIRST_INTERVIEW" and r["visa"]=="SPOUSAL_IR_CR" else
        1 if r["stage"]=="POST_INTERVIEW_221G" and r["visa"]=="SPOUSAL_IR_CR" else
        2 if r["stage"]!="UNKNOWN" else 3, r["court"], r["docket"]))

def spreadsheet_literal(v):
    if isinstance(v,str) and v.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + v
    return v

def write_csv(path, rows):
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=FIELDS)
        w.writeheader()
        for row in rows:
            w.writerow({k:spreadsheet_literal(row.get(k,"")) for k in FIELDS})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reviews",type=Path,default=Path(__file__).with_name("reviews.json"))
    p.add_argument("--output",type=Path,default=Path("output/montreal"))
    p.add_argument("--max-pages",type=int,choices=range(1,6),default=2)
    p.add_argument("--offline",action="store_true",help="Render only reviewed primary-source seed cases")
    a=p.parse_args()
    reviewed=load_reviews(a.reviews)
    if not a.offline and not os.environ.get("COURTLISTENER_API_KEY","").strip():
        p.error("Set COURTLISTENER_API_KEY in the environment or GitHub Actions secret; never pass it on the command line.")
    found,coverage=({},[]) if a.offline else discover(os.environ["COURTLISTENER_API_KEY"].strip(),a.max_pages)
    a.output.mkdir(parents=True,exist_ok=True)
    rows=combine(found,reviewed)
    write_csv(a.output/"montreal_cases.csv",rows)
    counts={
        "offline":a.offline, "filed_date_scope":"all indexed filing dates", "reviewed":len(reviewed), "discovered_unique":len(found),
        "same_stage_spousal_reviewed":sum(r["stage"]=="PRE_FIRST_INTERVIEW" and r["visa"]=="SPOUSAL_IR_CR" for r in reviewed.values()),
        "scope_note":"Search hits are leads only. A partial RECAP sample is not a win-rate denominator. A closure or 221(g) refusal is not approval.",
        "queries":coverage,
    }
    (a.output/"coverage.json").write_text(json.dumps(counts,indent=2)+"\n",encoding="utf-8")
    print(f"{len(reviewed)} reviewed, {len(found)} unique discovery leads, {counts['same_stage_spousal_reviewed']} verified pre-first-interview spousal cases.")
    return 2 if any(x["error"] for x in coverage) else 0

if __name__=="__main__":
    sys.exit(main())
