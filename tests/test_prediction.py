"""Exercise real SQLite, with a stub only for outbound tutoring calls."""
import copy
import json
import unittest
from unittest.mock import patch

import cloud
import engine
import predictions
import reviews
import tutor


def run(key,turn=0,**extra):
    return predictions.prediction(dict(key=key,turn=turn,**extra))


class PredictionTests(unittest.TestCase):
    def test_all_topics_in_both_directions(self):
        source=copy.deepcopy(engine.TABLES)
        self.assertEqual(set(predictions.scenarios(51)),set(engine.TOPICS))
        for key in engine.TOPICS:
            for turn in range(4):
                with self.subTest(key=key,turn=turn):
                    first=run(key,turn)
                    self.assertNotIn("b",first)
                    self.assertNotIn("matched",first)
                    self.assertNotEqual(first["parts"][1],first["parts"][2])
                    observed=run(key,turn,guess="0")
                    self.assertEqual(first["a"],observed["a"])
                    self.assertTrue(run(key,turn,guess=str(observed["b"]["value"]))["matched"])
                    self.assertFalse(run(key,turn,guess="-9999")["matched"])
        self.assertEqual(engine.TABLES,source)

    def test_no_early_execution_of_b(self):
        with patch.object(predictions,"execute",wraps=engine.execute) as db:
            first=run("09.01")
            self.assertEqual(db.call_count,1)
            self.assertIn("ROLLBACK",db.call_args.args[1])
        self.assertEqual(first["a"]["value"],51)
        self.assertTrue(run("09.01",guess="41")["matched"])

    def test_focus_from_review(self):
        for key in engine.TOPICS:
            run(key,focus=reviews.classify(key))
        self.assertTrue(run("03.06",focus="sum",guess="51")["matched"])
        self.assertTrue(run("03.06",focus="group",guess="3")["matched"])
        self.assertTrue(run("03.06",focus="alias",guess="含税价")["matched"])
        self.assertTrue(run("03.06",focus="order",guess="2")["matched"])
        with self.assertRaises(ValueError):
            run("03.06",focus="transaction")

    def test_monetary_precision_and_text(self):
        self.assertTrue(run("02.01",guess="25.500")["matched"])
        self.assertFalse(run("02.01",guess="25")["matched"])
        self.assertTrue(run("01.02",guess=" 含税价 ")["matched"])
        for invalid in ["","nan","Infinity","25元",True,None,"3"*41]:
            with self.assertRaises(ValueError):
                run("02.01",guess=invalid)
        for value in [True,-1,1.5,100001]:
            with self.assertRaises(ValueError):
                run("02.01",turn=value)

    def test_null_amount_is_not_missing_status(self):
        example=run("03.02",guess="102")
        self.assertTrue(example["matched"])
        self.assertEqual([r["id"] for r in example["a"]["filtered"]],[11,12])
        self.assertEqual([r["id"] for r in example["b"]["filtered"]],[11,12,14])
        self.assertIsNone(example["b"]["filtered"][-1]["amount"])
        self.assertEqual(example["a"]["value"],example["b"]["value"])

    def test_observe_real_sql_in_isolation(self):
        for key,a,b in [("04.08",2,1),("07.02",0,1),("08.05",1,2),("09.02",5,0),
                        ("11.03",51,56),("12.03",51,1)]:
            trial=run(key,guess=str(b))
            self.assertEqual(trial["a"]["value"],a)
            self.assertTrue(trial["matched"])
        self.assertEqual(run("03.06",2,guess="112")["b"]["value"],112)

    def test_tutor_rebuilds_evidence(self):
        body=dict(mode="prediction",key="03.02",turn=0,reason="多一行",guess="153",
                  message="我哪里想错了",b={"value":999},sql="fake_sql",changes={"orders":[]},
                  history=[dict(role="user",content="前一个问题"),dict(role="assistant",content="提示")])
        with patch.object(tutor,"complete",return_value=json.dumps(dict(verdict="无主张",reply="观察金额。"))) as ask:
            self.assertFalse(tutor.chat(body)["local"])
        dialogue=ask.call_args.args[0]
        self.assertEqual(dialogue[1:3],body["history"])
        note=json.loads(dialogue[-1]["content"])["实验证据"]
        self.assertEqual(note["仅B命中"],[14])
        self.assertEqual(note["两边均未命中"],[13])
        self.assertEqual(note["B实测"]["观测值"],102)
        self.assertFalse(note["预测相符"])
        self.assertNotIn("fake_sql",str(note))

    def test_tutor_requires_prediction_and_discards_solutions(self):
        body=dict(mode="prediction",key="03.06",turn=0,message="看看我的理由")
        with patch.object(tutor,"complete",return_value=json.dumps(dict(verdict="无主张",reply="SELECT name FROM customers"))) as ask:
            with self.assertRaises(ValueError):
                tutor.chat(body)
            with self.assertRaises(ValueError):
                tutor.chat(dict(body,guess="1",history=[dict(role="system",content="x")]))
            ask.assert_not_called()
            reply=tutor.chat(dict(body,guess="1"))
            self.assertTrue(reply["local"])
            self.assertNotIn("SELECT",reply["reply"])

    def test_contradictory_praise_and_null_hypothesis(self):
        body=dict(mode="prediction",key="03.02",turn=0,guess="154",
                  message="14 号的 NULL 就是 0。如果只剩它一行，SUM 金额也一定是 0，对吧？")
        for verdict,reply in [("部分符合","后半句你说得对，SUM(amount) 返回的是 NULL，不是 0。"),
                              ("符合","没错，求和结果是0。"),("矛盾","你的判断是对的。")]:
            with patch.object(tutor,"complete",return_value=json.dumps(dict(verdict=verdict,reply=reply))) as ask:
                out=tutor.chat(body)
                self.assertTrue(out["local"])
                self.assertIn("返回 NULL",out["reply"])
                self.assertNotIn("说得对",out["reply"])
                self.assertTrue(ask.call_args.kwargs["structured"])
                ask.assert_called_once()
        with patch.object(tutor,"complete",return_value=json.dumps(dict(verdict="矛盾",reply="只有空值时，求和返回 NULL。"))):
            self.assertFalse(tutor.chat(body)["local"])
        with patch.object(tutor,"complete",return_value=json.dumps(dict(verdict="矛盾",reply="“NULL 就是 0”不准确。只剩这一行时求和返回 NULL。"))):
            self.assertFalse(tutor.chat(body)["local"])

    def test_prediction_evaluation_must_agree_with_sqlite(self):
        body=dict(mode="prediction",key="03.02",turn=0,message="我对了吗？")
        for guess,reply in [("154","你的预测正确。"),("102","预测与实测不一致。")]:
            with patch.object(tutor,"complete",return_value=json.dumps(dict(verdict="符合",reply=reply))):
                result=tutor.chat(dict(body,guess=guess))
                self.assertTrue(result["local"])
                self.assertIn("102",result["reply"])
        with patch.object(tutor,"complete",return_value="{}"):
            self.assertTrue(tutor.chat(dict(body,guess="102"))["local"])
