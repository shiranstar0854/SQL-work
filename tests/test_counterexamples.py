"""Reviewed mistakes, independent equivalent solutions and isolated replay. No progress writes."""
import copy
import json
import unittest
from unittest.mock import patch

import cloud
import counterexamples as cases
import engine


# Each edit must produce executable SQL and change the meaning of this task.
MISTAKES = {
    "01.10":[
        ("='杭州'","<>'杭州'"),("balance DESC","balance ASC"),
        ("DESC, customer_id","DESC, customer_id DESC"),("city='杭州'","city='杭州' AND balance>0"),
        ("city='杭州'","city='杭州' OR city IS NULL"),("city='杭州'","city='杭州' AND customer_id<=6"),
        ("ORDER BY","GROUP BY name ORDER BY"),("ORDER BY","AND balance<=12800 ORDER BY")],
    "02.07":[
        (">=500",">500"),(">=500",">=499"),(">=500","<=500"),
        ("amount>=500","amount<500 OR amount IS NULL"),("amount>=500","COALESCE(amount,500)>=500"),
        ("amount>=500","amount>=500 AND amount<1000"),("ORDER BY","WHERE amount>0 ORDER BY"),
        ("amount>=500","amount>=500 AND status='已付'")],
    "03.06":[
        ("SUM(amount)","SUM(DISTINCT amount)"),("SUM(amount)","MAX(amount)"),
        ("GROUP BY customer_id","GROUP BY customer_id,strftime('%Y',day)"),
        ("GROUP BY customer_id","GROUP BY customer_id,day"),
        ("GROUP BY","AND amount>0 GROUP BY"),("GROUP BY","AND amount>=100 GROUP BY"),
        ("status='已付'","status<>'取消'"),("GROUP BY","AND id<=108 GROUP BY")],
    "04.08":[
        ("NOT EXISTS","EXISTS"),("NOT EXISTS(SELECT 1 FROM orders o WHERE o.customer_id=c.customer_id)",
         "customer_id NOT IN (SELECT customer_id FROM orders)"),
        ("NOT EXISTS(SELECT 1 FROM orders o WHERE o.customer_id=c.customer_id)",
         "(SELECT COUNT(o.amount) FROM orders o WHERE o.customer_id=c.customer_id)=0"),
        ("o.customer_id=c.customer_id","o.customer_id=c.customer_id AND o.status IS NOT '取消'"),
        ("o.customer_id=c.customer_id","o.customer_id=c.customer_id AND o.amount IS NOT 0"),
        ("o.customer_id=c.customer_id","o.customer_id=c.customer_id AND o.status='已付'"),
        ("ORDER BY","AND customer_id<=6 ORDER BY"),("ORDER BY","GROUP BY name ORDER BY")],
    "05.07":[
        ("EXCEPT","INTERSECT"),("EXCEPT","UNION"),("EXCEPT","UNION ALL"),
        ("id FROM books EXCEPT SELECT id FROM bank","id FROM bank EXCEPT SELECT id FROM books"),
        ("SELECT id FROM books EXCEPT SELECT id FROM bank","SELECT id FROM books WHERE amount NOT IN (SELECT amount FROM bank)"),
        ("books EXCEPT","books WHERE amount IS NOT NULL EXCEPT"),
        ("books EXCEPT","books WHERE id>0 EXCEPT"),("bank ORDER","bank WHERE amount IS NOT NULL ORDER")],
    "06.07":[
        ("ORDER BY day,id","ORDER BY id"),("ORDER BY day,id","ORDER BY day DESC,id"),
        ("day,id","day,id DESC"),("day,id","day,amount"),("day,id","day,amount DESC"),
        ("ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY day,id)",
         "RANK() OVER (PARTITION BY customer_id ORDER BY day)"),
        ("PARTITION BY customer_id","PARTITION BY customer_id,strftime('%Y',day)"),
        ("PARTITION BY customer_id ","")],
    "12.05":[
        ("spent>quota","spent>=quota"),("spent>quota","spent>quota AND quota>0"),
        ("spent>quota","spent>quota+1"),("spent>quota","spent>quota AND spent-quota<=1500"),
        ("spent-quota AS","ABS(quota)-spent AS"),("overrun DESC,dept","overrun DESC,dept DESC"),
        ("overrun DESC,dept","spent DESC,dept"),("spent>quota","spent>quota OR spent IS NULL")],
}


