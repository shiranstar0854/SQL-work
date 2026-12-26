"""Single local entry for the chapter workspace and the two original guided labs."""
import importlib.util
import hmac
import os
import json
import re
import sqlite3
import sys
import time
from http.cookies import CookieError, SimpleCookie
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.request import urlopen
from urllib.parse import urlsplit

from engine import ROOT, CHAPTERS, TOPICS, TABLES, run
from challenges import explore, GOALS
import reviews
import predictions
import tutor

HERE = Path(__file__).resolve().parent
HOST = "127.0.0.1:8767"
BASE = "http://" + HOST
LOG = HERE / "学习记录.jsonl"
LOCK = Lock()
AI_PATHS = {"/api/tutor","/api/sql-review","/api/questions"}
COOKIE = "__Host-sqllab"
SESSION_SECONDS = 86400


def invite_code():
    return os.getenv("AI_INVITE_CODE","").strip().encode()


def signature(expiry):
    # Changing either service secret revokes existing browser sessions.
    return hmac.digest(tutor.configured_key().encode(),b"sql-lab/session/"+expiry.encode()+b"/"+invite_code(),"sha256").hex()


def authorized(cookie):
    if not invite_code() or not tutor.configured_key():
        return False
    jar = SimpleCookie()
    try:
        jar.load(cookie)
        value = jar[COOKIE].value
    except (CookieError,KeyError,ValueError):
        return False
    if not re.fullmatch(r"[0-9]{10}\.[a-f0-9]{64}",value):
        return False
    expiry,mac = value.split(".")
    return int(expiry)>time.time() and hmac.compare_digest(signature(expiry),mac)


