"""V2.7 pilot. Simulated questions exercise the real prompts, not model quality."""
import json
import unittest
from unittest.mock import patch

import cloud
import coaching
import engine
import server
import tutor


# Simulated seeds from the plan. 'auto' does not imply a navigation or tool call.
SEEDS = [
    ("03.01","这段 SQL 是干什么的？","explain"),
    ("03.04","逐行解释一下。","explain"),
    ("03.02","为什么要加这个条件？","explain"),
    ("03.03","刚才那个是什么意思？","auto"),
    ("03.02","我改了哪里？","auto"),
    ("03.04","结合我现在写的解释。","explain"),
    ("03.01","COUNT(*) 和 COUNT(status) 有什么区别？","auto"),
    ("03.04","WHERE 和 HAVING 为什么不同？","explain"),
    ("03.03","为什么分组后行数变少了？","explain"),
    ("03.01","清空一个状态会发生什么？","auto"),
    ("03.04","把大于改成大于等于呢？","auto"),
    ("03.05","能实际验证一下吗？","auto"),
    ("03.06","我哪里写错了？","auto"),
    ("03.06","能运行为什么结果不对？","explain"),
    ("03.06","尽量保留我的写法。","auto"),
    ("03.03","不知道。","hint"),
    ("03.03","还是没理解，换个说法。","example"),
    ("03.05","不用一直问我，直接解释。","explain"),
    ("03.06","有没有反例？","auto"),
    ("03.03","换成银行业务考考我。","auto"),
    ("03.06","我这个写法一定正确吗？","auto"),
    ("03.04","我明白了，下一个。","auto"),
    ("03.02","我想自己试试。","auto"),
    ("03.05","上次学到哪里了？","auto"),
]


def materials(dialogue):
    return json.JSONDecoder().raw_decode(dialogue[1]["content"].split("\n",1)[1])[0]


