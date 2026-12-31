"""Regression cases from the V2.7.0 local dialogue. Only the provider is stubbed."""
import json
import unittest
from unittest.mock import patch

import cloud
import engine
import inquiry
import summary_coach
import tutor


def attempt(key, message, sql=None, changes=None):
    sql = sql or engine.TOPICS[key]["sql"]
    changes = changes or {}
    group = engine.run(key,sql,changes)["results"][-1]
    result = json.dumps({"lastResults":[{"columns":group["columns"],"firstRows":group["rows"][:8]}]})
    return dict(key=key,mode="reply",message=message,changes=changes,sql=sql,result=result)


class SummaryCoachTests(unittest.TestCase):
    def test_amount_evidence_uses_source_including_null_and_unseen_rows(self):
        body = attempt("03.02","用合计和笔数解释平均值。")
        facts = summary_coach.reference(body)
        self.assertEqual(facts["已付"]["非空客户号去重数"],4)
        self.assertIn((2,1), facts["已付各客户笔数（客户号,笔数）"])
        self.assertEqual(facts["其余含空状态"]["最大"],900)
        self.assertAlmostEqual(facts["其余含空状态"]["均值"],1310/3)
        rows = engine.TABLES["orders"]["rows"]+[[901,8,200,"已付",None],[902,2,None,"已付",None]]
        body = attempt("03.02","请解释均值。",changes={"orders":rows})
        with patch.object(tutor,"complete",return_value="按有金额的已付订单平均。") as model:
            tutor.chat(body)
            materials=json.JSONDecoder().raw_decode(model.call_args.args[0][1]["content"].split("\n",1)[1])[0]
            paid=materials["SQLite 独立统计（当前源表）"]["已付"]
            self.assertEqual((paid["订单笔数"],paid["非空金额笔数"],paid["非空客户号去重数"],paid["均值"]),(7,6,5,550))

    def test_rates_follow_edited_data_and_empty_denominator(self):
        facts=summary_coach.reference(dict(key="03.05"))
        self.assertEqual(facts["状态非空作分母百分比"],71.43)
        facts=summary_coach.reference(dict(key="03.05",changes={"orders":[[9,7,200,None,None]]}))
        self.assertEqual(facts["全部作分母百分比"],0)
        self.assertIsNone(facts["状态非空作分母百分比"])

    def test_itemized_claims_checked_against_sqlite(self):
        body=attempt("03.02","解释一下平均值。")
        for reply in ("已付订单，共 5 笔，金额 100、500、500、320、1400，加起来 3100。",
                      "已付订单来自3个客户。","多出来的三笔（900、90、320）都低于620。"):
            with self.subTest(reply=reply), patch.object(tutor,"complete",return_value=reply):
                self.assertTrue(tutor.chat(body)["local"])
        good="已付订单，共 5 笔，金额 100、500、500、600、1400。"
        with patch.object(tutor,"complete",return_value=good):
            self.assertEqual(tutor.chat(body),dict(reply=good,local=False))

    def test_hint_does_not_suggest_new_count(self):
        body=dict(key="03.04",mode="reply",message="我只改了订单103，给个提示，不要报结果。",
                  dataChanged=True,changes={"orders":[[103,2,900,"已付",None]]})
        with patch.object(tutor,"complete",return_value="看客户 2 那一行的 n 是否变成 2。"):
            out=tutor.chat(body)
            self.assertTrue(out["local"])
            self.assertIn("是否出现",out["reply"])

    def test_comparison_does_not_drop_requested_counts_or_block_a_negation(self):
        facts=summary_coach.reference(dict(key="03.02"))
        q="核对已付客户数、客户 2 的笔数，以及多出来的订单是否都低于620。"
        for reply in ("新增订单不是都低于620。","不能说新增订单都低于620。","新增订单都低于620的说法不对。"):
            self.assertIsNone(summary_coach.inconsistent_amounts(facts,reply,q))
        out=summary_coach.inconsistent_amounts(facts,"新增订单都低于620。",q)
        self.assertIn("4 个",out)
        self.assertIn("客户 2 有 1 笔",out)
        self.assertIn("900",out)
        out=summary_coach.inconsistent_amounts(facts,"所以均值从 620 降到 436.67。",q)
        self.assertIn("全部订单均值为 551.25",out)
        self.assertIsNone(summary_coach.inconsistent_amounts(facts,"均值从620降到551.25。",q))
        out=summary_coach.inconsistent_amounts(facts,"你指出的两处确实有偏差。","请重新"+q)
        self.assertIn("客户 2 有 1 笔",out)
        out=summary_coach.inconsistent_amounts(facts,"计数是4，这两项你说得对。","请重新"+q)
        self.assertNotIn("你说得对",out)

    def test_previous_preview_is_for_comparison_only(self):
        sql=engine.TOPICS["03.04"]["sql"].replace("GROUP BY","WHERE status='已付'\nGROUP BY")
        old=attempt("03.04","为什么？",sql)
        rows=[row[:] for row in engine.TABLES["orders"]["rows"]]
        rows[2][3]="已付"
        body=attempt("03.04","客户 2 怎么回来了？",sql,{"orders":rows})
        body["previousRun"]=dict(sql=sql,result=old["result"],sameData=False)
        probe=inquiry.contrast(body["key"],body["changes"])
        dialogue=tutor.messages(body,probe)
        materials=json.JSONDecoder().raw_decode(dialogue[1]["content"].split("\n",1)[1])[0]
        facts=materials["SQLite 独立统计（当前源表）"]
        self.assertEqual(facts["全部订单分组数"],4)
        self.assertIn([2,2,2],facts["按客户分组（客户号,全部笔数,已付笔数）"])
        previous=materials["上一版讨论过的输出（仅对照）"]
        self.assertTrue(previous["SQL相同"])
        self.assertFalse(previous["模拟数据相同"])
        self.assertNotIn("上一版讨论过的输出",str(tutor.messages(dict(body,result=""),probe)))

    def test_single_run_is_not_a_proof(self):
        body=attempt("03.06","就说明这题一定对吗？别给完整答案。",
                     "SELECT customer_id,SUM(DISTINCT amount) FROM orders GROUP BY customer_id")
        with patch.object(tutor,"complete",return_value="not JSON") as model:
            out=tutor.chat(body)
            model.assert_called_once()
            self.assertIn(tutor.CHECK_FEEDBACK,model.call_args.args[0][0]["content"])
            self.assertTrue(out["local"])
            self.assertIn("101 和 102",out["reply"])

    def test_incomplete_provider_reply_is_marked_and_not_retried(self):
        body=attempt("03.05","我猜变小了，对吗？")
        with patch.object(tutor,"complete",side_effect=tutor.IncompleteReply("empty")) as model:
            out=tutor.chat(body)
            model.assert_called_once()
            self.assertTrue(out["local"])
            self.assertIn("回复不完整",out["reply"])
            self.assertIn("104",out["reply"])

    def test_prediction_does_not_get_facts_or_direction(self):
        body=dict(key="03.05",mode="reply",message="我猜会变小，先别公布新数。",sql="SELECT COUNT(status) FROM orders")
        for reply in ("你的猜测方向对，分母从 8 变成 7，比值会变大。","支付率是71.43%。","你猜反了。"):
            with self.subTest(reply=reply), patch.object(tutor,"complete",return_value=reply) as model:
                out=tutor.chat(body)
                self.assertNotIn("SQLite 独立统计",str(model.call_args))
                self.assertTrue(out["local"])
                self.assertIn("尚未运行",out["reply"])
                self.assertIn("104",out["reply"])
                self.assertFalse(summary_coach.reveals_prediction(out["reply"]))

    def test_verdict_guards_generic_chat_without_second_call(self):
        body=attempt("03.05","我猜分母小了比值会变小，对吗？")
        for verdict,answer,local in [("矛盾","你的猜测方向对，但其实会变大。",True),
                                     ("矛盾","固定正分子时，分母变小，比值变大。",False)]:
            with patch.object(tutor,"complete",return_value=json.dumps(dict(verdict=verdict,reply=answer))) as model:
                out=tutor.chat(body)
                model.assert_called_once()
                self.assertIn(tutor.CHECK_FEEDBACK,model.call_args.args[0][0]["content"])
                self.assertEqual(out["local"],local)
                self.assertNotIn("方向对",out["reply"])

    def test_changed_order_and_edited_ids_drive_hints(self):
        changes={"orders":[[888,17,20,"已付",None],[999,17,50,"已付",None]]}
        with patch.object(tutor,"complete",return_value="正确答案是 2。"):
            for key,expected in [("03.04","客户 17"),("03.06","888 和 999")]:
                out=tutor.chat(dict(key=key,mode="reply",dataChanged=True,changes=changes,
                                    message="我改了订单 888。只给个提示。",help="hint"))
                self.assertIn(expected,out["reply"])
                self.assertNotIn("答案",out["reply"])

    def test_error_line_includes_blank_lines_and_ambiguous_location_is_skipped(self):
        body=dict(key="03.06",mode="reply",message="哪一行错了？",sql="\nSELECT customer_id\nFROM orders\nWHER status='已付'",
                  result='第 1 条语句 · near "status": syntax error')
        with patch.object(tutor,"complete",return_value="检查筛选关键字。"):
            self.assertIn("第 4 行",tutor.chat(body)["reply"])
            body["sql"]=body["sql"].replace("customer_id","status")
            self.assertNotIn("第 4 行",tutor.chat(body)["reply"])

    def test_no_extra_statistics_for_hint_task_or_untrusted_preview(self):
        body=attempt("03.02","给点提示。")
        for extra in (dict(help="hint"), dict(message="解释",task="自选任务"),dict(message="解释",result="{}")):
            b=dict(body,**extra)
            with patch.object(summary_coach,"execute",side_effect=AssertionError("unexpected query")):
                dialogue=tutor.messages(b,inquiry.contrast("03.02",{}))
                self.assertNotIn("SQLite 独立统计",str(dialogue))
