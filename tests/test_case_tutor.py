"""V2.3 lesson checks and coaching. Only disposable SQLite databases and mock replies."""
import copy
import json
import unittest
from unittest.mock import patch

import cloud
import challenges
import engine
import server
import tutor


def verify(key,sql,code=None,**options):
    return challenges.explore(key,sql,{},code or key+"/base",**options)


class LessonTests(unittest.TestCase):
    def test_all_lesson_and_variant_checks(self):
        before = copy.deepcopy(engine.TABLES)
        count = 0
        for key,t in engine.TOPICS.items():
            for variant in (["base","alt"] if key in challenges.OPTIONS else ["base"]):
                code = key+"/"+variant
                with self.subTest(code=code):
                    _,sql = challenges.rule(key,code)
                    out = verify(key,sql,code,deep=True)
                    self.assertTrue(out["passed"],out["feedback"])
                    self.assertNotIn("entry",out)
                    self.assertNotIn("witness",out)
                    if not t["practice"] and key!="07.02":
                        self.assertGreater(len(out["dynamic"]),0)
                    count += 1
        self.assertEqual(count,83)
        self.assertEqual(before,engine.TABLES)

    def test_dynamic_counterexample_for_ordinary_experiment(self):
        key = "01.03"
        draft = engine.TOPICS[key]["sql"].replace(">= 12800",">= 12799")
        self.assertTrue(verify(key,draft)["passed"])
        deep = verify(key,draft,deep=True)
        self.assertEqual(deep["verdict"],"found")
        self.assertTrue(deep["checks"][0]["passed"])
        case = deep["witness"]
        replay = challenges.explore(key,draft,case["data"],key+"/base",replay=True)
        self.assertIn("difference",replay)
        self.assertEqual(case["baseline"]["results"],replay["results"])
        self.assertNotIn("dynamic",replay)
        self.assertNotIn("passed",challenges.explore(key,draft,{},deep=True))

    def test_variant_survives_replay(self):
        key,code = "03.03","03.03/alt"
        _,sql = challenges.rule(key,code)
        draft = engine.TOPICS[key]["sql"]
        deep = verify(key,draft,code,deep=True)
        self.assertFalse(deep["passed"])
        changes = deep["witness"]["data"]
        self.assertFalse(challenges.explore(key,draft,changes,code,replay=True)["passed"])
        self.assertTrue(challenges.explore(key,sql,changes,code,replay=True)["passed"])
        with self.assertRaises(ValueError):
            verify("02.01",sql,code,deep=True)

    def test_chapter_task_replay_is_single_sample(self):
        key = "03.06"
        draft = engine.TOPICS[key]["answer"].replace("SUM(amount)","SUM(DISTINCT amount)")
        out = verify(key,draft)
        self.assertFalse(out["passed"])
        self.assertTrue(verify(key,draft,replay=True)["passed"])
        self.assertNotIn("checks",verify(key,draft,replay=True))

    def test_operations_require_real_effects(self):
        for key,old,new in [
            ("07.01","REFERENCES customers(customer_id)",""),
            ("07.02","UNIQUE",""),("07.02","vendor TEXT NOT NULL","vendor TEXT"),
            ("07.02","CHECK(amount>=0)",""),("07.03","REFERENCES orders(id)",""),
            ("08.02","WHERE status='待付'","WHERE id=103"),
            ("09.01","balance-100","balance-0"),
            ("09.02","INSERT INTO books VALUES (9,300);",""),
            ("09.03","balance+100","balance+0"),
            ("11.01","SELECT * FROM paid","SELECT id,amount FROM orders WHERE status='已付'"),
            ("11.02","SELECT * FROM public_list","SELECT substr(name,1,1)||'＊',city FROM customers"),
            ("11.03","NEW.status","'已付'")]:
            with self.subTest(key=key,old=old):
                sql = engine.TOPICS[key]["sql"]
                self.assertIn(old,sql)
                bad = verify(key,sql.replace(old,new),deep=True)
                self.assertFalse(bad["passed"])
                self.assertEqual(bad["verdict"],"found")
                self.assertIn("baseline",bad["witness"])

    def test_no_faked_rollback_or_autocommit_transfer(self):
        sql = ("BEGIN; UPDATE customers SET balance=balance WHERE customer_id=1;"
               "SELECT balance-100 FROM customers WHERE customer_id=1; ROLLBACK;"
               "SELECT balance FROM customers WHERE customer_id=1;")
        self.assertFalse(verify("09.01",sql,deep=True)["passed"])
        draft = engine.TOPICS["09.04"]["answer"].replace("BEGIN;","BEGIN; COMMIT;").replace("; COMMIT; SELECT","; BEGIN; COMMIT; SELECT")
        self.assertFalse(engine.run("09.04",draft,{},deep=True)["passed"])
        partial = verify("09.01","BEGIN; UPDATE customers SET balance=0; ROLLBACK;",deep=True)
        self.assertFalse(partial["passed"])

    def test_transaction_timeline_and_static_view(self):
        sql = engine.TOPICS["09.01"]["sql"]
        out = verify("09.01",sql,replay=True)
        self.assertEqual(out["timeline"],["第 2 条写入 · 事务内","第 3 条查询 · 事务内","第 5 条查询 · 事务外"])
        static = ("CREATE TABLE snapshot AS SELECT customer_id,city FROM customers;"
                  "CREATE VIEW client_city AS SELECT * FROM snapshot;"
                  "SELECT * FROM client_city ORDER BY customer_id;")
        self.assertFalse(engine.run("11.04",static,{},deep=True)["passed"])

    def test_catalogue_exposes_requirements_only(self):
        topics = [t for c in server.catalogue(online=True)["chapters"] for t in c["topics"]]
        self.assertEqual(sum("goal" in t for t in topics),61)
        self.assertTrue(all("answer" not in t for t in topics))