class LessonContextTests(unittest.TestCase):
    def test_seed_prompts(self):
        self.assertEqual(len(SEEDS),24)
        for key,message,kind in SEEDS:
            topic=engine.TOPICS[key]
            with self.subTest(message=message), patch.object(tutor,"complete",return_value="先看当前行。") as model:
                tutor.chat(dict(key=key,mode="reply",message=message,sql=topic.get("sql","")))
                model.assert_called_once()
                dialogue=model.call_args.args[0]
                context=materials(dialogue)
                self.assertIn(coaching.GUIDANCE[kind],dialogue[0]["content"])
                self.assertTrue(dialogue[-1]["content"].endswith(message))
                self.assertEqual(context["课程编号"],key)
                self.assertEqual(context["业务背景"],topic["question"])
                table=topic["tables"][0]
                sample=context["模拟表"][table]
                self.assertEqual(set(sample["字段含义"]),set(sample["前8行"][0]))
                self.assertEqual(context["运行状态"],"未运行")
                if topic["practice"]:
                    self.assertEqual(context["场景"],"独立练习")
                    self.assertNotIn("演示SQL",context)
                    self.assertNotIn(topic["answer"],str(dialogue))
                else:
                    self.assertEqual(context["场景"],"演示学习")
                    self.assertEqual(context["演示SQL"],topic["sql"])
                    self.assertEqual(context["编辑器"],"原始演示")

    def test_public_demo_quotation_only(self):
        for key in ("03.01","03.02","03.03","03.04","03.05"):
            sql=engine.TOPICS[key]["sql"]
            body=dict(key=key,mode="reply",message="这段一行一行解释",sql=sql)
            reply="先看演示。\n```sql\n"+sql+"\n```\n这里按题意汇总。"
            with self.subTest(key=key), patch.object(tutor,"complete",return_value=reply) as model:
                self.assertEqual(tutor.chat(body),dict(local=False,reply=reply))
                self.assertIn(tutor.DEMO_GUIDE,model.call_args.args[0][0]["content"])
                self.assertTrue(tutor.chat(dict(body,help="hint"))["local"])
                self.assertTrue(tutor.chat(dict(body,task="换一组条件"))["local"])
                self.assertNotIn("演示SQL",materials(model.call_args.args[0]))
                model.return_value=reply+"\nSELECT * FROM orders;"
                self.assertTrue(tutor.chat(body)["local"])

    def test_old_results_do_not_override_edited_sql_or_data(self):
        key="03.04"
        sql=engine.TOPICS[key]["sql"].replace(">= 2","> 2")
        history=[dict(role="assistant",content="上次返回了三行。")]
        changes={"orders":[[900,7,12,"已付","2026-12-01"]]}
        body=dict(mode="reply",key=key,message="逐句解释",history=history,changes=changes,sql=sql)
        with patch.object(tutor,"complete",return_value="你的查询已经运行成功。") as model:
            self.assertTrue(tutor.chat(body)["local"])
            context=materials(model.call_args.args[0])
            self.assertEqual(context["编辑器"],"当前草稿")
            self.assertEqual(context["学生SQL"],sql)
            self.assertIn("尚未运行",context["最近运行"])
            self.assertEqual(context["模拟表"]["orders"]["前8行"][0]["id"],900)
            run=engine.run(key,sql,changes)["results"][0]
            result=json.dumps({"lastResults":[{"columns":run["columns"],"firstRows":run["rows"]}]})
            tutor.chat(dict(body,result=result))
            dialogue=model.call_args.args[0]
            self.assertEqual(materials(dialogue)["运行状态"],"运行摘要")
            self.assertIn(sql+"\n"+result,dialogue[-1]["content"])
            tutor.chat(dict(body,result='near "HAVING": syntax error'))
            self.assertEqual(materials(model.call_args.args[0])["运行状态"],"报错或无可核对结果")

    def test_practice_is_not_a_demo(self):
        key="03.06"
        answer=engine.TOPICS[key]["answer"]
        self.assertNotIn(answer,str(server.catalogue(online=True)))
        for reply in (answer,"建议用SELECT*FROM orders","-- "+answer,answer.replace(" FROM ","/*x*/FROM "),
                      "```sql\n"+answer.lower()+"\n```"):
            with self.subTest(reply=reply), patch.object(tutor,"complete",return_value=reply):
                out=tutor.chat(dict(key=key,mode="reply",message="逐行解释",demo=True,practice=False))
                self.assertTrue(out["local"])
                self.assertNotIn("SELECT",out["reply"].upper())

    def test_inline_demo_clauses_and_negation(self):
        body=dict(key="03.04",mode="reply",message="请逐行解释一下")
        reply="`SELECT customer_id, COUNT(*) AS n` 指定输出，`FROM orders` 指明订单来源。"
        with patch.object(tutor,"complete",return_value=reply):
            self.assertEqual(tutor.chat(body),dict(reply=reply,local=False))
        self.assertEqual(coaching.approach({},"先别逐行解释，只给提示",[]),"hint")

    def test_review_keeps_a_local_syntax_fix(self):
        key="03.06"
        draft="SELEC customer_id\nFROM orders"
        edit=dict(line=1,before=draft.splitlines()[0],after="SELECT customer_id",reason="检查拼写")
        with patch.object(tutor,"complete",return_value=json.dumps(dict(summary="拼写",edits=[edit]))):
            out=tutor.review(dict(key=key,sql=draft))
            self.assertEqual(out["sql"],"-- 检查拼写\nSELECT customer_id\nFROM orders")

    def test_review_of_placeholder_does_not_fill_in_a_solution(self):
        key="03.06"
        answer=engine.TOPICS[key]["answer"]
        draft="SELECT 1"
        edit=dict(line=1,before=draft,after=answer,reason="改写")
        with patch.object(tutor,"complete",return_value=json.dumps(dict(summary="建议",edits=[edit]))) as model:
            out=tutor.review(dict(key=key,sql=draft))
            self.assertNotIn(answer,str(model.call_args.args[0]))
            self.assertEqual(out["sql"],draft)
            self.assertEqual(out["edits"],[])

    def test_opening_and_other_chapters_stay_separate(self):
        with patch.object(tutor,"complete",return_value="先观察什么？") as model:
            tutor.chat(dict(mode="new",key="03.04"))
            self.assertNotIn("演示SQL",materials(model.call_args.args[0]))
            tutor.chat(dict(mode="reply",key="02.01",message="逐行解释"))
            self.assertNotIn("演示SQL",materials(model.call_args.args[0]))
