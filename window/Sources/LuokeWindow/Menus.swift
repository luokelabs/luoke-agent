import SwiftUI

// 顶部菜单（螺壳在前台时的完整入口）和菜单栏图标的菜单。都从同一份描述来：
// 真窗口里画成系统菜单，截图时画成一样的图。

public enum MenuAction: Equatable, Sendable {
    case go(Page, String?)
    case ask
    case toggleSidebar
    case togglePanel
    case openWindow
    case pause
    case urgent(String)
    case none
}

public struct Shortcut: Equatable, Sendable {
    public let key: Character
    public let modifiers: EventModifiers
    public let label: String
}

public enum MenuIcon: Equatable, Sendable {
    case symbol(String)
    case tool(ToolIcon)
}

public struct MenuItemSpec: Identifiable, Equatable, Sendable {
    public enum Kind: Equatable, Sendable { case item, header, separator, plain }

    public let id: String
    public var title: String = ""
    public var icon: MenuIcon?
    public var shortcut: Shortcut?
    public var action: MenuAction = .none
    public var kind: Kind = .item
    public var bold = false

    /// 菜单项标题最多几个字：NSMenu 被最长的标题撑开，截不截由窗口定（设计评审 11-07）；完整的放进悬停提示
    public static let titleCap = 20
    /// 菜单上写的：超过 titleCap 个字的截掉尾巴，加「…」
    public var shortTitle: String {
        title.count > Self.titleCap ? String(title.prefix(Self.titleCap - 1)) + "…" : title
    }
    /// 截掉了尾巴时的悬停提示（完整标题）；没截就没有
    public var fullTitleTip: String? { shortTitle == title ? nil : title }

    static func sep(_ id: String) -> MenuItemSpec { MenuItemSpec(id: id, kind: .separator) }
    static func header(_ id: String, _ title: String) -> MenuItemSpec { MenuItemSpec(id: id, title: title, kind: .header) }
    /// 系统自带的一项（隐藏、拷贝……）：照样列出，演示里不做事
    static func plain(_ id: String, _ title: String, _ keys: String? = nil) -> MenuItemSpec {
        MenuItemSpec(id: id, title: title, shortcut: keys.map { Shortcut(key: " ", modifiers: [], label: $0) }, kind: .plain)
    }
}

public struct MenuSpec: Identifiable, Equatable, Sendable {
    public let id: String
    public let title: String
    public let items: [MenuItemSpec]
}

extension WindowModel {
    /// 顶部菜单。「前往」是完整入口；菜单只放入口，不写计数和状态。
    public var topMenus: [MenuSpec] {
        [
            MenuSpec(id: "app", title: T("螺壳"), items: [
                .plain("about", T("关于螺壳")), .sep("s1"),
                MenuItemSpec(id: "settings", title: T("设置"), shortcut: Shortcut(key: ",", modifiers: .command, label: "⌘,"), action: .go(.prefs, nil)),
                .plain("update", T("检查更新")), .sep("s2"),
                .plain("hide", T("隐藏螺壳"), "⌘H"), .plain("hideOthers", T("隐藏其他"), "⌥⌘H"), .plain("showAll", T("全部显示")), .sep("s3"),
                .plain("quit", T("退出螺壳"), "⌘Q"),
            ]),
            MenuSpec(id: "edit", title: T("编辑"), items: [
                .plain("undo", T("撤销"), "⌘Z"), .plain("redo", T("重做"), "⇧⌘Z"), .sep("s1"),
                .plain("cut", T("剪切"), "⌘X"), .plain("copy", T("拷贝"), "⌘C"), .plain("paste", T("粘贴"), "⌘V"), .plain("all", T("全选"), "⌘A"),
            ]),
            MenuSpec(id: "view", title: T("显示"), items: [
                MenuItemSpec(id: "sidebar", title: sidebarMini ? T("展开侧栏") : T("收起侧栏"),
                             shortcut: Shortcut(key: "s", modifiers: [.control, .command], label: "⌃⌘S"), action: .toggleSidebar),
                MenuItemSpec(id: "panel", title: panelOpen ? T("收起任务与历史") : T("显示任务与历史"),
                             shortcut: Shortcut(key: "s", modifiers: [.option, .command], label: "⌥⌘S"), action: .togglePanel),
                .sep("s1"), .plain("fullscreen", fullScreen ? T("退出全屏幕") : T("进入全屏幕"), "⌃⌘F"),
            ]),
            MenuSpec(id: "go", title: T("前往"), items: goItems),
            MenuSpec(id: "window", title: T("窗口"), items: [
                .plain("min", T("最小化"), "⌘M"), .plain("zoom", T("缩放")), .sep("s1"), .plain("front", T("前置全部窗口")), .sep("s2"), .plain("win", T("✓ 螺壳")),
            ]),
            MenuSpec(id: "help", title: T("帮助"), items: [.plain("checks", T("隐私与权限")), .plain("export", T("导出诊断信息"))]),
        ]
    }

