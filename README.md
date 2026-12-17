# Montréal consular delay audit

Find U.S. federal counsel with evidence from Montréal immigration-visa litigation. This is not an audit of how long USCIS takes to approve Form I-130. Historical Maryland and I-130 scripts remain in the repository for reproducibility, but are not run by the Montréal workflow.

## Start here

- From a checkout: python -m montreal.audit --offline
- To search live: set COURTLISTENER_API_KEY in your environment, then python -m montreal.audit
- From GitHub: open Actions and select the workflow at .github/workflows/audit.yml. Until this branch is merged, it may still be labeled I-130 Mandamus Audit. In Run workflow, select branch **montreal-consular-delay**, not main. For the first run, set offline to true, then verify the run shows the Montréal branch and job. For a bounded live test, select that same branch, set offline to false and max_pages to 1. The workflow reads COURTLISTENER_API_KEY from repository secrets. No tokens are printed, uploaded, or embedded.
- Tests: python -m unittest discover -s montreal -v

The report first lists verified Montréal spousal cases awaiting a first interview, then verified post-interview spousal cases, then other reviewed cases and unreviewed leads. A name parsed from an opening complaint appears only as a filing-counsel hint. New search hits start with UNKNOWN stage and outcome; the search phrase is not evidence of either. To promote one, review the actual complaint for stage and visa class, a notice of appearance or signed filing for counsel, and the dispositive filing/order for outcome. Add public links and review date to montreal/reviews.json. Case-level results do not establish which firm has the highest success rate. No automatic alerts, docket purchases, PACER access, or downloading case exhibits occur.

The CSV is safe to open in a spreadsheet. coverage.json provides query counts, incomplete pages and errors. Two pages per query is the default (eight API requests maximum); the report is intentionally bounded, not a census. Results use public court references only. Do not put your case, contact information, or documents into this public repository or its Actions artifacts. A branch-only update cannot replace the default workflow until merged.
