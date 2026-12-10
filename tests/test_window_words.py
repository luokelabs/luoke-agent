"""主窗口和画卡片的包自己写的中文：每一句在英文表里都有，没有漏在 `T()` 外面的按钮、标题（#206）"""
import glob
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WINDOW = os.path.join(ROOT, "window", "Sources", "LuokeWindow")
DRAWS = os.path.join(ROOT, "a2ui", "Sources", "LuokeA2UI")
HAN = re.compile("[\u4e00-\u9fff]")
# 现在的语言的字：`T("…")`、`A2UIWords.say("…")`、`A2UIWords.say(x ? "…" : "…")`。带插值的（`\\(…)`）在表里是 %@，这里不拆
SAID = re.compile(r'(?:\bT|A2UIWords\.say)\((?:\w+ \? "([^"\\]*)" : )?"([^"\\]*)"\)')
BARE = re.compile(r'case [^:]+: return "([^"\\]*)"')
# 名字本身是中文的值，画的地方再译（`TData`）：页名、应用名、语言自己的名字
NAMES = {"今天", "活动", "搜索", "应用管理", "设置", "对话", "记忆", "螺壳", "螺壳邮件助手", "螺壳扫描", "螺壳搜索", "螺壳输入法", "中文"}


def lines():
    for path in sorted(glob.glob(os.path.join(WINDOW, "*.swift")) + glob.glob(os.path.join(DRAWS, "*.swift"))):
        name = os.path.basename(path)
        if name.startswith(("Snapshot", "Sample")):
            continue
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                yield f"{name}:{n}", line.split(" //")[0] if not line.strip().startswith("//") else ""


class WindowWordsTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(WINDOW, "Resources", "l10n", "en.json"), encoding="utf-8") as f:
            self.table = json.load(f)

    def test_every_word_has_an_english_one(self):
        seen, missing = 0, []
        for at, line in lines():
            for pair in SAID.findall(line):
                for word in filter(HAN.search, pair):
                    seen += 1
                    if word not in self.table and word != "螺壳 Ag":        # 量行高用的字，不显示
                        missing.append(f"{at} {word}")
        self.assertGreater(seen, 300, "找词的写法对不上源码了")
        self.assertEqual(missing, [])

    def test_no_label_is_left_outside(self):
        bare = [f"{at} {w}" for at, line in lines() for w in BARE.findall(line) if HAN.search(w) and w not in NAMES]
        self.assertEqual(bare, [], "switch 里直接返回的中文：包上 T()")


if __name__ == "__main__":
    unittest.main()