    var goItems: [MenuItemSpec] {
        var items: [MenuItemSpec] = [
            MenuItemSpec(id: "today", title: T("今天"), icon: .symbol("inbox"), shortcut: Shortcut(key: "1", modifiers: .command, label: "⌘1"), action: .go(.today, nil)),
            MenuItemSpec(id: "activity", title: T("活动"), icon: .symbol("history"), shortcut: Shortcut(key: "2", modifiers: .command, label: "⌘2"), action: .go(.activity, nil)),
            MenuItemSpec(id: "ask", title: features.contains(.ask) ? T("搜索或问螺壳") : T("搜索"), icon: .symbol("sparkle"), shortcut: Shortcut(key: "k", modifiers: .command, label: "⌘K"), action: .ask),
            .sep("s1"), .header("h-apps", T("应用")),
        ].filter { item in
            switch item.action {
            case .go(let p, _): return shows(p)
            case .ask: return features.contains(.ask) || features.contains(.search)
            default: return true
            }
        }
        for a in apps where a.id != .mem {
            items.append(MenuItemSpec(id: "app-\(a.tool.rawValue)", title: a.tool.title, icon: .tool(a.tool), action: .go(a.id, nil)))
        }
        // 和侧栏一样：应用管理是包裹；记忆不算应用，是「记忆」加线条图标，在应用管理下面（负责人 11-15）
        items.append(MenuItemSpec(id: "add", title: T("应用管理"), icon: .symbol("package"), action: .go(.apps, nil)))
        if apps.contains(where: { $0.id == .mem }) {
            items.append(MenuItemSpec(id: "app-mem", title: T("记忆"), icon: .symbol("brain"), action: .go(.mem, nil)))
        }
        items += [
            .sep("s2"),
            MenuItemSpec(id: "permissions", title: PrefsTab.privacy.title, icon: .symbol("key"), action: .go(.prefs, PrefsTab.privacy.rawValue)),
            MenuItemSpec(id: "model", title: PrefsTab.model.title, icon: .symbol("sliders-horizontal"), action: .go(.prefs, PrefsTab.model.rawValue)),
            // 「前往」里也有「设置」（负责人 11-15：有「隐私与权限」「模型」，没有「设置」）；⌘, 在应用菜单的「设置」上，这里不重复
            MenuItemSpec(id: "prefs", title: T("设置"), icon: .symbol("settings"), action: .go(.prefs, PrefsTab.general.rawValue)),
        ]
        return items
    }

    /// 菜单栏图标的菜单：只放必要的。不列应用、活动、设置。
    public var statusMenu: MenuSpec {
        var items: [MenuItemSpec] = [
            MenuItemSpec(id: "state", title: pausedUntil.map { T("螺壳运行中 · 提醒已暂停至 \($0)") } ?? (engineReady ? T("螺壳运行中") : T("螺壳正在准备")), kind: .plain),
            .sep("s1"),
        ]
        if !urgent.isEmpty {
            items.append(.header("h-urgent", T("急事")))
            items += Self.urgentRows(urgent)
            items.append(.sep("s2"))
        }
        items += [
            MenuItemSpec(id: "open", title: T("打开螺壳"), action: .openWindow),
            MenuItemSpec(id: "pause", title: pausedUntil == nil ? T("暂停提醒一小时") : T("恢复提醒"), icon: .symbol("bell-off"), action: .pause),
            .sep("s3"),
            .plain("quit", T("退出螺壳"), "⌘Q"),
        ]
        return MenuSpec(id: "status", title: T("螺壳"), items: items)
    }

