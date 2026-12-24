"""Regression cases for the disposable SQLite lab. No progress writes or AI calls."""
import copy
from email.message import Message
from io import BytesIO
import json
import unittest
from unittest.mock import patch
import cloud
import server
import checks
import engine
import challenges
import inquiry
import tutor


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

    def test_save_rechecks_without_writing_failed_work(self):
        sql = engine.TOPICS["03.06"]["answer"]
        request = object.__new__(server.Handler)
        request.path = "/api/save"
        request.headers = Message()
        request.headers["Origin"] = server.BASE
        request.headers["Host"] = server.HOST
        request.headers["Content-Type"] = "application/json"
        responses = []
        request.send = responses.append
        def submit(query):
            body = json.dumps(dict(key="03.06",sql=query,deep=False)).encode()
            request.headers["Content-Length"] = str(len(body))
            request.rfile = BytesIO(body)
            try:
                request.do_POST()
                return responses.pop()
            finally:
                del request.headers["Content-Length"]
        with patch.object(server,"save",return_value={"key":"03.06"}) as write:
            failed = submit(sql.replace("SUM(amount)","SUM(DISTINCT amount)"))
            self.assertFalse(failed["passed"])
            self.assertNotIn("entry",failed)
            missed = submit(sql.replace("GROUP BY customer_id","GROUP BY customer_id,strftime('%Y',day)"))
            self.assertEqual(missed["verdict"],"found")
            self.assertNotIn("entry",missed)
            with patch.object(engine.examples,"DEEP_SECONDS",0):
                timed = submit(sql)
                self.assertEqual(timed["verdict"],"incomplete")
                self.assertNotIn("entry",timed)
            write.assert_not_called()
            self.assertTrue(submit(sql)["passed"])
            write.assert_called_once()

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


class ChallengeTests(unittest.TestCase):
    def test_all_lessons_have_checked_output(self):
        for key in engine.TOPICS:
            for variant in (("base","alt") if key in challenges.OPTIONS else ("base",)):
                with self.subTest(key=key,variant=variant):
                    code = key+"/"+variant
                    goal,sql = challenges.rule(key,code)
                    self.assertTrue(goal)
                    check = challenges.explore(key,sql,{},code)
                    self.assertTrue(check["passed"],check["feedback"])
                    bad = challenges.explore(key,"SELECT -99999",{},code)
                    self.assertFalse(bad["passed"])
                    self.assertNotIn("entry",check)

    def test_matching_literals_cannot_replace_database_operations(self):
        for key,sql in [("07.02","SELECT 'F01','远山',0"),
                        ("09.01","SELECT 12700; SELECT 12800")]:
            with self.subTest(key=key):
                out = challenges.explore(key,sql,{},key+"/base")
                self.assertFalse(out["passed"])
                self.assertIn("缺少要求的数据库操作",out["feedback"])

    def test_free_run_and_stale_or_unknown_rules(self):
        self.assertNotIn("passed",challenges.explore("02.01","SELECT 1",{}))
        for invalid in ("01.08/base","SELECT * FROM invoices","02.01/other"):
            with self.assertRaises(ValueError):
                challenges.explore("02.01","SELECT 1",{},invalid)
        first = challenges.prepare("03.03",{},None)
        second = challenges.prepare("03.03",{},first["id"])
        self.assertNotEqual(first,second)
        self.assertEqual(set(second),{"id","goal"})

    def test_untrusted_suggestions_only_supply_text(self):
        for reply in ["请查询 mystery_table？","请看金额 999999 的发票？","SELECT vendor FROM invoices"]:
            with patch.object(tutor,"complete",return_value=reply) as call:
                out = tutor.chat(dict(mode="new",key="02.01"))
                self.assertTrue(out["local"])
                self.assertNotIn(reply,out["reply"])
                self.assertIn(out["challenge"]["goal"],call.call_args.args[0][-1]["content"])
                call.assert_called_once()

    def test_new_table_prompt_omits_unrelated_invoice_samples(self):
        for key in tutor.NEW_TABLE_TASKS:
            with patch.object(tutor,"complete",return_value="请查询 mystery_table？") as model:
                response = tutor.chat(dict(key=key,mode="new"))
                prompt = model.call_args.args[0][-1]["content"]
                self.assertIn(response["challenge"]["goal"],prompt)
                self.assertNotIn("华为",prompt)
                self.assertNotIn("华为",response["reply"])

    def test_do_not_invent_counts_from_known_numbers(self):
        for key,wrong in [("04.02","客户号1和4各只有两笔订单，怎么统计？"),
                          ("03.03","杭州的三个账户该怎么统计？"),
                          ("07.02","金额为空时如何拒绝？")]:
            with patch.object(tutor,"complete",return_value=wrong):
                response = tutor.chat(dict(key=key,mode="new"))
                self.assertTrue(response["local"])
                self.assertNotEqual(response["reply"],wrong)
        with patch.object(tutor,"complete",return_value="客户号 4 的订单数怎么核对？"):
            edited = {"customers":[[29,"甲","杭州","湖滨",300]]}
            response = tutor.chat(dict(key="04.02",mode="new",changes=edited))
            self.assertIn("29",response["reply"])

    def test_vendor_and_amount_must_match(self):
        key = "02.01"
        probe = inquiry.contrast(key,{})
        sql = engine.TOPICS[key]["sql"]
        group = dict(columns=["vendor","amount","a","b"],firstRows=[])
        def caution():
            return tutor.run_evidence(key,sql,json.dumps({"lastResults":[group]}),probe)
        for values in [["华为",8500,25,25.5],["联想",12000,25,25.5],["联想",8500,25,25]]:
            group["firstRows"] = [values]
            self.assertTrue(caution())
        group["focusRow"] = ["联想",8500,25,25.5]
        self.assertFalse(caution())
        group.clear()
        group.update(firstRows=[[25,25.5]])
        self.assertTrue(caution())
