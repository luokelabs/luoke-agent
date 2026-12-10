# SPDX-License-Identifier: Apache-2.0
"""界面语言（beta 2.1 加英文，luoke-tasks#7）。核心出给窗口的字（卡片、出错提示、通知）按窗口说的语言出。

窗口每个请求都带 `Accept-Language`（`en` 或 `zh-Hans`，主窗口的 `L10n.header`）；核心记下最近一次的
（`set_from_header`），后台拼卡片、发通知也照它。窗口还没说过时照环境变量 `LUOKE_LANG`（`en` 是英文，没有或别的值
都是中文；螺壳本体起核心时设，评测程序也认它），每次用时读，不在导入时读死：窗口还没开过时后台问的简报也是对的语言。
模型任务（`explain`、`hello`、`brief`）拼提示词时也照 `lang()`。

`t("还有 {n} 件", n=3)`：中文原文就是键，`{名字}` 照 str.format 填。英文表在 `l10n/en.json`，
没有的照原文，所以没译完的地方是中文，不会空着。和窗口那边（`window/.../L10n.swift`）各管各的表。"""
from __future__ import annotations

import json
import os
import re
import threading

_lock = threading.Lock()
_lang: str | None = None        # 窗口说过的；None：还没说过，照 LUOKE_LANG
_tables: dict = {}


def from_env() -> str:
    """环境变量 `LUOKE_LANG`：en 是英文，别的（没有、zh、写错的）都是中文"""
    return "en" if os.environ.get("LUOKE_LANG", "").strip().lower() == "en" else "zh"


def lang() -> str:
    """现在用的：zh 或 en"""
    return _lang or from_env()


def set_lang(value: str) -> bool:
    """改语言；变了返回 True"""
    global _lang
    value = "en" if value == "en" else "zh"
    with _lock:
        changed, _lang = lang() != value, value
        if changed:
            _cache.clear()
    return changed


def reset() -> None:
    """忘掉窗口说过的，回到照 `LUOKE_LANG`（测试用）"""
    global _lang
    with _lock:
        _lang = None


def parse(header: str | None) -> str | None:
    """Accept-Language → zh / en；没给就是 None（不改）"""
    if not header:
        return None
    first = header.split(",")[0].split(";")[0].strip().lower()
    if not first:
        return None
    return "zh" if first.startswith("zh") else "en"


def set_from_header(header: str | None) -> bool:
    got = parse(header)
    return set_lang(got) if got else False


def table(name: str) -> dict:
    with _lock:
        if name not in _tables:
            path = os.path.join(os.path.dirname(__file__), "l10n", f"{name}.json")
            try:
                with open(path, encoding="utf-8") as f:
                    got = json.load(f)
            except (OSError, ValueError):
                got = {}
            _tables[name] = got if isinstance(got, dict) else {}
        return _tables[name]


def zh(text: str, **values) -> str:
    """要留着的字（notices、卡片）按中文存：出口（`outgoing`）每次照当时的语言译。存译好的，用户换了语言它就换不回来了"""
    return text.format(**values) if values else text


def t(text: str, **values) -> str:
    """中文原文进，当前语言的字出（马上就发出去的字用；要留着的用 `zh`）"""
    out = table("en").get(text, text) if lang() == "en" else text
    if values:
        if out is not text:
            out = singular(out, lambda k: values.get(k))
            # 填进去的名字也译（「{name}未运行」的 name 是应用的中文名：#206「螺壳记忆 is not running」）
            values = {k: ui(v) if isinstance(v, str) and CJK.search(v) else v for k, v in values.items()}
        try:
            return out.format(**values)
        except (KeyError, IndexError, ValueError):
            return text.format(**values)
    return out


def has_word(text: str, word: str) -> bool:
    """英文的那一句里有没有这个词（不分大小写）。词的头尾是字母或数字时要整词：`AI` 不认成 said 里的 ai。
    模型任务核英文答案用；中文的照旧是子串"""
    left = r"(?<![A-Za-z0-9])" if word[:1].isascii() and word[:1].isalnum() else ""
    right = r"(?![A-Za-z0-9])" if word[-1:].isascii() and word[-1:].isalnum() else ""
    return re.search(left + re.escape(word) + right, text, re.I) is not None


def contains(text: str, word: str, lang: str) -> bool:
    """模型的答案里有没有这个字眼：中文照旧是不分大小写的子串；英文时拉丁字母的按整词（`has_word`）"""
    if lang == "en" and word.isascii():
        return has_word(text, word)
    return word.lower() in text.lower()


