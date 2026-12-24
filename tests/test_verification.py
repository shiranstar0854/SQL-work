"""Regression cases for the disposable SQLite lab. No progress writes or AI calls."""
import copy
import unittest
import cloud
import checks
import engine


class VerificationTests(unittest.TestCase):
    def test_reference_and_isolation(self):
        seed = copy.deepcopy(engine.TABLES)
        topics = {k for k,t in engine.TOPICS.items() if t["practice"]}
        self.assertEqual(topics,set(checks.CASES))
        for key in topics:
            with self.subTest(key=key):
                sql = engine.TOPICS[key]["answer"]
                current = engine.run(key,sql,{})
                deep = engine.run(key,sql,{},deep=True)
                self.assertTrue(deep["passed"],deep)
                self.assertNotIn("checks",current)
                self.assertEqual(deep["results"],current["results"])
                self.assertEqual(len(deep["checks"]),3)
                self.assertTrue(all(c["passed"] for c in deep["checks"]))
        self.assertEqual(seed,engine.TABLES)

    def test_accidental_matches(self):
        for key,source,wrong,case in [
            ("03.06","SUM(amount)","SUM(DISTINCT amount)","同一客户两笔同额"),
            ("06.07","ORDER BY day,id","ORDER BY id","日期与编号逆序"),
            ("07.05","amount>=0","amount>0","零金额"),
            ("07.05","amount>=0","amount<>-1","其他负金额"),
            ("08.05","WHERE id=101","WHERE amount=100","同额的其他订单"),
            ("09.04","balance-200","12600","转出方余额改变"),
            ("10.05","status='已付'","id IN (101,102,105,107,108)","新增已付订单")]:
            with self.subTest(key=key,case=case):
                sql = engine.TOPICS[key]["answer"].replace(source,wrong)
                self.assertTrue(engine.run(key,sql,{})["passed"])
                deep = engine.run(key,sql,{},deep=True)
                self.assertFalse(deep["passed"])
                self.assertIn(case,deep["feedback"])

    def test_alt_sql_and_edited_sample(self):
        sql = ("SELECT c.customer_id,c.name FROM customers c LEFT JOIN orders o "
               "ON c.customer_id=o.customer_id WHERE o.id IS NULL ORDER BY c.customer_id")
        data = {"orders":[[111,1,9,"取消","2026-12-12"]]}
        before = copy.deepcopy(data)
        result = engine.run("04.08",sql,data,deep=True)
        self.assertTrue(result["passed"])
        self.assertEqual(len(result["results"][0]["rows"]),5)
        self.assertEqual(data,before)

    def test_feedback(self):
        target = dict(columns=["id","v"],rows=[(1,2),(2,3)])
        for actual,clue in [({"rows":[(2,3),(1,2)]},"顺序"),
                            ({"rows":[(1,2),(1,2),(2,3)]},"重复"),
                            ({"rows":[(1,8),(2,3)]},"「v」"),
                            ({"columns":["v","id"]},"第 1 列")]:
            self.assertIn(clue,checks.difference({**target,**actual},target))
        self.assertFalse(checks.difference({**target,"rows":[(2,3),(1,2)]},target,ordered=False))
