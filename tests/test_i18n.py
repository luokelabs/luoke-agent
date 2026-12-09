# SPDX-License-Identifier: Apache-2.0
import unittest

from luoke_agent import i18n


class I18nTests(unittest.TestCase):
    def tearDown(self) -> None:
        i18n.reset()

    def test_the_window_says_the_language(self):
        self.assertEqual((i18n.parse("en"), i18n.parse("zh-Hans"), i18n.parse("en-US,zh;q=0.8"), i18n.parse(None)),
                         ("en", "zh", "en", None))
        self.assertEqual(i18n.t("{n} 件急事", n=2), "2 件急事")
        self.assertTrue(i18n.set_from_header("en"))
        self.assertEqual(i18n.t("{n} 件急事", n=2), "2 urgent")
        self.assertEqual(i18n.t("没有译文的字"), "没有译文的字")      # not translated yet: as written
        self.assertFalse(i18n.set_from_header(None))                   # unsaid: unchanged
        self.assertEqual(i18n.lang(), "en")

    def test_every_english_entry_takes_the_same_names(self):
        import re
        for zh, en in i18n.table("en").items():
            self.assertEqual(sorted(re.findall(r"\{(\w+)\}", zh)), sorted(re.findall(r"\{(\w+)\}", en)), zh)


if __name__ == "__main__":
    unittest.main()


class OutgoingTests(unittest.TestCase):
    def tearDown(self) -> None:
        i18n.set_lang("zh")

    def test_what_the_window_reads_is_translated_but_not_what_comes_back(self):
        msg = {"updateComponents": {"surfaceId": "s1", "components": [
            {"id": "t1", "component": "Text", "text": "已归档 3 封。"},
            {"id": "b1", "component": "Button", "child": "t2", "action": {"event": {"name": "x", "context": {"label": "归档"}}}},
            {"id": "t2", "component": "Text", "text": "将「下载」移到废纸篓？"},
            {"id": "t3", "component": "Text", "text": "王老师：答辩时间确认"}]}}
        self.assertIs(i18n.outgoing(msg), msg)                                    # Chinese: untouched
        i18n.set_lang("en")
        out = i18n.outgoing(msg)["updateComponents"]["components"]
        self.assertEqual([c.get("text") for c in out], ["Archived 3 emails.", None, "Move “Downloads” to the Trash?",
                                                         "王老师：答辩时间确认"])      # someone's mail: as it is
        self.assertEqual(out[1]["action"]["event"]["context"], {"label": "归档"})     # sent back on a tap: as it is
        self.assertEqual(i18n.ui("下载 · 3月4日后未打开"), "Downloads · not opened since 3/4")

    def test_every_way_to_remove_a_deleted_apps_grants_is_in_english(self):
        """扫描页「已删除应用仍保留权限」那一行：带「−」的、只有开关的、登录项，几种怎么拼、一步里几个权限，都有英文；扫描给的权限名也译"""
        from luoke_agent.apppages import scan
        i18n.set_lang("en")
        for grants, login in [(["录屏"], None), (["麦克风"], None), ([], {"grant": "登录项"}), (["录屏", "麦克风"], None),
                              (["录屏"], {"grant": "登录项"}), (["麦克风"], {"grant": "登录项"}),
                              (["录屏", "麦克风"], {"grant": "登录项"}), (["录屏", "辅助功能"], None),
                              (["麦克风", "摄像头", "录屏", "完全磁盘访问"], {"grant": "登录项"})]:
            a = {"rule": "permission.stale-grant", "facts": {"app": "Tool", "grants": grants, "loginItems": login}}
            self.assertNotRegex(i18n.ui(scan._stale_grant(a)[1]), "[一-鿿]", (grants, login))
        a = {"rule": "permission.stale-grant", "facts": {"app": "Tool", "grants": ["录屏", "辅助功能", "麦克风"], "loginItems": {}}}
        self.assertEqual(scan._stale_grant(a)[1], "In “Screen Recording”, “Accessibility”, select “Tool” and click “−” to remove it; "
                                                  "in “Microphone”, turn off “Tool”")
        # 扫描给的权限名是固定的中文（luoke-scan rule_permission.go 的 grantNames），英文界面照系统设置里的英文名
        for g in ("完全磁盘访问", "辅助功能", "录屏", "输入监控", "控制电脑", "文稿", "下载", "桌面", "摄像头", "麦克风", "自动化",
                  "通讯录", "日历", "提醒事项", "照片", "语音识别", "可移除的宗卷", "网络宗卷", "蓝牙", "App 管理", "开发者工具",
                  "媒体与 Apple Music", "专注", "家庭", "登录项"):
            self.assertNotRegex(i18n.ui(f"打开「{g}」"), "[一-鿿]", g)
        self.assertEqual(i18n.ui("建议处理"), "Suggested")
        i18n.set_lang("zh")
        self.assertEqual(scan._stale_grant(a)[1], "在「录屏」「辅助功能」中选中「Tool」，点「−」移除；在「麦克风」中关掉「Tool」的开关")

    def test_every_page_entry_keeps_its_slots(self):
        import re
        for zh, en in i18n.table("en_ui").items():
            used = {int(n) for n in re.findall(r"\{(\d+)\}", en)}
            self.assertTrue(all(n < zh.count("{}") for n in used), zh)

    def test_the_lines_left_in_chinese_on_rc1_are_in_english(self):
        # 切英文后逐页看过仍是中文的（应用页、Today 上核心拼好送来的句子）
        i18n.set_lang("en")
        try:
            for zh, en in (("3 封，均暂不处理", "3 emails, all set aside for now"),
                           ("12-05 已过", "Passed 12-05"),
                           ("已过期（2026-12-05）", "Expired (2026-12-05)"),
                           ("曾发送可疑邮件，每月 3 封，已读 2 封", "Has sent suspicious mail, 3 a month, 2 read"),
                           ("关注话题 · 来自输入记录", "Topics · From typing history"),
                           ("来自 某某商城、周刊。", "From 某某商城, 周刊."),
                           ("来自 Alice、Bob、Carol 等", "From Alice, Bob, Carol and others"),
                           ("来自输入记录、邮件助手", "From typing history, Mail Assistant"),
                           ("整理：归档 1 · 删除 1，来自 某某商城、周刊。", "Sorting: Archive 1 · Delete 1, From 某某商城, 周刊.")):
                self.assertEqual(i18n.ui(zh), en)
            # 「来自」后面不是一串名字的，不当成来源列表
            self.assertEqual(i18n.ui("来自 3 个发件人。"), "来自 3 个发件人。")
            for zh in ("本周暂无精选", "自然码双拼", "语音输入按键", "需要注意的项目", "残留的临时文件", "自动清理", "搜索设置",
                       "来自邮件助手", "来自搜索记录", "找重复文件时在本机读内容"):
                self.assertNotRegex(i18n.ui(zh), "[一-鿿]", zh)
        finally:
            i18n.set_lang("zh")