# ---- 出口：发给窗口的字统一译（各应用页、卡片、工具报的字） ---------------------------------------------------
# 各页的源码照写中文，不逐行改：核心把要发给窗口的 JSON 交给 `outgoing`，界面是英文时把里面给人看的字译掉。
# 表 `l10n/en_ui.json` 的键是「归一」后的原文：「」里的内容和数字换成 `{}`（`norm`），译文里 `{0}`、`{1}` 按出现的
# 顺序填回原值（「」里的值先查一遍表，能译就译，比如「设置」）。大小的单位不分：表里写的是 MB，原文是 GB 也对得上，
# 译文里照原文的单位写。整句查不到，从大到小拆开（「 · 」「：」「；」「，」「、」）逐段查，一段查得到就不再往下拆；
# 查不到的照原文（用户的邮件标题、人名、文件名不会被改）。
import re as _re

CJK = _re.compile(r"[㐀-鿿]")
_QUOTED = r"「(?:[^「」]|「[^「」]*」)*」"          # 里面可以再套一层（记忆的一条里提到「某某」）
_SLOT = _re.compile(r"「((?:[^「」]|「[^「」]*」)*)」|(\d+(?:\.\d+)?)")
# 拆一句的先后：先拆大的（「下载的文件，多数可重新获取 · 可释放 2 GB」先按「 · 」分，前半句才对得上表）
_LEVELS = (" · ", "：", "；", "，", "、")
_SPLITTERS = [_re.compile(f"({_QUOTED})|({_re.escape(x)})") for x in _LEVELS]
_SENTENCE = _re.compile(r"(?<=。)(?=.)", _re.S)
_UNIT = r"(KB|MB|GB|TB|PB|字节)"
_UNIT_SLOT = _re.compile(r"\{\} " + _UNIT)
_UNIT_EN = {"字节": "bytes"}
_PUNCT = {"：": ": ", "，": ", ", "；": "; ", " · ": " · ", "、": ", "}

# 数量是 1 时英文用单数：译文里「{0} items」这样的数后面跟着的名词，值是 1 就换成单数（只换这张表里有的词，别的照写）
SINGULAR = {"items": "item", "emails": "email", "files": "file", "senders": "sender", "rules": "rule", "times": "time",
            "caches": "cache", "duplicates": "duplicate", "installers": "installer", "memories": "memory",
            "records": "record", "apps": "app", "filters": "filter", "minutes": "minute", "hours": "hour", "days": "day",
            "letters": "letter", "places": "place", "bills": "bill", "notices": "notice", "picks": "pick",
            "kinds": "kind", "characters": "character", "things": "thing", "pieces": "piece", "groups": "group",
            "folders": "folder", "bytes": "byte", "people": "person", "matches": "match", "messages": "message", "tasks": "task",
            "drafts": "draft", "checks": "check", "permissions": "permission", "cleanups": "cleanup"}
_COUNT_NOUN = _re.compile(r"\{(\w+)\} ((?:(?:rebuildable|login|more|new|old|earlier|automatic|smaller|sent|broken) )*)([a-z]+)")


def singular(template: str, value) -> str:
    """译文模板里「{名} 名词」：这个数是 1 时名词换成单数（`value(名)` 取值；位置号是 "0"、"1"……）"""
    def one(m):
        word = m.group(3)
        if word in SINGULAR and str(value(m.group(1))).strip() == "1":
            return "{" + m.group(1) + "} " + m.group(2) + SINGULAR[word]
        return m.group(0)
    return _COUNT_NOUN.sub(one, template)


# 拼起来时名字在前的几种（扫描「Bun 缓存」「Docker 数据」）：名字不是中文的，按英文的说法放回去
_NAMED = [(_re.compile(r"^([^㐀-鿿「」]+?) ?的?缓存$"), "{0} cache"), (_re.compile(r"^([^㐀-鿿「」]+?) ?的?数据$"), "{0} data"),
          (_re.compile(r"^([^㐀-鿿「」]+?) ?的?文件夹$"), "{0} folder"),
          # 扫描的自动清理记的标题（它的 `autoTitle`）：后面是文件名，照原样
          (_re.compile(r"^安装包 ([^「」：；]+)$"), "Installer {0}"), (_re.compile(r"^重复的 ([^「」：；]+)$"), "Duplicate of {0}"),
          (_re.compile(r"^临时文件夹 ([^「」：；]+)$"), "Temporary folder {0}")]