    /// 菜单里急事最多几行（#51）：一个工具一下报几十件时，「打开螺壳」「暂停提醒」还在菜单里
    static let urgentMenuRows = 5

    /// 急事的行：同一个应用同一类的合成一行（「8 封可疑邮件」，见 `TodayStack`），超过上限的合成「还有 N 件急事」
    static func urgentRows(_ urgent: [UrgentItem]) -> [MenuItemSpec] {
        let stacks = TodayStack.urgent(urgent)
        let room = stacks.count > urgentMenuRows ? urgentMenuRows - 1 : urgentMenuRows
        var rows = stacks.prefix(room).map { g in
            MenuItemSpec(id: "urgent-\(g[0].id)", title: TodayStack.countTitle(g[0].title, g.count, unit: TodayStack.unit(g[0].tool)), icon: .tool(g[0].tool), action: .urgent(g[0].id))
        }
        let rest = stacks.dropFirst(room).reduce(0) { $0 + $1.count }
        if rest > 0, let next = stacks.dropFirst(room).first?.first {
            // 点了：「今天」把急事全展开，滚到菜单里没列出的第一叠
            rows.append(MenuItemSpec(id: "urgent-more", title: T("其余 \(rest) 件急事"), action: .urgent(next.id)))
        }
        return rows
    }

    /// 菜单栏里点了一行急事（#51）：回「今天」，那一叠收在「还有 N 件急事」后面就先把急事全展开，叠了好几件的把这一叠展开，
    /// 再滚过去（页面看 `urgentJump`）
    public func revealUrgent(_ id: String) {
        let stacks = TodayStack.spread(TodayStack.urgent(urgent))
        guard let n = stacks.firstIndex(where: { $0.contains { $0.id == id } }) else { return }
        let stack = stacks[n]
        if n >= TodayPage.urgentLimit { urgentAll = true }
        if stack.count > 1 { urgentOpenStacks.insert(TodayStack.key(stack[0].tool, stack[0].kind, stack[0].title)) }
        urgentJumpCount += 1
        urgentJump = UrgentJump(id: stack[0].id, token: urgentJumpCount)
    }

    /// 菜单里点了一项
    /// 本体的界面占着整个窗口（首次设置、升级）时只有「暂停提醒」照做；内容区是本体的一页时先离开它（本体不放就不动）
    public func perform(_ action: MenuAction) {
        if hostTakeover != nil && action != .pause { return }
        switch action {
        case .go(let p, let tab): go(p, tab: tab)
        case .ask:
            guard mayNavigate() else { return }
            if features.contains(.ask) { go(.today); openAsk() } else { focusSearch() }
        case .toggleSidebar: toggleSidebar()
        case .togglePanel: togglePanel()
        case .openWindow: break
        case .pause: togglePause()
        case .urgent(let id):
            guard mayNavigate() else { return }
            go(.today)
            revealUrgent(id)
        case .none: break
        }
    }
}

/// 给螺壳.app（或演示窗口）的顶部菜单。「螺壳」「编辑」「窗口」「帮助」用系统的，这里换掉侧栏那一项、加「前往」。
public struct LuokeCommands: Commands {
    @ObservedObject var model: WindowModel
    /// 菜单里的一项要打开窗口时调（例如窗口关着）
    let openWindow: () -> Void

    public init(model: WindowModel, openWindow: @escaping () -> Void = {}) {
        self.model = model
        self.openWindow = openWindow
    }

