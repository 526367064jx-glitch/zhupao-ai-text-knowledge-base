#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""说话人 / 观点归属识别。

两类信息：
- speakers：文本里出现过的人（谁在说 / 谁的观点），带角色与出现次数；
- attribution：一句话交代“这段内容是谁的视角”，方便后期转写、二创时标注数据来源。

离线规则优先（永远可用），配置了 LLM 后可选用 AI 做更准的识别（失败自动回落）。
"""
import json
import re

# 常见“不是人名”的冒号前缀
_NOT_NAME = {
    "注意", "备注", "总结", "问题", "答案", "结论", "说明", "提示", "例", "例子", "参考",
    "引用", "原文", "正文", "附", "附录", "第一步", "第二步", "第三步", "方法", "步骤",
    "重点", "核心", "观点", "背景", "目标", "结果", "原因", "建议", "行动", "todo", "note",
    "tips", "tip", "ps", "by", "from", "to", "http", "https", "www", "时间", "地点", "人物",
    "事件", "内容", "标题", "来源", "链接", "日期", "版本", "注", "答", "问", "解说",
    "字幕", "翻译", "音效", "bgm", "画外音", "旁白说明",
}

_ROLE_HINT = [
    ("主持人", "主持人"), ("主播", "主持人"), ("嘉宾", "嘉宾"), ("嘉宾", "嘉宾"),
    ("受访", "受访者"), ("采访", "采访者"), ("讲师", "讲师"), ("老师", "老师"),
    ("同学", "提问者"), ("提问", "提问者"), ("观众", "观众"), ("网友", "网友"),
    ("记者", "记者"), ("客户", "客户"), ("老板", "老板"), ("员工", "员工"),
]

_TS_PREFIX = r"^\s*(?:[\[\(【]?\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?[\]\)】]?\s*)*"
_SPEAKER_LINE = re.compile(
    _TS_PREFIX + r"(?:[【\[])?([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9_·\-]{0,11})(?:】\]])?\s*[：:]\s*\S")
_SPEAK_INLINE = re.compile(_TS_PREFIX + r"([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9_·\-]{0,11})(?:】\]])?\s*[：:]\s*\S")
_VERB_MULTI = "说道|表示|认为|提到|强调|指出|分享|坦言|反问道|补充说|补充道|回答说|解释道|总结说"
_VERB_SINGLE = "说|问|答|讲|道"
_VERB = "%s|%s" % (_VERB_MULTI, _VERB_SINGLE)
# 多字动词：后面不必紧跟标点；单字动词：必须紧跟标点，避免把句子里的“问/说”误当动词
_SPEAK = re.compile(r"([\u4e00-\u9fff]{2,4})(?:(%s)|(%s)(?=[，。！？；、：,\"”」\s]))" % (
    _VERB_MULTI, _VERB_SINGLE))
# 单字动词（说/问/道…）太容易把“频道/顾问/知道”当人名：人物库只认多字引语动词
_REPORT = re.compile(r"([\u4e00-\u9fff·]{2,4})(?:%s)" % _VERB_MULTI)
# 名字里不该出现的字（动作/指代），出现就不是人名
_NAME_STOP = set("看想说要让把给被从对在是有个这那们我你他她它的了着过很都也还就才又再才")
_NOT_NAMES = {
    "今天", "明天", "昨天", "第一", "第二", "第三", "首先", "其次", "最后", "下面", "上面",
    "因此", "所以", "但是", "因为", "如果", "这个", "那个", "我们", "你们", "他们", "这些",
    "那些", "什么", "怎么", "为什么", "大家", "有人", "别人", "自己", "其实", "然后", "另外",
}
_QUOTED = re.compile(r"[“\"「]([^”\"」]{6,})[”\"」]")
_TITLE_SEP = re.compile(r"(访谈|对话|连麦|对谈|播客|直播|圆桌|专访|连线)")


def _clean(name, allow_single=False):
    name = (name or "").strip().strip("【】[]：:-—· ")
    name = re.sub(r"\s+", "", name)
    # 去掉粘连的动词与虚词尾巴（“李四说” → “李四”）
    name = re.sub(r"(?:%s)$" % _VERB_MULTI, "", name)
    name = re.sub(r"(?:%s)$" % _VERB, "", name)
    name = re.sub(r"[还也又则就再而且并]+$", "", name)
    # 去掉粘连的副词（“马云曾经”→“马云”）
    glued = re.sub(r"(?:曾经|一直|已经|总是|经常|终于|最终|还是|当然|确实|其实|真的|突然|立刻|马上|于是|然后|所以|但是|不过|而且|并且|或者|甚至|反正|毕竟|居然|竟然|果然|依然|仍然|始终|单纯地|单纯)$", "", name)
    if len(glued) >= 2:
        name = glued
    # 去掉称谓后缀（“何俊老师”→“何俊”）
    stripped = re.sub(r"(?:老师|先生|女士|小姐|博士|教授|校长|同学|总监|经理|师傅)$", "", name)
    if len(stripped) >= 2:
        name = stripped
    if not name or len(name) > 12:
        return ""
    if name.lower() in _NOT_NAME or name in _NOT_NAME:
        return ""
    if name in _NOT_NAMES:
        return ""
    if re.fullmatch(r"[\d\W_]+", name):
        return ""
    if len(name) == 1 and not allow_single and name not in ("我", "你", "他", "她"):
        return ""
    if any(ch in _NAME_STOP for ch in name) and name not in ("王五", "赵六"):
        return ""
    if not is_person_name(name):
        return ""
    return name


def _role_for(name, context=""):
    if name in ("作者", "本人", "笔者", "原作者"):
        return "作者"
    for kw, role in _ROLE_HINT:
        if kw and kw in name:
            return role
    return ""


def _dedupe(names):
    """去掉互为前缀/后缀的重复识别（张三 / 张三说 / 张三还）。"""
    names = sorted(set(names), key=len)
    kept = []
    for n in names:
        if any(n != k and (n.startswith(k) or k.startswith(n)) and len(k) >= 2 for k in kept):
            continue
        kept.append(n)
    return kept


def detect_rules(text, title=""):
    """纯规则识别：返回 {speakers:[{name,count,role}], attribution, mode}"""
    text = text or ""
    counts = {}
    order = []
    strong = set()   # 出现在“名字：内容”行首的，可信度更高

    def bump(name, line_based=False):
        if not name:
            return
        if name not in counts:
            counts[name] = 0
            order.append(name)
        counts[name] += 1
        if line_based:
            strong.add(name)

    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = _SPEAKER_LINE.match(line)
        if m:
            nm = _clean(m.group(1), allow_single=True)
            if nm in ("作者", "作者名", "原创", "文"):
                # “作者：张三” —— 冒号后面的才是人
                v = _clean(re.split(r"[：:]", line, 1)[-1].strip().split("　")[0].split()[0] if line else "")
                if v and not re.search(r"\d", v):
                    bump(v, "作者")
                continue
            if nm:
                bump(nm, line_based=True)

    # “某某说 / 某某认为”
    for m in _REPORT.finditer(text):
        # “李四说：” 这种行首前缀已由上面按行计入，这里不重复统计
        if text[m.end():m.end() + 1] in ("：", ":"):
            continue
        bump(_clean(m.group(1)))

    # “我是何俊 / 我叫张三”：自我介绍式署名，含人名最可靠的句式之一
    for m in re.finditer(r"(?:^|[\n。！？；;，,、\s])(?:我是|我叫|本人是|笔者是)([\u4e00-\u9fff·]{2,3}?)(?=(?:老师|先生|女士|小姐|博士|教授|校长|同学|总监|经理|师傅)?[，。！？；、,:：\s]|$)", text):
        bump(_clean(m.group(1)))

    # 引号里的长段话：捕获前置归属（“xxx：” 已覆盖），这里只补“xxx说”附近
    for m in _QUOTED.finditer(text):
        seg = text[max(0, m.start() - 14):m.start()]
        nm = re.search(r"([\u4e00-\u9fff]{2,4})(?:说|表示|认为|提到|强调|指出)[，,]?\s*$", seg)
        if nm:
            bump(_clean(nm.group(1)))

    seq = {n: i for i, n in enumerate(order)}
    canon = sorted(_dedupe(order), key=lambda n: seq.get(n, 999))
    merged = {n: 0 for n in canon}
    for name, c in counts.items():
        for n in canon:
            if name == n or name.startswith(n) or n.startswith(name):
                merged[n] += c
                break
        else:
            if name in merged:
                merged[name] += c
    speakers = []
    for name in canon:
        c = merged.get(name, 0)
        if c < 2 and len(order) > 6:
            continue
        base = next((s for s in strong if s == name or name.startswith(s) or s.startswith(name)), "")
        speakers.append({"name": name, "count": c,
                         "role": _role_for(name),
                         "_strong": bool(base)})
    speakers.sort(key=lambda x: (not x["_strong"], -x["count"], seq.get(x["name"], 999)))
    for s in speakers:
        s.pop("_strong", None)
    speakers = speakers[:12]

    attribution = build_attribution(speakers, text, title)
    return {"speakers": speakers, "attribution": attribution, "mode": "rules"}


def build_attribution(speakers, text, title=""):
    if not speakers:
        if _TITLE_SEP.search(title or ""):
            return "标题提示为访谈/对话，但正文未识别出明确说话人标注。"
        return ""
    main = speakers[0]
    if len(speakers) == 1 and main["name"] in ("作者", "本人", "笔者"):
        return "全文为作者本人的观点陈述。"
    if len(speakers) == 1:
        return "全文以「%s」的视角讲述。" % main["name"]
    if main["role"] == "主持人":
        others = [s["name"] for s in speakers[1:6] if s["name"] != "主持人"]
        if others:
            if main["name"] == "主持人":
                return "多人对话：由主持人串场，参与发言的有 %s。" % "、".join(others)
            return "多人对话：主持人为「%s」，参与发言的还有 %s。" % (main["name"], "、".join(others))
    tail = "、".join(s["name"] for s in speakers[1:6])
    return "多人对话：主要发声为「%s」，同场还有 %s。" % (main["name"], tail)


def detect(text, title="", cfg=None, use_ai=True):
    base = detect_rules(text, title)
    if not use_ai or not cfg:
        return base
    try:
        import llm
        if not llm.is_configured(cfg):
            return base
        out = llm.speakers(cfg, text, title)
    except Exception:  # noqa: BLE001
        out = None
    if not out:
        return base
    ai_sp = out.get("speakers") or []
    ai_sp = [{"name": _clean(s.get("name", "")) or s.get("name", ""),
              "count": int(s.get("count") or 0),
              "role": s.get("role") or ""} for s in ai_sp if s.get("name")]
    ai_sp = [s for s in ai_sp if s["name"]][:12]
    if not ai_sp:
        return base
    # 合并：AI 名单优先，保留规则里 AI 漏掉的（出现次数≥2）
    names = {s["name"] for s in ai_sp}
    for s in base["speakers"]:
        if s["name"] not in names and s["count"] >= 2:
            ai_sp.append(s)
    ai_sp.sort(key=lambda x: -x["count"])
    attribution = out.get("attribution") or build_attribution(ai_sp, text, title)
    return {"speakers": ai_sp, "attribution": attribution, "mode": "ai"}


def merge_manual(speakers, manual):
    """人工核对：manual=[{name,role}]，覆盖自动结果里的角色并补全缺失的人。"""
    by = {s["name"]: dict(s) for s in speakers or []}
    for m in manual or []:
        nm = _clean(m.get("name", "")) or (m.get("name") or "").strip()
        if not nm:
            continue
        cur = by.get(nm, {"name": nm, "count": 0, "role": ""})
        if m.get("role"):
            cur["role"] = m["role"]
        cur["manual"] = True
        by[nm] = cur
    out = list(by.values())
    out.sort(key=lambda x: (0 if x.get("manual") else 1, -x.get("count", 0)))
    return out


# ---------- v1.12 人名过滤：人物库只收"人名"，不收元数据/口语/角色 ----------
_EXTRA_NOT_NAME = set("""
模型 源文件 状态 bvid url cid 发布时间 频道 视频地址 视频标题 时长 简介 分类 标签 平台
来源 链接 标题 备注 封面 字幕 翻译 后期 解说 旁白 音效 bgm 授权 声明 下载 片头 片尾
比如 一般来 或者是 或者 简单 可以 废话不多 怎么用 严格来 严格 总体来 总体 其实不知
意义上来 程度上来 角度上来 方向上来 换句话 坦白 实测 视频 时长 里面 一直 互相 反复
按理 继续去 当时 每次 刚刚 人家 仍然 非常 包括 原理 反派 观众 创作者 老板 老师
同学 年轻人 初学者 普通人 心理学家 投资人 大家 自己 别人 讲真 说实话 事实上
理论上 实际上 基本上 本质上 一般来讲 总体来说 换句话讲 意味着 也就是说
红杉 高瓴 真格 经纬 线性 字节 阿里 腾讯 百度 谷歌 苹果 微软 英伟达 亚马逊 特斯拉 华为
小米 京东 美团 拼多多 快手 知乎 微博 得到 混沌 飞书 钉钉 语雀 豆包 智谱 海螺 可灵 即梦
通义 千问 文心 元宝 星火 天工 混元 盘古 大疆 比亚迪 宁德时代 商汤 旷视 云从 依图
讯飞 科大讯飞 网易 搜狐 新浪 头条 抖音 西瓜 火山 硅基流动 深度求索 印象笔记
""".split())
_GENERIC_ROLES = set("""
老师 同学 观众 作者 本人 笔者 原作者 博主 主播 主持人 嘉宾 受访者 记者 客户 老板
员工 网友 讲师 粉丝 朋友 大家 别人 自己 普通人 创作者 初学者 年轻人 青少年 高中生
心理学家 投资人 剪辑 字幕组 解说 配音 主持
""".split())
_BAD_CHARS = set("说问讲道看想说要让把给被从对在是有个这那们我你他她它的了着过很都也还就才又再并而但或如若则即虽因所之其以为等吗呢吧啊呀哦嗯嘛啥嘞啦咯呗哎诶唔唷呦不没跟和与及叫知确很最更太挺真好多少几第每各某本该此另同")
_BAD_TAIL = set("来去上下里外样么处边间候后前时年天日个月次点些种位个儿者们子头中出起开成到把被给让对在是有的了着过很都也还就才又再并而但或如若则即虽因所之其等吗呢吧啊呀哦嗯嘛啥嘞啦咯呗")
_BAD_HEAD = set("不没别很最更太挺真好多少几第每各某本该此另同再又也都就还才只仅全共总单双")



# ---------- 百家姓（常见单姓 + 复姓）：人物库只收“像人名”的词 ----------
_SURNAMES = set(
    "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜戚谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳酆鲍史唐费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮卞齐康伍余元卜顾孟平黄和穆萧尹姚邵湛汪祁毛禹狄米贝明臧计伏成戴谈宋茅庞熊纪舒屈项祝董梁杜阮蓝闵席季麻强贾路娄危江童颜郭梅盛林刁钟徐邱骆高夏蔡田樊胡凌霍虞万支柯昝管卢莫经房裘缪干解应宗丁宣贲邓郁单杭洪包诸左石崔吉钮龚程嵇邢滑裴陆荣翁荀羊於惠甄曲家封芮羿储靳汲邴糜松井段富巫乌焦巴弓牧隗山谷车侯宓蓬全郗班仰秋仲伊宫宁仇栾暴甘钭厉戎祖武符刘景詹束龙叶幸司韶郜黎蓟薄印宿白怀蒲邰从鄂索咸籍赖卓蔺屠蒙池乔阴郁胥能苍双闻莘党翟谭贡劳逄姬申扶堵冉宰郦雍却璩桑桂濮牛寿通边扈燕冀郏浦尚农温别庄晏柴瞿阎充慕连茹习宦艾鱼容向古易慎戈廖庾终暨居衡步都耿满弘匡国文寇广禄阙东瓯殳沃利蔚越夔隆师巩厍聂晁勾敖融冷訾辛阚那简饶空曾毋沙乜养鞠须丰巢关蒯相查后荆红游竺权逯盖益桓公"
)
_COMPOUND_SURNAMES = ("欧阳","上官","司马","诸葛","东方","皇甫","尉迟","公孙","慕容","夏侯","长孙","宇文","司徒","司空","令狐","西门","南宫","独孤","端木","百里","呼延","轩辕","公羊","闻人","澹台","公冶","宗政","濮阳","淳于","单于","太叔","申屠","公乘","万俟","赫连","拓跋","西门","钟离")
_SURNAME_NOISE = set("老大小阿某特定这那哪各每某该本此些")
_SURNAME_SET = _SURNAMES - _SURNAME_NOISE


def _has_surname(name):
    if name[:2] in _COMPOUND_SURNAMES:
        return len(name) >= 3
    return bool(name) and name[0] in _SURNAME_SET


_WORD_NOISE = (
    "比较", "文化", "科幻", "核心", "自己", "时候", "经常", "单纯", "经常", "感觉", "觉得",
    "相信", "高手", "小白", "新手", "老手", "大牛", "达人", "牛人", "山母", "不能", "可以",
    "可能", "应该", "需要", "知道", "明白", "问题", "方法", "工具", "方式", "内容", "信息",
    "知识", "数据", "时间", "空间", "地方", "东西", "事情", "情况", "状态", "结果", "原因",
    "目的", "意义", "价值", "作用", "影响", "关系", "结构", "逻辑", "系统", "过程", "阶段",
    "步骤", "方面", "角度", "程度", "水平", "能力", "经验", "教训", "机会", "挑战", "风险",
    "成本", "收益", "利润", "价格", "市场", "用户", "客户", "产品", "服务", "平台", "渠道",
    "流量", "粉丝", "账号", "视频", "文章", "文本", "文档", "图片", "音频", "网站", "软件",
    "模型", "算法", "概念", "理论", "原则", "规律", "趋势", "现象", "本质", "特点", "优势",
    "劣势", "优点", "缺点", "好处", "坏处", "困难", "答案", "技巧", "策略", "计划", "目标",
    "行动", "建议", "意见", "看法", "观点", "想法", "思路", "框架", "流程", "环节", "细节",
    "重点", "关键", "基础", "前提", "条件", "背景", "环境", "场景", "案例", "例子", "故事",
    "人物", "角色", "主题", "话题", "标题", "频率", "频道", "顾问", "启动", "支付", "文学",
)
_TAIL_WORDS = (
    "工具", "体裁", "字数", "要求", "标准", "路径", "清单", "模板", "步骤", "流程", "方法",
    "方式", "格式", "结构", "说明", "标题", "案例", "示例", "时间", "日期", "地址", "来源",
    "链接", "平台", "分类", "标签", "模型", "文件", "目录", "章节", "笔记", "课程", "问题",
    "答案", "结论", "原因", "结果", "背景", "目标", "建议", "行动", "重点", "核心", "要点",
    "技巧", "能力", "思维", "逻辑", "知识", "信息", "内容", "数据", "系统", "软件", "产品",
    "网站", "账号", "用户", "客户", "团队", "公司", "项目", "计划", "方案", "规则", "原则",
    "规律", "趋势", "现象", "本质", "价值", "意义", "经验", "教训", "策略", "路径", "入口",
    "渠道", "流量", "粉丝", "变现", "收入", "成本", "利润", "价格", "效率", "质量", "速度",
    "高度", "深度", "广度", "角度", "维度", "程度", "力度", "温度", "态度", "状态", "心态",
    "情绪", "感受", "体验", "印象", "记忆", "理解", "认知", "思考", "看法", "想法", "做法",
    "说法", "证据", "事实", "例子", "故事", "人物", "角色", "主角", "主题", "话题", "总结",
    "反思", "过程", "阶段", "环节", "框架", "公式", "核心", "工具", "高手", "新手", "小白",
    "大家", "自己", "时候", "依然", "始终", "比较", "文化", "科幻", "朋友", "同事", "领导",
    "家", "者", "员", "师", "生", "手",
)


def is_person_name(name):
    """严格过滤：人名 = 2-5 个汉字（可带 ·），不能是角色/元数据/口头语/句子片段。"""
    name = (name or "").strip()
    if not name or len(name) > 12:
        return False
    for w in _WORD_NOISE:
        if w in name and len(w) >= 2:
            return False
    for w in _TAIL_WORDS:
        if len(w) == 1:
            if name.endswith(w) and len(name) <= 2:
                return False
        elif name.endswith(w):
            return False
    low = name.lower()
    if name in _NOT_NAME or name in _NOT_NAMES or name in _EXTRA_NOT_NAME or name in _GENERIC_ROLES:
        return False
    if low in _NOT_NAME or low in _EXTRA_NOT_NAME or low in _GENERIC_ROLES:
        return False
    if not re.fullmatch(r"[\u4e00-\u9fff·]{2,5}", name):
        return False
    if any(ch in _BAD_CHARS for ch in name if ch != "·"):
        return False
    if name[0] in _BAD_HEAD or name[-1] in _BAD_TAIL:
        return False
    if name[-1] in "说问讲道":  # 结尾是动词说明是句子片段
        return False
    if len(name) >= 4 and name[0] in "一二三四五六七八九十几第每各某":  # "一鸣"可过，"一九八五"不过
        return False
    # 必须以常见姓氏开头（含复姓）。外文名带间隔号也放行。
    if "·" in name:
        parts = [x for x in name.split("·") if x]
        if len(parts) < 2 or any(len(x) < 1 or not re.fullmatch(r"[\u4e00-\u9fff]+", x) for x in parts):
            return False
    elif not _has_surname(name):
        return False
    return True
