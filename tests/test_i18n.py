# SPDX-License-Identifier: Apache-2.0
import json
import re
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

    def test_rc3_second_round(self):
        """beta2.1-rc3 英文界面复核又列的几句（#206）"""
        i18n.set_lang("en")
        for zh, en in (("可疑邮件，请勿点击链接或转账 · 已加星标", "Suspicious mail: don't click links or transfer money · Starred"),
                       ("清理所选 {n} 项", "Clean Up {n} Selected"), ("已发送", "Sent"), ("全局：关闭", "Global: Off"),
                       ("上次整理：今天 09:00，me@x.com：新邮件 1 封；b@y.com：没有新邮件",
                        "Last sorted: Today 09:00, me@x.com: 1 new email; b@y.com: No new mail")):
            self.assertEqual(i18n.ui(zh), en)

    def test_a_choice_that_is_off_says_off(self):
        from luoke_agent.apppages import ime
        data = {"apps": [{"id": "com.example.a", "name": "A", "settings": [{"key": "apps.com.example.a.predict", "value": "off", "follow": False}]}]}
        for lang, want in (("en", ["On", "Off"]), ("zh", ["开启", "关闭"])):
            i18n.set_lang(lang)
            msgs = ime.build("apps", {}, lambda uri: data)
            labels = [o["label"] for m in msgs for c in (m.get("updateComponents") or {}).get("components") or []
                      if c.get("component") == "ChoicePicker" for o in c["options"]]
            self.assertEqual(labels[1:], want)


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

    def test_the_lines_left_in_chinese_on_rc2_are_in_english(self):
        # beta2.1-rc2 切英文复查时仍是中文、译错的（#206）
        i18n.set_lang("en")
        try:
            for zh, en in (("3 封未分析，将在同步时分析", "3 not analyzed yet; they'll be analyzed at the next sync"),
                           ("上次检查：今天 19:12", "Last checked: Today 19:12"),
                           ("上次同步 今天 19:21", "Last synced today 19:21"),
                           ("正在检查 45%", "Checking 45%"),
                           ("依据 1 条", "1 piece of evidence"),
                           ("依据 3 条", "3 pieces of evidence"),
                           ("今天 19:21 · 手动清理：缓存 1 项", "Today 19:21 · Manual cleanup: 1 cache"),
                           ("Another copy exists elsewhere，共 2.41 GB", "Another copy exists elsewhere, 2.41 GB in total"),
                           ("录屏、麦克风、完全磁盘访问", "Screen Recording, Microphone, Full Disk Access"),
                           ("Bun 缓存", "Bun cache"),
                           ("移除 me@example.com？", "Remove me@example.com?"),
                           ("已归档（12月7日）", "Archived (12/7)"),
                           # 几个邮箱时可疑邮件的标题后面带着邮箱（「今天」顶上那句嵌的就是它）
                           ("可疑邮件「某银行：账户已冻结」（me@example.com）", "Suspicious email “某银行：账户已冻结” (me@example.com)"),
                           ("精选尚无来源。在「清理」中选择订阅发件人即可加入",
                            "Picks has no sources yet. Choose subscription senders in “Cleanup” to add them")):
                self.assertEqual(i18n.ui(zh), en)
            for zh in ("螺壳正在准备，应用稍后列出", "螺壳未运行，暂时找不到应用", "此版本未通过螺壳验证，暂时无法使用应用",
                       "相关记录已较长时间未更新", "已有更新的表述", "右 Alt 无效时请选择右 ⌘", "右 ⌥（Alt）", "暂无规则",
                       "开启定时整理？", "有待处理邮件时提醒", "此人物已不在记忆中", "程序运行时产生的临时文件",
                       "检查已开始，通常需要几分钟", "已关闭文件搜索，已读取的内容保留", "使用统计已清零"):
                self.assertNotRegex(i18n.ui(zh), "[一-鿿]", zh)
            # 名单整段没有译法时不硬拆：人名、文件名照原样
            self.assertEqual(i18n.ui("王老师、某银行"), "王老师、某银行")
            # t() 填进去的应用名也译
            self.assertEqual(i18n.t("{name}未运行", name="螺壳记忆"), "Luoke Memory is not running")
        finally:
            i18n.set_lang("zh")

    def test_results_and_history_are_in_english(self):
        # beta2.1-rc3 切英文后还是中文的：点完的提示、处理记录、清理记录，和应用拼进名字、名单、时间的句子
        i18n.set_lang("en")
        try:
            for zh, en in (("删除 4 封", "Delete 4"), ("加星标 2 封", "Star 2"), ("移到垃圾邮件 1 封", "Move 1 to Junk"),
                           ("按卡片方案 · Anna、Bob、Carol等", "From a Card · Anna, Bob, Carol and others"),
                           ("已撤销 · 按规则 · Anna", "Undone · By Rule · Anna"),
                           ("发给 me@example.com", "To me@example.com"),
                           ("发给 a@x.com、b@x.com 等 6 人", "To a@x.com, b@x.com and others (6 in total)"),
                           ("已生成草稿", "Draft created"), ("已开始同步", "Sync started"),
                           ("手动清理：开机启动项 1 项", "Manual cleanup: 1 login item"),
                           ("开机启动项 3 项", "3 login items"),
                           ("已归档 3 封账单", "Archived 3 bills"), ("已删除 1 封推广邮件", "Deleted 1 promotion"),
                           ("已归档 3 封；1 封没有找到，未作处理", "Archived 3; 1 email not found, left alone"),
                           ("已将「Shop」的 12 封邮件（约 3.2 MB）移到「已删除」。邮箱会在 30 天后自动清空，在此之前可以撤销。",
                            "Moved 12 emails from “Shop” to “Deleted” (about 3.2 MB). "
                            "Your mailbox empties it automatically after 30 days; you can undo until then."),
                           ("已停止：已归档 3 封（可在「所有邮件」中找到）。可以撤销。",
                            "Stopped: Archived 3 emails (find them in “All Mail”). You can undo this."),
                           ("已删除 3 条记录、2 条记忆", "Deleted 3 records and 2 memories"),
                           ("已归档 3 件，1 件未处理", "Archived 3 items, 1 item not handled"),
                           ("本周自动清理 4 项旧安装包，释放 1.2 GB",
                            "4 items cleaned automatically this week (Old installers), 1.2 GB freed"),
                           ("只比较了「桌面」「下载」中 5 MB 以上的文件", "Only files over 5 MB in “Desktop”, “Downloads” were compared"),
                           ("安装包：a.dmg、b.dmg 等 3 项", "Installers: a.dmg, b.dmg and others (3 items)"),
                           ("发件人是「a@x.com」→ 归档", "Sender is “a@x.com” → Archive"),
                           ("12-07 至 12-09", "12-07 to 12-09"),
                           ("3 月", "March")):
                self.assertEqual(i18n.ui(zh), en)
            # 用户的话、名单照原样：句子里有「等」、几个人名，不当成界面的字
            for zh in ("王老师、某银行", "关于合同等事项", "明天的会不用等", "苹果等"):
                self.assertEqual(i18n.ui(zh), zh)
        finally:
            i18n.set_lang("zh")

    def test_every_named_entry_fills_in(self):
        # 带 {名字} 的键：译文用的名字键里都有；照键填一遍都认得回来，填进去的值在译文里
        import re
        fill = {"n": "3", "m": "2", "size": "1.2 GB", "used": "2 GB", "total": "494 GB", "when": "12月7日", "w": "账单"}
        i18n.set_lang("en")
        try:
            keys = [k for k in i18n.table("en_ui") if re.search(r"\{[a-z]+\}", k)]
            self.assertGreater(len(keys), 60)
            for key in keys:
                names = re.findall(r"\{([a-z]+)\}", key)
                self.assertLessEqual(set(re.findall(r"\{([a-z]+)\}", i18n.table("en_ui")[key])), set(names), key)
                self.assertNotRegex(i18n.ui(re.sub(r"\{([a-z]+)\}", lambda m: fill.get(m.group(1), "Abc"), key)), "[一-鿿]", key)
        finally:
            i18n.set_lang("zh")

    def test_every_page_entry_can_be_reached(self):
        """表里的每个键，填上值以后真查得到（键里写死了「」里的词又带 `{}`，就永远对不上，译文等于没写）"""
        i18n.set_lang("en")
        fill = {"names": "Zoom、Slack", "n": "3", "m": "2", "size": "2 GB", "used": "2 GB", "total": "5 GB", "when": "12月7日", "w": "通知"}
        for key in i18n.table("en_ui"):
            if "{" not in key:
                continue
            said = re.sub(r"\{\}", lambda m: "Zoom" if key[:m.start()].endswith("「") else "3", key)
            said = re.sub(r"\{([a-z]+)\}", lambda m: fill.get(m.group(1), "Zoom"), said)
            self.assertFalse(i18n.CJK.search(i18n.ui(said)), f"{key} → {i18n.ui(said)}")

    def test_why_something_was_not_done_is_in_english(self):
        """扫描、搜索、邮件没做成时原样转出来的原因（agent 不重写它们）"""
        i18n.set_lang("en")
        for said in ("npm 的缓存：未能清理，npm 正在跑，等它停了再删", "npm 的缓存：未删完，312 个文件已锁定，剩 8.1 GB",
                     "安装包 Docker.dmg：未能清理，没能移进废纸篓（没有权限）", "重复的 a.mov：移了 2/5，其余查过以后又改过",
                     "临时文件夹 foo：未能清理，放它的文件夹要管理员权限才能改，要删得在访达里删（会要密码）",
                     "不知道删成了没有（等了 280 秒没有答复，可能已经做了一部分）：挪走的会记进清理记录，下一轮再看一遍",
                     "a.dmg：已经不在废纸篓里了（废纸篓倒过，或被挪走了）", "正在删：npm 的缓存", "没删成：删除那一步出错了",
                     "macOS 现在不让螺壳读「桌面」，先在系统设置里允许它。", "没有「Movies」这个文件夹。", "已经在搜这块盘了。",
                     "连接邮箱服务器超时，请检查网络后重试。", "邮箱未能完成归档，请稍后重试。", "模型未按要求返回结果。"):
            self.assertFalse(i18n.CJK.search(i18n.ui(said)), f"{said} → {i18n.ui(said)}")
        self.assertEqual(i18n.ui("临时文件：npm 遗留的临时文件夹等 21 项"), "Temporary files: temporary folders left by npm and others (21 items)")

    def test_every_word_the_pages_use_for_a_handling_is_in_english(self):
        # 处理记录的字是拼的（做法 + 封数、谁做的、分类），少一个就是一行中文
        from luoke_agent.apppages import mail
        i18n.set_lang("en")
        try:
            for w in [*mail.WAYS.values(), "加标签", "处理"]:
                for n in (1, 4):
                    self.assertNotRegex(i18n.ui(f"{w} {n} 封"), "[一-鿿]", w)
            for w in [*mail.BY.values(), *mail.KIND_WORD.values(), *mail.LIST_WORDS.values(), *mail.SAID_REWORDED.values()]:
                self.assertNotRegex(i18n.ui(w), "[一-鿿]", w)
            for op in mail.DONE.values():
                for w in ["", *mail.KIND_WORD.values()]:
                    self.assertNotRegex(i18n.ui(op.format(n=4, w=w)), "[一-鿿]", (op, w))
        finally:
            i18n.set_lang("zh")

    def test_a_size_reads_the_same_in_any_unit(self):
        # 表里只写了一个单位的句子，换成别的单位也译得了，而且写的是原文的单位（internal-1210-2：「释放 2.41 GB」是中文）
        import re
        i18n.set_lang("en")
        keys = [k for k in i18n.table("en_ui") if re.search(r"\{\} (KB|MB|GB|TB)", k)]
        self.assertGreater(len(keys), 60)
        for key in keys:
            for unit in ("KB", "MB", "GB", "TB"):
                zh = re.sub(r"\{\} (KB|MB|GB|TB)", "{} " + unit, key).replace("「{}」", "「Bank」").replace("{}", "7")
                en = i18n.ui(zh)
                self.assertNotRegex(en, "[一-鿿]", zh)
                self.assertEqual(set(re.findall(r"\b(KB|MB|GB|TB)\b", en)), {unit}, zh)
        for zh, en in (("释放 2.41 GB", "Free 2.41 GB"),
                       ("可重建的工具缓存可立即释放 2.41 GB，删除后不影响使用",
                        "Rebuildable tool caches can free 2.41 GB right away without affecting use"),
                       # 一句里几个大小，各写各的单位
                       ("已自动移到废纸篓 3 项（512 KB），清理 1.2 GB 工具缓存",
                        "Moved 3 items (512 KB) to the Trash automatically and cleaned 1.2 GB of tool caches"),
                       ("已删除可重建的缓存 1 项（释放 2.41 GB）", "Deleted 1 rebuildable cache (2.41 GB freed)"),
                       ("共 512 字节", "512 bytes in total")):
            self.assertEqual(i18n.ui(zh), en)

    def test_the_lines_left_in_chinese_on_internal_1210_2_are_in_english(self):
        from luoke_agent.apppages import mail, mem, scan
        i18n.set_lang("en")
        # 清理页每个发件人一行：频率、读没读、怎么退订
        for pw, read_n, method in ((4, 1, "one_click"), (0.2, 0, "mailto"), (2, 0, "web"), (1, 3, None)):
            sub = mail._per({"per_week": pw, "read": read_n}) + "，" + mail.METHOD.get(method, "没有退订方式") + \
                ("，点击查看步骤" if method == "mailto" else "")
            self.assertNotRegex(i18n.ui(sub), "[一-鿿]", sub)
            self.assertNotRegex(i18n.ui(sub.replace("，", " · ")), "[一-鿿]", sub)
        self.assertEqual(i18n.ui("每周 4 封 · 1 read · 支持一键退订"), "4 a week · 1 read · one-click unsubscribe")
        # 记忆的提问；里面的一条是用户的内容，照原样，自己带「」的也认得
        for kind in (*mem.ASK_NOTE, "fact"):
            for basis in ("guess", "quiet"):
                said, why = mem._card_words({"type": "note", "basis": basis, "note": {"kind": kind, "text": "在「某公司」上班"}})
                self.assertIn("“在「某公司」上班”", i18n.ui(said))
                self.assertNotRegex(i18n.ui(said).replace("在「某公司」上班", ""), "[一-鿿]", said)
                self.assertNotRegex(i18n.ui(why), "[一-鿿]", why)
        # 扫描「状态」里每个文件夹的说明：整段有译法的不先按逗号拆
        for what in (*scan.USAGE_WHAT.values(), scan._usage_what({"kind": "dev-caches"}), scan._usage_what({"kind": "temp"}),
                     scan._usage_what({"kind": "removed-apps"}), scan.UNSEEN_BIG_NOTE, scan.GAP_BIG_NOTE,
                     "只有系统能读取的位置，如 Spotlight 索引、本地快照"):
            line = f"{what} · 2026年10月17日统计，本轮未重新统计 · 近 7 天增加 2.3 GB · 可释放 120 KB"
            self.assertNotRegex(i18n.ui(line), "[一-鿿]", line)
        self.assertEqual(i18n.ui("claude 文件夹"), "claude folder")
        # 右边栏「历史」：卡片点完的结果，记忆的建议
        for zh, en in (("均暂不处理。", "All set aside for now."),
                       ("记忆建议：以后「ZA Bank」的「可疑」邮件，都自动归档？",
                        "Memory suggests: Automatically archive suspicious emails from “ZA Bank”?"),
                       ("「某商城」的「促销」邮件自动加上标签「购物」", "Automatically label promotional emails from “某商城” as “购物”"),
                       ("「Bank」的邮件自动标成已读", "Automatically mark emails from “Bank” as read"),
                       # 「历史」的标题没有问号
                       ("记忆想问：「PhD」，对吗 · 已确认", "Memory asks: “PhD”, right? · Confirmed"),
                       ("记忆想问：「A」和「B」是同一个人吗 · 已否定", "Memory asks: Are “A” and “B” the same person? · Rejected"),
                       ("记忆建议：以后「ZA Bank」的「可疑」邮件，都自动归档 · 已否定",
                        "Memory suggests: Automatically archive suspicious emails from “ZA Bank” · Rejected"),
                       ("已手动归档 3 次。同意后邮件助手自动归档并在「今天」中列出，可随时撤销",
                        "Archived by hand 3 times. If you agree, Mail Assistant archives them automatically and lists them "
                        "in “Today”; you can undo at any time")):
            self.assertEqual(i18n.ui(zh), en)

    def test_every_answer_in_history_is_in_english(self):
        # 「历史」的一行是「问的那件事（去掉问号） · 怎么答的」：每种问法配每种答复
        from luoke_agent import agent
        from luoke_agent.apppages import mem
        i18n.set_lang("en")
        titles = ("记忆想问：「PhD」，对吗？", "记忆想问：「A」和「B」是同一个人吗？", "记忆建议：「Bank」的「促销」邮件自动归档",
                  "记忆建议：以后「Bank」的「可疑」邮件，都自动归档？",
                  "记忆建议：「Bank」的邮件你最近自己整批清掉了 3 次，要不要在邮件助手里退订它？")
        answers = {*agent.VERDICTS, *agent.REPLY_WORDS, *agent.OLD_VERDICTS, *mem.SAID_REPLY.values(), *mem.SAID_NOTE.values(),
                   *mem.SAID_PERSON.values(), *(x[1] for x in mem.SAID_ERRORS), *mem.SAID_REASONS.values()}
        for title in titles:
            for said in sorted(answers):
                line = agent.done_line(said, title)
                self.assertNotRegex(i18n.ui(line), "[一-鿿]", line)

    def test_the_users_own_words_stay_as_written(self):
        i18n.set_lang("en")
        for text in ("工作", "个人", "在读研究生，导师是王老师", "王老师发来合同。无需处理。", "「工作，归档」的来信", "发票 3 GB 备份",
                     "「李四」的「家人」邮件自动归档", "某某商城的促销邮件都归档", "资料 文件夹"):
            self.assertEqual(i18n.ui(text), text)
        self.assertEqual(i18n.ui("「通知，归档」是否仍然成立？"), "Is “通知，归档” still true?")

    def test_mail_rule_lines_are_english(self):
        # 「发件人是 xxx → 归档」：条件、地址、做法是拼起来的，译表对不上（#206）；用户填的值照原样
        from luoke_agent.apppages import mail
        from luoke_agent.apppages.kit import PageKit
        rules = [{"id": i, "account": "a", "kind": k, "value": "账单 shop@example.com", "action": a}
                 for i, (k, a) in enumerate([(k, "archive") for k in mail.RULE_KIND] + [("sender", a) for a, _ in mail.RULE_ACTIONS])]
        ways = [{"kind": k, "value": "shop@example.com", "count": 3, "judged": 3, "risky": 1} for k in mail.RULE_KIND]

        def draw():
            kit = PageKit("settings")
            mail._rules(kit, {"rules": rules}, [])
            mail._preview(kit, {"checked": True, "ways": ways})
            return json.dumps(i18n.outgoing(kit.components), ensure_ascii=False)
        i18n.set_lang("en")
        try:
            got = draw()
            self.assertIn("Sender is 账单 shop@example.com → Archive", got)
            self.assertIn("Sender domain is shop@example.com", got)
            self.assertIn("The on-device model analyzed 3 of them; 1 may not belong", got)
            for zh in [*mail.RULE_KIND.values(), *dict(mail.RULE_ACTIONS).values()]:
                self.assertNotIn(zh, got)
        finally:
            i18n.set_lang("zh")
        self.assertIn("发件人是 账单 shop@example.com → 归档", draw())

    def test_scan_lines_built_from_lists_are_english(self):
        from luoke_agent.apppages import scan
        i18n.set_lang("en")
        try:
            got = scan._summary({"id": "cache", "count": 9, "facts": {"tools": ["Bun", "Cargo", "CocoaPods", "Go"]}})
            self.assertEqual(got, "Bun, Cargo, CocoaPods and other caches, rebuilt automatically")
            self.assertEqual(scan._summary({"id": "cache", "count": 1, "facts": {"tools": ["pip"]}}),
                             "pip cache, rebuilt automatically")
        finally:
            i18n.set_lang("zh")