    public var body: some Commands {
        CommandGroup(replacing: .sidebar) {
            Button(model.sidebarMini ? T("展开侧栏") : T("收起侧栏")) { model.toggleSidebar() }
                .keyboardShortcut("s", modifiers: [.control, .command])
                .disabled(model.hostTakeover != nil)      // 本体的界面占着整个窗口：没有侧栏
            Button(model.panelOpen ? T("收起任务与历史") : T("显示任务与历史")) { openWindow(); model.togglePanel() }
                .keyboardShortcut("s", modifiers: [.option, .command])
                .disabled(model.hostTakeover != nil || model.hostPage != nil)
            // 换掉系统的这一组以后，系统自带的全屏那一项也没了（#176：「显示」里没有全屏，⌃⌘F 不起作用）
            Divider()
            Button(model.fullScreen ? T("退出全屏幕") : T("进入全屏幕")) {
                openWindow()
                (NSApp.keyWindow ?? NSApp.mainWindow)?.toggleFullScreen(nil)
            }
            .keyboardShortcut("f", modifiers: [.control, .command])
        }
        // 应用菜单「设置」下面：检查更新（负责人 11-15：顶部菜单里没有「检查更新」）
        CommandGroup(after: .appSettings) {
            Button(T("检查更新")) { openWindow(); model.go(.prefs, tab: PrefsTab.general.rawValue); model.settingsAction(.checkUpdates) }
                .disabled(model.host == nil || model.hostTakeover != nil)
        }
        // 「帮助」：放现在就能用的两样（以前是空的）。使用说明、反馈问题要有网址以后再加
        CommandGroup(replacing: .help) {
            Button(T("隐私与权限")) { openWindow(); model.go(.prefs, tab: PrefsTab.privacy.rawValue) }
                .disabled(model.hostTakeover != nil)
            Button(T("导出诊断信息")) { model.settingsAction(.export) }
                .disabled(model.host == nil)
        }
        CommandMenu(T("前往")) {
            ForEach(model.goItems) { item in
                switch item.kind {
                case .separator: Divider()
                case .header: Text(item.title)
                default:
                    let b = Button(item.title) { openWindow(); model.perform(item.action) }
                        .disabled(model.hostTakeover != nil)      // 首次设置、升级占着整个窗口：哪儿都不去
                    if let s = item.shortcut {
                        b.keyboardShortcut(KeyEquivalent(s.key), modifiers: s.modifiers)
                    } else {
                        b
                    }
                }
            }
        }
    }
}

/// 菜单栏图标点开的菜单（MenuBarExtra 的 .menu 样式里放它）
public struct StatusMenuContent: View {
    @ObservedObject var model: WindowModel
    let openWindow: () -> Void

    public init(model: WindowModel, openWindow: @escaping () -> Void) {
        self.model = model
        self.openWindow = openWindow
    }

    public var body: some View {
        ForEach(model.statusMenu.items) { item in
            switch item.kind {
            case .separator: Divider()
            case .header, .plain: Text(item.title)
            case .item:
                Button(item.title) {
                    if item.action != .pause { openWindow() }
                    model.perform(item.action)
                }
            }
        }
    }
}

// MARK: 截图里画的菜单

/// 一个下拉菜单的样子（照原型 .menu）
struct MenuReplica: View {
    let spec: MenuSpec
    var width: CGFloat = 240
    @Environment(\.lk) private var p

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(spec.items) { item in
                switch item.kind {
                case .separator:
                    Rectangle().fill(p.border).frame(height: 1).padding(.horizontal, 8).padding(.vertical, 4)
                case .header:
                    Text(item.title).font(LKFont.ui(LKType.caption, .medium)).foregroundStyle(p.mutedFg)
                        .padding(.horizontal, 10).padding(.top, 6).padding(.bottom, 2)
                case .item, .plain:
                    HStack(spacing: 8) {
                        switch item.icon {
                        case .symbol(let s)?: LKIcon(s, size: 14).frame(width: 16)
                        case .tool(let t)?: AppIcon(tool: t, size: 16)
                        case nil:   // 菜单里有带图标的行时，没图标的字也从同一处起（和系统菜单一样）
                            if spec.items.contains(where: { $0.icon != nil }) && item.id != "state" { Color.clear.frame(width: 16, height: 1) }
                        }
                        Text(item.shortTitle).font(LKFont.ui(LKType.small, item.bold ? .semibold : .regular))
                            .foregroundStyle(item.id == "state" ? p.mutedFg : p.fg)
                            .help(item.fullTitleTip ?? "")
                        Spacer(minLength: 12)
                        if let s = item.shortcut { Text(s.label).font(LKFont.ui(LKType.caption)).foregroundStyle(p.mutedFg) }
                    }
                    .padding(.horizontal, 10)
                    .frame(height: 24)
                }
            }
        }
        .padding(5)
        .frame(width: width, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: p.controlRadius, style: .continuous).fill(p.card.opacity(0.96)))
        .overlay(RoundedRectangle(cornerRadius: p.controlRadius, style: .continuous).strokeBorder(p.border, lineWidth: 1))
        .shadow(color: .black.opacity(0.2), radius: 20, y: 12)
    }
}