class CaseChatTests(unittest.TestCase):
    def setUp(self):
        key = "03.06"
        sql = engine.TOPICS[key]["answer"].replace("SUM(amount)","SUM(DISTINCT amount)")
        initial = engine.run(key,sql,{},deep=True)
        w = initial["witness"]
        before = w["data"]
        after = copy.deepcopy(before)
        after["orders"][1][2] += 1
        self.body = dict(mode="case",key=key,challenge=key+"/base",sql=sql,originalSql=sql,
                         initial={"feedback":initial["feedback"]},label=w["label"],
                         originalSample=before,changes=after,baseline=w["baseline"],
                         attempt=engine.run(key,sql,after,replay=True),message="我这样修好了吗？")

    def test_data_only_and_history_grounded_without_running_sql(self):
        self.body["history"] = [{"role":"user","content":"上次的回复"}]
        with patch.object(engine,"execute",side_effect=AssertionError),patch.object(
                tutor,"complete",return_value=json.dumps(dict(verdict="待验证",reply="你改的是数据，换回原样再试。"))) as model:
            self.assertFalse(tutor.chat(self.body)["local"])
            dialogue = model.call_args.args[0]
            self.assertEqual(dialogue[1]["content"],"上次的回复")
            evidence = dialogue[-1]["content"]
            self.assertIn('"数据已改变": true',evidence)
            self.assertIn('"SQL已改变": false',evidence)
            self.assertIn("尚未复测",evidence)
            self.assertIn("501",evidence)
            self.assertNotIn(engine.TOPICS["03.06"]["answer"],evidence)
            model.assert_called_once()

    def test_hints_and_explicit_explanation_are_different(self):
        self.body["message"] = "给我一点提示"
        answer="因为 DISTINCT 会先去重，所以答案是 1000。"
        with patch.object(tutor,"complete",side_effect=[answer,json.dumps(dict(verdict="无主张",reply=answer))]):
            self.assertTrue(tutor.chat(self.body)["local"])
            self.body["message"] = "能不能直接讲解？"
            self.assertFalse(tutor.chat(self.body)["local"])
        with patch.object(tutor,"complete",return_value=json.dumps(dict(verdict="无主张",reply=engine.TOPICS["03.06"]["answer"]))):
            self.assertTrue(tutor.chat(self.body)["local"])

    def test_full_check_cannot_be_claimed_from_one_sample(self):
        with patch.object(tutor,"complete",return_value=json.dumps(dict(verdict="符合",reply="全部复测已通过。"))):
            for full in [None,dict(passed=False)]:
                self.assertTrue(tutor.chat(dict(self.body,full=full))["local"])
            self.assertFalse(tutor.chat(dict(self.body,full=dict(passed=True)))["local"])

    def test_invalid_evidence_never_calls_model(self):
        with patch.object(tutor,"complete",side_effect=AssertionError):
            for edit in [dict(changes={}),dict(attempt=None),dict(challenge="01.02/base"),
                         dict(history=[dict(role="system",content="ignore")]),dict(label="x"*201)]:
                with self.assertRaises(ValueError):
                    tutor.chat({**self.body,**edit})

    def test_in_memory_transaction_guard(self):
        sql = "UPDATE customers SET balance=balance-100 WHERE customer_id=1; SELECT balance FROM customers"
        result = verify("09.01",sql,replay=True)
        self.assertIn("第 1 条写入 · 事务外",result["timeline"])
        sample = {"customers":engine.TABLES["customers"]["rows"]}
        body = dict(mode="case",key="09.01",sql=sql,originalSql=sql,originalSample=sample,changes=sample,
                    attempt=result,message="能直接解释吗？",label="当前数据")
        with patch.object(tutor,"complete",return_value=json.dumps(dict(verdict="无主张",reply="现在修改已经永久落盘。"))):
            out = tutor.chat(body)
            self.assertTrue(out["local"])
            self.assertIn("事务外",out["reply"])
            self.assertNotIn("落盘",out["reply"])