def mistakes():
    for key,edits in MISTAKES.items():
        reference = engine.TOPICS[key]["answer"]
        for old,new in edits:
            assert old in reference
            yield key,reference.replace(old,new)


ALTERNATIVES = {
    "01.10":"SELECT customer_id 编号,balance 余额 FROM customers WHERE city IN ('杭州') ORDER BY 2 DESC,1",
    "02.07":"SELECT id,IIF(500<=amount,'大额','普通') level FROM orders ORDER BY 1",
    "03.06":"WITH p AS (SELECT * FROM orders WHERE status='已付') SELECT customer_id,SUM(amount) paid_total FROM p GROUP BY 1 ORDER BY 1",
    "04.08":"SELECT c.customer_id,c.name FROM customers c LEFT JOIN orders o USING(customer_id) WHERE o.id IS NULL ORDER BY 1",
    "05.07":"SELECT b.id FROM books b WHERE NOT EXISTS (SELECT 1 FROM bank k WHERE k.id=b.id) ORDER BY 1",
    "06.07":"SELECT customer_id,id,RANK() OVER (PARTITION BY customer_id ORDER BY day,id) seq FROM orders ORDER BY 1,3",
    "12.05":"SELECT dept,spent-quota overrun FROM budgets WHERE quota<spent ORDER BY 2 DESC,1",
}


