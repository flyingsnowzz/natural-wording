#!/usr/bin/env python3
"""可选的文本痕迹统计工具：只提示，不改写、不写回文件。

用法：
    python3 trace_lint.py 文件路径
    cat 文本 | python3 trace_lint.py
    python3 trace_lint.py --json 文件路径
    python3 trace_lint.py --coverage

输出的是识别强度提示，不是删除配额，也不是 AI 检测结果。
--coverage 只显示脚本对 patterns-zh.md 31 条中文模式的映射情况，不代表判定可靠。
"""

import re
import sys
from collections import Counter

ZH_WORDS = [
    "值得注意的是", "不可否认", "总体而言", "换句话说", "事实上", "总而言之",
    "至关重要", "深入探讨", "无缝", "闭环", "赋能", "助力", "驱动", "打造",
    "底层逻辑", "赛道", "抓手", "宏大叙事", "话语场", "本质上",
    "拆一拆", "盘一盘", "捋一捋", "划重点", "敲黑板", "说白了", "归根结底",
    "遮羞布", "揭开真面目", "戳穿谎言", "万能钥匙", "万能解药",
    # 补：拔高与评价类（对应 patterns-zh 12-17、trace-index 词表层）
    "彰显", "彰显着", "充分体现了", "深刻诠释", "有力印证", "生动展现",
    "不可或缺", "举足轻重", "弥足珍贵", "意义深远", "影响深远",
    "全新境界", "全新篇章", "全新入口", "效率的飞跃", "质的飞跃",
    "深刻的变化", "深刻的变革", "深刻的转变", "显著的变化",
    "完美融合", "和谐统一", "精心打造", "倾力打造", "致力于",
    "全方位", "多层次", "多维度", "显著提升", "大幅提升", "有效提升",
    # 补：套话收尾（对应 patterns-zh 31）
    "让我们拭目以待", "期待更多可能", "未来可期", "让我们共同期待",
    "综上所述", "总的来说", "不难看出", "不难发现", "由此可见",
    # 补：起跑式、假想敌、宣传语、借权威、知识免责（对应 #4/#5/#16/#17/#23）
    "让我们深入看看", "以下是你需要知道的", "进入正题", "无需多言",
    "不要误会", "我并不是说", "有人可能会说",
    "梦想天堂", "一站式", "极致体验", "全新可能", "全新视角",
    "专家认为", "研究表明", "业内一致认为", "可用信息有限", "目前资料有限",
]
EN_WORDS = [
    "delve", "pivotal", "crucial", "testament", "tapestry", "underscore",
    "showcase", "vibrant", "seamless", "robust", "additionally", "moreover",
    "in conclusion", "it is worth noting", "landscape", "realm",
    "game changer", "embark on", "unlock the", "navigate the", "testament to",
    "pivotal moment", "ever-evolving", "cutting-edge", "world-class",
]

