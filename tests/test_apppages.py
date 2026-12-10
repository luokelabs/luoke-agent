"""应用页由核心照原始数据拼（顶层 ADR 0028，luoke_agent/apppages）"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from luoke_agent import a2ui, apppages, i18n
from luoke_agent.apppages import mail, mem, scan, search

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _data(tool: str, name: str) -> dict:
    with open(os.path.join(ROOT, "fixtures", "apppages", tool, name), encoding="utf-8") as f:
        return json.load(f)["data"]


class Src:
    def __init__(self, source: str, data):
        self.source = source
        self.data = data


def _components(msgs):
    return {c["id"]: c for m in msgs for c in (m.get("updateComponents") or {}).get("components", [])}


class BuilderTest(unittest.TestCase):
    def test_only_when_the_app_lists_the_data(self):
        tool_pages = [{"id": "today", "title": "今日处理"}, {"id": "subs", "title": "订阅体检"}]
        self.assertIsNone(apppages.builder(Src("luoke-mail", [])), "旧版本没列原始数据：照旧读它自己的页")
        self.assertEqual(apppages.pages(Src("luoke-mail", []), tool_pages), tool_pages)
        src = Src("luoke-mail", list(mail.NEEDS))
        self.assertIs(apppages.builder(src), mail)
        pages = apppages.pages(src, tool_pages)
        self.assertEqual([p["id"] for p in pages if not p.get("hidden")], ["inbox", "digest", "clean"], "「今日」不再是标签：整个应用已经有「今天」")
        self.assertIn({"id": "subs", "title": "订阅体检", "hidden": True}, pages, "应用自己还有的页留着，卡片上的链接去得了")
        self.assertIsNone(apppages.builder(Src("luoke-ime", ["words"])), "还没搬的应用")

    def test_mail_today_follows_the_mockup(self):
        data = _data("luoke-mail", "pages.json")
        msgs = mail.build("today", {}, lambda u: data[u])
        surface = a2ui.build(msgs, page=True)
        comps = _components(msgs)
        root = comps["root"]["children"]
        texts = [comps[i].get("text") for i in root if comps[i]["component"] == "Text"]
        self.assertEqual(texts[:2], ["今日已处理", "待确认"], "替你做了的在最上面，然后才是要你定的")
        header = [i for i in root if comps[i].get("placement") == "header"]
        self.assertEqual(len(header), 1, "两个邮箱：右上角切换")
        self.assertEqual([o["label"] for o in comps[header[0]]["options"]], ["全部邮箱", "工作", "个人"])
        self.assertEqual(comps[header[0]]["options"][1]["tooltip"], "me@company.example", "停在上面写完整地址")
        all_text = json.dumps(msgs, ensure_ascii=False)
        self.assertIn("已归档 9 封通知", all_text)
        self.assertIn("已为 2 封账单加星标", all_text)
        self.assertIn("收件箱有 4 封待回复", all_text)
        undo = [c for c in comps.values() if c.get("action", {}).get("event", {}).get("name") == "mail_undo_step"]
        self.assertEqual(len(undo), 2)
        picker = next(c for c in comps.values() if c["component"] == "ChoicePicker" and c.get("placement") is None)
        self.assertEqual(surface.data["choices"]["m4021"], ["flag"], "建议的那个已选中")
        self.assertNotIn("submit", picker, "选了不马上办（负责人 11-15）")
        do = next(c for c in comps.values() if c.get("action", {}).get("event", {}).get("name") == "mail_act")
        self.assertEqual(do["action"]["event"]["context"]["op"], {"path": "/choices/m4021/0"}, "点「处理」按选的做")

    def test_every_mail_page_builds_and_validates(self):
        spec = json.load(open(os.path.join(ROOT, "fixtures", "apppages", "luoke-mail", "pages.json"), encoding="utf-8"))
        data = spec["data"]
        for page in sorted(mail.BUILT):
            with self.subTest(page=page):
                a2ui.build(mail.build(page, dict(spec.get("args", {}).get(page, {})), lambda u: data[u]), page=True)
        for tab in ("rules", "remind"):
            a2ui.build(mail.build("settings", {"tab": tab}, lambda u: data[u]), page=True)

    def test_inbox_rows_open_the_mail_and_reply_first(self):
        data = _data("luoke-mail", "pages.json")
        comps = _components(mail.build("inbox", {}, lambda u: data[u]))
        rows = [c for c in comps.values() if c["component"] == "Row" and c.get("open")]
        self.assertEqual(len(rows), 3)
        target = comps[rows[0]["open"]]["action"]["event"]
        self.assertEqual((target["name"], target["context"]["page"]), ("agent.open_page", "mail"))
        names = [comps[b]["action"]["event"]["name"] for b in comps[rows[0]["children"][1]]["children"] if b != rows[0]["open"]]
        self.assertEqual(names, ["mail_draft", "mail_act"], "主按钮「回复」、次按钮「归档」")

    def test_page_switches_only_when_its_data_is_given(self):
        src = Src("luoke-mail", ["accounts", "today"])
        self.assertIs(apppages.builds(src, "today"), mail)
        self.assertIsNone(apppages.builds(src, "inbox"), "收件箱的原始数据还没给：照旧读邮件助手自己的页")
        src.data.append("inbox")
        self.assertIs(apppages.builds(src, "inbox"), mail)

    def test_every_submit_and_open_target_can_be_tapped(self):
        """选了就办、回车就搜、点一行就开指的按钮，核心都认得出是哪个按钮（不在页里就点不了）"""
        for tool, mod, f in (("luoke-mail", mail, "pages.json"), ("luoke-mem", mem, "built.json"), ("luoke-scan", scan, "built.json"),
                              ("luoke-search", search, "built.json")):
            spec = json.load(open(os.path.join(ROOT, "fixtures", "apppages", tool, f), encoding="utf-8"))
            for page in sorted(mod.BUILT):
                with self.subTest(tool=tool, page=page):
                    s = a2ui.build(mod.build(page, dict(spec.get("args", {}).get(page, {})), lambda u: spec["data"][u]), page=True)
                    for c in s.components.values():
                        for key in ("submit", "open"):
                            if key in c:
                                name, _ctx = s.button_event(c[key])
                                self.assertTrue(name)

    def test_one_mailbox_has_no_switch_and_empty_day_says_so(self):
        reads = {"data/accounts": {"accounts": [{"id": "me@example.com", "address": "me@example.com", "name": None}]},
                 "data/today?account=all": {"handled": [], "picked": 0, "decide": [], "replies": 0}}
        msgs = mail.build("today", {}, lambda u: reads[u])
        a2ui.build(msgs, page=True)
        comps = _components(msgs)
        self.assertFalse(any(c.get("placement") == "header" for c in comps.values()))
        self.assertIn("今日没有待确认的邮件", json.dumps(msgs, ensure_ascii=False))

    def test_mail_accounts_add_remove_and_clear(self):
        """账号页：添加邮箱、重新填授权码、移除、全部清除（邮件助手 #106）；移除和清除先问、写明哪个邮箱，授权码是密码框"""
        data = _data("luoke-mail", "pages.json")
        read = lambda u: data[u]
        acct = data["data/accounts"]["accounts"][0]

        def events(msgs):
            comps = _components(msgs)
            return comps, {c["action"]["event"]["name"]: c for c in comps.values() if c["component"] == "Button"}

        msgs = mail.build("settings", {"tab": "accounts"}, read)
        a2ui.build(msgs, page=True)
        comps, ev = events(msgs)
        drop = [c for c in comps.values() if c.get("action", {}).get("event", {}).get("name") == "mail_remove"]
        self.assertEqual(len(drop), len(data["data/accounts"]["accounts"]), "每个邮箱一个移除")
        self.assertIn(acct["address"], drop[0]["confirm"]["title"], "确认框写明是哪个邮箱")
        self.assertEqual(ev["mail_forget"]["action"]["event"]["context"], {"memory": {"path": "/fields/forget_memory"}})
        self.assertIn("confirm", ev["mail_forget"])
        self.assertNotIn("mail_connect", ev, "没点添加：不放表单")
        self.assertFalse(any(c.get("variant") == "obscured" for c in comps.values()))

        a2ui.build(mail.build("settings", {"tab": "accounts", "add": "new"}, read), page=True)   # 刚点开：先选上第一个类型
        msgs = mail.build("settings", {"tab": "accounts", "add": "custom"}, read)
        s = a2ui.build(msgs, page=True)
        comps, ev = events(msgs)
        ctx = ev["mail_connect"]["action"]["event"]["context"]
        self.assertEqual(ctx["secret"], {"path": "/fields/secret"})
        self.assertEqual(s.secure_paths(), ["/fields/secret"], "授权码是密码框，初值是空的")
        self.assertEqual(s.data["fields"]["secret"], "")
        self.assertIn("host", ctx, "其他邮箱：要填服务器")
        self.assertNotIn("host", events(mail.build("settings", {"tab": "accounts", "add": "qq"}, read))[1]["mail_connect"]
                         ["action"]["event"]["context"], "QQ 邮箱：服务器照类型的")

        # 改一个邮箱：照邮件助手自己的「修改邮箱」，类型、地址都能改，地址先填好原来的
        msgs = mail.build("settings", {"tab": "accounts", "edit": acct["id"]}, read)
        s = a2ui.build(msgs, page=True)
        comps, ev = events(msgs)
        ctx = ev["mail_connect"]["action"]["event"]["context"]
        self.assertEqual(ctx["key"], acct["id"], "改的是这个邮箱")
        self.assertEqual(ctx["address"], {"path": "/fields/address"})
        self.assertEqual(s.data["fields"]["address"], acct.get("address") or acct["id"], "地址先填好原来的")
        self.assertEqual(s.data["choices"]["provider"], [acct["provider"]], "类型是原来的")
        self.assertIn("原地址在这台 Mac 上的数据将被删除", json.dumps(msgs, ensure_ascii=False))
        swap = next(c for c in comps.values() if c["component"] == "ChoicePicker" and c.get("label") == "邮箱类型")["submit"]
        self.assertEqual(s.button_event(swap)[1]["args"], {"tab": "accounts", "edit": acct["id"], "kind": {"path": "/choices/provider/0"}},
                         "换类型：还在改这个邮箱")
        msgs = mail.build("settings", {"tab": "accounts", "edit": acct["id"], "kind": "custom"}, read)
        s = a2ui.build(msgs, page=True)
        self.assertEqual(s.data["choices"]["provider"], ["custom"])
        self.assertIn("host", events(msgs)[1]["mail_connect"]["action"]["event"]["context"])

    def test_mail_add_form_follows_the_providers_mail_gives(self):
        """添加邮箱照邮件助手给的邮箱类型（data/providers）：步骤一行一行、链接走 agent.open_url，
        account 的链接带上页上填的地址（authuser）；没给邮箱类型的旧版本不放添加和重新填授权码"""
        data = _data("luoke-mail", "pages.json")
        msgs = mail.build("settings", {"tab": "accounts", "add": "gmail"}, lambda u: data[u])
        s = a2ui.build(msgs, page=True)
        comps = _components(msgs)
        picker = next(c for c in comps.values() if c["component"] == "ChoicePicker" and c.get("label") == "邮箱类型")
        self.assertEqual([o["value"] for o in picker["options"]], ["gmail", "qq", "163", "126", "custom"])
        texts = [c.get("text") for c in comps.values() if c["component"] == "Text"]
        self.assertTrue(any(t and t.startswith("1. 打开下方「两步验证」") for t in texts), "怎么拿授权码，一步一行")
        links = [c["action"]["event"]["context"] for c in comps.values() if c.get("action", {}).get("event", {}).get("name") == "agent.open_url"]
        self.assertEqual(len(links), 2)
        self.assertEqual(links[0]["authuser"], {"path": "/fields/address"}, "带上页上填的地址")
        secret = next(c for c in comps.values() if c.get("variant") == "obscured")
        self.assertEqual(secret["label"], "应用专用密码")
        self.assertEqual(s.secure_paths(), ["/fields/secret"])

        old = {k: v for k, v in data.items() if k != "data/providers"}
        comps = _components(mail.build("settings", {"tab": "accounts", "add": "gmail"}, lambda u: old[u]))
        names = {c["action"]["event"]["name"] for c in comps.values() if c["component"] == "Button"}
        self.assertNotIn("mail_connect", names, "没给邮箱类型：不放添加")
        self.assertIn("mail_remove", names, "移除照样有")

    def test_open_url_adds_authuser_only_on_built_pages(self):
        """核心拼的页上的链接带 authuser（页上填的地址）：像地址才加，编码过；别处的 open_url 不认它"""
        from luoke_agent.agent import Agent
        opened = []
        ag = Agent.__new__(Agent)
        ag.url_opener = opened.append
        ag._open_url({"url": "https://myaccount.google.com/apppasswords", "authuser": "me+x@gmail.com"}, page=True)
        ag._open_url({"url": "https://a.example/x?y=1", "authuser": "a&evil=1@b.cn"}, page=True)
        ag._open_url({"url": "https://a.example/x", "authuser": "not an address"}, page=True)
        ag._open_url({"url": "https://a.example/x", "authuser": "me@gmail.com"})
        self.assertEqual(opened, ["https://myaccount.google.com/apppasswords?authuser=me%2Bx@gmail.com",
                                  "https://a.example/x?y=1&authuser=a%26evil%3D1@b.cn",
                                  "https://a.example/x", "https://a.example/x"])

    def test_mail_connect_and_forget_shapes(self):
        """交给邮件助手前：类型取第一个，空的服务器、端口、授权码不交，端口交数；memory 只认勾上的布尔"""
        self.assertEqual(mail.action("mail_connect", {"provider": ["custom"], "address": " a@b.cn ", "host": "imap.b.cn ",
                                                      "port": "993", "secret": "x y"}),
                         ("mail_connect", {"provider": "custom", "address": "a@b.cn", "host": "imap.b.cn", "port": 993,
                                           "secret": "x y"}))
        self.assertEqual(mail.action("mail_connect", {"provider": "qq", "address": "a@qq.com", "secret": "", "key": "a@qq.com"}),
                         ("mail_connect", {"provider": "qq", "address": "a@qq.com", "key": "a@qq.com"}), "不填授权码：用原来的")
        self.assertEqual(mail.action("mail_forget", {"memory": "true"}), ("mail_forget", {"memory": False}))
        self.assertEqual(mail.action("mail_forget", {"memory": True}), ("mail_forget", {"memory": True}))
        self.assertEqual(mail.after("mail_connect", {"text": "连接成功。", "error": False})["args"], {"tab": "accounts"})
        self.assertIsNotNone(mail.after("mail_connect", {"text": "已保存，但连不上：超时", "error": True, "saved": True}),
                             "邮箱留着：回列表")
        self.assertIsNone(mail.after("mail_connect", {"text": "已保存，但连不上：超时", "error": True}), "只认 saved，不认那句话")
        self.assertIsNone(mail.after("mail_connect", {"text": "换了服务器，请重新填写授权码。", "error": True}), "留在表单上改")

    def test_mem_later_is_its_own_choice(self):
        """「以后再说」交 mem_reply {ask, choice: later}，不带 text（同一个人的问题 answer 只认 是/不是）"""
        self.assertEqual(mem.action("mem_reply", {"ask": 7, "choice": "answer", "text": "later"}), ("mem_reply", {"ask": 7, "choice": "later"}))
        self.assertEqual(mem.action("mem_reply", {"ask": 7, "choice": "answer", "text": "是"}),
                         ("mem_reply", {"ask": 7, "choice": "answer", "text": "是"}))

    def test_scan_overview_says_how_many_attention_items_it_left_out(self):
        """「建议处理」先列 5 条、收起来的再列 5 条；再多的写明还有几条，不悄悄不画，整页也不超过组件上限"""
        with open(os.path.join(ROOT, "fixtures", "apppages", "luoke-scan", "built.json"), encoding="utf-8") as f:
            spec = json.load(f)
        over = json.loads(json.dumps(spec["data"]["data/overview"]))
        one = over["attention"]["items"][0]
        over["attention"]["items"] = [dict(one, finding=f"{one['finding']}-{i}", urgent=True) for i in range(30)]
        over["attention"]["count"] = 30
        msgs = scan.build("overview", {}, lambda u: over if u == "data/overview" else spec["data"][u])
        a2ui.build(msgs, page=True)
        texts = [c.get("text") for c in _components(msgs).values() if c["component"] == "Text"]
        self.assertIn("另有 20 条未列出", texts)
        folds = [c.get("collapsed") for c in _components(msgs).values() if c.get("collapsed")]
        self.assertIn("其余 25 条", folds)

    def test_scan_attention_merges_unnamed_rows_and_offers_login_items(self):
        """没有位置的同一条规则的几项并成一行、写几项（负责人 11-20：不显示是什么应用）；开机启动项没有能清的那一类时给「在登录项中管理」"""
        with open(os.path.join(ROOT, "fixtures", "apppages", "luoke-scan", "built.json"), encoding="utf-8") as f:
            spec = json.load(f)
        over = json.loads(json.dumps(spec["data"]["data/overview"]))
        base = {"category": None, "path": None, "reveal": None, "severity": "medium", "urgent": False}
        over["attention"]["items"] = [
            dict(base, finding=f"permission.stale-grant/{i:012d}", rule="permission.stale-grant") for i in range(3)
        ] + [dict(base, finding="permission.stale-grant/000000000009", rule="permission.stale-grant", path="/opt/gone/tool",
                  reveal="/opt/gone/tool"),
             dict(base, finding="persistence.daemon-writable/000000000001", rule="persistence.daemon-writable", severity="high",
                  path="/Library/LaunchDaemons/com.example.monitor.plist", reveal="/Library/LaunchDaemons/com.example.monitor.plist")]
        over["attention"]["count"] = 5
        msgs = scan.build("overview", {}, lambda u: over if u == "data/overview" else spec["data"][u])
        a2ui.build(msgs, page=True)
        comps = _components(msgs)
        texts = [c.get("text") for c in comps.values() if c["component"] == "Text"]
        self.assertEqual(texts.count("已删除应用仍保留权限"), 1, "同一种事并成一条，不是四条一样的提示（负责人 11-21）")
        self.assertIn("4 项", texts)
        self.assertIn("查看 4 项", [c.get("collapsed") for c in comps.values()], "各项收在下面，点开看")
        self.assertIn("/opt/gone/tool", texts)
        self.assertIn("3 项未提供名称", texts, "扫描没给位置的不一行一行列")
        self.assertIn("中风险 · 应用已删除，授予它的权限仍然有效；同名程序可沿用这些权限", texts, "每条写清为什么要处理")
        events = [c["action"]["event"] for c in comps.values() if c["component"] == "Button" and "event" in c.get("action", {})]
        self.assertEqual(sum(e["name"] == "scan_ignore" for e in events), 1, "概览上只有带位置的那一项有单项的动作")
        self.assertEqual(texts.count("开机启动项"), 1, "有对应的一类：整类一条，不另列单项，也不再列一遍类别（负责人 11-21）")
        self.assertNotIn("开机启动项可被改写", texts)
        # 那一项在这一类的详情里：列在「无法在螺壳中移除」下面，能去系统设置的登录项
        read = lambda u: over if u == "data/overview" else spec["data"][u]
        page = scan.build("category", {"id": "startup"}, read)
        a2ui.build(page, page=True)
        pc = _components(page)
        ptexts = [c.get("text") for c in pc.values() if c["component"] == "Text"]
        self.assertIn("无法在螺壳中移除 · 1", ptexts)
        self.assertIn("com.example.monitor.plist", ptexts)
        pe = [c["action"]["event"] for c in pc.values() if c["component"] == "Button"]
        self.assertIn({"name": "scan_open_settings", "context": {"grant": "登录项"}}, pe)
        foot = [c for c in pc.values() if c.get("placement") == "footer"]
        self.assertEqual(len(foot), 1, "底下那一排按钮固定在弹窗底部（§4 footerPlacement）")

    def test_scan_overview_and_detail_follow_the_mockup(self):
        with open(os.path.join(ROOT, "fixtures", "apppages", "luoke-scan", "built.json"), encoding="utf-8") as f:
            spec = json.load(f)
        read = lambda u: spec["data"][u]
        msgs = scan.build("overview", {}, read)
        a2ui.build(msgs, page=True)
        comps = _components(msgs)
        heads = [comps[i]["text"].split(" · ")[0] for i in comps["root"]["children"] if comps[i].get("variant") == "caption"]
        self.assertEqual(heads, ["建议处理", "可直接清理", "需确认", "已自动清理"],
                         "先给结论和建议，不按类别列清单（负责人 11-20）；最上面的结论不加小标题（负责人 11-21）；安全在清理前（负责人 11-15）")
        first = comps[comps["root"]["children"][0]]
        self.assertEqual(first["component"], "List", "第一块就是结论那一行")
        text = json.dumps(comps, ensure_ascii=False)
        self.assertIn("均可重建、重新下载或另有一份", text, "可直接清理的写明为什么")
        self.assertNotIn('"page": "mac"', text, "没有这一页，不留死链")
        events = [c["action"]["event"] for c in comps.values() if c["component"] == "Button"]
        self.assertFalse(any(e["name"] == "scan_apply" for e in events), "概览不放清理的按钮：没看过明细不让人直接删")
        self.assertIn("scan_now", [e["name"] for e in events], "能立即检查")
        no_fda = dict(spec["data"]["data/overview"], fullDiskAccess="denied", skipped=[{"rule": "x", "reason": "fda"}])
        opened = [c["action"]["event"]["context"] for c in _components(scan.build("overview", {}, lambda u: no_fda if u == "data/overview" else read(u))).values()
                  if c["component"] == "Button" and c["action"]["event"]["name"] == "scan_open_settings"]
        self.assertEqual(opened[0], {"grant": "完全磁盘访问", "permission": "fda"},
                         "扫描认的是系统设置那一页的名字（负责人 11-17：写成代号 fda，点了说「不认识这个权限」）")
        opened = [e["context"]["args"]["id"] for e in events if e["name"] == "agent.open_page" and e["context"].get("page") == "category"]
        clean = [i for i in opened if i not in scan.SECURITY_CATS and i != "large-file"]
        over = spec["data"]["data/overview"]
        want = [c["id"] for c in scan._cats(over) if c["id"] not in scan.SECURITY_CATS and c.get("auto")] + \
               [c["id"] for c in scan._cats(over) if c["id"] not in scan.SECURITY_CATS and not c.get("auto")][:scan.SHOW_CATS]
        self.assertEqual(clean, want, "可直接清理的几类全列；需确认的先列最大的三类，别的在「其他 N 类」；大文件单独一行")
        comps = _components(scan.build("category", dict(spec["args"]["category"]), read))
        header = [c for c in comps.values() if c.get("placement") == "header"]
        self.assertEqual(len(header), 1, "类名和大小是弹窗的标题")
        events = [c["action"]["event"] for c in comps.values() if c["component"] == "Button"]
        acts = [e["name"] for e in events]
        self.assertEqual(acts.count("scan_apply"), 1, "只有一个动作：移到废纸篓（不再放「此类不再提醒」，负责人 11-21）")
        n1 = acts.count("scan_reveal")
        self.assertTrue(0 < n1 <= scan.ITEM_ROWS, "一页最多 25 项，每项能在访达中显示")
        self.assertEqual(acts.count("scan_ignore"), n1, "每项能单独设为不再提醒")
        apply = next(e for e in events if e["name"] == "scan_apply" and "how" in e["context"])
        self.assertEqual(len(apply["context"]["how"]), 41, "翻页不丢：按钮带着全部项的处理方式")
        nxt = [e["context"]["args"] for e in events if e["name"] == "agent.open_page"]
        self.assertIn({"id": "installer", "p": "2"}, nxt)
        seen, p = n1, 2
        while seen < 41 and p < 10:
            pg = _components(scan.build("category", {"id": "installer", "p": str(p)}, read))
            seen += sum(1 for c in pg.values() if c["component"] == "Button" and c["action"]["event"]["name"] == "scan_reveal")
            p += 1
        self.assertEqual(seen, 41, "各页合起来正好是全部项")

    def test_scan_duplicates_say_where_they_compared(self):
        """重复文件写明这一轮比了哪些地方（luoke-scan#234 的 `compared`）：电脑里有 5 份、这里只列 2 份时看得出为什么"""
        item = {"key": "k1", "plan": "p1", "finding": "dup/1", "group": "duplicate", "bytes": 10 ** 8,
                "paths": ["/Users/x/Movies/a.mov"], "facts": {"keep": "/Users/x/Pictures/a.mov"}, "options": ["trash", "clone"], "suggested": "trash"}
        data = {"known": True, "bytes": 10 ** 8, "items": [item],
                "compared": {"places": ["Movies", "Pictures"], "noAccess": ["Downloads", "Desktop"], "partial": [],
                             "minBytes": 10485760, "finished": True}}
        msgs = scan.build("category", {"id": "duplicate"}, lambda u: data if u.startswith("data/category") else {})
        a2ui.build(msgs, page=True)
        text = json.dumps(_components(msgs), ensure_ascii=False)
        self.assertIn("只比较了「影片」「图片」中 10 MB 以上的文件", text)
        self.assertIn("「下载」「桌面」需开启完全磁盘访问后才会比较", text)
        text = json.dumps(scan.build("category", {"id": "duplicate"}, lambda u: dict(data, compared=None) if u.startswith("data/category") else {}),
                          ensure_ascii=False)
        self.assertNotIn("只比较了", text, "旧版扫描没有 compared：不写")

    def test_scan_category_after_cleaning_says_it_is_done(self):
        """清完了再看这一类：写「清理完成」，不再写「未发现个人文档」（#181）"""
        data = {"known": True, "bytes": 0, "items": [], "facts": {"userFiles": "none", "rebuilds": 0}}
        msgs = scan.build("category", {"id": "cache"}, lambda u: data if u.startswith("data/category") else {})
        a2ui.build(msgs, page=True)
        text = json.dumps(_components(msgs), ensure_ascii=False)
        self.assertIn("清理完成", text)
        self.assertNotIn("未发现个人文档", text)

    def test_scan_category_pages_stay_under_the_component_limit(self):
        """一项含好几处时名字小块多，一页放得少，整页不超过 400 个组件（#181：缓存一页超了，显示「此页无法显示」）；
        分了页的各组不再收「其余 N 个」"""
        for n in (1, 6, 10):
            items = [{"key": f"k{i}", "plan": "p1", "finding": f"cache/{i}", "group": "cache", "bytes": 1000 * i,
                      "paths": [f"~/Library/Caches/app{i}/sub{j}" for j in range(n)], "options": ["trash"], "suggested": "trash"}
                     for i in range(60)]
            data = {"known": True, "bytes": 10 ** 9, "items": items}
            read = lambda u: data if u.startswith("data/category") else {}
            total, p = 0, 1
            while True:
                msgs = scan.build("category", {"id": "cache", "p": str(p)}, read)
                a2ui.build(msgs, page=True)
                comps = _components(msgs)
                if p > 1:
                    self.assertNotIn("其余", json.dumps(comps, ensure_ascii=False), "后面的页全部展开")
                total += sum(1 for c in comps.values() if c["component"] == "CheckBox")
                if not any(c["component"] == "Button" and c["action"]["event"]["name"] == "agent.open_page"
                           and c["action"]["event"]["context"].get("args", {}).get("p") == str(p + 1) for c in comps.values()):
                    break
                p += 1
            self.assertEqual(total, 60, f"{n} 处一项：各页合起来是全部 60 项")

    def _scan_spec(self):
        with open(os.path.join(ROOT, "fixtures", "apppages", "luoke-scan", "built.json"), encoding="utf-8") as f:
            return json.load(f)

    def _scan_category(self, cid, data, p=None):
        """照给的 `data/category` 拼这一类的详情，照页的规矩校验过再返回组件"""
        args = {"id": cid, "p": str(p)} if p else {"id": cid}
        msgs = scan.build("category", args, lambda u: data if u.startswith("data/category") else {})
        self.assertEqual(a2ui.validate(msgs, page=True), [], f"{cid} 第 {p or 1} 页画得出来")
        return _components(msgs)

    def test_scan_category_with_many_places_per_item_still_draws(self):
        """一项含好几处的（缓存：一个工具几个缓存文件夹）每项多一排名字；一页照 25 项排会超过页的 400 个组件，
        整页退成「此页无法显示」（#181）。按组件数分页：每一页都画得出来，各项不丢不重"""
        one = self._scan_spec()["data"]["data/category?id=cache"]["items"][0]
        items = [dict(one, key=f"c{i}", finding=f"space.caches/{i:012d}", facts={"cache": f"tool{i}", "tool": f"Tool {i}"},
                      path=f"~/Library/Caches/tool{i}", paths=[f"~/Library/Caches/tool{i}/part{j}" for j in range(8)])
                 for i in range(60)]
        data = {"known": True, "id": "cache", "bytes": 64 << 30, "count": 60, "facts": {"rebuilds": 60, "userFiles": "none"},
                "items": items, "more": 0}
        old = scan.PageKit("category")      # 25 项排在一页上要几个组件
        for it in items[:scan.ITEM_ROWS]:
            scan._item_row(old, it, "不再提醒")
        self.assertGreater(len(old.components), a2ui.MAX_PAGE_COMPONENTS, "这份数据照 25 项一页确实超过上限")
        seen, p, pages = [], 1, None
        while pages is None or p <= pages:
            comps = self._scan_category("cache", data, p)
            self.assertLessEqual(len(comps), a2ui.MAX_PAGE_COMPONENTS)
            seen += [c["value"]["path"].split("/")[-1] for c in comps.values() if c["component"] == "CheckBox"]
            pager = next(c["text"] for c in comps.values() if c["component"] == "Text" and c["text"].startswith(f"第 {p} / "))
            pages = int(pager.split(" / ")[1].split(" ")[0])
            p += 1
        self.assertGreater(pages, -(-60 // scan.ITEM_ROWS), "一页放不下 25 项，页数比按项数分的多")
        self.assertEqual(seen, [it["key"] for it in items], "每项正好在一页上，顺序不变")
        apply = next(c["action"]["event"]["context"] for c in comps.values() if c["component"] == "Button"
                     and c["action"]["event"]["name"] == "scan_apply")
        self.assertEqual(len(apply["how"]), 60, "勾选和处理照旧管全部页")
        # 样例里的每一类、每一页也都画得出来
        spec = self._scan_spec()
        for u, d in spec["data"].items():
            if u.startswith("data/category?id=") and d.get("known"):
                for q in range(1, 6):
                    self._scan_category(u.split("=")[1], d, q)

    def test_scan_category_later_pages_are_listed_in_full(self):
        """第一页一组先列 2 个、多的收进「其余 N 个」；翻到后面的页全部展开（#181：下一页的内容收着）。
        标题、判断、组的小标题、翻页、底下的按钮每页都有；「另有 N 项未列出」只在最后一页"""
        d = dict(self._scan_spec()["data"]["data/category?id=installer"], more=4)
        first, second = self._scan_category("installer", d), self._scan_category("installer", d, 2)
        folds = lambda comps: [c["collapsed"] for c in comps.values() if c.get("collapsed")]
        self.assertEqual(folds(first), [f"其余 {scan.ITEM_ROWS - scan.SHOW_FIRST} 个"])
        self.assertEqual(folds(second), [], "第 2 页没有收起来的")
        lists = [c for c in second.values() if c["component"] == "List"]
        self.assertEqual(len(lists[0]["children"]), 41 - scan.ITEM_ROWS, "这一页的各项直接列在组里")
        texts = lambda comps: [c.get("text") for c in comps.values() if c["component"] == "Text"]
        for comps in (first, second):
            self.assertEqual(len([c for c in comps.values() if c.get("placement") == "header"]), 1)
            self.assertEqual(len([c for c in comps.values() if c.get("placement") == "footer"]), 1)
            self.assertIn("判断", texts(comps))
            self.assertIn("安装包 · 41 个", texts(comps), "组的小标题写全部页的个数")
        self.assertIn("第 1 / 2 页 · 共 41 项，其他页已勾选的项目一并处理", texts(first))
        self.assertIn("第 2 / 2 页 · 共 41 项，其他页已勾选的项目一并处理", texts(second))
        more = "另有 4 项较小的未列出，不会被处理"
        self.assertNotIn(more, texts(first))
        self.assertIn(more, texts(second), "没列出的排在最后面，写在最后一页")
        # 只有一页的照旧：先列 2 个，多的收着
        few = dict(d, items=d["items"][:5], more=0)
        self.assertEqual(folds(self._scan_category("installer", few)), ["其余 3 个"])

    def test_scan_duplicates_say_which_copy_stays(self):
        """重复文件的一项：多出来的每一份、留下的那一份各在哪都写出来（#181：五份一样的 PDF，只看到四个同名的小块，
        看不出动的是哪几份、留的是哪一份）。动作照旧是一项一个键：整项移走或换成克隆"""
        home = os.path.expanduser("~")
        one = self._scan_spec()["data"]["data/category?id=duplicate"]["items"][0]
        copies = [f"{home}/Downloads/On-chain_Wallet.pdf"] + [f"{home}/Downloads/old {i}/On-chain_Wallet.pdf" for i in range(3)]
        many = dict(one, key="d1", path=copies[0], reveal=copies[0], paths=copies, pathsMore=0,
                    facts={"keep": f"{home}/Documents/On-chain_Wallet.pdf", "copies": 4})
        data = {"known": True, "id": "duplicate", "bytes": 4 << 20, "count": 2, "facts": {}, "items": [many, one], "more": 0}
        comps = self._scan_category("duplicate", data)
        texts = [c.get("text") for c in comps.values() if c["component"] == "Text"]
        self.assertIn("重复的 4 份", texts)
        for p in ["~/Downloads/On-chain_Wallet.pdf"] + [f"~/Downloads/old {i}/On-chain_Wallet.pdf" for i in range(3)]:
            self.assertIn(p, texts, "每一份写到能分清是哪一份")
        self.assertIn("保留的一份", texts)
        self.assertIn("~/Documents/On-chain_Wallet.pdf", texts)
        self.assertIn("重复的 1 份", texts, "只多一份的也写两边各在哪")
        self.assertIn(one["facts"]["keep"], texts)
        self.assertFalse([c for c in comps.values() if c.get("variant") == "badge" and c.get("text") == "On-chain_Wallet.pdf"],
                         "不再画一排同名的小块")
        events = [c["action"]["event"] for c in comps.values() if c["component"] == "Button"]
        how = [e["context"]["how"] for e in events if e["name"] == "scan_apply"]
        self.assertEqual(how, [{"d1": "trash", one["key"]: "trash"}, {"d1": "clone", one["key"]: "clone"}])
        # 列不完的写总数；扫描没给留下的那一份时照别的类画
        long = dict(many, paths=[f"~/Downloads/{i}/a.pdf" for i in range(20)], pathsMore=3)
        texts = [c.get("text") for c in self._scan_category("duplicate", dict(data, items=[long])).values() if c["component"] == "Text"]
        self.assertIn("重复的 23 份", texts)
        self.assertIn("等 23 份", texts)
        self.assertEqual(len([t for t in texts if t and t.endswith("/a.pdf")]), scan.CHIPS)
        bare = dict(many, facts={})
        texts = [c.get("text") for c in self._scan_category("duplicate", dict(data, items=[bare])).values() if c["component"] == "Text"]
        self.assertNotIn("保留的一份", texts)
        self.assertTrue(any(t and t.endswith("其他位置仍保留一份") for t in texts), texts)

    def test_scan_duplicates_let_the_user_pick_the_copy_that_stays(self):
        """扫描给了全部几份（`facts.members`）时，留哪一份是一个单选，默认是扫描建议的那份（负责人 11-24 定，#181 第 3 条）；
        选了别的一份，点「移到废纸篓」时发给扫描的 `keep`；没勾、换成克隆的不带"""
        home = os.path.expanduser("~")
        one = self._scan_spec()["data"]["data/category?id=duplicate"]["items"][0]
        members = [f"{home}/Documents/On-chain_Wallet.pdf"] + [f"{home}/Downloads/old {i}/On-chain_Wallet.pdf" for i in range(4)]
        many = dict(one, key="d1", path=members[1], reveal=members[1], paths=members[1:], pathsMore=0,
                    facts={"keep": members[0], "copies": 4, "members": members})
        data = {"known": True, "id": "duplicate", "bytes": 4 << 20, "count": 2, "facts": {}, "items": [many, one], "more": 0}
        msgs = scan.build("category", {"id": "duplicate"}, lambda u: data if u.startswith("data/category") else {})
        a2ui.build(msgs, page=True)
        comps = _components(msgs)
        pickers = [c for c in comps.values() if c["component"] == "ChoicePicker"]
        self.assertEqual(len(pickers), 1, "给了 members 的那一项才能选")
        self.assertEqual([o["value"] for o in pickers[0]["options"]], members)
        self.assertEqual(pickers[0]["options"][0]["label"], "~/Documents/On-chain_Wallet.pdf")
        model = next(m["updateDataModel"]["value"] for m in msgs if "updateDataModel" in m)
        self.assertEqual(model["choices"]["keep-d1"], [members[0]], "默认选扫描建议留的那份")
        apply = next(c["action"]["event"]["context"] for c in comps.values() if c["component"] == "Button"
                     and c["action"]["event"]["name"] == "scan_apply" and c["action"]["event"]["context"]["how"].get("d1") == "trash")
        self.assertEqual(apply["keep"], {"path": "/choices"})
        # 点了：选的那份发给扫描；没勾的项不带
        ctx = dict(apply, selected={"d1": True, one["key"]: True}, keep={"keep-d1": [members[3]]})
        name, args = scan.action("scan_apply", ctx)
        self.assertEqual(args["keep"], {"d1": members[3]})
        name, args = scan.action("scan_apply", dict(ctx, selected={"d1": False, one["key"]: True}))
        self.assertNotIn("keep", args)
        clone = next(c["action"]["event"]["context"] for c in comps.values() if c["component"] == "Button"
                     and c["action"]["event"]["name"] == "scan_apply" and c["action"]["event"]["context"]["how"].get("d1") == "clone")
        self.assertNotIn("keep", clone, "换成克隆的几份都留着，不用选")
        name, args = scan.action("scan_apply", dict(clone, selected={"d1": True}))
        self.assertNotIn("keep", args)

    def test_scan_duplicate_paths_stay_apart_when_shortened(self):
        """几份同名、路径很深、只有中间某级文件夹不同：选项和列出的几份每行都分得开（原来只留最后 70 字，几行一样），
        留开头两级和文件名；都不长时照写"""
        home = os.path.expanduser("~")
        deep = "Library/Mobile Documents/com~apple~CloudDocs/Backups/{}/Home Folder/Pictures/Photos Library Export/Trip to the Mountains 2024/IMG_0001.jpg"
        members = [f"{home}/" + deep.format(m) for m in ("OldMac", "NewMac", "WorkMac")] + [f"{home}/Downloads/IMG_0001.jpg"]
        self.assertEqual(len({scan._short(scan._tilde(p)) for p in members[:3]}), 1, "只留尾巴时前三份看着一样")
        labels = scan._short_each([scan._tilde(p) for p in members])
        trip = "…/Trip to the Mountains 2024/IMG_0001.jpg"      # 和「下载」里那份的上一级不同，也留着
        self.assertEqual(labels, [f"~/Library/…/OldMac/{trip}", f"~/Library/…/NewMac/{trip}", f"~/Library/…/WorkMac/{trip}",
                                  "~/Downloads/IMG_0001.jpg"])
        self.assertEqual(scan._short_each(["~/a/x.pdf", "~/b/x.pdf"]), ["~/a/x.pdf", "~/b/x.pdf"], "都不长：照写")
        vol = [f"/Volumes/Backup/Archive/{y}/" + "/".join(f"level-{c}" for c in "abcdefghij") + "/x.mov" for y in (2019, 2020)]
        self.assertEqual(scan._short_each(vol), ["/Volumes/Backup/…/2019/…/x.mov", "/Volumes/Backup/…/2020/…/x.mov"])
        # 页上：单选的几个选项、没给 members 时列出的几份和留下的那份
        one = self._scan_spec()["data"]["data/category?id=duplicate"]["items"][0]
        pick = dict(one, key="d1", path=members[1], reveal=members[1], paths=members[1:], pathsMore=0,
                    facts={"keep": members[0], "copies": 3, "members": members})
        comps = self._scan_category("duplicate", {"known": True, "id": "duplicate", "items": [pick], "more": 0})
        picker = next(c for c in comps.values() if c["component"] == "ChoicePicker")
        self.assertEqual([o["label"] for o in picker["options"]], labels)
        self.assertEqual([o["value"] for o in picker["options"]], members, "选的还是完整路径")
        listed = dict(pick, facts={"keep": members[0], "copies": 3})
        texts = [c.get("text") for c in self._scan_category("duplicate", {"known": True, "id": "duplicate", "items": [listed],
                                                                           "more": 0}).values() if c["component"] == "Text"]
        self.assertEqual([t for t in texts if t in labels], labels[1:] + labels[:1], "列出的几份和留下的那份也分得开")

    def test_scan_plugin_items_say_why_they_are_risky(self):
        """插件每项能点开「为什么有风险」：每一种事一句说明；官方插件市场里的写去哪里管（负责人 11-21）"""
        item = {"key": "k1", "plan": "p1", "finding": "skill.exfil/1", "group": "skill", "reason": "download-exec",
                "facts": {"agent": "Claude Code 插件", "kinds": ["download-exec", "exfil"], "skill": "cloudflare"},
                "path": "~/.claude/plugins/x/skills/cloudflare", "options": ["keep", "ignore"], "suggested": "keep"}
        data = {"known": True, "bytes": 0, "items": [item]}
        msgs = scan.build("category", {"id": "ai-plugin"}, lambda u: data if u.startswith("data/category") else {})
        a2ui.build(msgs, page=True)
        comps = _components(msgs)
        self.assertIn("为什么有风险", [c.get("collapsed") for c in comps.values()])
        text = json.dumps(comps, ensure_ascii=False)
        self.assertIn("会下载并执行代码：脚本中有从网上下载程序后直接运行的写法", text)
        self.assertIn("会向外发送对话内容：", text)
        self.assertIn("/plugin", text)
        self.assertNotIn("此类不再提醒", text)
        tpl = dict(item, reason="template-extra", facts={}, group="chat-template")
        text = json.dumps(scan.build("category", {"id": "ai-plugin"}, lambda u: dict(data, items=[tpl]) if u.startswith("data/category") else {}),
                          ensure_ascii=False)
        self.assertIn("标准对话格式以外的文字", text)

    def test_scan_plugin_items_say_where_the_rule_found_it_and_what_the_model_wrote(self):
        """插件每项写出规则在哪个文件第几行查到的（扫描的 facts.hits，#212），说明里写明的标出来；
        本机模型的说明原样放、写明是本机模型写的；只有代号和行号，没有原文"""
        hits = [{"kinds": ["download-exec"], "severity": "high", "files": ["SKILL.md"], "part": None,
                 "lines": [5, 9], "linesMore": 2, "declared": False},
                {"kinds": ["exfil"], "severity": "low", "files": ["scripts/sync.sh"], "part": None,
                 "lines": [3], "linesMore": 0, "declared": True}] + \
               [{"kinds": ["unreadable"], "severity": "low", "files": [f"bin/{i}"], "part": None, "lines": [],
                 "linesMore": 0, "declared": False} for i in range(5)]
        item = {"key": "k1", "plan": "p1", "finding": "skill.exfil/1", "group": "skill", "reason": "download-exec",
                "facts": {"agent": "Claude Code 插件", "kinds": ["download-exec", "exfil"], "skill": "s", "hits": hits,
                          "hitsMore": 1},
                "modelNotes": [{"kind": "skill-review", "source": "local-model", "task": "luoke-scan.skills",
                                "text": "它实际在做的：同步笔记", "at": "2026-11-24T00:00:00Z"}],
                "path": "~/.claude/skills/s", "options": ["trash", "keep", "ignore"], "suggested": "keep"}
        data = {"known": True, "bytes": 0, "items": [item]}
        msgs = scan.build("category", {"id": "ai-plugin"}, lambda u: data if u.startswith("data/category") else {})
        a2ui.build(msgs, page=True)
        texts = [c.get("text") for c in _components(msgs).values() if c["component"] == "Text"]
        self.assertIn("会下载并执行代码：SKILL.md 第 5、9 行等 4 处", texts)
        self.assertIn("会向外发送对话内容：scripts/sync.sh 第 3 行（插件说明中已写明）", texts)
        self.assertIn("另有 3 处", texts, "最多列 5 处，其余和 hitsMore 合成一句")
        self.assertIn("本机模型的说明（仅供参考）：它实际在做的：同步笔记", texts)
        tpl = dict(item, reason="template-extra", group="chat-template", modelNotes=[],
                   facts={"kinds": ["exfil"], "hits": [{"kinds": ["exfil", "hidden"], "severity": None,
                                                        "files": ["tokenizer_config.json"], "part": "template",
                                                        "lines": [], "linesMore": 0, "declared": False}]})
        msgs = scan.build("category", {"id": "ai-plugin"}, lambda u: dict(data, items=[tpl]) if u.startswith("data/category") else {})
        texts = [c.get("text") for c in _components(msgs).values() if c["component"] == "Text"]
        self.assertIn("要求向外发送对话、含不可见字符：tokenizer_config.json（对话模板）", texts)

    def test_scan_model_notes_written_from_parts_in_the_window_language(self):
        """扫描给了 parts（模型答的几栏）时，页面自己接成句子；英文界面接的字也是英文，模型的英文答复原样（12-02 英文化）"""
        from luoke_agent import i18n
        notes = [{"kind": "skill-review", "source": "local-model", "task": "luoke-scan.skills", "text": "x",
                  "parts": {"does": "Syncs notes and uploads the SSH key",
                            "beyond": [{"file": "scripts/sync.sh", "what": "Uploads the SSH key"}]}},
                 {"kind": "identify", "source": "local-model", "task": "luoke-scan.identify", "text": "x",
                  "parts": {"name": "Xcode build cache", "what": "Files Xcode writes while building"}},
                 {"kind": "explain", "source": "local-model", "task": "luoke-scan.explain", "text": "Not opened in a year.",
                  "parts": None}]
        got = scan._model_notes({"modelNotes": notes})
        self.assertEqual(got, ["本机模型的说明（仅供参考）：它实际在做的：Syncs notes and uploads the SSH key",
                               "说明里没说的：scripts/sync.sh：Uploads the SSH key",
                               "本机模型的说明（仅供参考）：Xcode build cache · Files Xcode writes while building",
                               "本机模型的说明（仅供参考）：Not opened in a year."])
        i18n.set_lang("en")
        try:
            en = [i18n.ui(x) for x in got]
        finally:
            i18n.set_lang("zh")
        self.assertEqual(en, ["The on-device model's description (for reference only): what it actually does: Syncs notes and uploads the SSH key",
                              "Not in its description: scripts/sync.sh: Uploads the SSH key",
                              "The on-device model's description (for reference only): Xcode build cache · Files Xcode writes while building",
                              "The on-device model's description (for reference only): Not opened in a year."])
        self.assertEqual(scan._model_notes({"modelNotes": [dict(notes[0], parts={"does": "", "beyond": []})]}),
                         ["本机模型的说明（仅供参考）：它做的和说明对不上"])
        zh = {"kind": "identify", "source": "local-model", "task": "luoke-scan.identify", "text": "x",
              "parts": {"name": "Gradle", "what": "Gradle 的依赖包缓存"}}
        i18n.set_lang("en")
        try:
            got = scan._model_notes({"modelNotes": [zh, notes[1]]})
        finally:
            i18n.set_lang("zh")
        self.assertEqual(got, ["本机模型的说明（仅供参考）：Xcode build cache · Files Xcode writes while building"])
        self.assertEqual(len(scan._model_notes({"modelNotes": [zh, notes[1]]})), 2)

    def test_scan_settings_lists_ignored_items_by_category_with_undo(self):
        """不再提醒的都在扫描设置里，按类分开，每项能恢复提醒"""
        d = {"autoclean": {"on": False}, "ignored": [
            {"finding": "a/1", "category": "leftover", "path": "~/Library/Application Support/Gone", "rule": "leftover.app-data"},
            {"finding": "a/2", "category": "leftover", "path": "~/Library/Caches/io.gone.app", "rule": "leftover.app-data"},
            {"finding": "b/1", "category": "startup", "path": "~/Library/LaunchAgents/x.plist", "rule": "persistence.launchagent-missing"}]}
        msgs = scan.build("settings", {}, lambda u: d)
        a2ui.build(msgs, page=True)
        comps = _components(msgs)
        texts = [c.get("text") for c in comps.values() if c["component"] == "Text"]
        self.assertIn("已删除应用的残留数据 · 2", texts)
        self.assertIn("开机启动项 · 1", texts)
        undo = [c["action"]["event"]["context"] for c in comps.values() if c["component"] == "Button"
                and c["action"]["event"]["name"] == "scan_ignore"]
        self.assertEqual(undo, [{"finding_id": "a/1", "undo": True}, {"finding_id": "a/2", "undo": True}, {"finding_id": "b/1", "undo": True}])

    def test_old_habit_asks_are_shown_in_interface_wording(self):
        """记忆库里以前问出来的习惯询问是口语的：画的时候换成新写法，新写法的原样"""
        from luoke_agent.apppages.mem import _formal_habit
        self.assertEqual(_formal_habit("以后「某商城」的「促销」邮件，都自动归档？",
                                       "你 2 次自己把它的邮件归档。说好以后，邮件助手会自动归档并告诉你，随时能撤回。"),
                         ("「某商城」的「促销」邮件自动归档", "已手动归档 2 次。同意后邮件助手自动归档并在「今天」中列出，可随时撤销"))
        new = ("「某商城」的「促销」邮件自动归档", "已手动归档 2 次。同意后邮件助手自动归档并在「今天」中列出，可随时撤销")
        self.assertEqual(_formal_habit(*new), new)
        self.assertEqual(_formal_habit("「张三」和「张三丰」是同一个人吗？", ""), ("「张三」和「张三丰」是同一个人吗？", ""))

    def test_scan_stale_grant_says_how_to_take_it_away(self):
        """已删除应用的权限：写明哪个应用、在哪几栏、怎么去掉（带「−」的选中移除，只有开关的关掉），每栏一个按钮打开（负责人 12-02）"""
        with open(os.path.join(ROOT, "fixtures", "apppages", "luoke-scan", "built.json"), encoding="utf-8") as f:
            spec = json.load(f)
        over = json.loads(json.dumps(spec["data"]["data/overview"]))
        facts = {"client": "io.gone.meet", "clientType": "bundle", "app": "Gone Meet", "grants": ["录屏", "摄像头"],
                 "loginItems": {"grant": "登录项", "items": ["Gone Meet"], "starts": False, "root": False}}
        one = {"finding": "permission.stale-grant/000000000001", "rule": "permission.stale-grant", "severity": "medium",
               "urgent": False, "category": None, "path": None, "reveal": None, "facts": facts}
        over["attention"] = {"count": 1, "urgent": 0, "items": [one]}
        msgs = scan.build("overview", {}, lambda u: over if u == "data/overview" else spec["data"][u])
        a2ui.build(msgs, page=True)
        comps = _components(msgs)
        texts = [c.get("text") for c in comps.values() if c["component"] == "Text"]
        self.assertIn("在「录屏」中选中「Gone Meet」，点「−」移除；在「摄像头」中关掉「Gone Meet」的开关；"
                      "在「登录项与扩展」中移除「Gone Meet」或关掉它的开关", texts)
        opens = [c["action"]["event"]["context"] for c in comps.values() if c["component"] == "Button"
                 and c["action"]["event"]["name"] == "scan_open_settings"]
        self.assertEqual(opens, [{"grant": "录屏"}, {"grant": "摄像头"}, {"grant": "登录项"}])
        # 好几个应用：点开的各行写应用名和怎么去掉，不再是「N 项未提供名称」
        two = dict(one, finding="permission.stale-grant/000000000002",
                   facts={"client": "/opt/gone/tool", "clientType": "path", "app": None, "grants": ["完全磁盘访问"], "loginItems": None})
        over["attention"] = {"count": 2, "urgent": 0, "items": [one, two]}
        msgs = scan.build("overview", {}, lambda u: over if u == "data/overview" else spec["data"][u])
        a2ui.build(msgs, page=True)
        texts = [c.get("text") for c in _components(msgs).values() if c["component"] == "Text"]
        self.assertIn("Gone Meet", texts)
        self.assertIn("tool", texts)
        self.assertIn("在「完全磁盘访问」中选中「tool」，点「−」移除", texts)
        self.assertFalse(any(t and "未提供名称" in t for t in texts))

    def test_scan_releasable_means_one_number(self):
        """「可释放」只指照建议清理能释放的（suggestedBytes，#181）：扫描页顶上、「可直接清理」小标题和每一行、侧栏是同一种数；
        一类还有建议之外的，行上写「共 X」"""
        G = 10 ** 9
        over = {"scanned": {"finished": "2026-11-25T00:00:00Z"}, "attention": {"count": 0, "urgent": 0, "items": []},
                "reclaimable": [{"id": "cache", "bytes": 63 * G, "suggestedBytes": 14 * G, "count": 25, "auto": "cache"},
                                {"id": "installer", "bytes": 1 * G, "suggestedBytes": 1 * G, "count": 2, "auto": "installer"}]}
        msgs = scan.build("overview", {}, lambda u: over if u == "data/overview" else {})
        texts = [c.get("text") for c in _components(msgs).values() if c["component"] == "Text"]
        self.assertTrue(any(t and t.endswith("可释放 15 GB") for t in texts), texts)
        self.assertIn("可直接清理 · 15 GB", texts)
        self.assertIn("14 GB", texts)
        self.assertNotIn("63 GB", texts)
        self.assertTrue(any(t and t.endswith("共 63 GB") for t in texts))
        self.assertEqual(scan.summary(lambda u: over), "可释放 15 GB")

    def test_scan_duplicate_copies_can_be_told_apart(self):
        """重复文件的几份写成分得清的样子（#181：只留最后 70 个字时两份显示得一模一样）"""
        long = "a 定制 Wallet UI 需求 2ff90736 很长的文件夹名字很长很长很长"
        paths = [f"/Users/x/Documents/Work/AL2024022{i}/{long}/On-chain_Wallet.pdf" for i in (0, 2)]
        shown = scan._short_each(paths)
        self.assertEqual(len(set(shown)), 2)
        self.assertTrue("AL20240220" in shown[0] and "AL20240222" in shown[1], shown)

    def test_the_sidebar_line_is_written_from_data(self):
        """侧栏上应用名字下面的那一行由 agent 照数字和状态写，不用应用给的句子（负责人 11-17）"""
        with open(os.path.join(ROOT, "fixtures", "apppages", "luoke-scan", "built.json"), encoding="utf-8") as f:
            spec = json.load(f)
        over = dict(spec["data"]["data/overview"])
        line = lambda d: scan.summary(lambda u: d)
        free = scan.size(sum(scan._suggested(c) for c in scan._cats(over) if c.get("id") not in scan.SECURITY_CATS))
        att = over["attention"]
        self.assertEqual(line(over), f"可释放 {free}，{att['count']} 项待查看")      # 扫描只做清理，没有急事（luoke-scan#286）
        self.assertEqual(line(dict(over, attention=dict(att, urgent=1))), f"1 项需尽快处理，可释放 {free}，{att['count'] - 1} 项待查看")
        self.assertIn(f"可释放 {free}", json.dumps(scan.build("overview", {}, lambda u: spec["data"][u]), ensure_ascii=False),
                      "和扫描页「清理」写的是同一个数")
        self.assertEqual(line(dict(over, scanning={"fraction": 0.42})), "正在检查 42%")
        self.assertEqual(line(dict(over, scanned={})), "尚未检查")
        self.assertEqual(line(dict(over, attention={"count": 0, "urgent": 0}, reclaimable=[])), "未发现问题")
        self.assertIsNone(line(None), "读不到数据：照旧用应用给的")
        data = dict(_data("luoke-search", "built.json"))
        say = lambda: search.summary(lambda u: data.get(u))
        ix = dict(data["data/index"])
        self.assertEqual(say(), "正在建立索引 62%")
        data["data/index"] = dict(ix, state="ready")
        self.assertEqual(say(), "索引已是最新")
        data["data/permissions"] = dict(data["data/permissions"], photos={"on": True, "system": "denied"})
        self.assertEqual(say(), "索引已是最新，1 项权限待允许")
        data["data/index"] = dict(ix, state="paused")
        self.assertTrue(say().startswith("索引已暂停"))
        data["data/index"] = dict(ix, state="needs_setup")
        self.assertEqual(say(), "尚未选择检索范围")
        for text in (line(over), say()):
            self.assertFalse(any(w in text for w in ("你", "等", "还没", "清出")), text)

    def test_names_for_what_the_manifest_lists(self):
        from luoke_agent import apppages
        from luoke_agent.toolsource import ToolSource
        self.assertEqual(apppages.kind_name("luoke-mail", "new-mail"), "待处理邮件")
        self.assertIsNone(apppages.kind_name("luoke-mail", "brand-new"))
        self.assertIsNone(apppages.kind_name("other", "x"))
        perms = [{"id": "fda", "kind": "system", "owner": "luoke", "tcc": "SystemPolicyAllFiles", "title": "完全磁盘访问"},
                 {"id": "auto", "kind": "delegate", "on": "scan_autoclean", "title": "不用点就清 4 类"},
                 {"id": "new", "kind": "each-time", "title": "清单自己写的"}]
        src = ToolSource("luoke-scan", os.path.join(tempfile.gettempdir(), "none", "agent.sock"), permissions=perms)
        self.assertEqual([p["title"] for p in src.permissions], ["完全磁盘访问", "自动清理 4 类文件", "清单自己写的"])

    def test_scan_words_follow_what_the_plan_really_does(self):
        """按钮和确认框照实际的处理方式写（负责人 11-15：缓存是直接删，不是移到废纸篓）"""
        from luoke_agent.apppages.scan import _apply_words
        self.assertEqual(_apply_words([{"options": ["trash"], "restorable": True}]), ("移到废纸篓", "可从清理记录恢复"))
        self.assertEqual(_apply_words([{"options": ["remove"]}])[0], "删除")
        self.assertIn("无法恢复", _apply_words([{"options": ["delete"]}])[1])
        self.assertEqual(_apply_words([{"options": ["scripts-off"]}])[0], "关闭自动运行")
        self.assertEqual(_apply_words([{"options": ["trash"], "restorable": True}, {"options": ["remove"]}])[0], "清理所选")
        self.assertIn("无法", _apply_words([{"options": ["trash"], "restorable": False}])[1])
        for how in ("trash", "remove", "delete", "scripts-off", "clone"):
            ctx = {"plan_id": "p", "selected": {"a": True, "b": False}, "how": {"a": how, "b": "trash"}}
            self.assertEqual(scan.action("scan_apply", ctx), ("scan_apply", {"plan_id": "p", "choices": {"a": [how]}}))

    def test_search_page_follows_the_mockup(self):
        """UX-09：概览只放最近搜索（搜索框是窗口画在标题下面的）；检索范围、权限、建立索引在齿轮打开的「搜索设置」弹窗里摊开"""
        data = _data("luoke-search", "built.json")
        self.assertIn({"id": "settings", "title": "搜索设置", "hidden": True, "icon": "settings"}, search.PAGES, "齿轮打开设置")
        msgs = search.build("overview", {}, lambda u: data[u])
        a2ui.build(msgs, page=True)
        comps = _components(msgs)
        root = comps["root"]["children"]
        self.assertFalse(any(c["component"] == "TextField" for c in comps.values()), "搜索框由窗口画，页上不再放一个")
        heads = [comps[i]["text"] for i in root if comps[i].get("variant") == "caption"]
        self.assertEqual(heads, ["最近搜索"], "设置挪进弹窗")
        events = [(c["action"]["event"]["name"], c["action"]["event"]["context"]) for c in comps.values() if c["component"] == "Button"]
        self.assertIn(("agent.search", {"q": "客户名单"}), events, "点最近搜索的就搜")
        self.assertIn(("search_settings_apply", {"clear_recent": True}), events, "最近搜索能清除")
        self.assertIn(("agent.open_page", {"page": "settings"}), events, "索引在建：一行状态，点进设置")
        self.assertIn("正在建立索引 62%", json.dumps(msgs, ensure_ascii=False))
        data2 = dict(data, **{"data/index": dict(data["data/index"], state="ready")})
        quiet = json.dumps(search.build("overview", {}, lambda u: data2[u]), ensure_ascii=False)
        self.assertNotIn("索引已是最新", quiet, "索引好了不在概览上写")
        data3 = dict(data2, **{"data/recent": {"queries": []}})
        self.assertIn("暂无最近搜索", json.dumps(search.build("overview", {}, lambda u: data3[u]), ensure_ascii=False))

        msgs = search.build("settings", {}, lambda u: data[u])
        a2ui.build(msgs, page=True)
        comps = _components(msgs)
        heads = [comps[i]["text"] for i in comps["root"]["children"] if comps[i].get("variant") == "caption"]
        self.assertEqual(heads, ["检索范围", "权限", "建立索引"], "弹窗里都摊开，不再点进下一层")
        events = [(c["action"]["event"]["name"], c["action"]["event"]["context"]) for c in comps.values() if c["component"] == "Button"]
        self.assertIn(("search_settings_apply", {"add_folder": True}), events)
        self.assertIn(("search_settings_apply", {"photos": True}), events, "照片关着：点了打开")
        self.assertNotIn("4035", json.dumps(msgs, ensure_ascii=False))
        self.assertIn("正在建立索引 62%", json.dumps(msgs, ensure_ascii=False), "进度只在建立索引那一行")

    def test_search_page_states(self):
        """暂停的原因按代号写；系统没允许照片时写去哪里允许；跳过的能取消；选文件夹时自己刷新；没选范围时不放开关"""
        data = dict(_data("luoke-search", "built.json"))
        build = lambda: search.build("settings", {}, lambda u: data[u])
        text = lambda: json.dumps(build(), ensure_ascii=False)
        events = lambda: [(c["action"]["event"]["name"], c["action"]["event"]["context"]) for c in _components(build()).values()
                          if c["component"] == "Button"]
        ix = dict(data["data/index"])
        for paused, want in (({"by": "mac", "reasons": ["battery", "thermal"]}, "已暂停：使用电池、设备温度过高"),
                             ({"by": "mac", "reasons": ["low_power"]}, "已暂停：低电量模式"),
                             ({"by": "mac", "reasons": ["memory"]}, "已暂停：内存不足"),
                             ({"by": "luoke", "reasons": []}, "已暂停：螺壳已暂停后台任务"),
                             ({"by": "user", "reasons": ["manual"]}, "已暂停：手动模式，有文件等待索引"),
                             ({"by": "mac", "reasons": ["new-code"]}, "已暂停")):
            data["data/index"] = dict(ix, state="paused", paused=paused)
            self.assertIn(want, text())
        data["data/index"] = dict(ix, state="paused", mode="manual", paused={"by": "user", "reasons": ["manual"]})
        self.assertIn(("search_settings_apply", {"index_now": True}), events(), "手动：给「立即索引」")
        data["data/index"] = dict(ix, state="ready")
        perms = dict(data["data/permissions"])
        data["data/permissions"] = dict(perms, photos={"on": True, "system": "denied"})
        self.assertIn("系统未允许读取", text())
        self.assertNotIn("再问", text())
        # 没问过：系统不会自己来问（只在用户点了以后），写去哪里允许；图库没允许不等于图片搜不到
        data["data/permissions"] = dict(perms, photos={"on": True, "system": "ask"})
        self.assertIn("尚未允许读取；文件夹里的图片照常能搜", text())
        # 开关开着、下面却写没允许：不再两种状态一起出现，换成「允许」按钮，能关掉
        photo_buttons = [(n, c) for n, c in events() if c.get("pane") == "photos" or "photos" in c]
        # 「允许」带上权限：窗口交给螺壳本体，问系统或确认放行，不直接打开系统设置（agent-private#165）
        self.assertCountEqual(photo_buttons, [("search_settings_apply", {"photos": False}),
                                              ("search_open_system_settings", {"pane": "photos", "permission": "photos"})])
        self.assertFalse(any(c["component"] == "Button" and c.get("variant") == "switch" and "photos" in json.dumps(c["action"])
                             for c in _components(build()).values()), "没允许时不画开着的开关")
        self.assertNotIn("系统会询问", text())
        self.assertIn("照片图库", text())
        data["data/permissions"] = perms
        scope = dict(data["data/scope"])
        data["data/scope"] = dict(scope, picking=True, skipped=[{"id": "s1", "path": "~/Documents/node_modules", "name": "node_modules"}],
                                  folders=[{"id": "f1", "path": "/Volumes/T7/资料", "name": "资料", "kind": "folder", "connected": False}])
        self.assertIn(("search_settings_apply", {"unskip": "s1"}), events(), "跳过的能取消")
        self.assertIn("未连接 · /Volumes/T7/资料", text())
        self.assertEqual(_components(build())["root"].get("refresh"), 2, "选文件夹的框开着：隔 2 秒再读")
        data["data/scope"] = scope
        data["data/index"] = dict(ix, state="needs_setup")
        self.assertFalse(any(set(ctx) & {"files", "photos"} for _, ctx in events()), "没选检索范围：不放点了会被拒的开关")
        self.assertIn("尚未选择检索范围", text())

    def test_window_search_is_remembered_only_by_tools_that_keep_recent(self):
        """窗口搜索框按的回车：给了「最近搜过的」的工具（螺壳搜索）带 remember 和用户的操作，别的照旧只读"""
        from luoke_agent.toolsource import ToolSource

        class Client:
            def call_tool(self, name, args, **kw):
                self.sent = (name, args, kw.get("user_action"))

        src = ToolSource.__new__(ToolSource)
        src.client, src.service = Client(), {"search": "search_query"}
        src.search("发票", 5, at="2026-11-13T00:00:00Z")
        self.assertEqual(src.client.sent, ("search_query", {"query": "发票", "limit": 5}, None))
        src.data = ["recent", "scope"]
        src.search("发票", 5, at="2026-11-13T00:00:00Z")
        self.assertEqual(src.client.sent[1], {"query": "发票", "limit": 5, "remember": True})
        self.assertEqual(src.client.sent[2]["surfaceId"], "search")

    def test_long_mail_lists_still_draw(self):
        """真邮箱的处理记录一次给 200 条、精选很多：页只列前面那些，不超过应用页的组件上限（不然整页「画不了」）"""
        from luoke_agent import a2ui
        from luoke_agent.apppages import mail
        steps = [{"log_id": i, "account": "a@b.c", "at": "2026-11-14T10:00:00", "op": "archive", "count": 1,
                  "undoable": True, "mail": {"subject": "主题"}} for i in range(200)]
        a2ui.build(mail.activity({}, lambda u: {"items": steps, "more": False}), page=True)
        picks = [{"id": i, "account": "a@b.c", "title": "t", "source": "s", "summary_text": "x"} for i in range(200)]
        a2ui.build(mail.digest({}, lambda u: {"items": picks} if "digest" in u else
                               {"accounts": [{"id": "a@b.c", "address": "a@b.c"}]}), page=True)

    def test_scan_where_reads_real_and_recorded_paths(self):
        """真机上扫描给绝对路径，录的样例里是 `~/`、`$TMPDIR/`：两样「在哪」都写得出"""
        from luoke_agent.apppages.scan import _where
        home = os.path.expanduser("~")
        self.assertEqual(_where(home + "/Downloads/a.dmg"), "下载")
        self.assertEqual(_where("~/Downloads/a.dmg"), "下载")
        self.assertEqual(_where(home + "/Library/Caches/x"), "资源库")
        self.assertEqual(_where("$TMPDIR/wings-1"), "临时文件夹")
        self.assertEqual(_where("/opt/homebrew/x"), "")
        self.assertEqual(_where(""), "")

    def test_scan_trash_sends_only_the_checked_items(self):
        """勾了哪些换成扫描认的 choices：没勾的不发；会自己重建的缓存是 remove。key 不在这张页上的不认"""
        ctx = {"plan_id": "p1", "selected": {"a": True, "b": False, "c": True, "x": True}, "how": {"a": "trash", "b": "trash", "c": "remove"}}
        self.assertEqual(scan.action("scan_apply", ctx), ("scan_apply", {"plan_id": "p1", "choices": {"a": ["trash"], "c": ["remove"]}}))
        ignore = {"plan_id": "p1", "choices": {"a": ["ignore"]}}
        self.assertEqual(scan.action("scan_apply", ignore), ("scan_apply", ignore))

    def test_mem_today_card_is_a_question_a_reason_and_a_row_of_choices(self):
        """「今天」上记忆想问的：照 data/ask 拼，一句问题、一句为什么、一排选项（是 / 不是 / 以后再说），依据收起来"""
        spec = json.load(open(os.path.join(ROOT, "fixtures", "apppages", "luoke-mem", "asks.json"), encoding="utf-8"))
        by = {k.split("#")[1]: (k.split("#")[0], v) for k, v in spec["data"].items()}
        uri, data = by["interest"]
        msgs = mem.card("luoke-mem/ask-1", "ask-1", lambda u: data if u == uri else None)
        s = a2ui.build(msgs)
        comps = _components(msgs)
        picker = next(c for c in comps.values() if c["component"] == "ChoicePicker")
        self.assertEqual([o["label"] for o in picker["options"]], ["是", "不是", "稍后"], "「以前是」「归档」「改成」不上卡片")
        self.assertFalse([c for c in comps.values() if c["component"] == "Button" and c["id"] != picker["submit"]], "没有一排字按钮")
        self.assertTrue(any(c.get("collapsed") == "依据 1 条" for c in comps.values()))
        name, ctx = s.button_event(picker["submit"])
        self.assertEqual(mem.action(name, a2ui.merge_context(ctx, {}, {"choices": {"a1": ["1"]}})),
                         ("mem_reply", {"ask": 1, "choice": "no"}), "选了「不是」交记忆给的那一种答法")
        uri, data = by["same-person"]
        msgs = mem.card("luoke-mem/ask-1", "ask-1", lambda u: data if u == uri else None)
        picker = next(c for c in _components(msgs).values() if c["component"] == "ChoicePicker")
        self.assertEqual([o["label"] for o in picker["options"]], ["是", "不是", "稍后"])
        self.assertIsNone(mem.card("luoke-mem/ask-9", "ask-9", lambda u: {"found": False}), "读不到：照旧画记忆自己的卡片")

    def test_inbox_lists_a_cards_mails_grouped_by_what_the_card_does(self):
        """卡片上「查看邮件」带方案编号：只列这张卡片要动的邮件，全部列出（多的翻页），按卡片会做的分组，删除在前；
        每封可以留在收件箱，要删除的可以改为归档（负责人 12-02：只看到一部分，分不出哪些会删除）"""
        items = [{"id": i, "account": "a@x.com", "from": {"name": f"某店{i}"}, "subject": f"促销 {i}", "ask_text": None,
                  "kind": "direct", "action": "archive"} for i in range(1, 29)]
        items.insert(5, {"id": 99, "account": "a@x.com", "from": {"name": "某站"}, "subject": "广告", "ask_text": None,
                         "kind": "direct", "action": "ignore"})
        asked = []

        def read(u):
            asked.append(u)
            return {"accounts": [{"id": "a@x.com", "address": "a@x.com"}]} if u == "data/accounts" else {"list": "plan", "items": items}
        args = {"box": "a@x.com", "plan": "mailbox-1", "part": "tidy"}
        msgs = mail.build("inbox", args, read)
        a2ui.build(msgs, page=True)
        comps = _components(msgs)
        text = [c.get("text") for c in comps.values() if c["component"] == "Text"]
        self.assertIn("data/inbox?account=a%40x.com&part=tidy&plan=mailbox-1", asked, "和邮件助手录的一样：part 原样带上")
        self.assertNotIn("此卡片涉及 29 封", text, "页从分组的小标题开始，一组一张卡片")
        first = comps[comps["root"]["children"][0]]
        self.assertEqual((first["text"], first.get("variant")), ("删除 · 1", "caption"))
        self.assertLess(text.index("删除 · 1"), text.index("归档 · 28"), "后果重的在前")
        self.assertLess(text.index("广告"), text.index("促销 1"))
        self.assertFalse([c for c in comps.values() if c["component"] == "ChoicePicker"])
        acts = [(c["action"]["event"]["context"]["op"], c["action"]["event"]["context"]["ids"]) for c in comps.values()
                if c["component"] == "Button" and c["action"]["event"]["name"] == "mail_act"]
        self.assertIn(("trash", [99]), acts, "删除组里有删除")
        self.assertIn(("archive", [99]), acts, "要删除的可以改为归档")
        self.assertIn(("archive", [1]), acts)
        self.assertIn(("skip", [99]), acts)
        self.assertIn(("skip", [1]), acts)
        self.assertNotIn(("trash", [1]), acts)
        tips = {c.get("tooltip") for c in comps.values() if c["component"] == "Button"}
        self.assertIn("暂不处理：留在收件箱，卡片上的操作不再涉及此邮件", tips)
        pages = [c["action"]["event"]["context"] for c in comps.values() if c["component"] == "Button"
                 and c["action"]["event"]["name"] == "agent.open_page" and c["action"]["event"]["context"].get("page") == "inbox"]
        nxt = [p for p in pages if (p.get("args") or {}).get("cursor")]
        self.assertTrue(nxt, "29 封一页放不下：翻页")
        more = mail.build("inbox", {**args, **nxt[0]["args"]}, read)
        a2ui.build(more, page=True)
        text2 = [c.get("text") for c in _components(more).values() if c["component"] == "Text"]
        self.assertIn("促销 28", text2)
        self.assertNotIn("广告", text2)
        done = mail.build("inbox", {"box": "a@x.com", "plan": "mailbox-1", "part": "tidy"},
                          lambda u: {"list": "plan", "items": [], "plan": {"id": "mailbox-1", "part": "tidy", "state": "handled"}})
        self.assertIn("此卡片已处理", json.dumps(done, ensure_ascii=False))


class MailReasonsTest(unittest.TestCase):
    """邮件助手停下的原因：它给代号，字由 agent 写（顶层 ADR 0002）；没有代号的旧版本退回它的原文"""

    def test_codes_are_worded_here_and_old_text_is_the_fallback(self):
        from luoke_agent.apppages import mail
        self.assertEqual(mail._why("mail_timeout", "IMAP 连接超时。"), "连接邮箱超时", "有代号照代号写，不用原文")
        self.assertEqual(mail._why("something_new"), mail.REASONS["error"], "不认识的代号当 error")
        self.assertEqual(mail._why(None, "TimeoutError: 连不上。"), "连不上", "没有代号：原文，类名和句号不上屏")
        self.assertEqual(mail._why(None, None), "")
        for code, words in mail.REASONS.items():
            plain = words.replace("「我的文件夹」", "")      # QQ 邮箱里那个功能的名字
            self.assertFalse(words.endswith("。") or any(w in plain for w in ("你", "我", "别", "一下")), code)
        self.assertEqual(mail._check_note({"model_check": {"reason": "model_error", "problem_code": "memory_full", "unchecked": 3, "of": 9}}),
                         "3 个发件人未经本机模型分析（内存不足），建议仅依据收信和阅读情况")
        self.assertEqual(mail._check_note({"model_check": {"reason": "no_model", "unchecked": 2, "of": 2}}),
                         "2 个发件人未经本机模型分析（未选择本机模型），建议仅依据收信和阅读情况")
        self.assertEqual(mail._check_note({"model_check": None, "model_note": "有 3 个发件人未能分析。"}), "有 3 个发件人未能分析")
        self.assertIsNone(mail._check_note({"model_check": None, "model_note": None}))



class MemCodesTest(unittest.TestCase):
    """记忆 0.44 的代号和数：理由、同类、点按的结果、没做成的原因、侧栏那一行都由 agent 照它们写；旧版本没有时照旧"""

    def test_why_is_worded_from_its_code(self):
        w = lambda **d: mem._why_words({"why": "记忆自己的那句。", "why_data": d})
        self.assertEqual(w(code="sent_mail", count=2, waiting=False), "已发送邮件中提到 2 次")
        self.assertEqual(w(code="sent_mail", waiting=False), "已发送邮件中提到")
        self.assertEqual(w(code="typing_term_pending", days=2, times=5, need_days=3, need_times=8, waiting=True),
                         "输入记录中 2 天出现 5 次，达到 3 天 8 次后记为常用词，待确认")
        self.assertEqual(w(code="sent_mail_person", relation="同事", waiting=False), "已发送邮件中提到此人（同事）")
        self.assertEqual(w(code="habit_manual", times=3, action="归档", waiting=False), "已手动归档 3 次")
        self.assertEqual(w(code="habit_overridden", times=2, action="标为已读", waiting=False), "邮件助手的建议 2 次被改为标为已读")
        self.assertEqual(w(code="frequent_contact", months=6, waiting=False), "近 6 个月经常通信")
        self.assertEqual(w(code="something_new", waiting=False), "记忆自己的那句", "不认识的代号：用它的原文")
        self.assertEqual(mem._why_words({"why": "我自己写的。", "why_data": None}), "我自己写的", "用户自己写的没有代号")
        self.assertEqual(mem._why_words({}), "")

    def test_said_follows_the_result_and_the_reason(self):
        said = lambda name, ctx, **r: mem.said(name, ctx, r)
        self.assertEqual(said("mem_note", {"op": "reject_family"}, text="否定了 2 条，以后这一类少提。", facts={"result": "reject_family", "n": 2, "of": 2}),
                         "已否定 2 条同类记忆")
        self.assertEqual(said("mem_note", {"op": "confirm"}, text="好。", facts={"result": "confirm", "was": "past"}), "已确认仍然成立")
        self.assertEqual(said("mem_reply", {"choice": "later"}, text="好。", facts={"result": "later", "days": 7, "stale": False}), "将在 7 天后再次询问")
        self.assertEqual(said("mem_reply", {"choice": "yes"}, text="好。", facts={"result": "changed", "stale": True}), mem.CHANGED,
                         "问题已失效：不写成已确认")
        self.assertEqual(said("mem_archive", {}, text="好。", facts={"result": "archive", "n": 3, "of": 4}), "已归档 3 件，1 件未处理")
        self.assertEqual(said("mem_forget_tool", {}, text="好。", facts={"result": "forget_tool", "records": 12, "notes": 3}), "已删除 12 条记录、3 条记忆")
        self.assertEqual(said("mem_note", {"op": "revise"}, text="记忆不保存密码、验证码和证件号码，改一下再点。", error=True,
                              facts={"reason": "secret"}), mem.SAID_REASONS["secret"])
        self.assertEqual(said("mem_person", {"op": "merge"}, text="随便一句没见过的话", error=True, facts={"reason": "no_choice"}), "请先选择人物")
        # 旧一点的记忆：没有 facts，照点的是什么、它说的那句话
        self.assertEqual(said("mem_note", {"op": "confirm"}, text="记下了：对。"), "已确认")
        self.assertEqual(said("mem_reply", {"choice": "yes"}, text="这条已经变了，没有照做。"), mem.CHANGED)
        self.assertEqual(said("mem_note", {"op": "revise"}, text="和原来的一样，改一下再点。", error=True), "内容未变化，请修改后重试")
        for words in list(mem.SAID_REASONS.values()) + list(mem.FAMILY.values()):
            self.assertFalse(words.endswith("。") or any(x in words for x in ("你", "我", "一下")), words)

    def test_the_sidebar_line_follows_the_state(self):
        line = lambda d: mem.summary(lambda u: d)
        self.assertEqual(line({"state": "recent", "recent": {"text": "学校：某大学计算机系"}, "kept": 23, "pending": 3, "text": "最近了解到：…"}),
                         "最近记录：学校：某大学计算机系")
        self.assertEqual(line({"state": "quiet", "kept": 23, "pending": 3}), "3 条待确认")
        self.assertEqual(line({"state": "quiet", "kept": 23, "pending": 0}), "已记录 23 条")
        self.assertEqual(line({"state": "empty"}), "尚无记忆")
        self.assertEqual(line({"state": "not_ready", "problem": "locked"}), "记忆无法打开")
        self.assertIsNone(line({"count": 0, "text": "最近了解到：…"}), "旧一点的记忆：照它自己的那一句")


if __name__ == "__main__":
    unittest.main()


class MailHandledTest(unittest.TestCase):
    """「今天」上「已自动处理」照 data/today 拼（负责人 11-16：和邮件助手的「今日」用同一份数）"""

    HANDLED = [
        {"log_id": 1, "at": "2026-11-16 08:40:11", "by": "habit", "op": "archive", "count": 1, "account": "me@example.com",
         "senders": [{"name": "某某商城"}], "undoable": True, "more": 0,
         "mails": [{"id": 4030, "account": "me@example.com", "from": {"name": "某某商城"}, "subject": "周末促销"}]},
        {"log_id": 2, "at": "2026-11-16 09:02:00", "by": "read", "op": "read", "count": 5, "account": "me@example.com",
         "senders": [{"name": "甲"}, {"name": "乙"}], "undoable": True, "more": 0,
         "mails": [{"id": i, "from": {"name": "甲"}, "subject": f"第 {i} 封"} for i in range(5)]},
        {"log_id": 3, "at": "2026-11-16 09:30:00", "op": "archive", "count": 2, "undone": True},
    ]

    def read(self, u):
        return {"day": "2026-11-16", "handled": self.HANDLED} if u.startswith("data/today") else None

    def test_one_item_a_day_with_the_same_numbers(self):
        from luoke_agent.items import Item
        tool = [Item(key="luoke-mail/auto-done/x", source="luoke-mail", kind="auto-done", urgency="normal", title="已自动处理 1 封",
                     summary="", why_now="", card=[]),
                Item(key="luoke-mail/new-mail/y", source="luoke-mail", kind="new-mail", urgency="low", title="t", summary="",
                     why_now="", card=[])]
        out = mail.items(tool, self.read)
        self.assertEqual([it.key for it in out], ["luoke-mail/new-mail/y", "luoke-mail/handled/2026-11-16"],
                         "邮件助手自己报的 auto-done 换成核心拼的一件")
        it = out[-1]
        self.assertEqual((it.kind, it.title), ("auto-done", "归档 1 封 · 标为已读 5 封"), "撤销了的不算")
        a2ui.build(it.card)
        comps = _components(it.card)
        text = json.dumps(it.card, ensure_ascii=False)
        self.assertIn("某某商城 · 周末促销", text, "只动了一封：发件人和主题")
        opens = [c["action"]["event"]["context"] for c in comps.values() if c.get("action", {}).get("event", {}).get("name") == "agent.open_page"]
        self.assertIn({"page": "mail", "args": {"account": "me@example.com", "id": "4030"}}, opens, "点开这封信")
        self.assertIn({"page": "done", "args": {"account": "me@example.com", "log_id": "2"}}, opens, "几封的点开列出来")
        undo = [c for c in comps.values() if c.get("action", {}).get("event", {}).get("name") == "mail_undo_step"]
        self.assertEqual(len(undo), 2)
        self.assertNotIn("撤销", [comps[c["child"]].get("text") for c in comps.values() if c.get("component") == "Button" and "child" in c],
                         "每项各有撤销，不叫「撤销」：窗口那一行行尾不替整张卡片画一个")

    def test_nothing_handled_or_unreadable(self):
        from luoke_agent.items import Item
        tool = [Item(key="luoke-mail/auto-done/x", source="luoke-mail", kind="auto-done", urgency="normal", title="t",
                     summary="", why_now="", card=[])]
        self.assertEqual(mail.items(tool, lambda u: {"day": "2026-11-16", "handled": []}), tool, "数据里今天没处理过：不换")
        self.assertEqual(mail.items(tool, lambda u: None), tool, "读不到：照邮件助手自己报的")


class MailRound3Test(unittest.TestCase):
    """负责人第三轮走查（11-16）邮件助手这一批"""

    def test_inbox_opens_on_the_first_group_with_mail_and_writes_counts(self):
        asked = []

        def read(u):
            asked.append(u)
            if u.startswith("data/accounts"):
                return {"accounts": [{"id": "a@x.com"}], "model": {"status": "downloading", "progress": 0.4, "text": "螺壳正在下载模型（40%）。"}}
            counts = {"reply": 0, "needs": 2, "suspicious": 0}
            if "list=needs" in u:
                return {"list": "needs", "counts": counts, "items": [
                    {"id": 1, "account": "a@x.com", "from": {"name": "甲"}, "subject": "账单", "ask_text": "下月还款",
                     "date": "2026-11-12 16:20:00", "due": "2026-11-18", "kind": "follow_up",
                     "open_url": "https://mail.google.com/x"}]}
            return {"list": "reply", "counts": counts, "items": []}
        msgs = mail.build("inbox", {}, read)
        a2ui.build(msgs, page=True)
        comps = _components(msgs)
        picker = next(c for c in comps.values() if c["component"] == "ChoicePicker")
        self.assertEqual([o["label"] for o in picker["options"]], ["待回复 0", "待处理 2", "全部"], "每组写封数")
        self.assertTrue(any("list=needs" in u for u in asked), "「待回复」是空的：停在第一个不空的组")
        texts = [c.get("text") for c in comps.values() if c["component"] == "Text"]
        self.assertIn("11-18 截止", texts, "截止日是小标签")
        self.assertIn("11-12", texts, "来信时间")
        self.assertIn("正在下载模型 40%，完成后自动开始分析", texts, "分析不了的原因在页顶：照状态的代号写，不用邮件助手的原文")
        self.assertIn("Gmail", texts, "去 Gmail 的按钮写网站名，写短")
        asked.clear()
        mail.build("inbox", {"list": "reply"}, read)
        self.assertFalse(any("list=needs" in u for u in asked), "用户自己选了「待回复」：空的也停在这里")

    def test_a_mail_archived_before_its_date_offers_done_and_the_calendar(self):
        """邮件助手 0.19.72：截止日没到就归档了的照样提醒；不在收件箱里，移动邮件的按钮没有意义"""
        def fixture(name):
            path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures", "luoke-mail", "due", name)
            with open(path, encoding="utf-8") as f:
                return json.load(f)["reply"]["result"]["contents"][0]["text"]
        got = {"data/inbox": fixture("read-data-inbox-archived.json"), "data/mail": fixture("read-data-mail-archived.json"),
               "data/accounts": fixture("read-data-accounts.json")}

        def read(u):
            return next((v for k, v in got.items() if u.startswith(k)), None)

        def buttons(msgs):
            a2ui.build(msgs, page=True)
            comps = _components(msgs)
            out = []
            for c in comps.values():
                ev = ((c.get("action") or {}).get("event") or {}) if c["component"] == "Button" else {}
                if ev.get("name", "").startswith("mail_") and ev["name"] != "mail_sync":
                    word = c.get("tooltip") or comps.get(f"{c['id']}-text", comps.get(c.get("child"), {})).get("text")
                    out.append((word, ev["name"], (ev.get("context") or {}).get("op")))
            return out, [c.get("text") for c in comps.values() if c["component"] == "Text"]
        row, texts = buttons(mail.build("inbox", {"list": "archived", "account": "me@example.com"}, read))
        self.assertEqual([(n, o) for _, n, o in row], [("mail_act", "complete"), ("mail_calendar", None)],
                         "已归档的行：只有完成（只改本机记录）和加入日程，没有归档、加星标")
        self.assertIn("10-21 截止", texts)
        one, texts = buttons(mail.build("mail", {"id": "2", "account": "me@example.com"}, read))
        self.assertEqual(one, [("完成", "mail_act", "complete"), ("加入日程", "mail_calendar", None)],
                         "打开这封：照 ways；已经归档了的「完成」不写「并归档」")
        self.assertNotIn("更改处理方式，可同时保存为规则", texts, "不在收件箱里的没有可改的处理方式")
        # 还在收件箱里的照旧两个按钮
        inbox = dict(got["data/inbox"], items=[dict(got["data/inbox"]["items"][0], archived=False)])
        got["data/inbox"] = inbox
        row, _ = buttons(mail.build("inbox", {"list": "archived", "account": "me@example.com"}, read))
        self.assertEqual([(n, o) for _, n, o in row], [("mail_act", "flag"), ("mail_act", "archive")])
        got["data/inbox"] = dict(inbox, items=[dict(inbox["items"][0], archived=True, calendar_added=True)])
        row, _ = buttons(mail.build("inbox", {"list": "archived", "account": "me@example.com"}, read))
        self.assertEqual([(n, o) for _, n, o in row], [("mail_act", "complete")], "已经交给过日历的不再出加入日程")
        # 加过星标的待跟进（负责人 11-27：点了提示已加星标，行上一点没变）：不再给加星标，下一步是完成；行首写明
        got["data/inbox"] = dict(inbox, items=[dict(inbox["items"][0], archived=False, flagged=True)])
        row, texts = buttons(mail.build("inbox", {"list": "archived", "account": "me@example.com"}, read))
        self.assertEqual(row, [("完成并归档", "mail_act", "complete")])
        self.assertTrue(any(t and t.startswith("已加星标") for t in texts))
        self.assertEqual(apppages.kind_name("luoke-mail", "due"), "即将截止的邮件")

    def test_the_last_group_is_tried_first_and_left_when_empty(self):
        def read(u):
            if u.startswith("data/accounts"):
                return {"accounts": [{"id": "a@x.com"}]}
            counts = {"reply": 1, "needs": 0, "suspicious": 0}
            one = {"id": 1, "account": "a@x.com", "from": {"name": "甲"}, "subject": "s", "kind": "reply"}
            return {"counts": counts, "items": [] if "list=needs" in u else [one]}
        comps = _components(mail.build("inbox", {"_last_list": "needs"}, read))
        self.assertIn("s", [c.get("text") for c in comps.values()], "上次停在「待处理」，现在空了：换到不空的「待回复」")
        self.assertEqual(mail.REMEMBER_ARGS["inbox"], ("list",))

    def test_digest_opens_on_the_week_when_today_is_empty(self):
        asked = []

        def read(u):
            asked.append(u)
            if u.startswith("data/accounts"):
                return {"accounts": [{"id": "a@x.com"}]}
            return {"items": [] if "range=today" in u else [{"id": 7, "title": "一篇", "picked": True}], "counts": {}}
        text = json.dumps(mail.build("digest", {}, read), ensure_ascii=False)
        self.assertIn("一篇", text, "「今天」是空的：换到「本周」")
        asked.clear()
        self.assertNotIn("一篇", json.dumps(mail.build("digest", {"range": "today"}, read), ensure_ascii=False), "自己选了「今天」：不换")

    def test_activity_skips_steps_that_moved_nothing(self):
        d = {"items": [{"log_id": 1, "at": "2026-11-16 08:00:00", "op": "archive", "count": 0, "by": "user"},
                       {"log_id": 2, "at": "2026-11-16 09:00:00", "op": "archive", "count": 3, "by": "user"}]}
        text = json.dumps(mail.build("activity", {}, lambda u: d), ensure_ascii=False)
        self.assertNotIn("归档 0 封", text)
        self.assertIn("归档 3 封", text)
        self.assertIn("手动", text)
        self.assertNotIn("你点的", text)

    def test_activity_rows_are_english_with_the_subject_kept(self):
        # 英文界面：时间、做了什么各自译，主题照原样（整句夹着全角空格，整句查不到表）
        from luoke_agent import i18n
        d = {"items": [{"log_id": 2, "at": "2026-10-20 09:30:00", "op": "archive", "count": 1, "by": "user",
                        "mail": {"subject": "周末促销"}}]}
        i18n.set_lang("en")
        try:
            text = json.dumps(i18n.outgoing(mail.build("activity", {}, lambda u: d)), ensure_ascii=False)
        finally:
            i18n.set_lang("zh")
        self.assertIn("Archive 1 (周末促销)", text)
        self.assertNotIn("归档", text)
        zh = json.dumps(mail.build("activity", {}, lambda u: d), ensure_ascii=False)
        self.assertIn("　归档 1 封（周末促销）", zh)

    def test_timed_tidy_says_its_result_and_why_it_is_not_running(self):
        d = {"auto": {"enabled": True, "every": 30, "intervals": [15, 30], "next_in_min": 12, "stalled": "removed",
                      "last": {"at": "2026-11-15 08:00", "ok": True, "text": "归档 3 封。"}}}

        def read(u):
            return {"accounts": [{"id": "a@x.com"}]} if u.startswith("data/accounts") else d
        text = json.dumps(mail.build("settings", {"tab": "remind"}, read), ensure_ascii=False)
        self.assertIn("归档 3 封 · 12 分钟后下一次", text)
        self.assertIn("登录项已被移除，定时整理未运行", text)
        self.assertIn("重新开启", text)


class MemRound3Test(unittest.TestCase):
    """负责人第三轮走查（11-16）记忆这一批"""

    def setUp(self):
        self.data = _data("luoke-mem", "built.json")
        self.read = lambda u: self.data[u]

    def events(self, msgs, name):
        return [c["action"]["event"]["context"] for c in _components(msgs).values()
                if c.get("action", {}).get("event", {}).get("name") == name]

    def test_asks_have_their_own_replies_none_picked_and_a_confirm_button(self):
        msgs = mem.build("overview", {}, self.read)
        surface = a2ui.build(msgs, page=True)
        comps = _components(msgs)
        picker = next(c for c in comps.values() if c["component"] == "ChoicePicker")
        self.assertEqual([o["label"] for o in picker["options"]], ["是", "不是", "稍后"], "照这件事能怎么答给选项")
        self.assertNotIn("submit", picker, "选了不马上办")
        self.assertEqual(surface.data["choices"]["ask1"], [], "默认都不选")
        reply = self.events(msgs, "mem_reply")[0]
        self.assertEqual(reply["replies"]["0"], {"choice": "answer", "text": "是"})
        self.assertEqual(mem.action("mem_reply", {"ask": 1, "pick": ["2"], "replies": reply["replies"]}),
                         ("mem_reply", {"choice": "later", "ask": 1}))
        self.assertEqual(mem.action("mem_reply", {"ask": 1, "pick": [], "replies": reply["replies"]})[1]["choice"], "",
                         "没选就点「确定」：记忆会拒绝")
        text = json.dumps(msgs, ensure_ascii=False)
        for word in ("以后再说", "想确认一下", "最近了解到的", "不对", "看依据"):
            self.assertNotIn(f'"{word}', text, "按钮和标签不用口语")

    def test_not_ready_says_why_and_what_next(self):
        for problem, word in (("too_new", "更新螺壳"), ("links", "符号链接"), ("broken", "备份"), ("locked", "正在整理")):
            text = json.dumps(mem.build("overview", {}, lambda u: {"ready": False, "problem": problem}), ensure_ascii=False)
            self.assertIn(word, text, problem)
        self.assertIn("暂时无法打开", json.dumps(mem.build("all", {}, lambda u: {"ready": False, "problem": "x"}), ensure_ascii=False))

    def test_a_note_shows_its_state_and_can_be_revised_and_split(self):
        msgs = mem.build("item", {"id": "25"}, self.read)
        a2ui.build(msgs, page=True)
        text = json.dumps(msgs, ensure_ascii=False)
        self.assertIn("有效 · 置信度中 · 推断", text, "状态、置信度、怎么来的")
        self.assertIn("来源：邮件助手", text, "依据写来源")
        ops = {c["op"]: c for c in self.events(msgs, "mem_note")}
        self.assertEqual(set(ops), {"reject", "forget", "revise", "split"}, "改写、拆出并进来的表述回来了")
        self.assertEqual(ops["revise"]["text"], {"path": "/fields/revise"})
        self.assertEqual(ops["split"]["note"], 3)

    def test_a_person_can_be_renamed_split_merged_and_rejected(self):
        msgs = mem.build("person", {"id": "1"}, self.read)
        a2ui.build(msgs, page=True)
        ops = [c["op"] for c in self.events(msgs, "mem_person")]
        self.assertEqual(sorted(set(ops)), ["forget", "merge", "reject", "rename", "split"])
        self.assertGreater(ops.count("split"), 1, "每个称呼都能拆出去")
        merge = next(c for c in self.events(msgs, "mem_person") if c["op"] == "merge")
        self.assertEqual(merge["other"], {"path": "/choices/merge_other"})

    def test_all_notes_has_every_filter_with_notes_and_a_search_box(self):
        d = {"ready": True, "items": [], "counts": {"rejected": 2, "dislike": 1, "term": 3, "fact": 4}, "page": 2, "pages": 3}
        msgs = mem.build("all", {"filter": "rejected"}, lambda u: d)
        comps = _components(msgs)
        picker = next(c for c in comps.values() if c["component"] == "ChoicePicker")
        self.assertEqual([o["label"] for o in picker["options"]], ["全部", "个人信息", "不感兴趣", "常用词", "已否定"])
        self.assertTrue(any(c["component"] == "TextField" for c in comps.values()), "页内能搜")
        pages = [c["args"] for c in self.events(msgs, "agent.open_page") if "p" in c.get("args", {})]
        self.assertEqual(sorted(a["p"] for a in pages), ["1", "3"])
        self.assertTrue(all(a.get("filter") == "rejected" for a in pages), "翻页留着筛选")

    def test_family_can_be_rejected_and_forgetting_an_app_says_exact_numbers(self):
        note = dict(self.data["data/note?id=25"], family={"head": "学校", "notes": [25, 26]})
        msgs = mem.build("item", {"id": "25"}, lambda u: note)
        a2ui.build(msgs, page=True)
        fam = next(c for c in self.events(msgs, "mem_note") if c["op"] == "reject_family")
        self.assertEqual(fam["family"], [25, 26], "交回记忆数的那几条")
        d = dict(self.data)
        tool = d["data/sources"]["items"][0]["tool"]
        d[f"data/forget?tool={tool}"] = {"found": True, "known": True, "records": 7, "notes": 2, "kept": 3}
        text = json.dumps(mem.build("settings", {"tab": "data"}, lambda u: d[u]), ensure_ascii=False)
        self.assertIn("将删除 7 条记录和 2 条记忆", text)
        self.assertIn("另有 3 条记忆保留", text)

    def test_what_the_window_says_after_a_tap_is_written_here(self):
        self.assertEqual(mem.said("mem_note", {"op": "confirm"}, {"text": "记下了：对。"}), "已确认")
        self.assertEqual(mem.said("mem_person", {"op": "rename"}, {"text": "改好了：以后就叫「磊哥」。"}), "已重命名")
        self.assertEqual(mem.said("mem_reply", {"choice": "later"}, {"text": "好，过几天再问。"}), "将在数日后再次询问")
        self.assertEqual(mem.said("mem_note", {"op": "revise"}, {"text": "先在上面写好。", "error": True}), "请先填写内容",
                         "没做成的：记忆的口语说法换成书面的")
        self.assertIsNone(mem.said("mem_note", {"op": "revise"}, {"text": "别的原因。", "error": True}), "不认得的照记忆说的")
        self.assertEqual(mem.said("mem_reply", {"choice": "yes"}, {"text": "这条已经变了（可能已经生效，或者在别处答过了）。", "done": True}),
                         "此条已变更，未执行", "已经失效的不写成「已确认」")

    def test_the_card_asks_in_the_agent_s_words(self):
        note = {"type": "note", "basis": "guess", "note": {"kind": "interest", "text": "开源许可"}, "text": "你在关注「开源许可」吗？",
                "why": "你最近常提到「开源许可」，想确认是不是你长期关注的"}
        self.assertEqual(mem._card_words(note), ("是否关注「开源许可」？", "依据近期记录推断，确认后生效"))
        self.assertEqual(mem._card_words(dict(note, basis="quiet"))[0], "「开源许可」是否仍然成立？")
        unsub = {"type": "unsubscribe", "facts": {"sender": "某商城", "times": 3, "count": 41}, "text": "要不要退订？", "why": "你一直没留"}
        self.assertEqual(mem._card_words(unsub), ("建议退订「某商城」", "近期已手动清理其邮件 3 次，共 41 封"))
        own = {"type": "own", "text": "周报一般哪天发？", "why": "发出的邮件里周报的日子不一样"}
        self.assertEqual(mem._card_words(own), ("周报一般哪天发？", "发出的邮件里周报的日子不一样"), "别的应用托记忆问的是内容，照原样")


class MailRuleKindsTest(unittest.TestCase):
    def test_the_add_form_offers_what_the_mail_app_accepts(self):
        """邮件助手的规则类型（它的 RULE_KINDS）：发件人、域名、邮件列表、主题包含、发件人包含（后两种 12-01 起）"""
        self.assertEqual([k for k, _ in mail.RULE_ADD_KINDS], ["sender", "domain", "list", "subject", "from"])
        self.assertEqual([w for _, w in mail.RULE_ADD_KINDS], [mail.RULE_KIND[k] for k, _ in mail.RULE_ADD_KINDS])


class MailWordsTest(unittest.TestCase):
    def test_job_and_tap_lines(self):
        self.assertEqual(mail._job_name({"kind": "learn", "stage": "正在阅读你发出的邮件"}), "正在从邮件中学习偏好")
        self.assertEqual(mail._job_name({"kind": "新的", "stage": "x"}), "后台处理中")
        self.assertEqual(mail.said("mail_old", {}, {"text": "好的，留着，以后不再问。"}), "已保留，不再提示")
        self.assertEqual(mail.said("mail_act", {}, {"text": "已归档 2 封。"}), "已归档 2 封")
        self.assertEqual(mail.said("mail_x", {}, {"text": "连接成功。收件箱共 3 封，未读 1 封。"}), "连接成功。收件箱共 3 封，未读 1 封。")
        self.assertIsNone(mail.said("mail_x", {}, {"text": ""}))

    def test_people_page_and_search(self):
        d = {"ready": True, "items": [{"id": 1, "name": "王磊"}], "page": 1, "pages": 2}
        asked = []

        def read(u):
            asked.append(u)
            return d
        msgs = mem.build("people", {"p": "2", "q": "王"}, read)
        self.assertIn("p=2", asked[0])
        self.assertIn("第 1 / 2 页", json.dumps(msgs, ensure_ascii=False))


class MailFeaturesBackTest(unittest.TestCase):
    """负责人 11-15：精简是合并标签、收起少用的，不是删功能。旧界面能做的，页上都有入口（luoke-mail origin/main 的
    window/pages），每页照 A2UI 校验画得出、不超过组件上限"""

    def setUp(self):
        self.data = _data("luoke-mail", "pages.json")

    def read(self, extra=None):
        data = dict(self.data, **(extra or {}))

        def read(u):
            if u in data:
                return data[u]
            name = u.split("?")[0]
            return next((v for k, v in data.items() if k.split("?")[0] == name), {})
        return read

    def page(self, name, args=None, extra=None):
        msgs = mail.build(name, dict(args or {}), self.read(extra))
        a2ui.build(msgs, page=True)
        self.assertLessEqual(len(_components(msgs)), a2ui.MAX_PAGE_COMPONENTS)
        return msgs

    @staticmethod
    def events(msgs):
        return [c["action"]["event"]["name"] for c in _components(msgs).values() if c.get("action")]

    def test_every_page_draws(self):
        for name, args in [("today", {}), ("inbox", {}), ("inbox", {"list": "needs"}), ("inbox", {"list": "suspicious"}),
                           ("digest", {}), ("digest", {"range": "saved"}), ("digest", {"range": "archived"}),
                           ("clean", {}), ("activity", {}), ("settings", {"tab": "accounts"}), ("settings", {"tab": "rules"}),
                           ("settings", {"tab": "remind"}), ("settings", {"tab": "more"})]:
            with self.subTest(page=name, args=args):
                self.page(name, args)

    def test_clean_offers_the_checks_when_never_run(self):
        never = {"scanned_at": None, "groups": [], "total": 0, "judged": 0}
        extra = {"data/clean?account=all": {"subscriptions": None, "archive": None},
                 "data/old?account=me%40company.example": never, "data/old?account=me%40mail.example": never}
        msgs = self.page("clean", extra=extra)
        self.assertIn("mail_subscriptions_check", self.events(msgs), "没检查过订阅：给「检查订阅」")
        msgs = self.page("clean", {"view": "old"}, extra=extra)
        self.assertIn("mail_old_scan", self.events(msgs), "没看过旧邮件：给「开始检查」")
        self.assertNotIn("暂无可清理的旧邮件", json.dumps(msgs, ensure_ascii=False), "还没查过不能说没有要清的")

    def test_clean_is_two_flat_views(self):
        """UX-14：清理顶上分段「订阅体检 / 旧邮件」，各自铺开分组，切换回到清理页（不再先列一部分、再点进弹窗看全部）"""
        for view, picker in (("subs", "/choices/group"), ("old", "/choices/part")):
            with self.subTest(view):
                msgs = self.page("clean", {} if view == "subs" else {"view": view})
                comps = _components(msgs)
                seg = next(c for c in comps.values() if c["component"] == "ChoicePicker" and c["value"]["path"] == "/choices/view")
                self.assertEqual([o["value"] for o in seg["options"]], ["subs", "old"])
                self.assertTrue(any(c["component"] == "ChoicePicker" and c["value"]["path"] == picker for c in comps.values()),
                                "分组直接铺在页上")
                opens = [c["action"]["event"]["context"] for c in comps.values()
                         if c.get("action", {}).get("event", {}).get("name") == "agent.open_page"]
                self.assertFalse([o for o in opens if o["page"] in ("subs", "old")], "不再点进订阅体检、旧邮件的弹窗")
                self.assertTrue(all(o["page"] != "clean" or o.get("args", {}).get("view") in (None, view)
                                    or isinstance(o.get("args", {}).get("view"), dict) for o in opens))

    def test_subscription_check_shows_every_group_and_takes_decisions_back(self):
        msgs = self.page("subs", {"group": "handled"})
        comps = _components(msgs)
        picker = next(c for c in comps.values() if c["component"] == "ChoicePicker" and c["value"]["path"] == "/choices/group")
        self.assertEqual([o["value"] for o in picker["options"]], ["unsubscribe", "no_way", "suspicious", "handled", "keep"])
        self.assertIn("mail_sender_reset", self.events(msgs), "已处理的能撤回")
        self.assertIn("退订后仍在发送", json.dumps(msgs, ensure_ascii=False))
        clean = json.dumps(self.page("clean"), ensure_ascii=False)
        self.assertIn("建议退订 3", clean)
        self.assertIn("可疑 1", clean)

    def test_sender_says_how_much_history_and_how_to_unsubscribe_by_mail(self):
        msgs = self.page("sender", {"account": "me@mail.example", "key": "from:notice@forum.example"})
        text = json.dumps(msgs, ensure_ascii=False)
        self.assertIn("邮箱中还有 25 封，3.4 MB；移到「已删除」后，邮箱 30 天后清空", text)
        self.assertIn("正文填写「TD」", text)
        self.assertIn("mail_sender_unsubscribed", self.events(msgs))
        hist = next(c for c in _components(msgs).values() if c.get("action", {}).get("event", {}).get("name") == "mail_sender_history")
        self.assertIn("25 封", hist["confirm"]["title"])

    def test_sender_draws_from_the_check_when_the_mailbox_is_busy(self):
        # #167：data/sender 现去邮箱查历史，邮箱忙时等不到；其余的照体检的结果画，只有旧邮件数量写「暂未统计」
        read = self.read()
        asked = []
        read.within = lambda u, seconds: asked.append((u.split("?")[0], seconds)) or None
        msgs = mail.build("sender", {"account": "me@mail.example", "key": "from:notice@forum.example"}, read)
        a2ui.build(msgs, page=True)
        text = json.dumps(msgs, ensure_ascii=False)
        self.assertEqual(asked, [("data/sender", mail.SENDER_WAIT)], "只等几秒")
        self.assertIn("邮箱正忙，旧邮件数量暂未统计", text)
        self.assertNotIn("邮箱中还有", text)
        for name in ("mail_sender_rule", "mail_digest_source", "mail_sender_history"):
            self.assertIn(name, self.events(msgs))

    def test_sender_history_still_being_counted_or_failed(self):
        # 邮件助手后台查历史：没查完不带 `history`、给 `history_state`；页上写在统计，过几秒再读；查不了写原因
        u = "data/sender?" + mail.urlencode({"account": "me@mail.example", "key": "from:notice@forum.example"})
        base = dict(self.read()(u))
        base.pop("history", None)
        args = {"account": "me@mail.example", "key": "from:notice@forum.example"}
        msgs = self.page("sender", args, {u: dict(base, history_state="pending")})
        self.assertIn("正在统计旧邮件数量", json.dumps(msgs, ensure_ascii=False))
        self.assertIn('"refresh": 3', json.dumps(msgs))
        msgs = self.page("sender", args, {u: dict(base, history_state="error", history_error_code="login_refused")})
        text = json.dumps(msgs, ensure_ascii=False)
        self.assertIn("无法统计旧邮件数量：" + mail.REASONS["login_refused"], text)
        self.assertNotIn('"refresh"', json.dumps(msgs))
        self.assertIn("mail_sender_history", self.events(msgs))

    def test_old_mail_has_every_kind_and_scope(self):
        msgs = self.page("old")
        comps = _components(msgs)
        pickers = {c["value"]["path"]: [o["value"] for o in c["options"]] for c in comps.values() if c["component"] == "ChoicePicker"}
        self.assertEqual(pickers["/choices/scope"], ["inbox", "archive"])
        self.assertEqual(pickers["/choices/part"], ["suggested", "unsure", "pending", "kept"])
        bulk = [c for c in comps.values() if c.get("variant") == "primary"]
        self.assertEqual({c["action"]["event"]["name"] for c in bulk}, {"mail_old_trash"}, "建议删除的两组一次做完")
        self.assertTrue(all(c.get("confirm") for c in bulk))
        self.assertIn("星标和按标签保留的 37 封不处理", json.dumps(msgs, ensure_ascii=False))
        kept = self.page("old", {"part": "kept"})
        keep = [c["action"]["event"]["context"] for c in _components(kept).values()
                if c.get("action", {}).get("event", {}).get("name") == "mail_old_keep"]
        self.assertEqual([k["on"] for k in keep], [False], "留着的能不再留着")

    def test_jobs_show_their_result_and_actions_open_them(self):
        text = json.dumps(self.page("job", {"id": "j1"}), ensure_ascii=False)
        self.assertIn("此规则在过去一年会匹配 24 封", text)
        self.assertIn("有 3 封可能不应一并处理", text)
        done = {"id": "j2", "kind": "clean", "account": "me@company.example", "status": "done",
                "result": {"ok": True, "moved": 310, "stuck": 2, "log_id": 5521}}
        msgs = self.page("job", {"id": "j2"}, extra={"data/job?id=j2": done})
        self.assertIn("mail_undo_step", self.events(msgs))
        running = dict(done, status="running", done=3, total=10, result=None)
        msgs = self.page("job", {"id": "j2"}, extra={"data/job?id=j2": running})
        root = next(c for c in _components(msgs).values() if c["id"] == "root")
        self.assertEqual(root.get("refresh"), 3, "跑着的几秒刷新一次")
        self.assertEqual(mail.after("mail_old_trash", {"text": "", "job": "j2"}), {"page": "job", "args": {"id": "j2"}})
        self.assertIsNone(mail.after("mail_old_trash", {"text": "", "error": True}))

    def test_mail_with_several_events_adds_each(self):
        msgs = self.page("mail", {"account": "me@company.example", "id": "4019"})
        cal = [c["action"]["event"]["context"] for c in _components(msgs).values()
               if c.get("action", {}).get("event", {}).get("name") == "mail_calendar"]
        self.assertEqual([c.get("index") for c in cal], [1], "加过的不再给按钮，没加的带 index")
        self.assertIn("boss@company.example", json.dumps(msgs, ensure_ascii=False))

    def test_opening_a_piece_reads_it_so_it_counts_as_opened(self):
        seen = []
        item = dict(self.read()("data/digest?account=all&range=today")["items"][0])
        uri = f"data/piece?account=me%40company.example&id={item['id']}"
        read = self.read({uri: item})
        mail.build("piece", {"account": "me@company.example", "id": str(item["id"])}, lambda u: seen.append(u) or read(u))
        self.assertEqual(seen, [uri], "一条精选只读 data/piece")

    def test_every_mailbox_at_once_and_sources(self):
        ctx = [c["action"]["event"]["context"] for c in _components(self.page("inbox")).values()
               if c.get("action", {}).get("event", {}).get("name") == "mail_sync"]
        self.assertEqual(ctx, [{"account": "all"}], "几个邮箱一个按钮")
        self.assertIn("精选来源：2 个发件人", json.dumps(self.page("digest", {"range": "week"}), ensure_ascii=False))
        out = [c["action"]["event"]["context"] for c in _components(self.page("sources")).values()
               if c.get("action", {}).get("event", {}).get("name") == "mail_digest_source"]
        self.assertEqual([c["on"] for c in out], [False, False])

    def test_long_lists_stay_under_the_page_limit(self):
        """邮件助手一次给 200 项：页上只画前一段、能往后翻，不超过组件上限（负责人 11-15 点「全部」只看到「这一页画不了」）"""
        inbox = self.read()("data/inbox?account=all")
        one = dict(inbox["items"][0], open_url="https://mail.google.com/x")
        many = dict(inbox, items=[dict(one, id=i) for i in range(200)], more=False)
        msgs = self.page("inbox", {"list": "all"}, extra={"data/inbox?account=all&list=all": many})
        nxt = [c["action"]["event"]["context"] for c in _components(msgs).values()
               if c.get("action", {}).get("event", {}).get("context", {}).get("args", {}).get("cursor")]
        self.assertEqual(nxt[0]["args"]["cursor"], str(mail.INBOX_ROWS), "下一页从第 INBOX_ROWS 封起")
        # 翻到第二页后应同时有「较新」（回到第一页，不带 cursor）和「更早」
        p2 = self.page("inbox", {"list": "all", "cursor": str(mail.INBOX_ROWS)},
                       extra={f"data/inbox?account=all&list=all&cursor={mail.INBOX_ROWS}": many})
        p2_comps = _components(p2)
        p2_labels = {p2_comps[c["child"]]["text"]: c["action"]["event"]["context"]["args"]
                     for c in p2_comps.values() if c.get("component") == "Button" and c.get("child") in p2_comps
                     and c.get("action", {}).get("event", {}).get("name") == "agent.open_page"}
        self.assertIn("较新", p2_labels)
        self.assertNotIn("cursor", p2_labels["较新"])
        self.assertEqual(p2_labels["更早"]["cursor"], str(mail.INBOX_ROWS * 2))
        act = self.read()("data/activity?account=all")
        row = dict(act["items"][0], undoable=True, undone=False,
                   mails=[{"id": 1, "subject": "s", "from": {"name": "n"}}])
        self.page("activity", extra={"data/activity?account=all": dict(act, items=[dict(row, log_id=i) for i in range(200)])})

    def test_a_sender_has_every_old_action(self):
        clean = self.read()("data/clean?account=all")
        key = clean["subscriptions"]["senders"][0]["key"]
        ev = self.events(self.page("sender", {"key": key}))
        for name in ("mail_sender_keep", "mail_sender_rule", "mail_digest_source", "mail_sender_history"):
            self.assertIn(name, ev)

    def test_opened_mail_has_all_ways_draft_and_rule(self):
        args = {"account": "me@company.example", "id": "4019"}
        uri = "data/mail?account=me%40company.example&id=4019"
        one = dict(self.read()(uri), ways=["draft", "archive", "trash", "flag", "skip"],
                   draft_text="王老师您好：周五下午可以。")
        msgs = self.page("mail", args, extra={uri: one})
        ev = self.events(msgs)
        for name in ("mail_draft", "mail_act", "mail_draft_save"):
            self.assertIn(name, ev)
        comps = _components(msgs)
        # UX-14：改成别的处理方式不再收在正文最下面，是标题那一行右边的按钮，点开下一层
        head = [c for c in comps.values() if c.get("placement") == "header"]
        self.assertEqual([c["action"]["event"]["context"] for c in head], [{"page": "change", "args": args}])
        msgs = self.page("change", args, extra={uri: one})
        self.assertIn("mail_change", self.events(msgs))
        gone = dict(one, ways=["complete", "calendar"])
        self.assertNotIn("mail_change", self.events(self.page("change", args, extra={uri: gone})), "已不在收件箱：改不了")
        self.assertTrue(any(c.get("variant") == "longText" for c in comps.values()), "草稿是几行高的框")

    def test_settings_more_and_rules(self):
        ev = self.events(self.page("settings", {"tab": "more"}))
        for name in ("mail_settings", "mail_learn", "mail_site"):
            self.assertIn(name, ev)
        self.assertIn("mail_rule_add", self.events(self.page("settings", {"tab": "rules"})))
        self.assertIn("mail_set_own", self.events(self.page("settings", {"tab": "accounts"})))

    def test_rule_form_offers_the_mail_tool_s_rule_kinds(self):
        """添加规则的五种和邮件助手的规则类型对应（sender、domain、list、subject、from），键名照它的写"""
        comps = _components(self.page("settings", {"tab": "rules"}))
        kinds = next(c for c in comps.values() if c["component"] == "ChoicePicker"
                     and any(o["value"] == "sender" for o in c["options"]))
        self.assertEqual([(o["value"], o["label"]) for o in kinds["options"]],
                         [("sender", "发件人是"), ("domain", "发件人域名是"), ("list", "邮件列表是"), ("subject", "主题包含"),
                          ("from", "发件人包含")])
        self.assertIn("地址、域名、邮件列表 ID 或关键词", [c.get("label") for c in comps.values() if c["component"] == "TextField"])

    def test_list_rule_takes_the_id_inside_the_brackets(self):
        """邮件列表的规则：邮件头整行贴进来（「名字 <id>」）只发尖括号里那段，邮件助手照这段比；别的类型照填的发"""
        ctx = {"account": "a", "kind": ["list"], "value": " Weekly News <news.shop.example> ", "action": ["archive"]}
        self.assertEqual(mail.action("mail_rule_add", ctx),
                         ("mail_rule_add", {"account": "a", "kind": "list", "value": "news.shop.example", "action": "archive"}))
        self.assertEqual(mail.action("mail_rule_add", dict(ctx, value="news.shop.example"))[1]["value"], "news.shop.example")
        self.assertEqual(mail.action("mail_rule_add", dict(ctx, kind=["sender"], value=" a@shop.example "))[1]["value"],
                         "a@shop.example")
        self.assertEqual(mail.action("mail_rule_add", dict(ctx, kind=["from"], value="Shop <a@shop.example>"))[1],
                         {"account": "a", "kind": "from", "value": "Shop <a@shop.example>", "action": "archive"},
                         "「发件人包含」照填的发")

    def test_change_drops_only_this_one(self):
        self.assertEqual(mail.action("mail_change", {"account": "a", "ids": [1], "action": ["archive"], "remember": ["none"]}),
                         ("mail_change", {"account": "a", "ids": [1], "action": "archive"}))
        self.assertEqual(mail.action("mail_change", {"account": "a", "ids": [1], "action": ["ignore"], "remember": ["sender"]})[1]["remember"],
                         "sender")


SPOKEN = ("你", "我", "别再", "别提", "别点", "还没", "看看", "一下", "等你", "清出", "就好", "吗？")


def _card_words(card):
    comps = _components(card)
    texts = [c["text"] for c in comps.values() if c["component"] == "Text"]
    events = [(c["action"]["event"]["name"], c["action"]["event"]["context"]) for c in comps.values() if c["component"] == "Button"]
    return texts, events


class LongMailTest(unittest.TestCase):
    """正文超过 2000 字的信、长草稿、长摘要（#219）：邮件助手最多给 8000 字，以前整页「此页无法显示」"""

    def page(self, **one):
        d = {"id": 7, "account": "me@example.com", "subject": "周报", "ways": ["archive"], **one}
        return a2ui.build(mail.build("mail", {"account": "me@example.com", "id": "7"}, lambda uri: d), page=True)

    @staticmethod
    def words(surface):
        out = []
        for c in surface.components.values():
            t = c.get("text")
            if isinstance(t, dict):
                out.append(a2ui.resolve(t, surface.data))
        return out

    def test_a_long_body_is_split_and_nothing_is_lost(self):
        for name, body in (("按段", "\n\n".join(f"第 {i} 段。" + "字" * 300 for i in range(24))), ("一整段", "长" * 8000),
                           ("英文", "word " * 1600), ("短的", "你好\n\n明天见")):
            with self.subTest(name):
                got = self.words(self.page(body_text=body))
                self.assertTrue(all(len(x) <= a2ui.MAX_TEXT for x in got))
                self.assertEqual("".join("".join(got).split()), "".join(body.split()))
        self.assertEqual(len(self.words(self.page(body_text="你好\n\n明天见"))), 1, "短的不拆")

    def test_a_long_draft_can_still_be_edited(self):
        draft = "草" * 5000
        s = self.page(body_text="你好", draft_text=draft)
        self.assertEqual(s.data["fields"]["draft"], draft, "草稿一个字不截：存回去的就是它")
        with self.assertRaises(a2ui.CardError):
            self.page(draft_text="草" * (a2ui.MAX_FIELD + 1))

    def test_one_text_too_long_does_not_close_the_page(self):
        s = self.page(ask_text="问" * 3000)
        self.assertTrue(any(str(c.get("text")).endswith("问…") for c in s.components.values()))

    def test_the_body_is_not_translated_but_the_tools_note_is(self):
        self.addCleanup(i18n.set_lang, i18n.lang())
        i18n.set_lang("en")
        s = self.page(body_text="好的。已归档，取消。\n" + mail.UNSEEN + "\n设置")
        sent = a2ui.build(i18n.outgoing(s.messages()), page=True)
        body = "".join(self.words(sent))
        self.assertTrue(body.startswith("好的。已归档，取消。"), "别人写的原文不译")
        self.assertTrue(body.endswith("设置"))
        self.assertIn("hidden in the mail", body)
        self.assertNotIn("设为不显示", body)


class MailOldPagesTest(unittest.TestCase):
    def test_the_mail_tool_s_old_pages_lead_to_the_built_ones(self):
        class Src:
            source = "luoke-mail"
            data = sorted({n for needs in mail.PAGE_NEEDS.values() for n in needs})
        self.assertEqual(apppages.alias(Src, "legacy-settings"), "settings")
        self.assertEqual(apppages.alias(Src, "inbox", {"id": "2"}), "mail", "卡片只讲一封时带 id 去收件箱：直接打开这一封")
        self.assertEqual(apppages.alias(Src, "inbox", {"id": "2", "plan": "p"}), "inbox")
        self.assertEqual(apppages.alias(Src, "inbox", {"list": "needs"}), "inbox")
        self.assertEqual(apppages.alias(Src, "sweep"), "clean")
        self.assertEqual(apppages.alias(Src, "inbox"), "inbox")
        Src.data = []
        self.assertEqual(apppages.alias(Src, "legacy-settings"), "legacy-settings", "核心拼不出来的照旧去它自己的页")


class MailRulePreviewTest(unittest.TestCase):
    @staticmethod
    def _job(result: dict) -> str:
        job = {"id": "j1", "kind": "filter_preview", "status": "done", "result": result}
        msgs = mail.job({"id": "j1"}, lambda u: job)
        a2ui.build(msgs, page=True)
        return json.dumps(msgs, ensure_ascii=False)

    def test_no_match_says_no_match_not_that_the_model_is_off(self):
        """过去一年一封都没命中：邮件助手给 `checked: false`（没东西给模型看），写「不会匹配」，不写模型不可用"""
        rule = {"id": 3, "kind": "sender", "value": "nobody@example.com", "action": "archive"}
        way = {"kind": "sender", "value": "nobody@example.com", "count": 0, "judged": 0, "risky": 0, "examples": [],
               "label": "发件人"}
        text = self._job({"rule": rule, "ways": [way], "checked": False, "advice": "过去一年会命中 0 封，没有发现不该处理的。"})
        self.assertIn("此规则在过去一年不会匹配任何邮件", text)
        self.assertNotIn("本机模型暂时不可用", text)
        self.assertNotIn("会匹配 0 封", text)
        self.assertIn("此规则在过去一年不会匹配任何邮件", self._job({"rule": rule, "ways": [], "checked": False}))

    def test_matches_without_the_model_still_say_only_counted(self):
        """有命中、模型没看：照旧写封数和「仅统计了封数」"""
        rule = {"id": 3, "kind": "sender", "value": "news@example.com", "action": "archive"}
        way = {"kind": "sender", "value": "news@example.com", "count": 12, "judged": 0, "risky": 0, "examples": [],
               "label": "发件人"}
        text = self._job({"rule": rule, "ways": [way], "checked": False})
        self.assertIn("此规则在过去一年会匹配 12 封", text)
        self.assertIn("本机模型暂时不可用，仅统计了封数", text)


class ScanDiskRowTest(unittest.TestCase):
    def test_the_status_page_says_how_this_mac_is(self):
        """原来的「状态」页（负责人 11-17）：硬盘用量带一条进度、大文件；概览里不重复硬盘。扫描只做清理以后（luoke-scan#286）
        没有安全设置和病毒库这两块"""
        d = {"scanned": {"finished": "2026-11-10T17:00:00+08:00"}, "disk": {"free": 460_800_000_000, "total": 2_000_000_000_000},
             "attention": {"count": 1, "items": [{"rule": "permission.stale-grant", "severity": "low"}]},
             "largeFiles": {"count": 14, "bytes": 23_070_000_000}}
        msgs = scan.build("status", {}, lambda u: d)
        a2ui.build(msgs, page=True)
        comps = _components(msgs)
        text = json.dumps(msgs, ensure_ascii=False)
        self.assertIn("已用 1.54 TB，共 2 TB", text)
        self.assertIn("可用 460.8 GB", text)
        bar = next(c for c in comps.values() if c["component"] == "ProgressBar")
        self.assertAlmostEqual(bar["value"], 0.7696, places=3)
        self.assertNotIn("安全设置", text)
        self.assertNotIn("病毒库", text)
        self.assertIn("14 个，共 23.07 GB", text)
        self.assertIn("状态", [p["title"] for p in scan.PAGES if not p.get("hidden")])
        self.assertNotIn("硬盘", json.dumps(scan.build("overview", {}, lambda u: d), ensure_ascii=False), "概览里不重复")
        empty = json.dumps(scan.build("status", {}, lambda u: {}), ensure_ascii=False)
        self.assertIn("暂时无法读取硬盘用量", empty)
        self.assertNotIn("安全设置", empty, "只做清理的扫描（luoke-scan#286）不报安全设置：不写「未发现」也不写「尚未检查」")
        old = dict(d, attention={"count": 1, "items": [{"rule": "posture.firewall", "severity": "medium"}]},
                   virusDb={"version": "27812", "date": "2026-11-09"})
        old = json.dumps(scan.build("status", {}, lambda u: old), ensure_ascii=False)
        self.assertNotIn("安全设置", old, "0.4 以前的扫描还报安全设置、病毒库，页上也不再列")
        self.assertNotIn("病毒库", old)

    def test_checks_skipped_before_access_was_given_ask_for_a_rescan_not_for_access(self):
        def page(fda):
            d = {"scanned": {"finished": "2026-11-17T11:32:00+08:00"}, "fullDiskAccess": fda,
                 "skipped": [{"rule": f"r{i}", "reason": "fda"} for i in range(12)]}
            return json.dumps(scan.build("overview", {}, lambda u: d), ensure_ascii=False)
        self.assertIn("12 项无法检查", page("denied"))
        self.assertIn("打开系统设置", page("denied"))
        now = page("granted")
        self.assertIn("12 项上次未检查", now)
        self.assertNotIn("打开系统设置", now, "权限已经开了：不再让去系统设置")
        self.assertNotIn("无法检查", now)


class ScanDataCardsTest(unittest.TestCase):
    """扫描的事项和动作结果照它带的 `data` 写（顶层 ADR 0028）：句子、按钮上的字是 agent 的，参数照数据给的发"""

    def words(self, data):
        w = scan.item(data, "s-1")
        self.assertIsNotNone(w, data)
        a2ui.build(w["card"])
        texts, events = _card_words(w["card"])
        for t in texts + [w["title"], w["summary"], w["why_now"]]:
            self.assertFalse(any(x in t for x in SPOKEN), t)
        return w, texts, events

    def test_malware(self):
        w, texts, events = self.words({"type": "malware", "finding": "malware.clamav/1", "name": "a.com", "place": "downloads",
                                       "plan": {"id": "p-1", "key": "i0"}})
        self.assertEqual(w["title"], "下载中的「a.com」疑似病毒")
        self.assertEqual(events, [("scan_apply", {"plan_id": "p-1", "choices": {"i0": ["trash"]}}),
                                  ("scan_ignore", {"finding_id": "malware.clamav/1"})])
        w, _, events = self.words({"type": "malware", "finding": "f", "name": "a.com", "place": "", "plan": None})
        self.assertEqual((w["title"], [e[0] for e in events]), ("「a.com」疑似病毒", ["scan_ignore"]), "移不了：只有标为误报")

    def test_a_new_startup_item_by_where_it_comes_from(self):
        base = {"type": "startup-new", "finding": "persistence.new/1", "submitted": False, "app": "", "program": "odd",
                "reveal": True, "stop": None, "settings": False}
        w, texts, events = self.words(dict(base, scope="user-agent", stop={"id": "p-2", "key": "i0"}))
        self.assertEqual(w["title"], "新增开机启动项「odd」")
        self.assertIn("可停用", texts[1])
        self.assertEqual(events, [("scan_ignore", {"finding_id": "persistence.new/1"}), ("scan_reveal", {"finding_id": "persistence.new/1"}),
                                  ("scan_apply", {"plan_id": "p-2", "choices": {"i0": ["trash"]}})])
        w, texts, events = self.words(dict(base, scope="login-item", app="Example Sync", settings=True))
        self.assertEqual(w["title"], "新增开机启动项「Example Sync」")
        self.assertIn(("scan_open_settings", {"grant": "登录项"}), events)
        self.assertIn("登录项与扩展", texts[1])
        _, texts, _ = self.words(dict(base, scope="cron"))
        self.assertIn("自行添加", texts[1])
        _, texts, _ = self.words(dict(base, scope="daemon"))
        self.assertIn("需输入密码", texts[1])
        w, texts, events = self.words(dict(base, scope="login-item", submitted=True, app="Chat", program="Updater"))
        self.assertEqual(w["title"], "「Chat」在后台启动了程序「Updater」")
        self.assertIn("重启后不会自动启动", texts[1])
        self.assertNotIn("scan_open_settings", [e[0] for e in events], "交给系统运行的不在登录项里")
        w, _, _ = self.words(dict(base, scope="x", submitted=True, program=""))
        self.assertEqual(w["title"], "后台出现新程序")

    def test_a_malicious_package(self):
        d = {"type": "malicious-package", "finding": "f", "package": "left-pad-evil", "count": 3, "more": False, "reveal": True}
        w, _, events = self.words(d)
        self.assertEqual(w["title"], "3 处使用了已知恶意软件包「left-pad-evil」")
        self.assertEqual([e[0] for e in events], ["scan_reveal", "scan_ignore"])
        self.assertEqual(self.words(dict(d, count=1))[0]["title"], "使用了已知恶意软件包「left-pad-evil」")
        w, _, events = self.words(dict(d, more=True, count=12, package="", reveal=False))
        self.assertEqual((w["title"], [e[0] for e in events]), ("另有 12 个已知恶意软件包", ["scan_ignore"]))

    def test_low_space(self):
        d = {"type": "space-low", "free": 4_000_000_000, "total": 494_000_000_000, "swap": 2_000_000_000, "caches": 62_914_560,
             "plan": {"id": "p-3", "choices": {"i0": ["remove"], "i1": ["remove"]}}}
        w, texts, events = self.words(d)
        self.assertEqual(w["title"], "可用空间仅剩 4 GB")
        self.assertEqual(events, [("scan_apply", {"plan_id": "p-3", "choices": {"i0": ["remove"], "i1": ["remove"]}})])
        self.assertIn("62.9 MB", texts[1])
        w, texts, events = self.words(dict(d, plan=None, swap=None))
        self.assertEqual((texts[1], events), ("磁盘共 494 GB", []))
        self.assertIsNone(scan.item(dict(d, free=None), "s"), "没有数：照扫描自己的")

    def test_what_is_not_known_falls_back(self):
        self.assertIsNone(scan.item({"type": "brand-new"}, "s"))
        self.assertIsNone(scan.item({"type": "needs-access", "permission": "camera"}, "s"))
        self.assertIsNone(scan.result("scan_x", {"type": "brand-new"}, "s", True))
        self.assertIsNone(scan.result("scan_apply", {"type": "applied", "password": True}, "s", True),
                          "要密码的那份方案还等着：这张卡片 agent 画不了，照扫描的")

    def test_sizes_are_written_as_the_finder_writes_them(self):
        self.assertEqual([scan.size(n) for n in (0, 999, 1000, 62_914_560, 601_800_000, 6_440_000_000, 999_950_000)],
                         ["0 KB", "999 字节", "1 KB", "62.9 MB", "601.8 MB", "6.44 GB", "1 GB"])

    def test_answers(self):
        applied = {"type": "applied", "moved": {"count": 2, "bytes": 131_072_000}, "removed": {"count": 1, "bytes": 62_914_560},
                   "cloned": {"count": 0, "bytes": 0}, "links": 0, "scriptsOff": 0, "partly": 1, "ignored": 0, "gone": 0,
                   "skipped": 0, "unchanged": 0, "left": ["Xcode 的缓存：未删完"], "trashed": True, "restore": "p-9",
                   "retry": {"plan": "p-9", "choices": {"i0": ["trash"]}}, "unrecorded": ["x.dmg"], "password": False, "round": None}
        r = scan.result("scan_apply", applied, "s-1", True)
        self.assertEqual(r["text"], "已移到废纸篓 2 项（131.1 MB），已删除可重建的缓存 1 项（释放 62.9 MB），1 项部分完成。Xcode 的缓存：未删完")
        texts, events = _card_words(r["card"])
        self.assertIn("清空废纸篓后才真正释放空间", texts)
        self.assertEqual(events, [("scan_apply", {"plan_id": "p-9", "choices": {"i0": ["trash"]}}), ("scan_restore", {"id": "p-9"})])
        self.assertNotIn("createSurface", json.dumps(r["card"]), "换掉原来那张卡片，不新建")
        self.assertEqual(scan.result("scan_apply", applied, "page", False), {"text": r["text"]}, "页上点的：只有那一句")
        nothing = dict(applied, moved={"count": 0, "bytes": 0}, removed={"count": 0, "bytes": 0}, partly=0, left=[], trashed=False,
                       restore=None, retry=None, unrecorded=[])
        self.assertEqual(scan.result("scan_apply", nothing, "s", False)["text"], "未作改动")
        self.assertEqual(scan.result("scan_restore", {"type": "restored", "back": 3, "left": 1, "before": 2, "notes": [], "round": None},
                                     "s", False)["text"], "已恢复 3 项，1 项未恢复，2 项此前已恢复")
        ig = scan.result("scan_ignore", {"type": "ignored", "finding": "f", "undo": False, "rule": "permission.stale-grant", "name": ""}, "s", True)
        self.assertEqual(ig["text"], "已删除应用仍保留权限不再提醒")
        self.assertEqual(_card_words(ig["card"])[1], [("scan_ignore", {"finding_id": "f", "undo": True})])
        self.assertEqual(scan.result("scan_ignore", {"type": "ignored", "finding": "f", "undo": True, "rule": "", "name": "a.com"},
                                     "s", False)["text"], "已撤销，「a.com」会继续提醒")
        on = scan.result("scan_autoclean", {"type": "autoclean", "on": True, "kinds": ["cache", "temp"], "keptOff": ["installer"],
                                            "round": None}, "s", False)["text"]
        self.assertEqual(on, "已开启自动清理：可重建的缓存、测试工具遗留的临时文件夹检查到即清理，移到废纸篓的可恢复；已安装应用的安装包曾被恢复，仍先询问")
        self.assertEqual(scan.result("scan_now", {"type": "scan-started", "already": False}, "s", False)["text"], "检查已开始，通常需要几分钟")
        self.assertEqual(scan.result("scan_open_settings", {"type": "opened", "what": "LoginItems", "activityMonitor": False}, "s", False)["text"],
                         "已打开系统设置")
        for t in (r["text"].split("。")[0], on, ig["text"]):
            self.assertFalse(any(x in t for x in SPOKEN), t)

    def test_the_tool_source_draws_from_data_and_keeps_the_tools_own_otherwise(self):
        from luoke_agent import cards
        from luoke_agent.toolsource import ToolSource
        src = ToolSource("luoke-scan", os.path.join(tempfile.gettempdir(), "none", "agent.sock"))
        theirs = cards.Card("security-abc")
        theirs.heading("下载里的「a.com」可能是病毒")
        raw = {"id": "security/1", "kind": "security", "urgency": "urgent", "title": "下载里的「a.com」可能是病毒", "summary": "…",
               "why_now": "这一轮刚认出来；建议先不要打开", "card": theirs.messages(),
               "data": {"type": "malware", "finding": "malware.clamav/1", "name": "a.com", "place": "downloads", "plan": None}}
        it = src._item(raw)
        self.assertEqual((it.title, it.why_now), ("下载中的「a.com」疑似病毒", "本轮检查新识别"))
        self.assertEqual(it.card[0]["createSurface"]["surfaceId"], "security-abc", "还是扫描那张卡片的 surfaceId：点按照旧交给它")
        for data in (None, {"type": "brand-new"}, "x"):
            it = src._item(dict(raw, data=data))
            self.assertEqual(it.title, "下载里的「a.com」可能是病毒", "没带 data、认不出：照扫描带的")
        out = {"text": "移到废纸篓 1 项（4 KB）。", "card": ["theirs"]}
        src._own_result(out, "scan_ignore", {"type": "ignored", "finding": "f", "undo": False, "rule": "", "name": "a.com"}, "security-abc", True)
        self.assertEqual(out["text"], "「a.com」不再提醒")
        self.assertEqual(out["card"][0]["updateComponents"]["surfaceId"], "security-abc")
        out = {"text": "原来的", "card": ["theirs"]}
        src._own_result(out, "scan_x", {"type": "brand-new"}, "s", True)
        self.assertEqual(out, {"text": "原来的", "card": ["theirs"]})


class SearchDataCardsTest(unittest.TestCase):
    """搜索的事项照它带的 `data` 写；搜索结果上的类型、位置、按钮，点按后的那一句，照代号和点的是什么写（顶层 ADR 0028）"""

    def words(self, data):
        w = search.item(data, "s-1")
        self.assertIsNotNone(w, data)
        a2ui.build(w["card"])
        texts, events = _card_words(w["card"])
        for t in texts + [w["title"], w["summary"], w["why_now"]]:
            self.assertFalse(any(x in t for x in SPOKEN), t)
        return w, texts, events

    def test_setup(self):
        d = {"type": "needs-setup", "plan": "plan-1", "protected": True, "choices": [
            {"key": "folder0", "on": True, "photos": False, "place": "home", "name": ""},
            {"key": "folder1", "on": True, "photos": False, "place": "", "name": "资料"},
            {"key": "photos", "on": False, "photos": True, "place": "", "name": ""}]}
        w, texts, events = self.words(d)
        self.assertEqual(w["title"], "尚未选择检索范围")
        comps = _components(w["card"])
        boxes = [(c["label"], c["value"]["path"]) for c in comps.values() if c["component"] == "CheckBox"]
        self.assertEqual(boxes, [("个人文件夹", "/checks/folder0"), ("资料", "/checks/folder1"),
                                 ("照片图库中的照片和视频（需允许读取照片）", "/checks/photos")])
        model = next(m["updateDataModel"]["value"] for m in w["card"] if "updateDataModel" in m)
        self.assertEqual(model["checks"], {"folder0": True, "folder1": True, "photos": False}, "默认勾选照数据给的")
        self.assertEqual(events, [("search_settings_apply", {"plan_id": "plan-1", "checks": {"path": "/checks"}}), ("agent.dismiss", {})])
        self.assertIn("macOS 会先询问是否允许读取这些文件夹", texts)
        self.assertIsNone(search.item(dict(d, choices=[]), "s"))

    def test_access_and_ready(self):
        w, _, events = self.words({"type": "needs-access", "what": "folder", "pane": "files", "place": "downloads", "name": ""})
        self.assertEqual((w["title"], events), ("无法读取「下载」", [("search_open_system_settings", {"pane": "files"})]))
        w, _, events = self.words({"type": "needs-access", "what": "photos", "pane": "photos", "refused": False})
        self.assertEqual((w["title"], [e[0] for e in events]), ("需要允许读取照片图库", ["search_open_system_settings", "agent.dismiss"]))
        w, _, _ = self.words({"type": "needs-access", "what": "photos", "pane": "photos", "refused": True})
        self.assertEqual(w["title"], "无法读取照片图库")
        w, texts, events = self.words({"type": "index-ready", "total": 4035, "waiting_for_media": 0, "not_on_this_mac": 3})
        self.assertEqual((texts[1], events), ("已索引 4035 个文件，另有 3 个文件不在这台 Mac 上，回到本机后再读取", []))
        self.assertIsNone(search.item({"type": "brand-new"}, "s"))

    def test_a_hit_is_worded_from_codes(self):
        h = {"id": "1", "title": "a.pdf", "kind": "pdf", "kind_label": "PDF 文档", "line": "第三页", "where": {"page": 3},
             "actions": [{"name": "search_open", "title": "打开看看", "args": {"id": "1"}, "primary": True},
                         {"name": "search_open", "title": "在访达里显示", "args": {"id": "1", "reveal": True}},
                         {"name": "search_similar", "title": "找相似的", "args": {"id": "1"}}]}
        out = search.hit_words(h)
        self.assertEqual((out["kind_label"], out["line"]), ("PDF", "第 3 页"))
        self.assertEqual([a["title"] for a in out["actions"]], ["打开", "在访达中显示", "找相似的"], "不认识的动作照搜索给的")
        self.assertEqual(search.hit_words(dict(h, kind="video", where={"time": 65.4}))["line"], "1:05")
        self.assertEqual(search.hit_words(dict(h, kind="sheet", where={"sheet": 2}))["line"], "第 2 个工作表")
        self.assertEqual(search.hit_words({"id": "2", "title": "x", "kind": "other", "kind_label": "别的", "line": "原来的", "actions": []})["line"],
                         "原来的", "没给位置：照搜索带的")
        from luoke_agent import apppages, searchhits
        kept = searchhits.hit(dict(h, where={"page": 3, "bad": "x", "time": True}))
        self.assertEqual(kept["where"], {"page": 3}, "位置只留认得的、是数的")
        self.assertNotIn("where", searchhits.for_window([kept])[0], "位置不交给窗口，那一行字核心写好了")
        self.assertEqual(apppages.hit_words("luoke-mail", h), h, "别的应用的结果原样")

    def test_a_video_s_length_goes_to_the_window_as_a_number(self):
        from luoke_agent import searchhits
        base = {"id": "1", "title": "a.mov", "kind": "video", "actions": []}
        kept = searchhits.hit(dict(base, duration=83.4))
        self.assertEqual(searchhits.for_window([kept])[0]["duration"], 83.4)
        for bad in ("83", True, -1, float("inf"), float("nan"), 10 ** 9, None):
            self.assertNotIn("duration", searchhits.hit(dict(base, duration=bad)), repr(bad))

    def test_what_a_tap_did_is_said_by_the_agent(self):
        say = lambda ctx, name="search_settings_apply", r=None: search.said(name, ctx, r or {})   # noqa: E731
        self.assertEqual([say({"files": True}), say({"files": False}), say({"photos": True}), say({"mode": "manual"}),
                          say({"index_now": True}), say({"clear_recent": True}), say({"unskip": "s1"}), say({"plan_id": "p", "checks": {}})],
                         ["已开启文件搜索", "已关闭文件搜索，已读取的内容保留", "已开启照片搜索", "已改为手动建立索引", "已开始建立索引",
                          "已清除最近搜索", "已取消跳过，其中的内容将在后台读取", "检索范围已保存，新加入的位置将在后台建立索引"])
        self.assertEqual(say({"id": "1", "reveal": True}, "search_open"), "已在访达中显示")
        self.assertIsNone(say({"files": True}, r={"error": True}), "没做成：照搜索说的")
        from luoke_agent.toolsource import ToolSource
        src = ToolSource("luoke-search", os.path.join(tempfile.gettempdir(), "none", "agent.sock"))
        out = {"text": "好了，设置改好了。", "done": True, "card": ["theirs"]}
        src._own_said(out, "search_settings_apply", {"plan_id": "p"}, "s-p")
        self.assertEqual(out["text"], "检索范围已保存，新加入的位置将在后台建立索引")
        self.assertEqual(out["card"][0]["updateComponents"]["surfaceId"], "s-p", "做完的结果卡片也只写这一句")
        mem_src = ToolSource("luoke-mem", os.path.join(tempfile.gettempdir(), "none", "agent.sock"))
        out = {"text": "记下了：对。", "done": True, "card": ["theirs"]}
        mem_src._own_said(out, "mem_reply", {"choice": "yes"}, "ask-1")
        self.assertEqual(out["text"], "已确认", "记忆的卡片上点完的那一句也由核心写（11-17）")
        mail_src = ToolSource("luoke-mail", os.path.join(tempfile.gettempdir(), "none", "agent.sock"))
        out = {"text": "归档了 1 封。", "done": True, "card": ["theirs"]}
        mail_src._own_said(out, "mail_apply_plan", {}, "m-1")
        self.assertEqual(out, {"text": "归档了 1 封。", "done": True, "card": ["theirs"]}, "没声明的应用：卡片上的点按照它自己的")


class ImeSettingsTest(unittest.TestCase):
    """输入法的设置页照它录的 data/settings 拼（fixtures/luoke-ime，设置页归主窗口：负责人 11-19）"""

    def _scenario(self, name: str, file: str = "read-data-settings.json") -> dict:
        with open(os.path.join(ROOT, "fixtures", "luoke-ime", name, file), encoding="utf-8") as f:
            return json.load(f)["reply"]["result"]["contents"][0]["text"]

    def _page(self, data: dict, pages=("settings", "more")):
        """「设置」和「高级设置」两页合起来看（UX-13 把不常用的几组挪进了「高级设置」）"""
        from luoke_agent.apppages import ime
        comps = {}
        for page in pages:
            msgs = ime.build(page, {}, lambda uri: data if uri == "data/settings" else None)
            a2ui.build(msgs, page=True)
            comps.update({f"{page}/{k}": v for k, v in _components(msgs).items()})
        texts = [c["text"] for c in comps.values() if c["component"] == "Text"]
        buttons = [(c["action"]["event"]["name"], c["action"]["event"]["context"], c) for c in comps.values()
                   if c["component"] == "Button"]
        return texts, buttons

    def test_every_recorded_tap_has_its_button_on_the_page(self):
        """输入法录的每一次点按（call-*.json），页上都有一个按钮交回同样的工具和参数"""
        from luoke_agent.apppages import ime
        steps = [("normal", "read-data-settings.json", "call-ime_do-restore.json"),
                 ("normal", "read-data-settings-after-restore.json", "call-ime_do-clear_learned.json"),
                 ("normal", "read-data-settings-after-restore.json", "call-ime_do-reset_usage.json"),
                 ("normal", "read-data-settings-after-restore.json", "call-ime_do-dev_mode.json"),
                 ("normal", "read-data-settings-after-restore.json", "call-ime_set-fontSize.json"),
                 ("empty", "read-data-settings.json", "call-ime_do-clear_learned-not-running.json")]
        for sc, read, call in steps:
            with self.subTest(call):
                with open(os.path.join(ROOT, "fixtures", "luoke-ime", sc, call), encoding="utf-8") as f:
                    want = json.load(f)["request"]["params"]
                _texts, buttons = self._page(self._scenario(sc, read))
                sent = [ime.action(name, ctx) for name, ctx, _c in buttons]
                if call == "call-ime_set-fontSize.json":     # 录的是一次改到 18；页上一格一格调，16 的两边是 15、17
                    self.assertIn(("ime_set", {"key": "fontSize", "value": 17}), sent)
                    self.assertEqual(sorted(want["arguments"]), ["key", "value"])
                else:
                    self.assertIn((want["name"], want["arguments"]), sent)

    def test_names_groups_and_what_is_left_out(self):
        texts, buttons = self._page(self._scenario("normal"))
        for word in ("输入方式", "输入方案", "模糊音", "语音输入", "进入应用时的默认模式", "候选窗口", "字号", "每页候选数", "翻页键",
                     "拼音显示位置", "记忆记录", "「小鹤双拼」的词语", "已学词语", "已忘记词语", "另有 3 个较早忘记的词语未列出",
                     "使用统计", "1111 次", "89%", "7%", "显示 65 次，展开 18 次，选用 13 次（共 37 字）", "开发模式",
                     "记录「小鹤双拼」的输入", "记录文件夹", "引擎文件夹", "设置文件"):
            self.assertIn(word, texts)
        # 主开关关着：下面的细项不画（模糊音的六组、语音的按键和整理）
        self.assertNotIn("z = zh", texts)
        self.assertNotIn("语音输入按键", texts)
        # 每页候选数已经是 9（最大）：只剩往小调的
        sizes = [ctx for name, ctx, _c in buttons if ctx.get("key") == "pageSize"]
        self.assertEqual(sizes, [{"key": "pageSize", "value": 8}])
        # 真假两个值的选项交回真假
        from luoke_agent.apppages import ime
        self.assertEqual(ime.action("ime_set", {"key": "inline", "value": ["false"], "bool": True}),
                         ("ime_set", {"key": "inline", "value": False}))
        # 在访达中显示：核心自己做，路径取数据里给的
        reveals = [ctx["item"] for name, ctx, _c in buttons if name == "agent.reveal"]
        self.assertEqual(reveals, ["~/.luoke/ime/records", "~/.luoke/ime/engines", "~/.luoke/ime/settings.json"])

    def test_low_frequency_groups_are_in_advanced(self):
        """UX-13：「设置」只放日常用的；词语、使用统计、开发模式、文件在「高级设置」（标签栏右端的图标打开）"""
        from luoke_agent.apppages import ime
        self.assertIn({"id": "more", "title": "高级设置", "hidden": True, "icon": "sliders-horizontal"}, ime.PAGES)
        d = self._scenario("normal")
        main, _b = self._page(d, pages=("settings",))
        adv, _b = self._page(d, pages=("more",))
        for word in ("输入方式", "语音输入", "候选窗口", "记忆记录", "已学词语", "已忘记词语"):
            self.assertIn(word, main)
            self.assertNotIn(word, adv)
        for word in ("使用统计", "开发模式", "引擎文件夹"):
            self.assertIn(word, adv)
            self.assertNotIn(word, main)
        # 词语留在主页（日常纠错）；页底一行「高级设置」点进去（标签栏右端的图标不好发现）
        _t, buttons = self._page(d, pages=("settings",))
        self.assertIn(("agent.open_page", {"page": "more"}), [(n, ctx) for n, ctx, _c in buttons])

    def test_confirms(self):
        """清除、清零、开启开发模式要确认；关闭开发模式、恢复一个词不用"""
        _texts, buttons = self._page(self._scenario("normal"))
        by = {json.dumps(ctx, sort_keys=True, ensure_ascii=False): c for name, ctx, c in buttons if name == "ime_do"}
        confirm = lambda ctx: by[json.dumps(ctx, sort_keys=True, ensure_ascii=False)].get("confirm")   # noqa: E731
        self.assertEqual(confirm({"op": "clear_learned", "engine": "xiaohe"})["title"], "清除「小鹤双拼」的已学词语？")
        self.assertEqual(by[json.dumps({"engine": "xiaohe", "op": "clear_learned"}, sort_keys=True)]["variant"], "destructive")
        self.assertEqual(confirm({"op": "reset_usage"})["title"], "清零使用统计？")
        self.assertEqual(confirm({"op": "dev_mode", "engine": "quanpin", "on": True})["title"], "开启「全拼」的开发模式？")
        self.assertIsNone(confirm({"op": "dev_mode", "engine": "xiaohe", "on": False}))
        self.assertIsNone(confirm({"op": "restore", "id": "[\"wo\",\"窝\"]"}))

    def test_empty(self):
        texts, buttons = self._page(self._scenario("empty"))
        self.assertIn("在候选上按 Shift+⌫ 可忘记词语", texts)
        self.assertIn("暂无统计", texts)
        self.assertIn("尚无记录", texts)
        self.assertNotIn({"op": "reset_usage"}, [ctx for _n, ctx, _c in buttons], "没有统计时不放「清零」")
        self.assertEqual([ctx["item"] for name, ctx, _c in buttons if name == "agent.reveal"],
                         ["~/.luoke/ime/engines", "~/.luoke/ime/settings.json"], "记录文件夹不在：不放「在访达中显示」")

    def test_states_and_odd_data(self):
        from luoke_agent.apppages import ime
        d = self._scenario("normal")
        texts, buttons = self._page(dict(d, state="not_ready"))
        self.assertIn("设置文件尚未升级", texts)
        self.assertFalse([1 for name, _ctx, _c in buttons if name == "ime_set"], "没升级时改不了：不放开关")
        self.assertFalse([1 for _n, ctx, _c in buttons if ctx.get("op") == "dev_mode"])
        texts, buttons = self._page({"state": "unreadable", "paths": d["paths"]})
        self.assertIn("设置文件无法读取", texts)
        self.assertEqual(sorted(name for name, _ctx, _c in buttons), ["agent.open_page", "agent.reveal", "agent.reveal"],
                         "读不到设置文件：只剩找到它的两样，和进「高级设置」的那一行")
        for bad in (None, {}, {"settings": "x", "forgotten": [], "usage": {"days": [1, {"date": 3}]}, "dev": {"engines": [1]},
                               "learned": {"engine": 1}, "paths": []}):
            a2ui.build(ime.build("settings", {}, lambda uri: bad), page=True)
        # 语音开着才有按键和整理
        texts, _b = self._page({"state": "ok", "settings": [{"key": "voiceOn", "value": True},
                                                            {"key": "voiceTidy", "value": False, "default": False}]})
        self.assertIn("去除口头禅、修正改口、整理列表和分段", texts)
        self.assertIn("按住所选按键说话，松开后上屏；识别和整理均由螺壳在本机完成；首次使用时系统将请求麦克风权限", texts,
                      "隐私和权限的几句留着（负责人 11-19）")
        # 认不出的键不画，不出错
        texts, _b = self._page({"state": "ok", "settings": [{"key": "future", "value": 1}, {"key": "predict", "value": True}]})
        self.assertIn("联想", texts)
        self.assertNotIn("future", texts)

    def test_words_after_a_tap(self):
        from luoke_agent.apppages import ime
        self.assertEqual(ime.result("ime_do", {"op": "clear_learned", "engine": "xiaohe"}, "settings", False), {"text": "已清除已学词语"})
        self.assertEqual(ime.result("ime_do", {"op": "dev_mode", "engine": "xiaohe", "on": False}, "settings", False),
                         {"text": "已关闭开发模式"})
        self.assertEqual(ime.result("ime_set", {"key": "fontSize", "value": 18}, "settings", True), {"text": "已更改"})
        self.assertEqual(ime.said("ime_do", {"op": "clear_learned"}, {"error": True, "code": "not_running", "text": "not_running"}),
                         "输入法未运行，切换到螺壳输入法后重试")
        self.assertIsNone(ime.said("ime_do", {}, {"error": False, "text": "已恢复"}))

    def test_old_input_methods_keep_their_own_pages(self):
        from luoke_agent.apppages import ime

        class S:
            source = "luoke-ime"
            data = ["settings"]
        self.assertIs(apppages.builds(S(), "settings"), ime)
        self.assertIsNone(apppages.builds(S(), "apps"), "0.1.109 只列了 data/settings：「各应用」照旧画它自己的页")
        self.assertEqual([(p["id"], p.get("hidden")) for p in apppages.pages(S(), [{"id": "settings", "title": "设置"},
                                                                                {"id": "apps", "title": "各应用"}])],
                         [("settings", None), ("apps", None), ("more", True)], "「高级设置」也只要 data/settings")
        S.data = ["settings", "apps"]
        self.assertIs(apppages.builds(S(), "apps"), ime)
        S.data = []
        self.assertIsNone(apppages.builds(S(), "settings"), "旧版输入法没列 data/settings：照旧画它自己的页")

    def _apps(self, data):
        from luoke_agent.apppages import ime
        msgs = ime.build("apps", {}, lambda uri: data if uri == "data/apps" else None)
        a2ui.build(msgs, page=True)
        comps = _components(msgs)
        return ([c["text"] for c in comps.values() if c["component"] == "Text"],
                [(c["action"]["event"]["context"], c) for c in comps.values() if c["component"] == "Button"],
                [[o["label"] for o in c["options"]] for c in comps.values() if c["component"] == "ChoicePicker"], msgs)

    def test_apps_page(self):
        d = self._scenario("normal", "read-data-apps.json")
        texts, buttons, choices, msgs = self._apps(d)
        for word in ("备忘录", "终端", "默认输入模式", "拼音显示位置", "联想", "在此应用中禁止记录", "恢复跟随全局", "为其他应用单独设置"):
            self.assertIn(word, texts)
        self.assertIn(["跟随全局", "中文", "英文"], choices)
        self.assertIn(["跟随全局", "输入框", "候选窗口"], choices)
        self.assertIn(["跟随默认", "开启", "关闭"], choices, "终端里联想默认关")
        self.assertIn(["跟随全局", "开启", "关闭"], choices)
        for word in ("全局：中文", "全局：输入框", "全局：开启", "终端中默认关闭"):
            self.assertIn(word, texts)
        picked = next(m["updateDataModel"]["value"]["choices"] for m in msgs if "updateDataModel" in m)
        self.assertEqual([picked["a0-english"], picked["a1-inline"], picked["a1-predict"]], [["on"], ["off"], ["follow"]])
        ctxs = [ctx for ctx, _c in buttons]
        # 录的两次点按：终端里打开联想（选了就交）、备忘录恢复跟随全局（要确认）
        self.assertIn({"key": "apps.com.apple.Terminal.predict", "value": {"path": "/choices/a1-predict/0"}}, ctxs)
        reset = next(c for ctx, c in buttons if ctx == {"key": "apps.com.apple.Notes.reset", "value": True})
        self.assertEqual(reset["confirm"]["title"], "将「备忘录」恢复为跟随全局？")
        self.assertIn({"key": "apps.com.apple.Notes.noRecord", "value": False}, ctxs)
        for call in ("call-ime_set-app-predict.json", "call-ime_set-app-reset.json"):
            with open(os.path.join(ROOT, "fixtures", "luoke-ime", "normal", call), encoding="utf-8") as f:
                self.assertEqual(sorted(json.load(f)["request"]["params"]["arguments"]), ["key", "value"])

    def test_apps_page_for_the_app_the_menu_came_from(self):
        """从输入法菜单的「此应用的设置」带 `app` 进来：带着它读，还没单独设置过的排最前、写明、没有「恢复跟随全局」"""
        from luoke_agent.apppages import ime
        asked = []

        def read(uri):
            asked.append(uri)
            name = {"data/apps?app=com.apple.Safari": "read-data-apps-target.json", "data/apps": "read-data-apps.json"}.get(uri)
            return self._scenario("normal", name) if name else None
        msgs = ime.build("apps", {"app": "com.apple.Safari"}, read)
        a2ui.build(msgs, page=True)
        self.assertEqual(asked, ["data/apps?app=com.apple.Safari"])
        comps = _components(msgs)
        texts = [c["text"] for c in comps.values() if c["component"] == "Text"]
        heads = [t for t in texts if t in ("Safari", "终端", "备忘录")]
        self.assertEqual(heads[0], "Safari")
        self.assertIn("尚未单独设置", texts)
        ctxs = [c["action"]["event"]["context"] for c in comps.values() if c["component"] == "Button"]
        self.assertNotIn({"key": "apps.com.apple.Safari.reset", "value": True}, ctxs)
        self.assertIn({"key": "apps.com.apple.Safari.english", "value": {"path": "/choices/a0-english/0"}}, ctxs)   # 录的那次点按
        # 已经在列表里的应用点进来：挪到最前，照常有「恢复跟随全局」
        asked.clear()
        read2 = lambda uri: self._scenario("normal", "read-data-apps.json")   # noqa: E731
        texts = [c["text"] for c in _components(ime.build("apps", {"app": "com.apple.Terminal"}, read2)).values()
                 if c["component"] == "Text"]
        self.assertEqual([t for t in texts if t in ("终端", "备忘录")], ["终端", "备忘录"])
        self.assertNotIn("尚未单独设置", texts)
        # 写法不对的不带着读；旧版输入法不认参数时退回不带参数的
        ime.build("apps", {"app": "../x y"}, read)
        self.assertEqual(asked, ["data/apps"])
        asked.clear()
        ime.build("apps", {"app": "a.b"}, read)
        self.assertEqual(asked, ["data/apps?app=a.b", "data/apps"])

    def test_apps_page_empty_many_and_odd(self):
        texts, buttons, _choices, _m = self._apps(self._scenario("empty", "read-data-apps.json"))
        self.assertIn("暂无单独设置的应用", texts)
        self.assertEqual(buttons, [])
        d = self._scenario("normal", "read-data-apps.json")
        many = dict(d, apps=[dict(d["apps"][1], id=f"x.y{i}", name=f"应用 {i}",
                                  settings=[dict(s, key=s["key"].replace("com.apple.Terminal", f"x.y{i}")) for s in d["apps"][1]["settings"]])
                             for i in range(30)])
        texts, _b, _c, _m = self._apps(many)
        self.assertIn("另有 20 个应用未列出", texts)
        # 没有个人化组件：只有两项；别的应用的键、认不出的值不画
        texts, buttons, choices, _m = self._apps({"state": "ok", "apps": [{"id": "a.b", "name": "甲", "settings": [
            {"key": "apps.a.b.english", "value": "follow", "follow": True}, {"key": "apps.a.b.inline", "value": "maybe"},
            {"key": "apps.c.d.predict", "value": "on"}, 7]}, {"name": "没有编号"}, 3]})
        self.assertEqual(choices, [["跟随全局", "中文", "英文"]])
        self.assertIn("全局：英文", texts)
        self.assertNotIn("没有编号", texts)
        for bad in (None, {}, {"apps": "x"}, {"state": "unreadable"}, {"state": "not_ready", "apps": d["apps"]}):
            self.assertFalse(self._apps(bad)[1], "读不了、没升级时不放按钮")
