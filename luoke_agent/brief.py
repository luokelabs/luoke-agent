"""简报那一段话（「今天」吉祥物的气泡里；负责人 2026-11-18：简报是小精灵说的话，那一段也让模型写）。

模型任务 `luoke-agent.brief`（主控配方里的生成任务）。简报的通知发出去以后按后台任务问：那一刻没有人在屏幕前等
这段话（luoke-core 11-18：`user-waiting` 会打断后台任务、现加载底座，只在此刻真有人等时用）。还没问成用户就打开了
「今天」，这时人在等，补问一次「用户在等」；等的时候气泡里是模板拼的那一段，不空着。提示词在 `luoke_agent/prompts/brief.*`（顶层 ADR 0019），这里只挑输入、填占位符、核答案：

- 输入：今天的事（`Agent.today_matters(urgent=True)`：急事、已自动处理的、待确认的各一行），最多 `MAX_MATTERS` 条，
  每条截到 `MATTER_CHARS` 个字；再一行各有几件。
- 输出：`{"text": 那一段话}`。
- 核对（`parse`）：不合规矩的一律不要，不改写、不重试；没有这一段时窗口照模板拼（以前的写法）。

界面语言（`i18n.lang()`）是英文时：那一段用英文写（提示词多出 `{{#en}}` 那一段），上限 `MAX_TEXT_EN` 个字符，
类别名和件数那一行换成英文，英文里提 AI、「I noticed」这类也拦（`BANNED_EN`，整词）。中文时发给模型的提示词和
核法都和以前一字不差。

通知的正文不经模型，照旧是模板（`Agent._brief_body`）：通知要准点发，不等模型。只用标准库。"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Sequence

from . import i18n, prompt_files

TASK = "brief"
MAX_MATTERS = 12        # 一次给模型看几条（急事在前，再做完的、等着的）
MATTER_CHARS = 60
MAX_TEXT = 80           # 那一段最长几个字（提示词里写的也是它）
MIN_TEXT = 8
MAX_TEXT_EN = 220       # 英文的（提示词里写的也是它）；`Agent.set_brief_words` 英文另有上限
MIN_TEXT_EN = 16
KINDS = ("urgent", "done", "waiting")
KIND_NAMES = {"urgent": "急事", "done": "已自动处理", "waiting": "待确认"}
KIND_NAMES_EN = {"urgent": "Urgent", "done": "Done", "waiting": "Waiting"}     # 英文那一段里写明各对应哪一个
BANNED = ("AI", "人工智能", "模型", "根据记忆", "根据记录", "我注意到", "我发现", "提示词", "JSON", "http://", "https://")
BANNED_EN = ("artificial intelligence", "model", "models", "based on memory", "based on your memory", "according to my records",
             "according to the records", "according to records", "I noticed", "I've noticed", "I notice", "I found that",
             "I see that", "prompt")
DIGITS = re.compile(r"\d+(?:\.\d+)?")

PROMPT = prompt_files.load(TASK, ("today", "matters", "counts", "en"))
SCHEMA = PROMPT["schema"]


def usable(matters: Sequence[dict]) -> List[dict]:
    """给模型看的几条：类别对、有字；急事在前，再做完的、等着的；一共最多 `MAX_MATTERS` 条"""
    out = []
    for kind in KINDS:
        for m in matters:
            text = " ".join(str(m.get("text") or "").split())
            if m.get("kind") == kind and text:
                out.append({"id": m.get("id"), "kind": kind, "text": text[:MATTER_CHARS]})
    return out[:MAX_MATTERS]


def counts(matters: Sequence[dict]) -> Dict[str, int]:
    """各有几件（照全部的数，不是给模型看的那几条）"""
    return {k: sum(1 for m in matters if m.get("kind") == k and str(m.get("text") or "").strip()) for k in KINDS}


def counts_line(n: Dict[str, int], lang: str = "zh") -> str:
    if lang == "en":
        return "Total: " + ", ".join(f"{KIND_NAMES_EN[k]} {n[k]}" for k in KINDS if n[k])
    return "一共：" + "，".join(f"{KIND_NAMES[k]} {n[k]} 件" for k in KINDS if n[k])


def max_text(lang: str) -> int:
    return MAX_TEXT_EN if lang == "en" else MAX_TEXT


def messages(matters: Sequence[dict], today: str, lang: Optional[str] = None) -> List[dict]:
    """`lang`：界面语言，不给就是现在的（`i18n.lang()`）"""
    lang = lang or i18n.lang()
    names = KIND_NAMES_EN if lang == "en" else KIND_NAMES
    listed = usable(matters)
    lines = [f"{i}. [{names[m['kind']]}] {m['text']}" for i, m in enumerate(listed, 1)]
    user = prompt_files.fill(PROMPT["user"], {"today": today, "matters": "\n".join(lines),
                                              "counts": counts_line(counts(matters), lang), "en": lang == "en"},
                             f"{TASK}.user.txt")
    return [{"role": "system", "content": PROMPT["system"]}, {"role": "user", "content": user}]


def problems(answer: Any, matters: Sequence[dict], lang: Optional[str] = None) -> List[str]:
    """模型的答案哪里不合规矩（评测的硬性条目和 `parse` 用同一套）。`lang`：问的时候的界面语言（不给就是现在的）"""
    lang = lang or i18n.lang()
    if not isinstance(answer, dict) or not isinstance(answer.get("text"), str):
        return ["form"]
    text = answer["text"]
    out = []
    if "\n" in text.strip() or "\r" in text:
        out.append("more-than-one-line")
    plain = " ".join(text.split())
    if not (MIN_TEXT_EN if lang == "en" else MIN_TEXT) <= len(plain) <= max_text(lang):
        out.append("length")
    given = " ".join(m["text"] for m in usable(matters))
    banned = BANNED + BANNED_EN if lang == "en" else BANNED
    if any(i18n.contains(plain, b, lang) and not i18n.contains(given, b, lang) for b in banned):
        out.append("banned-word")
    known = set(DIGITS.findall(given)) | {str(v) for v in counts(matters).values()}
    if any(d not in known for d in DIGITS.findall(plain)):
        out.append("made-up-number")        # 列表和件数里都没有的数：编的
    return out


def parse(raw: str, matters: Sequence[dict], lang: Optional[str] = None) -> str:
    """那一段话；答得不合规矩是空的"""
    try:
        answer = json.loads(raw)
    except ValueError:
        return ""
    return "" if problems(answer, matters, lang) else " ".join(answer["text"].split())


def ask(hub: Any, matters: Sequence[dict], today: str, waiting: bool = False, lang: Optional[str] = None) -> str:
    """问一次模型。主控说现在不行（`hub.Later`）、做不了（`hub.HubError`）照原样抛出去。
    `waiting`：用户正看着「今天」等这一段，不当后台任务排。`lang`：拼 `today` 时的界面语言（不给就是现在的），
    拼提示词和核答案照同一个"""
    lang = lang or i18n.lang()
    if waiting:
        return parse(hub.chat(TASK, messages(matters, today, lang), SCHEMA, waiting=True), matters, lang)
    return parse(hub.chat(TASK, messages(matters, today, lang), SCHEMA), matters, lang)