# 每项为 (标签, 正则, flags)。注释中的 #N 对应 patterns-zh.md 条目号。
STRUCTURES = [
    ("二分对照壳", r"不是.{1,20}而是|不在于.{1,20}而在于|不是.{1,20}更是|不仅是.{1,25}更是|不只是.{1,20}而是|not (?:just|only|merely).{0,40}but", re.I),  # #1
    ("关联词对", r"一旦.{0,20}就|只有.{0,20}才|无论.{0,20}都|正是因为.{0,20}所以|随着.{0,20}的发展", 0),  # #30 部分
    ("步骤承接", r"(?:拆完|说完|看完|理完|梳理完).{0,10}(?:再|便|就)", 0),
    ("戏剧化揭露", r"扯下.{0,6}面具|撕下.{0,6}外衣|揭开.{0,6}真面目|戳穿.{0,6}谎言", 0),
    ("极值判断壳", r"最(?:残酷|可怕|麻烦|棘手|讽刺|吊诡).{0,8}(?:地方|之处)在于|真正可怕的是", 0),
    ("位置定位壳", r"(?:正在|恰恰|就)(?:这里|这一点上)|裂缝里|夹缝中", 0),
    ("协作口吻", r"作为\s*(?:AI|人工智能)|截至我的知识|希望这能帮助你|接下来我们将|我们先来看|下面我们", re.I),
    # 补：语法层面的模板（对应 patterns-zh 13/15/27/30、trace-index 句式层）
    ("拔高尾句", r"彰显(?:了|着)?.{0,25}(?:追求|价值|精神|实力|地位|理念|决心)|标志(?:着)?.{0,25}(?:新时代|新篇章|里程碑|重要一步|时刻)|体现(?:了)?.{0,20}(?:追求|理念|价值|决心)", 0),  # #13/#15
    ("时代背景开头", r"随着.{0,30}的发展|在.{0,25}的时代背景下|在.{0,25}的大背景下|在.{0,25}的背景下", 0),  # #30
    ("套话收尾", r"让我们拭目以待|期待更多可能|未来可期|让我们共同期待|综上(?:所述)?|总而言之|总的来说", 0),  # #31
    ("进行＋动词", r"进行(?:了)?.{2,8}(?:调整|测试|优化|检查|分析|研究|改进|升级)", 0),  # #27
    ("层叠的", r"(?:\S{2,8}的){3,}", 0),  # #26
    # P1-1：按条目号补齐 31 条中文模式的脚本映射。hint 表示弱提示，不单独作为修改依据。
    ("碎片收尾", r"(?:[^。！？\n]{1,12}[。！？]){3,}", 0),  # #2
    ("格言伪深度", r"(?:本质上|说到底|归根结底).{0,20}(?:是|就是)|(?:协作|沟通|成长|效率|信任)是.{0,10}的语言|真正的.{0,10}是.{0,15}", 0),  # #3
    ("起跑式铺垫", r"让我们(?:深入)?(?:看看|聊一聊|聊聊)|接下来让我们|以下是你需要知道的|下面(?:我们)?(?:来看|说说)|话不多说|进入正题|无需多言", 0),  # #4
    ("假想敌辩论", r"不要误会|别误会|我并不是说|并不是在|有人可能会说|你可能会(?:觉得|想)|有人会说.{0,20}但", 0),  # #5
    ("三项并列壳", r"[\u4e00-\u9fa5]{2,6}、[\u4e00-\u9fa5]{2,6}(?:和|以及|与)[一-龥]{2,10}", 0),  # #6
    ("破折号串联", r"[—–].{0,40}[—–]", 0),  # #8
    ("限定词堆叠", r"(?:也许|可能|或许|大概|应该).{0,8}(?:可能|或许|也许|大概)", 0),  # #9
    ("生造复合词", r"[\u4e00-\u9fa5]{2,6}[-－—][\u4e00-\u9fa5]{2,6}[-－—][\u4e00-\u9fa5]{2,6}(?:机制|体系|模式|方案|流程)", 0),  # #10
    ("被字句前置", r"被[^。；]{1,20}(?:后|时)，[^。；]{1,12}(?:其|该|将其|编辑|系统|团队)", 0),  # #11
    ("模糊关联", r"与[^。；]{1,15}有着?(?:密切|紧密|千丝万缕)的?联系|和[^。；]{1,15}关系密切", 0),  # #14
    ("回避是/有", r"作为[^。；]{1,20}[，,](?:设有|拥有|具备|提供)|serves as|stands as|functions as", re.I),  # #18
    ("装饰性粗体", r"\*\*[^*\n]{1,12}\*\*", 0),  # #19（弱提示，警示加粗不据此删除）
    ("装饰性标题", r"(?m)^#{1,6}\s*(?:[^\w\u4e00-\u9fa5\s]*[🚀✅→🔹⚡🎯⭐]|.{0,30}[|｜].{0,30})\s*$", 0),  # #20
    ("中文直引号", r"[\u4e00-\u9fa5]\"[^\"\n]{1,30}\"", 0),  # #21
    ("知识边界免责", r"关于这一点.{0,15}(?:信息|资料).{0,10}(?:有限|不多)|现有材料.{0,15}没有记载|可用信息.{0,10}有限", 0),  # #23
    ("谈论上一稿", r"这一段是(?:刚|刚刚|新)?补充的|前面(?:已经)?改成了|上一版(?:是|把)|之前写的是", 0),  # #25
    ("被字句堆叠", r"(?:被[^。；]{1,20}，){2,}", 0),  # #28
    ("四字格堆叠", r"(?:[\u4e00-\u9fa5]{4}[、，]){2,}[\u4e00-\u9fa5]{4}", 0),  # #29
]

