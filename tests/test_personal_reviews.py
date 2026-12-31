"""Personal review tasks run independently from saved progress."""
import copy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import cloud
import challenges
import engine
import reviews
import server


def request(key,step="retry",focus=None,turn=0,variant="base"):
    return dict(key=key,challenge=key+"/"+variant,focus=focus or reviews.classify(key),
                review=step,turn=turn)


class ReviewTests(unittest.TestCase):
    def test_all_tasks_and_transfers(self):
        original = copy.deepcopy(engine.TABLES)
        total = 0
        for key,t in engine.TOPICS.items():
            for variant in (["base","alt"] if key in challenges.OPTIONS else ["base"]):
                total += 1
                for step in ["retry","transfer"]:
                    with self.subTest(key=key,variant=variant,step=step):
                        req = request(key,step,variant=variant)
                        prompt = reviews.review(req)
                        self.assertEqual(set(prompt),{"goal","sample"})
                        if step=="retry":
                            goal,sql = challenges.rule(key,req["challenge"])
                            self.assertEqual(prompt["goal"],goal)
                        elif key in reviews.PARTNERS:
                            other = reviews.PARTNERS[key]
                            sql = challenges.rule(other,other+"/base")[1]
                        else:
                            sql = reviews.transfer(req["focus"],0,t["tables"])[2]
                        self.assertTrue(reviews.review(dict(req,sql=sql))["passed"])
        self.assertEqual(total,83)
        self.assertEqual(engine.TABLES,original)

    def test_revised_fixture_requires_new_evidence(self):
        for key in ("03.06","04.08","03.03","01.10","01.01","02.07","06.07"):
            req = request(key,turn=1)
            self.assertNotEqual(reviews.review(req)["sample"],reviews.review(dict(req,turn=2))["sample"])
            sql = challenges.rule(key,req["challenge"])[1]
            self.assertTrue(reviews.review(dict(req,sql=sql))["passed"])

    def test_different_evidence_same_lesson(self):
        key = "03.06"
        good = "SELECT customer_id,SUM(amount) AS paid_total FROM orders WHERE status='已付' GROUP BY customer_id ORDER BY customer_id"
        for focus,bad in [("sum",good.replace("SUM(amount)","SUM(DISTINCT amount)")),
                          ("group",good.replace("GROUP BY customer_id","GROUP BY customer_id,strftime('%Y',day)")),
                          ("alias",good.replace("paid_total","total")),
                          ("order",good+" DESC")]:
            with self.subTest(focus=focus):
                output = engine.run(key,bad,{},deep=True)
                self.assertEqual(reviews.record(key,output),focus)
                req = request(key,focus=focus)
                self.assertFalse(reviews.review(dict(req,sql=bad))["passed"])
                self.assertTrue(reviews.review(dict(req,sql=good))["passed"])

    def test_focus_changes_retry_and_transfer(self):
        for step in ("retry","transfer"):
            a,b = [reviews.review(request("03.06",step,focus)) for focus in ("sum","group")]
            self.assertNotEqual(a["sample"],b["sample"])
        self.assertIn("ledger",reviews.review(request("03.06","transfer","sum"))["sample"])
        self.assertIn("events",reviews.review(request("03.06","transfer","group"))["sample"])

    def test_focus_follows_actual_mismatch_and_lesson(self):
        for key,old,new,focus in [
            ("01.06","城%","%北%","pattern"),
            ("05.06","depth+1","depth+2","hierarchy"),
            ("05.06","ORDER BY depth,id","ORDER BY id DESC","order"),
            ("11.03","NEW.status","'已付'","trigger"),
            ("03.03","SUM(balance)","MAX(balance)","sum")]:
            with self.subTest(key=key,focus=focus):
                sql=engine.TOPICS[key]["sql"].replace(old,new)
                out=challenges.explore(key,sql,{},key+"/base",deep=True)
                self.assertEqual(reviews.record(key,out),focus)

    def test_focused_transfers_require_real_behavior(self):
        for key,old,new in [("01.06","海%","%海%"),("05.06","t.d+1","t.d+2"),
                            ("11.03","NEW.amount","OLD.amount+5"),
                            ("11.03","CREATE TRIGGER","DELETE FROM bank WHERE id=3; CREATE TRIGGER")]:
            req=request(key,"transfer")
            sql=reviews.transfer(req["focus"],0,engine.TOPICS[key]["tables"])[2]
            self.assertFalse(reviews.review(dict(req,sql=sql.replace(old,new)))["passed"])
        self.assertFalse(reviews.review(dict(request("11.03","transfer"),sql="SELECT 1,31,36"))["passed"])

    def test_control_catches_hardcoded_result(self):
        req = request("03.06","transfer","sum")
        out = reviews.review(dict(req,sql="SELECT 'A',62 UNION ALL SELECT 'B',33"))
        self.assertFalse(out["passed"])
        self.assertIn("补充样本",out["feedback"])
        self.assertIn("ledger",out["sample"])
        with self.assertRaises(ValueError):
            reviews.review(dict(req,sql="DELETE FROM ledger; SELECT 1"))

    def test_unmatched_record_with_missing_amount(self):
        req = request("04.08","transfer")
        good = "SELECT id FROM bank EXCEPT SELECT id FROM books ORDER BY id"
        bad = "SELECT bank.id FROM bank LEFT JOIN books USING(id) WHERE books.amount IS NULL ORDER BY 1"
        self.assertFalse(reviews.review(dict(req,sql=bad))["passed"])
        self.assertTrue(reviews.review(dict(req,sql=good))["passed"])

    def test_transfer_counterexamples_and_equivalent_queries(self):
        for key,bad,good in [
            ("03.03","SELECT customer_id,MAX(amount)*COUNT(*) FROM orders WHERE status='已付' GROUP BY customer_id ORDER BY 1",
             "SELECT customer_id,TOTAL(amount) FROM orders WHERE status='已付' GROUP BY customer_id ORDER BY 1"),
            ("02.03","SELECT DISTINCT user_id FROM events WHERE action='登录' AND day LIKE '2026-%' ORDER BY 1",
             "SELECT user_id FROM events WHERE action='登录' AND day>='2026-12-01' AND day<'2027-01-01' GROUP BY user_id ORDER BY 1"),
            ("05.07","SELECT customer_id FROM customers WHERE customer_id NOT IN (SELECT customer_id FROM orders) ORDER BY 1",
             "SELECT c.customer_id FROM customers c LEFT JOIN orders o USING(customer_id) WHERE o.id IS NULL ORDER BY 1")]:
            for turn in range(8):
                with self.subTest(key=key,turn=turn):
                    req=request(key,"transfer",turn=turn)
                    rejected=reviews.review(dict(req,sql=bad))
                    self.assertFalse(rejected["passed"])
                    self.assertIn("补充样本",rejected["feedback"])
                    self.assertTrue(reviews.review(dict(req,sql=good))["passed"])
        filtered="SELECT customer_id FROM customers WHERE customer_id NOT IN (SELECT customer_id FROM orders WHERE customer_id IS NOT NULL) ORDER BY 1"
        self.assertTrue(reviews.review(dict(request("05.07","transfer"),sql=filtered))["passed"])

    def test_no_progress_from_incomplete_or_free_run(self):
        for verdict in ("incomplete","error"):
            self.assertIsNone(reviews.record("03.06",dict(checks=[{}],passed=False,verdict=verdict)))
        self.assertIsNone(reviews.record("03.06",dict(passed=False)))
        self.assertIsNone(reviews.record("03.06",dict(passed=True,checks=[{}])))

    def test_explanation_needs_a_correct_reason(self):
        for key in engine.TOPICS:
            req=request(key,"explain")
            prompt=reviews.review(req)
            self.assertEqual(set(prompt),{"question","choices"})
            self.assertEqual(sum(reviews.review(dict(req,choice=i))["passed"] for i in range(3)),1)

    def test_task_and_control_integrity(self):
        for changes in [dict(challenge="03.03/alt"),dict(turn=-1),dict(turn=True),
                        dict(focus="transaction"),dict(review="other"),dict(review="explain",choice=True)]:
            with self.assertRaises(ValueError):
                reviews.review(dict(request("03.06"),**changes))

    def test_legacy_local_only(self):
        with TemporaryDirectory() as tmp:
            log=Path(tmp)/"test.md"
            log.write_text("| 2026-01-01 · 01.01 | PRIVATE | 复核通过 |\n| 2026-01-02 · 01.02 | PRIVATE | 待复测 |",encoding="utf8")
            old=reviews.legacy(log)
            self.assertEqual([r["resolved"] for r in old],[True,False])
            self.assertNotIn("PRIVATE",json.dumps(old))
        self.assertNotIn("previousMistakes",server.catalogue(online=True))
