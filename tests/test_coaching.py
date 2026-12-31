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
            ("先不要直接讲解，只给一点提示。","hint"),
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

    def test_hint_does_not_reveal_solution_or_value(self):
        for body in self.bodies:
            for text in ("直接改用 SUM(amount)。","结果是 51。","SELECT SUM(amount) FROM orders"):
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