# 末尾括号里的一段（几个邮箱时标题后面跟的「（me@example.com）」、处理结果后面的「（12月7日）」）：前面照常译，括号里能译就译
_TAIL = _re.compile(r"^(.*\S)（([^（）]+)）$")
# 不是给人看的：标识、动作、上下文（点按时原样送回）、数据模型
SKIP_KEYS = frozenset({"id", "component", "child", "children", "surfaceId", "catalogId", "version", "context", "event",
                       "action", "icon", "url", "path", "variant", "updateDataModel", "key", "ref", "source",
                       "tool", "app", "kind", "category", "page", "args", "value", "values", "account", "sender",
                       "subject", "from", "to", "file", "folder", "query", "q"})


def norm(text: str) -> tuple:
    """原文 → (键, 填回的值)"""
    values: list = []

    def slot(m):
        if m.group(1) is not None:
            values.append(m.group(1))
            return "「{}」"
        values.append(m.group(2))
        return "{}"
    return _SLOT.sub(slot, text), values


_formats: list = []


def _format_patterns() -> list:
    """`t()` 的表（`l10n/en.json`）里带 {名字} 的键，做成正则：核心先拼好、后来才译的（启动时的提示）也认得"""
    if not _formats:
        for zh, en in table("en").items():
            names = _re.findall(r"\{(\w+)\}", zh)
            if names:
                parts = _re.split(r"\{\w+\}", zh)
                rx = "".join(_re.escape(p) + ("(.+?)" if i < len(names) else "") for i, p in enumerate(parts))
                _formats.append((_re.compile("^" + rx + "$"), names, en))
    return _formats


# `en_ui` 里带 {名字} 的键：句子里嵌着名字、名单、时间的（「已加入 {name} …」），整句查不到，照样子认。名字按叫法管认什么：
# n、m 是数，size、used、total 是大小，when 是时间，w 是分类的词（`_KINDS`）；别的是一小段字，不跨句子
_KINDS = {"通知": ("notification", "notifications"), "推广邮件": ("promotion", "promotions"), "订阅邮件": ("newsletter", "newsletters"),
          "账单": ("bill", "bills"), "收据": ("receipt", "receipts"), "社交通知": ("social notification", "social notifications"),
          "安全提醒": ("security alert", "security alerts"), "快递通知": ("delivery notice", "delivery notices")}
_SIZE = r"([\d.]+ (?:KB|MB|GB|TB|PB|字节))"
_SLOT_RX = {"n": r"(\d+)", "m": r"(\d+)", "size": _SIZE, "used": _SIZE, "total": _SIZE, "w": "(" + "|".join(_KINDS) + ")",
            "when": r"((?:\d+年)?\d+月\d+日(?: \d+:\d+)?|(?:今天|昨天|明天)(?: \d+:\d+)?|[\d-]+)", "word": "([^「」]+?)",
            "subject": "(.+?)", "why": "(.+?)", "done": "(.+?)"}
# 一小段字：不跨句子、不跨段（「 · 」「；」）、不跨括号，也不跨前面的小标题（「临时文件：npm 遗留的……」的名字是 npm）
_ANY = r"((?:(?! · )[^。！？；：（）\n]){1,120}?)"
_named_keys: list = []


def _named_patterns() -> list:
    """`en_ui` 里带 {名字} 的键做成正则；字多的在前（「{names} 等 {n} 个文件」先于「{names} 等 {n} 处」这类更短的）"""
    if not _named_keys:
        found = []
        for zh_key, en in table("en_ui").items():
            names = _re.findall(r"\{([a-z]+)\}", zh_key)
            if names:
                parts = _re.split(r"\{[a-z]+\}", zh_key)
                rx = "".join(_re.escape(p) + (_SLOT_RX.get(names[i], _ANY) if i < len(names) else "")
                             for i, p in enumerate(parts))
                found.append((len("".join(parts)), _re.compile("^" + rx + "$"), names, en))
        found.sort(key=lambda x: -x[0])
        _named_keys.extend(x[1:] for x in found)
    return _named_keys


_QUOTES = _re.compile(r"^(?:「[^「」]+」)+$")


def _slot_words(v: str) -> str:
    """填进句子里的一段：「桌面」「下载」和 A、B 这样的名单逐个译、用英文的逗号连，别的整段译；译不了的照原样"""
    if _QUOTES.match(v):
        return ", ".join(f"“{_whole(x) or x}”" for x in _re.findall(r"「([^「」]+)」", v))
    got = _whole(v) if CJK.search(v) else None
    if got is None and "、" in v:
        return ", ".join((_phrase(x) or x) if CJK.search(x) else x for x in v.split("、"))
    return got or ((_phrase(v) or v) if CJK.search(v) else v)


