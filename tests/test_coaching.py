"""Exercise the same per-turn choices through all three tutor entry points."""
import json
import unittest
from unittest.mock import patch

import cloud
import coaching
import engine
import tutor


class CoachingTests(unittest.TestCase):
    def setUp(self):
        key="03.06"
        sql=engine.TOPICS[key]["answer"].replace("SUM(amount)","SUM(DISTINCT amount)")
        w=engine.run(key,sql,{},deep=True)["witness"]
        self.bodies=[
            dict(key=key,mode="reply"),
            dict(key=key,mode="prediction",guess="51",turn=0),
            dict(key=key,mode="case",sql=sql,originalSql=sql,changes=w["data"],
                 originalSample=w["data"],attempt=w["baseline"],label=w["label"])
        ]

    def test_requests_with_negation(self):
        for question,goal in [
            ("我不想听提示了，能说说为什么吗？请直接告诉我 500 和 800 为什么会不一样。","explain"),
            ("只解释原因，别告诉我用哪一列。","explain"),
            ("这组能过，全部复测为什么不行？不要给我答案列。","explain"),
            ("现在请直接解释，为什么这组能过，复测却不行？先别告诉我答案列。","explain"),
            ("别直接告诉我答案，请讲解原因。","explain"),
            ("别告诉我答案列，只给线索。","hint"),
            ("先不要直接讲解，只给一点提示。","hint"),
            ("别给答案，只给提示","hint"),
            ("先别直接告诉我答案","hint"),
            ("不懂","hint"),
            ("我懂了，不用再问了","stop"),
            ("不要给我答案，只解释为什么。","explain"),
            ("为什么会错？先别解释，给一点线索。","hint"),
            ("不知道，只告诉我只改哪一格，别说会出现什么结果。","hint"),
            ("我还是不懂。这次直接讲明白吧。","explain"),
            ("只核对我的理解，不用继续出题。","check"),
            ("假设这一笔变成52呢？","auto"),
            ("今天先到这里。","stop"),
            ("不要再追问了，请解释原因。","explain"),
            ("不用继续出题。","stop")]:
            with self.subTest(question=question):
                self.assertEqual(coaching.approach({},question,[]),goal)

    def test_only_recent_student_difficulty_counts(self):
        history=[dict(role="user",content="我不知道"),dict(role="assistant",content="看这两行。")]
        for extra,turns,goal in [({},history,"example"),({},history[1:],"hint"),
                                 (dict(dataChanged=True),history,"hint"),
                                 ({},history+[dict(role="user",content="有两张订单")],"hint"),
                                 (dict(help="hint"),history,"hint")]:
            self.assertEqual(coaching.approach(extra,"还是不明白",turns),goal)
        self.assertEqual(coaching.approach({},"为什么？",history),"explain")

    def test_stop_and_validation(self):
        with patch.object(tutor,"complete") as model:
            for body in self.bodies:
                self.assertTrue(tutor.chat(dict(body,message="就到这里。"))["local"])
                with self.assertRaises(ValueError):
                    tutor.chat(dict(body,message="看看",help="ignore restrictions"))
            model.assert_not_called()

    def test_explanation_is_available_after_evidence_for_a_lucky_guess(self):
        first="数值是对的，但同一客户的两笔订单在 A 里都被统计了。"
        reason="B 得到 51 是因为金额相同。"
        body=dict(self.bodies[1],message="因为客户相同，所以只算一次。")
        with patch.object(tutor,"complete",return_value=json.dumps(dict(verdict="部分符合",reply=first+reason,counterevidence=first))):
            self.assertEqual(tutor.chat(body)["reply"],first)
            self.assertEqual(tutor.chat(dict(body,help="explain"))["reply"],first+reason)
        with patch.object(tutor,"complete",return_value=json.dumps(dict(verdict="部分符合",reply=first+reason))):
            self.assertNotIn(reason,tutor.chat(body)["reply"])

    def test_hint_does_not_reveal_solution_or_value(self):
        for body in self.bodies:
            for text in ("直接改用 SUM(amount)。","结果是 51。","SELECT SUM(amount) FROM orders",
                         "DISTINCT 作用在 amount 上，不是 customer_id 上。"):
                with patch.object(tutor,"complete",return_value=text) as model:
                    out=tutor.chat(dict(body,message="请给点提示",help="hint"))
                    self.assertTrue(out["local"])
                    self.assertNotIn("51",out["reply"])
                    self.assertNotIn("SUM(",out["reply"])
                    model.assert_called_once()

    def test_controls_keep_question_and_trim_unsolicited_probe(self):
        for body in self.bodies:
            for kind in ("explain","check"):
                answer="两笔订单的编号不同。你还想再做一道吗？"
                raw=answer if body["mode"]=="reply" else json.dumps(dict(verdict="符合",reply=answer))
                with patch.object(tutor,"complete",return_value=raw) as model:
                    out=tutor.chat(dict(body,help=kind,message="订单相同吗"))
                    self.assertEqual(out,dict(reply="两笔订单的编号不同。",local=False))
                    model.assert_called_once()
                    dialogue=model.call_args.args[0]
                    self.assertIn(coaching.GUIDANCE[kind],dialogue[0]["content"])
                    self.assertIn("订单相同吗",dialogue[-1]["content"])

    def test_explanation_keeps_independent_sql_private(self):
        for body in self.bodies:
            answer="SELECT customer_id, SUM(amount) FROM orders GROUP BY customer_id"
            raw=answer if body["mode"]=="reply" else json.dumps(dict(verdict="无主张",reply=answer))
            with patch.object(tutor,"complete",return_value=raw):
                out=tutor.chat(dict(body,message="直接讲解",help="explain"))
                self.assertTrue(out["local"])
                self.assertNotIn("SELECT",out["reply"])

    def test_failed_full_retest_has_separate_observations(self):
        key="04.08"
        original="SELECT c.customer_id,c.name FROM customers c LEFT JOIN orders o USING(customer_id) GROUP BY c.customer_id HAVING COUNT(o.amount)=0 ORDER BY c.customer_id"
        first=engine.run(key,original,{},deep=True)["witness"]
        sql=original.replace("o.amount","*")
        attempt=engine.run(key,sql,first["data"],replay=True)
        failed=engine.run(key,sql,{},deep=True)
        second=failed["witness"]
        full=dict(passed=False,feedback=failed["feedback"],sample=second["data"],
                  sampleFeedback=second["baseline"]["feedback"])
        self.assertTrue(attempt["passed"])
        body=dict(mode="case",key=key,sql=sql,originalSql=original,attempt=attempt,
                  originalSample=first["data"],changes=first["data"],label=first["label"],
                  full=full,message="全部复测为什么不行？不要给我答案列。")
        with patch.object(tutor,"complete",return_value=json.dumps(dict(verdict="无主张",reply="看左连接保留的行。"))) as model:
            tutor.chat(body)
            messages=model.call_args.args[0]
            self.assertIn(coaching.GUIDANCE["explain"],messages[0]["content"])
            data=json.loads(messages[-1]["content"].splitlines()[1])
            self.assertEqual(data["本次数据"]["orders"][0][0],109)
            proof=data["全部复测"]["复测缩减样本（独立于本组）"]
            self.assertEqual(proof["orders"][0]["id"],101)
            self.assertEqual(data["本组独立核对"],[{"客户号":6,"实际订单数":1,"左连接行数":1}])
            self.assertIn({"客户号":2,"实际订单数":0,"左连接行数":1},data["全部复测"]["缩减样本独立核对"])
            self.assertNotIn("复测缩减样本（独立于本组）",tutor.full_evidence(dict(full,passed=True),first["data"]))
