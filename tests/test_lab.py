"""Offline checks. No model calls or student records."""
import json
import os
import secrets
import unittest
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import patch

import cloud
import engine
import server
import tutor


class LabTests(unittest.TestCase):
    def test_courses(self):
        for key, topic in engine.TOPICS.items():
            with self.subTest(key=key):
                result = engine.run(key, topic.get("sql") or topic["answer"], {})
                if topic["practice"]:
                    self.assertTrue(result["passed"])
                    try:
                        bad = engine.run(key, "SELECT 1", {})
                    except ValueError:
                        continue
                    self.assertFalse(bad["passed"])

    def test_minimal_review(self):
        sql = ("SELECT customer_id AS 编号, balance AS 余额\nFROM customers\n"
               "WHERE city = '杭州'\nORDER BY balance DESC, customer_id ASC;")
        for n, right, wrong in [(3, "WHERE", "WHER"), (4, "DESC", "ASC")]:
            draft = sql.replace(right, wrong)
            edit = dict(line=n, before=draft.splitlines()[n-1], after=sql.splitlines()[n-1], reason="原因")
            with patch.object(tutor, "complete", return_value=json.dumps(dict(summary="建议", edits=[edit]))):
                result = tutor.review(dict(key="01.10", sql=draft))
                self.assertEqual(result["sql"].replace("-- 原因\n", ""), sql)
                self.assertTrue(engine.run("01.10", result["sql"], {})["passed"])
                with self.assertRaises(tutor.TutorError):
                    tutor.review(dict(key="01.10", sql="\n"+draft))

    def test_invitation(self):
        code = secrets.token_hex()
        items = {k: k+"如何比较余额次序？" for k in ("概念", "对比", "实操", "排错")}
        with (patch.dict(os.environ, DEEPSEEK_API_KEY=secrets.token_hex(), AI_INVITE_CODE=code),
              patch.object(tutor, "complete", return_value=json.dumps(items)) as model,
              server.Server(("127.0.0.1", 0), cloud.handler) as http):
            thread = Thread(target=http.serve_forever, daemon=True)
            thread.start()

            def request(path, data=None, cookie=""):
                host, port = http.server_address
                conn = HTTPConnection(host, port, timeout=5)
                headers = {"Origin": f"https://{host}:{port}", "Content-Type": "application/json", "Cookie": cookie}
                conn.request("GET" if data is None else "POST", "/api/"+path, json.dumps(data), headers)
                response = conn.getresponse()
                body = json.loads(response.read())
                conn.close()
                return response.status, body, response.getheader("Set-Cookie")

            try:
                info = request("start")[1]
                self.assertEqual(info["history"], {})
                self.assertNotIn("progress", info)
                self.assertFalse(info["tutor"]["authorized"])
                for path in ("tutor", "questions", "sql-review"):
                    self.assertEqual(request(path, {})[0], 401)
                self.assertEqual(request("invite", {"code": "invalid"})[0], 403)
                model.assert_not_called()
                status, _, header = request("invite", {"code": code})
                self.assertEqual(status, 200)
                for flag in ("HttpOnly", "Secure", "SameSite=Strict", "Max-Age=86400"):
                    self.assertTrue(flag in header)
                cookie = header.split(";")[0]
                self.assertTrue(request("start", cookie=cookie)[1]["tutor"]["authorized"])
                self.assertEqual(request("questions", {"key": "01.10"}, cookie)[1]["questions"], items)
                with patch("time.time", return_value=server.time.time()+86401):
                    self.assertFalse(server.authorized(cookie))
            finally:
                http.shutdown()
                thread.join()