# 31 条中文模式与脚本检测项的映射。regex/wordlist=可提示，hint=弱提示，custom=自定义统计。
PATTERN_COVERAGE = {
    1: ("二分对照壳", "regex"),
    2: ("碎片收尾", "hint"),
    3: ("格言伪深度", "hint"),
    4: ("起跑式铺垫", "regex"),
    5: ("假想敌辩论", "regex"),
    6: ("三项并列壳", "hint"),
    7: ("句式开头复读", "custom"),
    8: ("破折号串联", "hint"),
    9: ("限定词堆叠", "regex"),
    10: ("生造复合词", "regex"),
    11: ("被字句前置", "hint"),
    12: ("ZH_WORDS 高频词", "wordlist"),
    13: ("拔高尾句", "regex"),
    14: ("模糊关联", "regex"),
    15: ("拔高尾句", "regex"),
    16: ("ZH_WORDS 宣传语", "wordlist"),
    17: ("ZH_WORDS 借权威", "wordlist"),
    18: ("回避是/有", "regex"),
    19: ("装饰性粗体", "hint"),
    20: ("装饰性标题", "hint"),
    21: ("中文直引号", "hint"),
    22: ("CHATBOT 客服腔", "wordlist"),
    23: ("知识边界免责", "regex"),
    24: ("首句复读标题", "custom"),
    25: ("谈论上一稿", "regex"),
    26: ("层叠的", "regex"),
    27: ("进行＋动词", "regex"),
    28: ("被字句堆叠", "regex"),
    29: ("四字格堆叠", "hint"),
    30: ("时代背景开头", "regex"),
    31: ("套话收尾", "wordlist+regex"),
}
CHATBOT = [
    "I hope this helps", "Great question", "Let me know", "Would you like",
    "好问题", "希望这对您有帮助", "希望这对你有帮助", "如果您愿意",
    "当然可以", "很高兴为您", "很抱歉让您久等",
]


def read_input(path):
    if path:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    return sys.stdin.read()


def protected_spans(text):
    """代码块与行内代码不参与统计。"""
    spans = []
    for match in re.finditer(r"```.*?```|`[^`\n]+`", text, re.S):
        spans.append(match.span())
    return spans


def in_protected(pos, spans):
    return any(start <= pos < end for start, end in spans)


def count_hits(text, needles, spans, flags=0):
    found = Counter()
    for needle in needles:
        pattern = re.compile(re.escape(needle), flags)
        for match in pattern.finditer(text):
            if not in_protected(match.start(), spans):
                found[needle] += 1
    return found


def repeated_openings(text):
    """对应 patterns-zh #7：连续三句以相同二字/三字开头时提示一次。"""
    body = re.sub(r"```.*?```|`[^`\n]+`", "", text, flags=re.S)
    sentences = [s.strip() for s in re.split(r"[。！？!?]+", body) if s.strip()]
    hits = 0
    run_prefix = None
    run_len = 0
    for sentence in sentences:
        if re.match(r"^[\u4e00-\u9fa5]{2,3}", sentence):
            prefix = sentence[:3]
            if prefix == run_prefix:
                run_len += 1
            else:
                if run_len >= 3:
                    hits += 1
                run_prefix = prefix
                run_len = 1
        else:
            if run_len >= 3:
                hits += 1
            run_prefix = None
            run_len = 0
    if run_len >= 3:
        hits += 1
    return hits


def heading_repeat(text):
    """对应 patterns-zh #24：首个 Markdown 标题被首句原样复述时提示一次。"""
    heading = None
    for line in text.splitlines():
        match = re.match(r"^#{1,6}\s+(.+?)\s*$", line)
        if match:
            heading = match.group(1).strip()
            break
    if not heading:
        return 0
    body = re.sub(r"```.*?```|`[^`\n]+`", "", text, flags=re.S)
    body = re.sub(r"^#{1,6}\s+.*$", "", body, flags=re.M)
    first = next((s.strip() for s in re.split(r"[。！？!?\n]+", body) if s.strip()), "")
    return 1 if heading in first and len(first) <= 30 else 0


def collect_counts(text):
    """返回 (词表命中 Counter, 结构命中 dict, 聊天残留 Counter, 段落长度列表)。"""
    spans = protected_spans(text)
    words = count_hits(text, ZH_WORDS, spans) + count_hits(text, EN_WORDS, spans, re.I)
    structs = {}
    for label, pattern, flags in STRUCTURES:
        hits = [m for m in re.finditer(pattern, text, flags) if not in_protected(m.start(), spans)]
        if hits:
            structs[label] = len(hits)
    custom_hits = {
        "句式开头复读": repeated_openings(text),
        "首句复读标题": heading_repeat(text),
    }
    for label, count in custom_hits.items():
        if count:
            structs[label] = structs.get(label, 0) + count
    bot = count_hits(text, CHATBOT, spans, re.I)
    body = re.sub(r"```.*?```|`[^`\n]+`", "", text, flags=re.S)
    paragraphs = [len(p.strip()) for p in re.split(r"\n\s*\n", body) if p.strip()]
    return words, structs, bot, paragraphs


