import unittest
from pathlib import Path
from montreal import audit

class MontrealAuditTests(unittest.TestCase):
    def row(self, **kw):
        return {"court_id":"dcd","docketNumber":"1:25-cv-01234","caseName":"Illustrative v Example","docket_absolute_url":"/docket/123/illustrative-v-example/",**kw}

    def test_deduplication_and_no_automated_outcome(self):
        item=self.row(attorney=["Gov Counsel","Plaintiff Counsel"],dateTerminated="2026-01-01")
        def get(url,key):
            return {"count":2,"next":None,"results":[item, self.row(source="scotus")]}
        hits,status=audit.discover("fixture",2,get)
        self.assertEqual(len(hits),1)
        row=next(iter(hits.values()))
        self.assertEqual((row["stage"],row["visa"],row["outcome"]),("UNKNOWN","UNKNOWN","UNKNOWN"))
        self.assertNotIn("plaintiff_counsel",row)
        self.assertEqual(len(row["search_cohorts"]),4)
        self.assertTrue(all(s["complete"] for s in status))

    def test_complaint_filing_counsel_is_only_a_hint(self):
        row=self.row(recap_documents=[{"document_number":1,"attachment_number":None,
          "description":"COMPLAINT filed by plaintiff. (Example, Jane) (Entered: 08/01/2026)",
          "absolute_url":"/docket/123/1/illustrative-v-example/"}])
        hits,_=audit.discover("fixture",1,lambda u,k:{"results":[row],"next":None})
        answer=next(iter(hits.values()))
        self.assertEqual(answer["filing_counsel_hint"],"Example, Jane")
        self.assertNotIn("plaintiff_counsel",answer)

    def test_mixed_recap_and_scotus_payload(self):
        district=self.row(recap_documents=[{"id":321,"uid":None}])
        scotus={**self.row(), "court_id":"scotus", "docketNumber":"26-123",
          "recap_documents":[{"id":None,"uid":"scotus_123","docket_entry_uid":"scotus_124","pacer_doc_id":None}]}
        appeal={**self.row(), "court_id":"cadc"}
        hits,_=audit.discover("fixture",1,lambda u,k:{"results":[district,scotus,appeal],"next":None})
        self.assertEqual(set(hits),{("dcd","1:25-cv-01234")})

    def test_page_limit_is_reported(self):
        _,coverage=audit.discover("fixture",1,lambda u,k:{"next":audit.SEARCH+"?cursor=2","results":[]})
        self.assertFalse(any(c["complete"] for c in coverage))

    def test_never_forward_token_to_unexpected_endpoint(self):
        seen=[]
        def fake(url,token):
            seen.append(url)
            return {"next":"https://example.org/steal","results":[]}
        _,coverage=audit.discover("fixture",2,fake)
        self.assertTrue(all(u.startswith(audit.SEARCH) for u in seen))
        self.assertFalse(any(c["complete"] for c in coverage))

    def test_rate_limit_stops_other_cohorts(self):
        def fake(url,token):
            raise RuntimeError("CourtListener HTTP 429: rate limit")
        _,coverage=audit.discover("fixture",2,fake)
        self.assertEqual(len(coverage),1)

    def test_reviewed_seeds_keep_stage_and_outcome_separate(self):
        rows=audit.load_reviews(Path(audit.__file__).with_name("reviews.json"))
        r=audit.combine({},rows)
        self.assertEqual(sum(x["visa"]=="SPOUSAL_IR_CR" for x in r),2)
        self.assertFalse(any(x["stage"]=="PRE_FIRST_INTERVIEW" and x["visa"]=="SPOUSAL_IR_CR" for x in r))
        f21=next(x for x in r if x["visa"]=="SPOUSAL_F21_FAMILY_PREFERENCE")
        self.assertEqual((f21["stage"],f21["outcome"]),("PRE_FIRST_INTERVIEW","SUMMARY_JUDGMENT_FOR_GOVERNMENT"))

    def test_csv_literal(self):
        self.assertEqual(audit.spreadsheet_literal(' =HYPERLINK("x")'),'\' =HYPERLINK("x")')