def _named(text: str) -> str | None:
    for rx, names, en in _named_patterns():
        m = rx.match(text)
        if not m:
            continue
        vals = dict(zip(names, m.groups()))
        for k, v in vals.items():
            if k == "w":
                vals[k] = _KINDS[v][0 if vals.get("n") == "1" else 1]
            elif k in ("size", "used", "total"):
                vals[k] = v.replace("字节", "bytes")
            else:
                vals[k] = _slot_words(v)
        return singular(en, vals.get).format(**vals)
    return None


# 「A、B 等」：没全列出来的一串名字（处理记录的发件人）。要有顿号，或者是英文名字，免得把正文里的「……等」当成名单
_OTHERS = _re.compile(r"^([^：:，,（(。；！？「」·]+?) ?等$")


def _and_others(text: str) -> str | None:
    m = _OTHERS.match(text)
    if not m or not ("、" in m.group(1) or m.group(1)[-1].isascii()):
        return None
    names = [i.strip() for i in m.group(1).split("、") if i.strip()]
    return ", ".join((_whole(i) or i) if CJK.search(i) else i for i in names) + " and others"


# 「来自 A、B 等。」：应用拼好的一串来源（发件人、记忆的来源）。名字能译的译、别的照原样；
# 带数字、冒号、括号、逗号的不认（「来自 3 个发件人」「来自邮件：……」各有各的键）
_FROM = _re.compile(r"^来自 ?([^\d：:，,（(。；]+?)( ?等)?(。)?$")


def _from_list(text: str) -> str | None:
    m = _FROM.match(text)
    if not m:
        return None
    items = [i.strip() for i in m.group(1).split("、") if i.strip()]
    if not items:
        return None
    names = [(_whole(i) or i) if CJK.search(i) else i for i in items]
    return "From " + ", ".join(names) + (" and others" if m.group(2) else "") + ("." if m.group(3) else "")


# 记忆问「这类邮件以后都自动……？」的几种写法（luoke-mem `learn._habit_offers` 现在的，和它 2026-11-16 以前存下来的）：
# 发件人照原样，类别和做法是固定的几个。类别不放进表里：「工作」「个人」单独出现时多半是用户自己起的名字
_HABIT = _re.compile(r"^(?:以后)?「(?P<who>[^「」]+)」的(?:「(?P<cat>[^「」]+)」)?邮件，?(?:都)?自动"
                     r"(?P<act>归档|标成已读|加上标签「(?P<label>[^「」]+)」)(?P<ask>？)?$")
_HABIT_KIND = {"工作": "work", "个人": "personal", "财务": "finance", "通知": "notification", "促销": "promotional",
               "社交": "social", "可疑": "suspicious", "其他": "other"}


def _habit(text: str) -> str | None:
    m = _HABIT.match(text)
    if not m or (m.group("cat") and m.group("cat") not in _HABIT_KIND):
        return None
    mail = (_HABIT_KIND[m.group("cat")] + " " if m.group("cat") else "") + f"emails from “{m.group('who')}”"
    said = {"归档": f"archive {mail}", "标成已读": f"mark {mail} as read"}.get(
        m.group("act"), f"label {mail} as “{m.group('label')}”")
    return f"Automatically {said}" + ("?" if m.group("ask") else "")


_unit_keys: dict = {}


def _any_unit(key: str) -> str | None:
    """表里这一句写的是别的大小单位：译文换成原文的单位"""
    if not _UNIT_SLOT.search(key):
        return None
    if not _unit_keys:
        for zh_key, en in table("en_ui").items():
            if _UNIT_SLOT.search(zh_key):
                _unit_keys.setdefault(_UNIT_SLOT.sub("{} ?", zh_key), en)
    got = _unit_keys.get(_UNIT_SLOT.sub("{} ?", key))
    if got is None:
        return None
    units = [m.group(1) for m in _re.finditer(r"\{\}(?: " + _UNIT + ")?", key)]

    def unit(m):
        u = units[int(m.group(1))] or m.group(2)
        return "{" + m.group(1) + "} " + _UNIT_EN.get(u, u)
    return _re.sub(r"\{(\d+)\} " + _UNIT, unit, got)


