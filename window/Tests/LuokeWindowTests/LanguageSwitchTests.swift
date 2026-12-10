import AppKit
import LuokeA2UI
import LuokeA2UICore
import SwiftUI
import XCTest
@testable import LuokeWindow

/// 设置里换界面语言：不用重开螺壳，窗口里的字马上都换（agent#206）
@MainActor
final class LanguageSwitchTests: XCTestCase {
    override func setUp() async throws { try XCTSkipIf(ProcessInfo.processInfo.environment["LUOKE_LANG"] != nil, "环境变量定死了语言") }
    override func tearDown() async throws { L10n.choice = .system }

    private final class Log: @unchecked Sendable {
        private let lock = NSLock()
        private var items: [String] = []
        func add(_ s: String) { lock.lock(); items.append(s); lock.unlock() }
        func take() -> [String] { lock.lock(); defer { items = []; lock.unlock() }; return items.sorted() }
        var count: Int { lock.lock(); defer { lock.unlock() }; return items.count }
    }

    private func wait(_ ok: () -> Bool) -> Bool {
        let end = Date().addingTimeInterval(5)
        while !ok() { if Date() > end { return false }; RunLoop.main.run(until: Date().addingTimeInterval(0.01)) }
        return true
    }

    /// 核心给过的都重新取：应用列表、取过的每一页、权限、设置，带的是新语言；换成同一种语言不取
    func testWhatTheCoreGaveIsAskedForAgain() {
        let log = Log()
        let m = WindowModel()
        let c = AgentConnection(model: m) { method, path, _ in
            log.add("\(L10n.header) \(method) \(path)")
            if path == "/apps" {
                let title = L10n.header == "en" ? "Inbox" : "收件箱"
                return (200, Data(#"{"apps": [{"id": "luoke-mail", "running": true, "pages": [{"id": "inbox", "title": "\#(title)"}]}]}"#.utf8))
            }
            return (200, Data("{}".utf8))
        }
        c.reloadApps()
        XCTAssertTrue(wait { m.agentApps != nil })
        m.agentPages["luoke-mail/page/inbox"] = AgentPage(app: "luoke-mail", page: "inbox", surface: nil, error: "x")
        m.agentPermissions = []
        XCTAssertEqual(m.agentApps?.first?.pages.first?.title, "收件箱")
        _ = log.take()

        m.setLanguage(.en)
        XCTAssertTrue(wait { m.agentApps?.first?.pages.first?.title == "Inbox" && log.count >= 4 })
        XCTAssertEqual(log.take(), ["en GET /apps", "en GET /apps/luoke-mail/pages/inbox", "en GET /permissions", "en GET /settings"])
        m.setLanguage(.zh)
        XCTAssertTrue(wait { m.agentApps?.first?.pages.first?.title == "收件箱" && log.count >= 4 })
        _ = log.take()
        m.setLanguage(.system)          // 测试里系统算中文：字没有变
        RunLoop.main.run(until: Date().addingTimeInterval(0.1))
        XCTAssertEqual(log.take(), [])
        XCTAssertEqual(m.language, .system)
        c.stop()
    }

    /// 窗口自己拼好存着的：有新版的那几行、卡片右上角的日期
    func testTextTheWindowKeepsIsMadeAgain() throws {
        let m = WindowModel()
        let f = AgentFeed(model: m)
        final class Back: WindowBackend {
            let feed: AgentFeed
            init(_ f: AgentFeed) { feed = f }
            func action(surfaceId: String, componentId: String, context: JSONValue) {}
            func updateSettings(_ patch: [String: JSONValue]) {}
            func languageChanged() { feed.languageChanged() }
        }
        let back = Back(f)
        m.backend = back
        f.handle("settings", Data(#"{"quiet": null}"#.utf8))
        m.setInstalledApps([InstalledApp(accessory: "luoke-mail", version: "1", update: "2")])
        f.handle("feed", Data(#"{"cards": [], "notices": []}"#.utf8))
        let zh = try XCTUnwrap(m.quiet.first)
        XCTAssertEqual(zh.action, "升级")
        m.setLanguage(.en)
        let en = try XCTUnwrap(m.quiet.first)
        XCTAssertEqual(m.quiet.count, 1)
        for s in [en.text, en.sub ?? "", en.action ?? "", m.quietHours] {
            XCTAssertNil(s.range(of: "\\p{Han}", options: .regularExpression), s)
        }
        m.setLanguage(.zh)
        XCTAssertEqual(m.quiet.first?.text, zh.text)
        XCTAssertEqual(m.quietHours, "关")
    }

    /// 搜索结果的分组名：搜过一次再换语言，也跟着换
    func testSearchGroupNamesFollowTheLanguage() {
        let hit = WindowHit(app: "s", hitID: "1", kind: "sheet", title: "t")
        L10n.choice = .zh
        XCTAssertEqual(HitGroup.make([hit]).map(\.label), ["表格"])
        L10n.choice = .en
        XCTAssertEqual(HitGroup.make([hit]).map(\.label), ["Spreadsheets"])
        L10n.choice = .zh
        XCTAssertEqual(HitGroup.make([hit]).map(\.label), ["表格"])
    }

    /// 画着的窗口：换了语言以后和重开一个那种语言的窗口画得一模一样（侧栏、标题栏、右边栏的任务名、设置页）
    func testTheOpenWindowLooksLikeAFreshOne() throws {
        func make(_ l: LKLanguage) -> WindowModel {
            let m = WindowModel()
            m.setLanguage(l)
            m.machineLoad = MachineLoad(ram: 0.62, gpu: 0.18)
            m.setInstalledApps([InstalledApp(accessory: "luoke-mail", version: "1"), InstalledApp(accessory: "luoke-scan", version: "1")])
            m.tasks = [TaskRow(id: "a", tool: .mail, title: "从邮件中学习偏好", state: .running(fraction: 0.4, note: nil)),
                       TaskRow(id: "b", tool: .scan, title: "后台任务", state: .queued(wait: .power))]
            if !m.appsExpanded { m.toggleApps() }
            m.panelOpen = true
            m.go(.prefs)
            return m
        }
        func open(_ m: WindowModel) -> NSWindow {
            let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1180, height: 760), styleMask: [.borderless], backing: .buffered, defer: false)
            w.isReleasedWhenClosed = false
            w.contentView = NSHostingView(rootView: MainWindowView(model: m).transaction { $0.disablesAnimations = true })
            return w
        }
        func shot(_ w: NSWindow) throws -> Data {
            RunLoop.main.run(until: Date().addingTimeInterval(0.6))
            let v = try XCTUnwrap(w.contentView)
            v.layoutSubtreeIfNeeded()
            let rep = try XCTUnwrap(v.bitmapImageRepForCachingDisplay(in: v.bounds))
            v.cacheDisplay(in: v.bounds, to: rep)
            let png = try XCTUnwrap(rep.representation(using: .png, properties: [:]))
            if let dir = ProcessInfo.processInfo.environment["LUOKE_SHOTS"] {
                n += 1
                try png.write(to: URL(fileURLWithPath: dir).appendingPathComponent("lang-\(n).png"))
            }
            return png
        }
        var n = 0
        let m = make(.zh)
        let w = open(m)
        let zh = try shot(w)
        m.setLanguage(.en)
        let switched = try shot(w)
        let fresh = try shot(open(make(.en)))
        XCTAssertNotEqual(zh, switched)
        XCTAssertEqual(switched, fresh, "还有停在中文的字")
        m.setLanguage(.zh)
        XCTAssertEqual(try shot(w), try shot(open(make(.zh))), "换回来还有停在英文的字")
    }
}
