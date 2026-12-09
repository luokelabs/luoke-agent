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


def t(text: str, **values) -> str:
    """中文原文进，当前语言的字出"""
    out = table("en").get(text, text) if lang() == "en" else text
    if values:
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
# 顺序填回原值（「」里的值先查一遍表，能译就译，比如「设置」）。整句查不到，按「 · 」「：」「，」「；」拆开逐段查，
# 每段都查得到才换；查不到的照原文（用户的邮件标题、人名、文件名不会被改）。
import re as _re

CJK = _re.compile(r"[㐀-鿿]")
_SLOT = _re.compile(r"「([^」]*)」|(\d+(?:\.\d+)?)")
_SPLIT = _re.compile(r"( · |：|，|；)")
_PUNCT = {"：": ": ", "，": ", ", "；": "; ", " · ": " · "}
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


def _whole(text: str) -> str | None:
    ui_table = table("en_ui")
    if text in ui_table:
        return ui_table[text]
    key, values = norm(text)
    got = ui_table.get(key) or table("en").get(text)
    if got is None:
        listed = _from_list(text)
        if listed is not None:
            return listed
        for rx, names, en in _format_patterns():
            m = rx.match(text)
            if m:
                vals = {n: (_whole(v) or v) if CJK.search(v) else v for n, v in zip(names, m.groups())}
                try:
                    return en.format(**vals)
                except (KeyError, IndexError, ValueError):
                    return None
        return None
    values = [(_whole(v) or v) if CJK.search(v) else v for v in values]
    try:
        return _re.sub(r"\{(\d+)\}", lambda m: values[int(m.group(1))] if int(m.group(1)) < len(values) else "", got)
    except (IndexError, ValueError):
        return None


_cache: dict = {}


def ui(text: str) -> str:
    """给人看的一句：英文界面时能译就译，不能就原样"""
    if lang() != "en" or not isinstance(text, str) or not CJK.search(text):
        return text
    if text in _cache:
        return _cache[text]
    got = _whole(text)
    if got is None:
        # 拼起来的一句（「记忆想问：……」「邮件助手 · 11月5日：……」）：能译的段换掉，别的段（多是邮件、记忆里的原话）照原样
        parts = _SPLIT.split(text)
        if len(parts) > 1:
            done, any_done = [], False
            for i, p in enumerate(parts):
                if i % 2:
                    done.append(p)
                elif not CJK.search(p) or not p.strip():
                    done.append(p)
                else:
                    w = _whole(p.strip())
                    any_done = any_done or w is not None
                    done.append(w if w is not None else p)
            if any_done:
                # 分隔符：两边都是英文才换成英文的写法
                out_parts = []
                for i, p in enumerate(done):
                    if i % 2 and p in _PUNCT and not CJK.search(done[i - 1][-1:] + done[i + 1][:1] if i + 1 < len(done) else ""):
                        out_parts.append(_PUNCT[p])
                    else:
                        out_parts.append(p)
                got = "".join(out_parts)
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