def _whole(text: str) -> str | None:
    ui_table = table("en_ui")
    if text in ui_table:
        return ui_table[text]
    key, values = norm(text)
    got = ui_table.get(key) or table("en").get(text) or _any_unit(key)
    if got is None:
        listed = _from_list(text) or _habit(text) or _named(text) or _and_others(text)
        if listed is not None:
            return listed
        for rx, names, en in _format_patterns():
            m = rx.match(text)
            if m:
                vals = {n: (_whole(v) or v) if CJK.search(v) else v for n, v in zip(names, m.groups())}
                try:
                    return singular(en, lambda k: vals.get(k)).format(**vals)
                except (KeyError, IndexError, ValueError):
                    return None
        for rx, en in _NAMED:
            m = rx.match(text)
            if m:
                return en.format(m.group(1))
        return None
    got = singular(got, lambda k: values[int(k)] if k.isdigit() and int(k) < len(values) else None)
    values = [(_whole(v) or v) if CJK.search(v) else v for v in values]
    try:
        return _re.sub(r"\{(\d+)\}", lambda m: values[int(m.group(1))] if int(m.group(1)) < len(values) else "", got)
    except (IndexError, ValueError):
        return None


_cache: dict = {}


def _split(text: str, level: int) -> list:
    """按这一级的分隔符拆成几段，「」里面的不拆"""
    parts, at = [], 0
    for m in _SPLITTERS[level].finditer(text):
        if m.group(2):
            parts.append(text[at:m.start()])
            at = m.end()
    return parts + [text[at:]]


def _pieces(text: str, level: int = 0) -> str | None:
    """从大到小拆开逐段译：整段有译法就用，没有再往下拆；一段都没译成是 None"""
    while level < len(_LEVELS):
        parts = _split(text, level)
        if len(parts) > 1:
            break
        level += 1
    else:
        return None
    done, any_done = [], False
    for p in parts:
        got = _phrase(p.strip(), level + 1) if CJK.search(p) else None
        any_done = any_done or got is not None
        done.append(p if got is None else got)
    if not any_done:
        return None
    # 分隔符：两边都是英文才换成英文的写法
    sep, out = _LEVELS[level], done[0]
    for before, after in zip(done, done[1:]):
        out += (sep if CJK.search(before[-1:] + after[:1]) else _PUNCT[sep]) + after
    return out


def _left(text: str) -> bool:
    """“”外面还有没有中文（里面的是用户的内容）"""
    return bool(CJK.search(_re.sub(r"“[^“”]*”", "", text)))


def _phrase(text: str, level: int = 0) -> str | None:
    """一段的译法；译不了是 None。拆开的（「记忆想问：……」「邮件助手 · 11月5日：……」）能译的段换掉，别的段
    （多是邮件、记忆里的原话）照原样"""
    got = _whole(text)
    if got is None and text.endswith("。"):
        got = _whole(text[:-1])
        got = got + "." if got else None
    if got is None and text[-1:] not in "？。":
        # 右边栏「历史」的标题去掉了问句的问号（「记忆想问：「在读博士」，对吗 · 已确认」）
        # 译文里的问号留着，英文少了它读不通
        got = _whole(text + "？")
    if got is None:
        # 连着的几句：每一句都译得了才换（邮件摘要、记忆的原话里碰巧有一句认得的，不换成半中半英）
        said = _SENTENCE.split(text)
        if len(said) > 1:
            each = [_phrase(x) or x for x in said]
            if not any(_left(x) for x in each):
                got = " ".join(x[:-1] + "." if x.endswith("。") else x for x in each)
    if got is None:
        got = _pieces(text, level)
    if got is None:
        m = _TAIL.match(text)
        if m:
            head, inner = _phrase(m.group(1), level), ui(m.group(2))
            if head is not None and not CJK.search(inner):
                got = f"{head} ({inner})"
    return got


def ui(text: str) -> str:
    """给人看的一句：英文界面时能译就译，不能就原样"""
    if lang() != "en" or not isinstance(text, str) or not CJK.search(text):
        return text
    if text in _cache:
        return _cache[text]
    got = _phrase(text)
    out = got if got is not None else text
    if len(_cache) < 20000:
        _cache[text] = out
    return out


def outgoing(obj, key: str | None = None):
    """发给窗口的 JSON：给人看的字段译掉（`SKIP_KEYS` 以外、含中文的字串）。中文界面原样返回。"""
    if lang() != "en":
        return obj
    if isinstance(obj, dict):
        return {k: (v if k in SKIP_KEYS else outgoing(v, k)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [outgoing(v, key) for v in obj]
    if isinstance(obj, str):
        return ui(obj)
    return obj