def classic(name):
    path = ROOT / "01-单表查询" / name / "lab.py"
    spec = importlib.util.spec_from_file_location("classic_" + name[:2],path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.BASE = BASE
    return module


ORIGINALS = {f"/guided/{i}/":classic(name)
             for i,name in enumerate(("01-银行客户核对","02-财务报表列别名"),1)
             if (ROOT / "01-单表查询" / name / "lab.py").is_file()}
FILES = {"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),
         "/reviews.js":("reviews.js","text/javascript"),
         "/prediction.js":("prediction.js","text/javascript"),
         "/tutor.js":("tutor.js","text/javascript"),"/tutor.css":("tutor.css","text/css"),
         "/home.js":("home.js","text/javascript"),"/home.css":("home.css","text/css"),
         "/atlas.svg":("atlas.svg","image/svg+xml"),
         "/app.css":("app.css","text/css"),"/mark.svg":("mark.svg","image/svg+xml")}


def history(path, guided_key=None):
    last = {}
    if path.exists():
        with LOCK, path.open(encoding="utf-8-sig") as records:
            for line in records:
                if line.strip():
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(entry,dict) and isinstance(entry.get("date"),str):
                        key = guided_key or entry.get("key")
                        if isinstance(key,str) and key in TOPICS:
                            last[key] = entry
    return last


def progress():
    """Only the tutor's assessment can confirm mastery. Keep browser work separate."""
    result = {}
    path = ROOT / "PROGRESS.md"
    if not path.exists():
        return result
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        cells = [s.strip() for s in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if len(cells)!=5 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",cells[0]):
            continue
        date, label, stage, evidence, assessment = cells
        key = label.split(" ",1)[0]
        if key not in TOPICS:
            continue
        state = "探索中"
        if assessment.startswith(("待复习","需复习")):
            state = "待复习"
        elif assessment.startswith("已掌握"):
            state = "已掌握"
        elif assessment.startswith(("待验证","待复核")) or "复核" in stage:
            state = "待验证"
        match = re.search(r"([1-6])\s*/\s*6",stage)
        result[key] = dict(date=date, stage=stage, step=int(match[1]) if match else None,
                           evidence=evidence, assessment=assessment, state=state)
    return result


def catalogue(online=False):
    chapters = []
    for ch in CHAPTERS:
        topics = [{k:v for k,v in t.items() if k!="answer"} for t in ch["topics"]]
        for t in topics:
            if not t["practice"]:
                t["goal"] = GOALS[t["key"]]
        chapters.append({**ch,"topics":topics})
    if online:
        return {"lesson":"sql-workspace","home":"sql-home-v1","version":sqlite3.sqlite_version,
                "tutor":{"model":tutor.MODEL,"configured":bool(invite_code() and tutor.configured_key())},
                "online":True,"originals":[],"chapters":chapters,"tables":TABLES,"history":{},
                "reviewTopics":reviews.catalog()}
    guided = {}
    for module in ORIGINALS.values():
        guided.update(history(module.LOG, "01."+module.LOG.parent.name[:2]))
    return {"lesson":"sql-workspace", "home":"sql-home-v1", "version":sqlite3.sqlite_version,
            "tutor":tutor.settings(),"originals":list(ORIGINALS),
            "chapters":chapters,"tables":TABLES,"history":history(LOG),
            "guided":guided,"progress":progress(),"reviewTopics":reviews.catalog(),
            "previousMistakes":reviews.legacy(ROOT/"MISTAKES.md")}


def save(body, output):
    key = body["key"]
    note = body.get("note","")
    if not isinstance(note,str) or len(note)>1000:
        raise ValueError("笔记最多 1000 字。")
    entry = dict(date=datetime.now().isoformat(timespec="seconds"),key=key,
                 title=TOPICS[key]["title"],sql=body["sql"],note=note,
                 passed=output.get("passed"),edited=bool(body.get("changes")),
                 rowCounts=[len(r["rows"]) for r in output["results"] if "rows" in r])
    with LOCK, LOG.open("a",encoding="utf-8") as records:
        records.write(json.dumps(entry,ensure_ascii=False)+"\n")
    return entry


class Handler(BaseHTTPRequestHandler):
    online = False

    def send(self,data,status=200,mime="application/json",cookie=None):
        if isinstance(data,bytes):
            if getattr(self,"prefix",None) and mime in ("text/html","text/css","text/javascript"):
                # Serve the original files without modifying them on disk.
                for token in (b'"/api/',b'"/route"',b'href="/',b'src="/',b'url(/'):
                    data = data.replace(token,token.replace(b'/',self.prefix.encode(),1))
        else:
            data = json.dumps(data,ensure_ascii=False,allow_nan=False).encode()
        self.send_response(status)
        if cookie:
            self.send_header("Set-Cookie",cookie)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy","default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        self.wfile.write(data)

    def guided(self):
        for prefix, module in ORIGINALS.items():
            if self.path.startswith(prefix):
                self.prefix = prefix
                self.path = "/" + self.path[len(prefix):]
                if self.command=="GET":
                    module.Handler.do_GET(self)
                else:
                    module.Handler.do_POST(self)
                return True
        return False

    def do_GET(self):
        if self.online:
            if urlsplit(self.path).path=="/api/start":
                info=catalogue(online=True)
                info["tutor"]["authorized"]=authorized(self.headers.get("Cookie",""))
                return self.send(info)
            return self.send({},404)
        if self.headers.get("Host") != HOST:
            return self.send({},403)
        if self.guided():
            return
        if self.path=="/api/start":
            return self.send(catalogue())
        if self.path=="/api/tutor":
            return self.send({"service":"sql-tutor-v2"})
        if self.path in FILES:
            file,mime = FILES[self.path]
            return self.send((HERE/file).read_bytes(),mime=mime)
        self.send({},404)

    def do_POST(self):
        host = self.headers.get("Host")
        origin = "https://"+host if self.online and host else BASE
        if ((not self.online and host!=HOST) or self.headers.get("Origin")!=origin
                or self.headers.get_content_type()!="application/json"):
            return self.send({},403)
        if self.online and self.path not in AI_PATHS|{"/api/invite","/api/run","/api/explore"}:
            return self.send({},404)
        if not self.online and self.guided():
            return
        if self.path not in AI_PATHS|{"/api/run","/api/save","/api/invite","/api/explore"}:
            return self.send({},404)
        try:
            size = int(self.headers.get("Content-Length",0))
            if not 0<size<=65536:
                raise ValueError("数据过大，请减少输入。")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body,dict) or "apiKey" in body:
                return self.send({"error":"请求格式不正确。"},400)
            if self.path=="/api/invite" and not self.online:
                return self.send({},404)
            if self.online and self.path in AI_PATHS|{"/api/invite"}:
                if not invite_code() or not tutor.configured_key():
                    return self.send({"error":"站点尚未启用 AI，仍可使用 SQL 实验。"},503)
                if self.path=="/api/invite":
                    supplied=tutor.text(body.get("code",""),256).encode()
                    if not hmac.compare_digest(supplied,invite_code()):
                        return self.send({"error":"邀请码不正确。"},403)
                    expiry=str(int(time.time())+SESSION_SECONDS)
                    cookie=f"{COOKIE}={expiry}.{signature(expiry)}; Max-Age={SESSION_SECONDS}; Path=/; HttpOnly; Secure; SameSite=Strict"
                    return self.send({"authorized":True},cookie=cookie)
                if not authorized(self.headers.get("Cookie","")):
                    return self.send({"error":"请重新验证邀请码。"},401)
            if self.path=="/api/sql-review":
                return self.send(tutor.review(body))
            if self.path=="/api/questions":
                return self.send(tutor.questions(body))
            if self.path=="/api/tutor":
                return self.send(tutor.chat(body))
            if self.path=="/api/explore":
                if body.get("experiment")=="predict":
                    return self.send(predictions.prediction(body))
                if "review" in body:
                    return self.send(reviews.review(body))
                output = explore(body["key"],body["sql"],body.get("changes",{}),body.get("challenge"),
                                 deep=body.get("deep") is True,replay=body.get("replay") is True)
            else:
                output = run(body["key"],body["sql"],body.get("changes",{}),
                             replay=self.path=="/api/run" and body.get("replay") is True,
                             deep=self.path=="/api/save" or body.get("deep") is True)
            focus = reviews.record(body["key"],output) if body.get("deep") is True else None
            if focus:
                output["reviewFocus"] = dict(id=focus,name=reviews.CONCEPTS[focus][0])
            if self.path=="/api/save":
                if output.get("passed") is not False:
                    output["entry"] = save(body,output)
            self.send(output)
        except tutor.TutorError as exc:
            self.send({"error":str(exc)},502)
        except (sqlite3.Error,ValueError) as exc:
            self.send({"error":str(exc)},400)
        except (KeyError,TypeError,AttributeError,OverflowError,MemoryError,RecursionError):
            self.send({"error":"请检查输入类型、列值和查询规模。"},400)
        except OSError:
            self.send({"error":"无法写入本机学习记录。"},500)


class Server(ThreadingHTTPServer):
    allow_reuse_address = False


if __name__=="__main__":
    port = 8769 if "--tutor-port" in sys.argv else 8768 if "--alternate" in sys.argv else 8767
    HOST = f"127.0.0.1:{port}"
    BASE = "http://" + HOST
    for module in ORIGINALS.values():
        module.BASE = BASE
    try:
        server = Server(("127.0.0.1",port),Handler)
    except OSError:
        with urlopen(BASE+"/api/tutor", timeout=3) as response:
            if json.load(response).get("service")!="sql-tutor-v2":
                raise RuntimeError(f"Port {port} is in use")
        webbrowser.open(BASE)
    else:
        print(f"SQL Lab  {BASE}  (Ctrl+C to stop)", flush=True)
        if "--open" in sys.argv:
            webbrowser.open(BASE)
        with server:
            server.serve_forever()
