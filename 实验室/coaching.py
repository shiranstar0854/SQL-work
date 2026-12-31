"""Per-message tutoring choices. No student score or persistent teaching stage."""
import re


STUCK = re.compile(r"不知道|不会(?:了|做|写)?[。！!？? ]*$|没(?:看|听|弄)?懂|不明白|不理解|不太?懂|卡住|没思路|搞不清")
NO_MORE = re.compile(r"(?:不用|不要|别|无需|不必|不想)(?:再|继续|接着)?(?:追问|出题|反问|问我|提问|往下问|问了)")
STOP = re.compile(r"(?:好[的了]?|明白了|懂了|知道了|谢谢你?|可以了|这题|我们|我)?[，, ]*"
                  r"(?:就到这[里儿]?|到此为止|先?不学了|先?结束(?:本次)?(?:对话|学习|练习)?|"
                  r"先?停(?:一?下|止|在这[里儿]?)?|下次再[学聊说]|(?:今天)?先?到这[里儿]?|不用回复了?)")

GUIDANCE = {
    "auto":"先回应最新发言。判断有偏差就指出最小分歧，结论对但理由错要分开说。能说明依据就简短确认并停下。"
           "提出假设时给一处可以验证的变化，把预想和实测分开。不要重复上一问或只换对象考读数。",
    "hint":"只给一句具体的观察提示，50 字以内。沿用刚才的对象，指出看哪一行、哪一列或只改哪个变量。"
           "不要透露目标值、规则、原因、改法或结论，不要再问刚问过的数值。",
    "example":"学生连续卡在同一步。换一种说法，用一条记录或两个假想值示范一个小步骤，明确标出假设。"
              "不要重复上一条提示，不给整题解法，不再出题。",
    "explain":"直接回答学生问的原因，结合具体证据把因果讲清楚。若学生只要原因不要答案，就不透露改法或目标列。"
              "不要要求再猜、再操作或用问题收尾。没有实测时只能用明确标注的假设。",
    "check":"只核对学生刚说的理解、预测理由或最新操作。区分数值是否相符和理由是否成立，给一条依据。"
            "没有足够证据时明确说缺什么，不替学生补理由。核对后结束，不追问、不布置下一题。",
}


def approach(body, question, history):
    """Buttons apply to one turn only. Use user messages, never SQL or assistant text."""
    choice = body.get("help","auto")
    if choice not in ("auto","hint","explain","check"):
        raise ValueError("请重新选择本轮帮助方式。")
    q = question.strip(" \n，,。！!？?")
    if STOP.fullmatch(q) or NO_MORE.fullmatch(re.sub(r"^我?(?:懂了|明白了|知道了)[，, ]*","",q)):
        return "stop"
    if choice!="auto":
        return choice
    # Negation applies to the thing being declined, not every clause in the request.
    no_hint = re.search(r"(?:别|不要|不用|不想|无需|不需要)(?:再|只|给我|听|给|要|一点|看)*(?:提示|线索)",q)
    # Declining the solution still allows a separate request for an explanation.
    q,no_answer = re.subn(r"(?:别|不要|不用|不想|无需|不需要)(?:再|直接|给我|听)*(?:讲|告诉我|给|说)?答案(?:列)?"," ",q)
    no_explanation = re.search(r"(?:别|不要|不用|不想|无需|不需要)(?:再|直接|给我|听|逐行|逐句)*(?:解释|讲解|讲原理|讲原因|说原因)",q)
    if re.search(r"(?:核对|确认|检查一下)(?:我的?|一下|这次|是否|理解|解释)|只核对|我这样理解对吗",q):
        return "check"
    if not no_hint and (no_explanation or re.search(r"只[^，。！？,]{0,4}(?:提示|线索|方向)|只.{0,6}看哪|只改哪|别说.{0,4}结果",q)):
        return "hint"
    if (body.get("key","").startswith("03.") and body.get("result") and
            re.search(r"一定(?:正确|对)|就说明|能证明",q) and not re.search("提示|线索",q)):
        return "check"
    if no_hint or re.search(r"为什么|为啥|怎么回事|是怎么.{0,6}的|干什么的|讲明白|讲清楚|直接(?:讲|说|告诉)|"
                            r"(?:这段|现在写的|这条|这个)\s*(?:代码|语句|查询|[Ss][Qq][Ll])?\s*(?:怎么理解|解释|讲解|解读)|"
                            r"(?:逐行|逐句|逐条|一行一行|一句一句)(?:地)?(?:解释|讲解|讲讲|分析|解读)|"
                            r"(?:帮我|请|能否|能不能|详细|具体|只|直接|再|^)(?:解释|讲解|说说|讲讲)",q):
        return "explain"
    if NO_MORE.search(q):
        return "check"
    if no_answer or re.search(r"提示|线索|(?:别|不要|不用).{0,5}(?:答案|结论|结果)|给.{0,3}方向",q):
        return "hint"
    if re.search(r"换个说法|换一种说法|换个例子",q):
        return "example"
    if STUCK.search(q):
        last = next((m["content"] for m in reversed(history) if m["role"]=="user"),"")
        if not body.get("dataChanged") and (STUCK.search(last) or re.search(r"给.{0,4}(?:提示|线索)",last)):
            return "example"
        return "hint"
    return "auto"


def instruction(kind, *, demo=False):
    boundary = "仅可引用已有演示原文。" if demo else "不提供整题 SQL。"
    return "\n本轮优先采用以下反馈方式。"+GUIDANCE[kind]+" "+boundary+"不宣布掌握或记录进度。"


def finish(reply,kind,fallback):
    """Guard explicit hint boundaries and remove unsolicited follow-up questions."""
    if kind=="hint":
        if len(reply)>100 or re.search(
                r"所以|因为|原因是|这说明|应该用|只需|只算|会先|只数|正确|去掉|删掉|改用|"
                r"换成\s*.?(?:SUM|COUNT)|答案|(?:结果|返回|等于|得到|只剩|合计)(?:是|为)?\s*[\d零一二三四五六七八九十]|"
                r"会(?:忽略|过滤|去重|合并|跳过)|(?:返回|结果为)\s*NULL|只(?:影响|改变|修改|保留)|"
                r"DISTINCT\s*(?:只)?作用[在于]\s*[\x60\w]+.{0,8}(?:不是|而非)|"
                r"(?:原表|表本身|原字段|字段名)(?:并|仍然)?(?:没|不)(?:会)?(?:变|改|动)|"
                r"只[是有]?[一两二三四五六七八九十\d]+(?:行|条|笔)|[=＝]\s*\d+",reply,re.I):
            return dict(local=True,reply=fallback)
    if kind in ("check","explain","example") and re.search("[?？]",reply):
        # Keep a complete explanation before a trailing question, never a half sentence.
        reply = re.sub(r"[^。！？!?\n]*[?？]", "", reply).strip()
        if not reply:
            return dict(local=True,reply=fallback)
    return dict(local=False,reply=reply)


def stop():
    return dict(local=True,reply="好，先到这里。")
