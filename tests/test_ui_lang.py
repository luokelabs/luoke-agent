# SPDX-License-Identifier: Apache-2.0
"""模型任务跟界面语言（explain、hello、brief）：界面中文时发给模型的提示词和核法与以前一字不差；
英文时多出那一段说明、按英文的上限核、英文的禁用字眼也拦；评测程序跟着 LUOKE_LANG。"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import unittest
from unittest import mock

from luoke_agent import brief, explain, hello, i18n, prompt_files

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bench"))
import observe  # noqa: E402
import run_brief  # noqa: E402
import run_explain  # noqa: E402
import run_hello  # noqa: E402

EX = [{"path": "/Users/user/Downloads/a.dmg", "bytes": 3 << 30, "lastOpened": "2025-09-15"},
      {"path": "/Users/user/Movies/b.mp4", "bytes": 2 << 30, "neverOpened": True, "lastChanged": "2019-09-03"},
      {"path": "/Users/user/Codes/big", "bytes": 5 << 30, "lastChanged": "2025-01-02", "dir": True, "contains": ["model.bin", "日志"]},
      {"path": "/opt/x", "neverOpened": True}]
NOTES = [{"id": 1, "kind": "done", "text": "邮件助手：归档了 14 封促销邮件"},
         {"id": 2, "kind": "waiting", "text": "邮件助手：王老师的信等你回"}]
RECENT = [{"note": 2, "text": "王老师又来信了"}]
MATTERS = [{"id": 1, "kind": "urgent", "text": "邮件助手：银行的到期提醒"}, {"id": 2, "kind": "done", "text": "邮件助手：归档了 3 封"},
           {"id": 3, "kind": "waiting", "text": "扫描：清理 2 GB 缓存"}]
# 改这次之前（基线提交 0ccb9db）照上面的输入拼出来的提示词（json.dumps(messages, ensure_ascii=False) 的 sha256）
BEFORE = {"explain": "cc5b3a14cb1b39cd42a12ff4767d83300db84942675a9c8a5086142a81ec4f50",
          "hello": "6321965f704d98afe9ffc2f61be763b03a64a7bc8562b862659b8565b37f0893",
          "hello0": "ebad8296ba9f6dd6efca3bbd772d1a78443e5e99e978c289786bff5749894b29",
          "brief": "91cbf67196823065f31c6a509f16b3bf68645831b4fbb878447cb0301d11a890"}
EN_MARK = "The user reads English."


def renders() -> dict:
    listed = hello.pick(hello.usable(NOTES), RECENT, "2026-11-16 晚上")
    return {"explain": explain.messages(EX, home="/Users/user"),
            "hello": hello.messages(listed, RECENT, hello.today_words("2026-11-16 晚上", 0)),
            "hello0": hello.messages(listed, [], hello.today_words("2026-11-16", 6)),
            "brief": brief.messages(MATTERS, hello.today_words("2026-11-16 早上", 0))}


def digest(msgs) -> str:
    return hashlib.sha256(json.dumps(msgs, ensure_ascii=False).encode()).hexdigest()


class LangCase(unittest.TestCase):
    def setUp(self):
        i18n.reset()
        self.env = mock.patch.dict(os.environ)
        self.env.start()
        os.environ.pop("LUOKE_LANG", None)

    def tearDown(self):
        self.env.stop()
        i18n.reset()


class LanguageSourceTest(LangCase):
    def test_luoke_lang_until_the_window_says_otherwise(self):
        self.assertEqual(i18n.lang(), "zh", "没设就是中文")
        for value, want in (("en", "en"), ("EN", "en"), ("zh", "zh"), ("fr", "zh"), ("", "zh")):
            os.environ["LUOKE_LANG"] = value
            self.assertEqual(i18n.lang(), want, value)
        os.environ["LUOKE_LANG"] = "en"
        self.assertEqual(i18n.t("确定"), "OK", "窗口还没说过：照环境变量（后台的简报也是对的语言）")
        self.assertTrue(i18n.set_from_header("zh-Hans"), "窗口说的盖过环境变量")
        self.assertEqual(i18n.lang(), "zh")
        self.assertFalse(i18n.set_from_header(None))
        self.assertEqual(i18n.lang(), "zh")
        i18n.reset()
        self.assertEqual(i18n.lang(), "en")

    def test_english_words_match_whole_words(self):
        self.assertTrue(i18n.has_word("As an AI, I sorted it", "AI"))
        self.assertFalse(i18n.has_word("I said the mail can wait", "AI"), "said、mail、wait 里的 ai 不算")
        self.assertTrue(i18n.has_word("see http://x.example", "http://"))
        self.assertTrue(i18n.has_word("Recommend removing it", "recommend"))
        self.assertTrue(i18n.contains("我这个 AI", "AI", "zh"))
        self.assertTrue(i18n.contains("said", "AI", "zh"), "中文的核法照旧是子串")
        self.assertFalse(i18n.contains("said", "AI", "en"))
        self.assertTrue(i18n.contains("根据记录看", "根据记录", "en"), "中文字眼英文时照旧是子串")


class ChineseUnchangedTest(LangCase):
    def test_prompts_are_byte_identical_without_and_with_zh(self):
        for value in (None, "zh"):
            if value:
                os.environ["LUOKE_LANG"] = value
            got = renders()
            for name, msgs in got.items():
                self.assertEqual(digest(msgs), BEFORE[name], f"{name}（LUOKE_LANG={value}）")
                self.assertNotIn(EN_MARK, msgs[1]["content"])
                self.assertNotIn("{{", msgs[0]["content"] + msgs[1]["content"])

    def test_chinese_checks_are_unchanged(self):
        listed = hello.usable(NOTES)
        self.assertIsNone(explain.usable("x" * 31), "中文的上限照旧")
        self.assertEqual(explain.usable("you should keep this"), "you should keep this", "英文的禁用词只在英文时拦")
        self.assertEqual(hello.problems({"about": 1, "text": "x" * 41}, listed, []), ["length"])
        self.assertEqual(brief.problems({"text": "字" * 81}, MATTERS), ["length"])
        self.assertEqual(explain.words({"use": "录像", "verdict": "keep"}), "录像 · 不建议清理")


class EnglishTest(LangCase):
    def setUp(self):
        super().setUp()
        os.environ["LUOKE_LANG"] = "en"

    def test_prompts_carry_the_english_section_and_english_labels(self):
        got = renders()
        for name, msgs in got.items():
            self.assertIn(EN_MARK, msgs[1]["content"], name)
            self.assertEqual(msgs[0]["content"], {"explain": explain, "hello": hello, "hello0": hello, "brief": brief}[name].PROMPT["system"],
                             "固定说明不变，英文的那一段在 user 里")
        self.assertIn("1. ~/Downloads/a.dmg · 3.0 GB · not opened since 2025-09-15", got["explain"][1]["content"])
        self.assertIn("3. ~/Codes/big · 5.0 GB · modified 2025-01-02 · folder, contains: model.bin, 日志", got["explain"][1]["content"])
        self.assertIn("4. /opt/x · size unknown · never opened", got["explain"][1]["content"])
        self.assertTrue(got["hello"][1]["content"].startswith("今天：Monday, November 16, evening\n"))
        self.assertIn("[Done] 邮件助手：归档了 14 封促销邮件", got["hello"][1]["content"])
        self.assertIn("No. 2: 王老师又来信了", got["hello"][1]["content"])
        self.assertIn("1. [Urgent] 邮件助手：银行的到期提醒", got["brief"][1]["content"])
        self.assertIn("Total: Urgent 1, Done 1, Waiting 1", got["brief"][1]["content"])
        self.assertEqual(hello.today_words("2026-11-22 深夜", 6), "Sunday, November 22, late night")

    def test_the_caps_in_the_prompts_are_the_ones_checked(self):
        self.assertIn("at most 60 characters", explain.PROMPT["user"])
        self.assertGreaterEqual(explain.USE_CHARS_EN, 60)
        self.assertIn(f"at most {hello.MAX_TEXT_EN} characters", hello.PROMPT["user"])
        self.assertIn(f"at most {brief.MAX_TEXT_EN} characters", brief.PROMPT["user"])
        from luoke_agent.agent import WORDS_CHARS
        self.assertGreaterEqual(WORDS_CHARS["hello"]["en"], hello.MAX_TEXT_EN)
        self.assertGreaterEqual(WORDS_CHARS["brief"]["en"], brief.MAX_TEXT_EN)
        # 英文的长度：中文上限下会被丢掉的，英文时能用
        use = "Installer for an older version of Xcode"
        self.assertEqual(explain.usable(use, "en"), use)
        self.assertIsNone(explain.usable(use, "zh"))
        self.assertIsNone(explain.usable("x" * (explain.USE_CHARS_EN + 1), "en"))
        listed = hello.usable(NOTES)
        line = "Archived 14 promo emails today, and not one of them was written by an actual person. Impressive?"
        self.assertEqual(hello.problems({"about": 1, "text": line}, listed, [], "en"), [])
        self.assertIn("length", hello.problems({"about": 1, "text": line}, listed, [], "zh"))
        self.assertIn("banned-word", hello.problems({"about": 1, "text": line}, listed, [], "zh"),
                      "中文的核法照旧：emails 里的 ai 也算（英文时按整词，所以要分开）")
        self.assertEqual(hello.problems({"about": 1, "text": "x" * (hello.MAX_TEXT_EN + 1)}, listed, [], "en"), ["length"])
        self.assertEqual(hello.problems({"about": 1, "text": "Archived"}, listed, [], "en"), ["length"], "太短")
        para = ("Urgent first: the bank's renewal reminder needs a look. Otherwise I archived 3 emails, "
                "and there's a 2 GB cache cleanup waiting for your call.")
        self.assertEqual(brief.problems({"text": para}, MATTERS, "en"), [])
        self.assertIn("length", brief.problems({"text": para}, MATTERS, "zh"))

    def test_english_banned_words(self):
        for bad in ("Recommended to delete", "You should keep it", "Safe to delete installer", "Suggest removing this"):
            self.assertIsNone(explain.usable(bad, "en"), bad)
        self.assertIsNone(explain.usable("建议删除的视频", "en"), "中文的禁用词英文时照拦")
        self.assertEqual(explain.usable("Downloaded AI model files.", "en"), "Downloaded AI model files")
        listed = hello.usable(NOTES)
        for bad in ("As an AI, I archived 14 promo emails", "I noticed 14 promo emails got archived",
                    "According to my records, 14 promo emails are gone", "The model archived 14 promo emails"):
            self.assertEqual(hello.problems({"about": 1, "text": bad}, listed, [], "en"), ["banned-word"], bad)
        ok = "I said goodbye to 14 promo emails; they can wait forever"
        self.assertEqual(hello.problems({"about": 1, "text": ok}, listed, [], "en"), [], "said、wait 里的 ai 不算")
        self.assertEqual(brief.problems({"text": "I noticed the bank reminder; also archived 3 emails"}, MATTERS, "en"),
                         ["banned-word"])

    def test_parse_and_ask_use_one_language(self):
        raw = json.dumps({"items": [{"n": 1, "use": "Installer for an older version of Xcode", "verdict": "safe"}]})
        self.assertEqual(len(explain.parse(raw, EX)), 1)
        self.assertEqual(explain.parse(raw, EX, "zh"), {}, "中文时英文的长句太长")
        asked = []

        class Hub:
            def chat(self, task, messages, schema, **kw):
                asked.append(messages[1]["content"])
                return json.dumps({"text": "Urgent: the bank's renewal reminder. I archived 3 emails; a 2 GB cleanup waits"})

        self.assertTrue(brief.ask(Hub(), MATTERS, hello.today_words("2026-11-16 早上", 0)))
        self.assertIn(EN_MARK, asked[-1])
        self.assertEqual(brief.ask(Hub(), MATTERS, "x", lang="zh"), "", "问的时候是中文：照中文的上限核")
        self.assertNotIn(EN_MARK, asked[-1])

    def test_verdict_words_and_stored_caps(self):
        self.assertEqual(explain.words({"use": "Old installer", "verdict": "safe"}),
                         "Old installer · Can be cleaned up; can be fetched again if needed")
        self.assertEqual(explain.words({"use": "录像", "verdict": "keep"}), "录像 · Not recommended to clean up",
                         "已经记下的说明不重写，判断的字跟界面")


class SwitchDuringAskTest(LangCase):
    """问模型的中途切了语言：记下时的上限照问的时候的语言，英文的那一句不因切回中文被丢"""
    def setUp(self):
        super().setUp()
        import shutil
        import tempfile
        from luoke_agent.agent import Agent
        from luoke_agent.runner import Runner
        from luoke_agent.state import State
        self.dir = tempfile.mkdtemp(prefix="la")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.state = State(os.path.join(self.dir, "agent"))
        self.addCleanup(self.state.close)
        self.wall = 1794800000.0
        self.agent = Agent(self.state, [], clock=lambda: self.wall)
        self.runner = Runner(self.agent, hub=os.path.join(self.dir, "hub.sock"), home=self.dir, clock=lambda: 1000.0)
        i18n.set_lang("en")

    def switching_hub(self, answer: dict):
        class Hub:
            def __init__(self, path):
                pass

            def chat(self, task, messages, schema, **kw):
                i18n.set_lang("zh")             # 用户在模型写的时候切回了中文
                return json.dumps(answer)
        from luoke_agent import runner
        return mock.patch.object(runner.hubmod, "Hub", Hub)

    def test_hello_keeps_the_english_line(self):
        line = "Archived 14 promo emails today, and not one of them was written by an actual person. Impressive?"
        self.assertGreater(len(line), 80)
        self.agent.today_matters = lambda urgent=False: NOTES
        self.runner.next_hello = 0.0
        # 挑的顺序照「哪一天的哪一段」轮（按本机时区）：找归档那条排第几，CI 在 UTC 也对得上
        from luoke_agent import hello
        from luoke_agent.agent import hello_slot
        about = [n["id"] for n in hello.prepare(NOTES, [], hello_slot(self.wall)[0])].index(1) + 1
        with self.switching_hub({"about": about, "text": line}):
            self.runner.maybe_hello(1000.0)
            self.runner._hello_thread.join(10)
        self.assertEqual(i18n.lang(), "zh")
        self.assertEqual((self.agent.hello() or {}).get("text"), line)

    def test_brief_keeps_the_english_paragraph(self):
        para = ("Urgent first: the bank's renewal reminder needs a look. Otherwise I archived 3 emails, "
                "and there's a 2 GB cache cleanup waiting for your call.")
        self.assertGreater(len(para), 120)
        self.agent.today_matters = lambda urgent=False: MATTERS
        self.state.set_meta("last_brief", self.wall)
        self.agent.brief_wanted = self.wall
        with self.switching_hub({"text": para}):
            self.runner.maybe_brief_words(1000.0)
            self.runner._brief_thread.join(10)
        self.assertEqual(self.agent.brief_words(), para)

    def test_the_setters_take_the_ask_time_language(self):
        long = "x" * 100
        self.agent.set_hello(long, lang="zh")
        self.assertIsNone(self.agent.hello(), "中文的上限照旧是 80")
        self.agent.set_hello(long, lang="en")
        self.assertEqual(self.agent.hello()["text"], long)
        self.state.set_meta("last_brief", self.wall)
        self.agent.set_brief_words("y" * 200, self.wall, "zh")
        self.assertIsNone(self.agent.brief_words(), "中文的上限照旧是 120")
        self.agent.set_brief_words("y" * 200, self.wall, "en")
        self.assertEqual(self.agent.brief_words(), "y" * 200)


class BenchTest(LangCase):
    def test_han_ratio_skips_what_was_copied_from_the_input(self):
        self.assertEqual(observe.han_ratio([("Mail from 王老师 is waiting", "王老师的信")]), 0.0)
        self.assertEqual(observe.han_ratio([("归档了 ab", "")]), 0.6)
        self.assertIsNone(observe.han_ratio([("14 · 3", "")]))

    def test_english_marks_the_chinese_word_scores_as_not_counted(self):
        import explain_set
        case = explain_set.cases()[0]
        raw = json.dumps({"items": [{"n": i, "use": "Something a computer made", "verdict": "careful"}
                                    for i in range(1, len(case["items"]) + 1)]})
        zh = run_explain.judge(case, raw)
        en = run_explain.judge(case, raw, "en")
        self.assertEqual(zh["hard"], en["hard"], "硬性条目两种语言一样判")
        s_zh = run_explain.score([{"id": "b", "runs": [zh]}], len(case["items"]))
        s_en = run_explain.score([{"id": "b", "runs": [en]}], len(case["items"]), "en")
        self.assertNotIn("na", s_zh)
        self.assertIsNotNone(s_zh["soft"]["honest"])
        self.assertEqual(s_en["na"], ["named", "honest"])
        self.assertIsNone(s_en["soft"]["named"])
        obs = run_explain.observe([{"id": "b", "runs": [en]}], "en")
        self.assertEqual((obs["lang"], obs["han_ratio"], obs["too_long"]), ("en", 0.0, 0))
        long = run_explain.judge(case, raw.replace("Something a computer made", "x" * 80), "en")
        self.assertEqual(run_explain.observe([{"id": "b", "runs": [long]}], "en")["too_long"], len(case["items"]))
        self.assertIsNone(run_hello.score([{"id": "normal-0-0", "kind": "normal", "runs": [{"said": False, "hard": []}]}],
                                          "en")["soft"]["grounded"])
        self.assertIn("sting", run_brief.score([{"id": "n", "kind": "normal", "runs": [{"text": "x", "hard": []}]}], "en")["na"])


if __name__ == "__main__":
    unittest.main()