/// 屏幕顶部的菜单栏：螺壳在前台时（open 是哪个菜单开着），或别的程序在前台时只看螺壳的图标
struct MenuBarScene: View {
    @ObservedObject var model: WindowModel
    /// 顶部菜单开着哪个；nil 就是别的程序在前台、菜单栏图标的菜单开着
    let open: String?
    @Environment(\.lk) private var p

    var body: some View {
        let menus = model.topMenus
        let titles: [(String, String)] = open == nil
            ? [("finder", T("访达")), ("f", T("文件")), ("e", T("编辑")), ("v", T("显示")), ("g", T("前往")), ("w", T("窗口")), ("h", T("帮助"))]
            : menus.map { ($0.id, $0.title) }
        ZStack(alignment: .topLeading) {
            // 桌面：纯色（渐变会让每张截图大好几倍）
            (p.dark ? Color.hex(0x23272C) : Color.hex(0xD5D2CD))
            VStack(spacing: 0) {
                HStack(spacing: 2) {
                    ForEach(Array(titles.enumerated()), id: \.offset) { i, t in
                        Text(t.1)
                            .font(LKFont.ui(LKType.small, i == 0 ? .semibold : .regular))
                            .padding(.horizontal, 8).frame(height: 22)
                            .background(RoundedRectangle(cornerRadius: LKRadius.small, style: .continuous).fill(t.0 == open ? p.fg.opacity(0.14) : .clear))
                    }
                    Spacer()
                    ZStack(alignment: .topTrailing) {
                        ConchMark(size: 15).padding(3)
                            .background(RoundedRectangle(cornerRadius: LKRadius.small, style: .continuous).fill(open == nil ? p.fg.opacity(0.14) : .clear))
                        if model.hasUrgent {
                            Circle().fill(Color.hex(0xE0605A)).frame(width: 7, height: 7).offset(x: 2, y: -1)
                                .accessibilityLabel(T("有急事"))
                        }
                    }
                    LKIcon("search", size: 14).padding(.horizontal, 10)
                    Text(T("周一 10:02")).font(LKFont.ui(LKType.small)).monospacedDigit()
                }
                .padding(.horizontal, 14)
                .frame(height: 26)
                .background(p.card.opacity(0.72))
                Spacer()
            }
            if let open, let spec = menus.first(where: { $0.id == open }) {
                MenuReplica(spec: spec).padding(.leading, menuOffset(open, menus: menus)).padding(.top, 30)
            }
            if open == nil {
                HStack(alignment: .top, spacing: 18) {
                    Spacer()
                    MenuReplica(spec: model.statusMenu, width: 290)   // 放得下「可疑邮件：某银行：账户已冻结」这样的一行
                    if model.hasUrgent, let u = model.urgent.first {
                        HStack(spacing: 10) {
                            AppIcon(tool: .core, size: 34)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(T("螺壳")).font(LKFont.ui(LKType.small, .semibold))
                                Text(u.title).font(LKFont.ui(LKType.small))
                            }
                            Spacer()
                        }
                        .padding(.horizontal, 14).padding(.vertical, 12)
                        .frame(width: 330)
                        .background(RoundedRectangle(cornerRadius: p.cardRadius, style: .continuous).fill(p.card.opacity(0.95)))
                        .shadow(color: .black.opacity(0.18), radius: 15, y: 10)
                    } else {
                        Color.clear.frame(width: 330, height: 1)
                    }
                }
                .padding(.top, 30).padding(.trailing, 14)
            }
        }
        .foregroundStyle(p.fg)
    }

    private func menuOffset(_ id: String, menus: [MenuSpec]) -> CGFloat {
        // 每个菜单名大约多宽：两个汉字 26 + 两边 16 + 间距 2
        var x: CGFloat = 14
        for m in menus {
            if m.id == id { return x - 4 }
            x += CGFloat(m.title.count) * 13 + 18
        }
        return x
    }
}
