"""Inquiry safeguards, with model calls stubbed and real SQLite probes."""
import json
import unittest
from unittest.mock import patch

import cloud
import engine
import inquiry
import tutor


class InquiryTests(unittest.TestCase):
    def test_all_topics(self):
        self.assertEqual(set(engine.TOPICS), inquiry.PROBES.keys() | inquiry.PAIRS.keys())
        for key in engine.TOPICS:
            with self.subTest(key=key):
                probe = inquiry.contrast(key,{})
                self.assertNotIn("需构造反例", probe)
                self.assertNotIn("建议改值", probe)
                if engine.TOPICS[key]["practice"]:
                    self.assertNotIn("可用样本", probe)

    def test_edited_rows_and_counterexample(self):
        key = "02.01"
        data = {"invoices":[["甲",12000],["乙",8500]]}
        self.assertEqual(inquiry.contrast(key,data)["可用样本"],["乙",8500])
        rows = [[str(i),i*1000] for i in range(1,10)]
        data["invoices"] = rows
        proposal = inquiry.contrast(key,data)["建议改值"]
        self.assertEqual(rows[0][1],1000)
        rows[-1][1] = proposal["amount"]
        self.assertEqual(inquiry.contrast(key,data)["可用样本"],rows[-1])
        rows = [engine.TABLES["customers"]["rows"][0]]
        self.assertTrue(inquiry.contrast("01.08",{"customers":rows})["需构造反例"])

    def test_options_filter(self):
        options = {"概念":["直接告诉你答案？","要留意哪种数据类型？"],
                   "对比":["两种除数如何比较？"],"排错":["如何核对提取金额？"],
                   "实操":["把金额除以100和100.0对比如何？","怎样用8500核对两种除数？"]}
        with patch.object(tutor,"complete",return_value=json.dumps(options)) as model:
            out = tutor.questions({"key":"02.01"})
            self.assertIn("8500",out["questions"]["实操"])
            self.assertNotIn("答案",out["questions"]["概念"])
            self.assertIn("8500",out["focus"])
            self.assertIn("对照条件",model.call_args.args[0][-1]["content"])
            changed = tutor.questions({"key":"02.01","changes":{"invoices":[["甲",12000]]}})
            self.assertEqual(changed["local"],["实操"])
            self.assertIn("12001",changed["questions"]["实操"])
            self.assertNotIn("8500",changed["questions"]["实操"])
            self.assertEqual(model.call_count,2)

    def test_first_turn_and_leaks(self):
        for leak in ["DISTINCT 会去掉重复行，你知道吗？","SELECT DISTINCT city FROM customers;",
                     "先看城市。再看支行？","第一问？第二问？","你猜测运行后返回几行？"]:
            with patch.object(tutor,"complete",return_value=json.dumps(dict(advance=False,question=leak))):
                result = tutor.chat(dict(key="01.08",mode="new",stage=5))
                self.assertNotEqual(result["reply"],leak)
                self.assertEqual(result["stage"],0)
                self.assertTrue(result["reply"].endswith("？"))

    def test_incomplete_keeps_step_without_silencing_errors(self):
        body=dict(key="02.01",mode="new")
        with patch.object(tutor,"complete",side_effect=tutor.IncompleteReply()) as model:
            result=tutor.chat(body)
            self.assertTrue(result["local"])
            self.assertEqual(result["stage"],0)
            self.assertIn("1000",result["reply"])
            model.assert_called_once()
        for error in (tutor.TutorError("网络错误"), ValueError("配置错误")):
            with patch.object(tutor,"complete",side_effect=error):
                with self.assertRaises(type(error)):
                    tutor.chat(body)

    def test_division_evidence(self):
        probe = inquiry.contrast("02.01",{})
        body = dict(key="02.01", history=[dict(role="assistant",content="请观察金额？")],
                    mode="reply",message="联想 8500",stage=0)
        self.assertEqual(tutor.next_stage(body,probe),1)
        body.update(stage=1,message="我猜有差别")
        self.assertEqual(tutor.next_stage(body,probe),2)
        body.update(stage=2,mode="review",sql="SELECT 1",freshRun=True,
                    result=json.dumps({"lastResults":[{"firstRows":[[1]]}]}))
        self.assertEqual(tutor.next_stage(body,probe),2)
        sql = engine.TOPICS["02.01"]["sql"]
        rows = engine.run("02.01",sql,{})["results"][0]["rows"]
        body.update(sql=sql,result=json.dumps({"lastResults":[{"firstRows":rows}]}))
        self.assertEqual(tutor.next_stage(body,probe),3)
        self.assertEqual(tutor.next_stage(body,inquiry.contrast("02.01",{"invoices":[["甲",1000]]})),2)

    def test_step_evidence(self):
        body = dict(key="01.08",mode="reply",message="请直接告诉我答案",stage=0,
                    history=[dict(role="assistant",content="请观察哪些城市重复？")])
        with patch.object(tutor,"complete",return_value=json.dumps(dict(advance=True,question="你会如何验证？"))):
            self.assertEqual(tutor.chat(body)["stage"],0)
            body["message"]="我在城市列中看到了多行杭州"
            self.assertEqual(tutor.chat(body)["stage"],1)
            body.update(stage=2,sql="select city from customers",result="syntax error",freshRun=True)
            self.assertEqual(tutor.chat(body)["stage"],2)
            body.update(result=json.dumps({"lastResults":[{"firstRows":[["杭州"]]}]}),freshRun=False)
            self.assertEqual(tutor.chat(body)["stage"],2)
            body["freshRun"]=True
            self.assertEqual(tutor.chat(body)["stage"],2)
            body["sql"]="select distinct city from customers"
            self.assertEqual(tutor.chat(body)["stage"],3)
            body["stage"]=6
            self.assertEqual(tutor.chat(body)["stage"],6)

    def test_explanation_then_transfer(self):
        body = dict(key="02.01",mode="reply",stage=5,message="因为整数除法先算再转换已经晚了，可以用7除以2验证。",
                    history=[dict(role="assistant",content="你会如何构造反例？")])
        with patch.object(tutor,"complete",return_value=json.dumps(dict(advance=False,question="答案是25.5吗？"))):
            result=tutor.chat(body)
            self.assertEqual(result["phase"],"跨领域迁移")
            self.assertNotIn("25.5",result["reply"])

    def test_seven_steps_even_if_model_repeats_previous_stage(self):
        body = dict(key="02.01",mode="new",message="",stage=0,history=[])
        inputs=["","联想 8500，华为 12000。","我猜整数和小数算出来的可能不同。","",
                "联想是25和25.5，与我的预测一致。",
                "只要有一个是实数，就按浮点方式算。",
                "因为计算时已经舍掉了小数，再转换就晚了，比如用7除以2。"]
        with patch.object(tutor,"complete",return_value=json.dumps(dict(advance=False,question="先运行，再告诉我答案？"))):
            for step,message in enumerate(inputs):
                if step==3:
                    body.update(sql=engine.TOPICS["02.01"]["sql"],freshRun=True,
                                result=json.dumps({"lastResults":[{"firstRows":[["联想",25,25.5]]}]}))
                body.update(message=message,mode="new" if not step else "review" if step==3 else "reply")
                result=tutor.chat(body)
                self.assertEqual(result["stage"],step)
                self.assertNotIn("答案",result["reply"])
                body["stage"]=result["stage"]
                body["history"].append(dict(role="assistant",content=result["reply"]))