def score(text):
    """总量化分：词表命中 + 结构命中 + 聊天残留。仅用于对照，不代表文本质量。"""
    words, structs, bot, _ = collect_counts(text)
    return sum(words.values()) + sum(structs.values()) + sum(bot.values())


def coverage_report():
    print("patterns-zh 中文模式映射（仅表示脚本有对应提示项，不代表单项判定可靠）")
    print("-" * 60)
    for num in range(1, 32):
        label, strength = PATTERN_COVERAGE[num]
        print(f"  {num:02d}. {label} [{strength}]")
    print("-" * 60)
    total = len(PATTERN_COVERAGE)
    print(f"映射覆盖：{total}/31 = {total / 31:.0%}")


def report(text):
    spans = protected_spans(text)
    print("文本痕迹统计（识别强度提示，不是删除配额，也不是 AI 检测结果）")
    print("-" * 60)

    zh = count_hits(text, ZH_WORDS, spans)
    en = count_hits(text, EN_WORDS, spans, re.I)
    words = zh + en
    if words:
        print("高频词命中：")
        for word, count in words.most_common():
            print(f"  {word}: {count}")
    else:
        print("高频词命中：无")

    print("结构模板命中：")
    any_struct = False
    for label, pattern, flags in STRUCTURES:
        hits = [m for m in re.finditer(pattern, text, flags) if not in_protected(m.start(), spans)]
        if hits:
            any_struct = True
            print(f"  {label}: {len(hits)}")
            for match in hits[:3]:
                snippet = match.group(0).replace("\n", " ")[:40]
                print(f"    - {snippet}")
    custom_hits = {
        "句式开头复读": repeated_openings(text),
        "首句复读标题": heading_repeat(text),
    }
    for label, count in custom_hits.items():
        if count:
            any_struct = True
            print(f"  {label}: {count}")
    if not any_struct:
        print("  无")

    bot = count_hits(text, CHATBOT, spans, re.I)
    if bot:
        print("聊天残留命中：")
        for phrase, count in bot.most_common():
            print(f"  {phrase}: {count}")

    body = re.sub(r"```.*?```|`[^`\n]+`", "", text, flags=re.S)
    dashes = body.count("—") + body.count("–")
    colons = body.count("：") + body.count(":")
    print("标点密度：破折号 %d，冒号 %d（按语义判断，不设硬门槛）" % (dashes, colons))

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    lengths = [len(p) for p in paragraphs]
    if lengths:
        short = sum(1 for n in lengths if n < 40)
        long = sum(1 for n in lengths if n > 250)
        print(f"段落数：{len(lengths)}，短段 {short}，厚段 {long}")
        runs = Counter()
        run = 1
        for i in range(1, len(lengths)):
            same = (lengths[i] < 40) == (lengths[i - 1] < 40)
            run = run + 1 if same else 1
            runs[run] += 1
        max_run = max(runs) if runs else 0
        if max_run >= 3:
            print(f"  注意：存在连续 {max_run} 段同类长度，检查段落节奏")

    print("-" * 60)
    print(f"patterns-zh 映射覆盖：{len(PATTERN_COVERAGE)}/31（仅表示有对应提示项）")
    print("请回到原文语境逐条判断。单次出现且读感自然的不算问题。")


def main():
    args = sys.argv[1:]
    json_mode = "--json" in args
    coverage_mode = "--coverage" in args
    args = [a for a in args if a not in ("--json", "--coverage")]
    if coverage_mode:
        coverage_report()
        return
    text = read_input(args[0] if args else None)
    if json_mode:
        import json
        words, structs, bot, paragraphs = collect_counts(text)
        print(json.dumps({
            "score": score(text),
            "word_hits": dict(words),
            "structure_hits": structs,
            "chatbot_hits": dict(bot),
            "paragraph_lengths": paragraphs,
        }, ensure_ascii=False, indent=2))
    else:
        report(text)


if __name__ == "__main__":
    main()