class CounterexampleTests(unittest.TestCase):
    def test_executable_mistakes_and_replay(self):
        wrong = list(mistakes())
        self.assertGreaterEqual(len(set(wrong)),50)
        for key,sql in wrong:
            with self.subTest(key=key,sql=sql):
                out = engine.run(key,sql,{},deep=True)
                self.assertEqual(out["verdict"],"found",sql)
                self.assertFalse(out["passed"])
                data = json.loads(json.dumps(out["witness"]["data"]))
                replay = engine.run(key,sql,data)
                self.assertFalse(replay["passed"])
                self.assertTrue(engine.run(key,ALTERNATIVES[key],data)["passed"])

    def test_alternative_solutions_and_limits(self):
        self.assertEqual(set(ALTERNATIVES),cases.SUPPORTED)
        original = copy.deepcopy(engine.TABLES)
        for key,sql in ALTERNATIVES.items():
            with self.subTest(key=key):
                out = engine.run(key,sql,{},deep=True)
                self.assertTrue(out["passed"],out)
                self.assertEqual(out["verdict"],"clear")
                self.assertTrue(5<=len(out["dynamic"])<=15)
                self.assertNotIn("witness",out)
        self.assertEqual(engine.TABLES,original)

    def test_reported_false_positives(self):
        for key,sql in [
            ("03.06",engine.TOPICS["03.06"]["answer"].replace("GROUP BY customer_id","GROUP BY customer_id,strftime('%Y',day)")),
            ("04.08","SELECT c.customer_id,c.name FROM customers c LEFT JOIN orders o ON c.customer_id=o.customer_id GROUP BY c.customer_id,c.name HAVING COUNT(o.amount)=0 ORDER BY c.customer_id")]:
            with self.subTest(key=key):
                out = engine.run(key,sql,{},deep=True)
                self.assertTrue(all(c["passed"] for c in out["checks"]))
                self.assertFalse(out["dynamic"][-1]["passed"])
                witness = out["witness"]
                self.assertEqual(cases.size(witness["data"]),2)
                self.assertTrue(witness["complete"])
                self.assertEqual(out,engine.run(key,sql,{},deep=True))
                self.assertFalse(engine.run(key,sql,witness["data"])["passed"])

    def test_custom_sample_isolated(self):
        changes = {"orders":[[51,3,20,"已付","2026-03-02"],[71,3,20,"已付","2026-03-03"]]}
        before = copy.deepcopy(changes)
        sql = engine.TOPICS["03.06"]["answer"].replace("SUM(amount)","SUM(DISTINCT amount)")
        out = engine.run("03.06",sql,changes,deep=True)
        self.assertEqual(out["witness"]["data"],before)
        self.assertEqual(before,changes)
        self.assertEqual(out["results"],engine.run("03.06",sql,changes)["results"])
        self.assertNotIn("dynamic",engine.run("03.06",sql,changes))
        self.assertNotIn("dynamic",engine.run("07.05",engine.TOPICS["07.05"]["answer"],{},deep=True))

    def test_budget_and_reduction_limit(self):
        with patch.object(cases,"DEEP_SECONDS",0):
            out = engine.run("03.06",ALTERNATIVES["03.06"],{},deep=True)
            self.assertEqual(out["verdict"],"incomplete")
            self.assertFalse(out["passed"])
        with patch.object(cases,"MAX_REDUCTIONS",0):
            sql = ALTERNATIVES["03.06"].replace("SUM(amount)","SUM(DISTINCT amount)")
            out = engine.run("03.06",sql,{},deep=True)
            self.assertFalse(out["witness"]["complete"])
            self.assertFalse(engine.run("03.06",sql,out["witness"]["data"])["passed"])

    def test_query_specific_boundary(self):
        key = "03.06"
        sql = engine.TOPICS[key]["answer"].replace("GROUP BY","AND amount<>731 GROUP BY")
        out = engine.run(key,sql,{},deep=True)
        self.assertFalse(out["passed"])
        self.assertIn("731",out["feedback"])

    def test_use_edited_data_and_preserve_source(self):
        key = "03.06"
        sql = engine.TOPICS[key]["answer"].replace("ORDER BY","HAVING SUM(amount)<>731 ORDER BY")
        changes = {"orders":[[11,8,15,"已付","2026-04-02"],[12,8,731,"已付","2026-04-03"]]}
        original = copy.deepcopy(changes)
        out = engine.run(key,sql,changes,deep=True)
        self.assertTrue(all(c["passed"] for c in out["checks"]))
        self.assertIn("当前样本",out["witness"]["label"])
        self.assertEqual(out["witness"]["data"]["orders"],original["orders"][1:])
        self.assertNotIn("difference",out)
        trial = engine.run(key,sql,out["witness"]["data"],replay=True)
        self.assertEqual(trial["difference"],dict(label="第 1 行",actual=None,expected=(8,731)))
        self.assertEqual(changes,original)

    def test_generated_inputs(self):
        for key in cases.SUPPORTED:
            t = engine.TOPICS[key]
            data = {name:engine.TABLES[name]["rows"] for name in t["tables"]}
            samples = cases.scenarios(key,data,t["answer"],data)
            self.assertLessEqual(len(samples),cases.MAX_CASES)
            for label,sample in samples:
                with self.subTest(key=key,label=label):
                    self.assertNotEqual(sample,data)
                    self.assertTrue(engine.run(key,ALTERNATIVES[key],sample)["passed"])
                    if key=="04.08":
                        ids = {row[0] for row in sample["customers"]}
                        self.assertTrue(all(row[1] is None or row[1] in ids for row in sample["orders"]))

    def test_runtime_error_distinct_from_counterexample(self):
        sql = engine.TOPICS["03.06"]["answer"].replace("SUM(amount)",
            "SUM(CASE WHEN amount=731 THEN abs(-9223372036854775808) ELSE amount END)")
        out = engine.run("03.06",sql,{},deep=True)
        self.assertEqual(out["verdict"],"error")
        self.assertFalse(out["passed"])
        self.assertIn("overflow",out["feedback"])
