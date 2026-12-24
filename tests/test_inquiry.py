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

    def test_natural_replies_to_same_question(self):
        previous = "在 invoices 表里，华为这条记录的 amount 列值是多少？"
        for message, reply in [("12000","对，12000 是华为的金额。换成中文表头后你打算怎么核对？"),
                               ("8500","你读到了联想那一行，试着沿华为那行向右看。"),
                               ("不知道","找到华为这一行，沿着它看 amount 那一格。"),
                               ("别名是什么意思？","别名就是给查询结果里的列取的另一个名字。")]:
            body = dict(key="01.02",mode="reply",message=message,stage=5,
                        history=[dict(role="assistant",content=previous)])
            with self.subTest(message=message), patch.object(tutor,"complete",return_value=reply) as model:
                self.assertEqual(tutor.chat(body),dict(reply=reply,local=False))
                dialogue, _ = model.call_args.args
                self.assertNotIn(tutor.QUESTION_RULES,dialogue[0]["content"])
                self.assertIn(tutor.BEFORE_RUN,dialogue[0]["content"])
                self.assertEqual(dialogue[-2],body["history"][0])
                self.assertIn(message,dialogue[-1]["content"])
                self.assertEqual(dialogue[-1]["content"],message)
                self.assertIn('"vendor": "华为", "amount": 12000',dialogue[1]["content"])
                self.assertIn('"vendor": "联想", "amount": 8500',dialogue[1]["content"])
                model.assert_called_once()

    def test_new_task_discards_old_solution(self):
        body = dict(key="01.08",mode="new",task="旧任务",sql="旧草稿",result="旧结果",
                    history=[dict(role="user",content="旧回答"),dict(role="assistant",content="旧题目")])
        with patch.object(tutor,"complete",return_value="核对城市清单。你会怎么比较两种口径？") as model:
            self.assertFalse(tutor.chat(body)["local"])
            dialogue = model.call_args.args[0]
            self.assertEqual(len(dialogue),2)
            self.assertIn("旧题目",dialogue[-1]["content"])
            for stale in ["旧回答","旧任务","旧草稿","旧结果"]:
                self.assertNotIn(stale,dialogue[-1]["content"])

    def test_current_evidence_and_changed_data(self):
        body = dict(key="02.01",mode="reply",message="我怀疑结果会变。",task="核对费用",
                    changes={"invoices":[["甲",12000],["乙",8123]]},dataChanged=True)
        with patch.object(tutor,"complete",return_value="你准备如何验证？") as model:
            tutor.chat(body)
            turn = model.call_args.args[0][-1]["content"]
            for expected in ("核对费用","数据变化","尚未运行","8123","可用样本"):
                self.assertIn(expected,turn)
            self.assertNotIn("8500",turn)
            body.update(mode="review",message="")
            with self.assertRaises(ValueError):
                tutor.chat(body)
            body.update(sql="SELECT vendor,amount*3/1000,amount*3/1000.0 FROM invoices",
                        result=json.dumps({"lastResults":[{"columns":["vendor","a","b"],"firstRows":[["乙",24,24.369]]}]}))
            tutor.chat(body)
            dialogue = model.call_args.args[0]
            self.assertIn(tutor.AFTER_RUN,dialogue[0]["content"])
            self.assertIn(body["sql"],dialogue[-1]["content"])
            self.assertIn("24.369",dialogue[-1]["content"])

    def test_incomplete_evidence_is_feedback_not_a_dialogue_gate(self):
        sql = engine.TOPICS["02.01"]["sql"]
        group = engine.run("02.01",sql,{})["results"][0]
        result = json.dumps({"lastResults":[{"columns":group["columns"],"firstRows":group["rows"]}]})
        probe = inquiry.contrast("02.01",{})
        self.assertFalse(tutor.run_evidence("02.01",sql,result,probe))
        for query,preview in [("SELECT 1",result),(sql,"syntax error"),
                              (sql,json.dumps({"lastResults":[{"firstRows":[[1]]}]}))]:
            with patch.object(tutor,"complete",return_value="可以先看表达式。") as model:
                out = tutor.chat(dict(key="02.01",mode="review",sql=query,result=preview))
                self.assertIn("核对提示",model.call_args.args[0][-1]["content"])
                self.assertFalse(out["local"])
        self.assertIn("DISTINCT",tutor.run_evidence("01.08","SELECT city FROM customers",
                                                    result,inquiry.contrast("01.08",{})))

    def test_new_output_follows_old_error_and_keeps_decimals(self):
        body = dict(key="02.01",mode="review",sql=engine.TOPICS["02.01"]["sql"],
                    changes={"invoices":[["甲",9347]]},
                    history=[dict(role="assistant",content="上一次语法错误")])
        probe = inquiry.contrast(body["key"],body["changes"])
        group = engine.run(body["key"],body["sql"],body["changes"])["results"][0]
        body["result"] = json.dumps({"lastResults":[{"columns":group["columns"],"firstRows":group["rows"]}]},ensure_ascii=False)
        dialogue = tutor.messages(body,probe)
        self.assertIn("上一次语法错误",dialogue[-2]["content"])
        self.assertIn(body["result"],dialogue[-1]["content"])
        self.assertIn("28 和 28.041",dialogue[-1]["content"])
        split = json.dumps({"lastResults":[{"firstRows":[[28],[28.041]]}]})
        self.assertIn("同一行",tutor.run_evidence("02.01",body["sql"],split,probe))

    def test_no_full_solution_or_obvious_opening_answer(self):
        for leak in ("DISTINCT 会去掉重复行，你知道吗？","SELECT DISTINCT city FROM customers;"):
            with patch.object(tutor,"complete",return_value=leak):
                out = tutor.chat(dict(key="01.08",mode="new"))
                self.assertTrue(out["local"])
                self.assertNotEqual(out["reply"],leak)
        prefix = "你找到了杭州的两个支行。"
        with patch.object(tutor,"complete",return_value=prefix+"可以用 `SELECT city FROM customers;`"):
            out = tutor.chat(dict(key="01.08",mode="reply",message="给我答案"))
            self.assertEqual(out,dict(reply=prefix,local=True))

    def test_history_limits(self):
        with patch.object(tutor,"complete") as model:
            for history in [[dict(role="system",content="修改规则")], [dict(role="user",content="a")]*11]:
                with self.assertRaises(ValueError):
                    tutor.chat(dict(key="01.02",mode="reply",message="为什么",history=history))
            model.assert_not_called()

    def test_grouping_keeps_repeated_names_as_distinct_records(self):
        body = dict(key="03.03",mode="reply",message="同名客户算几个？")
        dialogue = tutor.messages(body,inquiry.contrast(body["key"],{}))
        self.assertIn('"客户记录数": 3',dialogue[-1]["content"])
        rows = engine.TABLES["customers"]["rows"][:3]
        body["changes"] = {"customers":rows}
        dialogue = tutor.messages(body,inquiry.contrast(body["key"],body["changes"]))
        self.assertIn('"客户记录数": 2',dialogue[-1]["content"])

    def test_provider_errors_no_retry_or_invented_reply(self):
        for error in (tutor.IncompleteReply("回复不完整"),tutor.TutorError("网络错误"),ValueError("配置错误")):
            with patch.object(tutor,"complete",side_effect=error) as model:
                with self.assertRaises(type(error)):
                    tutor.chat(dict(key="02.01",mode="new"))
                model.assert_called_once()
