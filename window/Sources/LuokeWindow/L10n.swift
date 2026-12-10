import Foundation

/// 界面语言（beta 2.1 加英文，luoke-tasks#7）：默认跟系统，设置里可以切。
/// 中文原文就是键：`T("今天")`，带插值的照写 `T("还有 \(n) 件")`，查表时插值换成 `%@`（键是「还有 %@ 件」）。
/// 英文表在 `Resources/l10n/en.json`（键 → 译文，译文里的 `%@` 依次填插值，`%1$@`、`%2$@` 可以换顺序）。
/// 表里没有的照原文显示，所以没译完的地方是中文，不会空着。
public enum LKLanguage: String, CaseIterable, Sendable {
    case system, zh, en

    public var title: String {
        switch self {
        case .system: return T("跟随系统")
        case .zh: return "中文"
        case .en: return "English"
        }
    }
}

public enum L10n {
    /// 设置里选的（`WindowModel.languageKey`）；环境变量 `LUOKE_LANG`（zh / en）优先，截图和测试用
    nonisolated(unsafe) public static var choice: LKLanguage = .system

    /// 实际用的：zh 或 en
    public static var current: LKLanguage {
        if let env = ProcessInfo.processInfo.environment["LUOKE_LANG"], let l = LKLanguage(rawValue: env), l != .system { return l }
        if choice != .system { return choice }
        if testing { return .zh }                 // 测试照中文写，跑在英文系统的机器上也一样
        return system(Locale.preferredLanguages)
    }

    static let testing = NSClassFromString("XCTestCase") != nil

    /// 系统的首选语言里有中文（排第几都算）就用中文，一个都没有才用英文：螺壳以中文为主，
    /// 很多中文用户的系统是英文、中文排在后面，不该因为跟系统就变成英文
    static func system(_ preferred: [String]) -> LKLanguage {
        if preferred.isEmpty { return .zh }
        return preferred.contains { $0.lowercased().hasPrefix("zh") } ? .zh : .en
    }

    /// 拼日期用的区域：月份、星期按界面语言写（中文界面「12月7日」，英文「Dec 7」）
    public static var dateLocale: Locale { Locale(identifier: current == .en ? "en_US" : "zh_CN") }

    /// 给核心的 Accept-Language（核心按它出卡片上的字）
    public static var header: String { current == .en ? "en" : "zh-Hans" }

    nonisolated(unsafe) static var tables: [LKLanguage: [String: String]] = [:]
    private static let lock = NSLock()

    static func table(_ lang: LKLanguage) -> [String: String] {
        lock.lock(); defer { lock.unlock() }
        if let t = tables[lang] { return t }
        var t: [String: String] = [:]
        if lang == .en, let url = ResourceBundle.bundle?.url(forResource: "en", withExtension: "json", subdirectory: "Resources/l10n")
            ?? ResourceBundle.bundle?.url(forResource: "en", withExtension: "json", subdirectory: "l10n"),
           let data = try? Data(contentsOf: url),
           let obj = try? JSONSerialization.jsonObject(with: data) as? [String: String] {
            t = obj
        }
        tables[lang] = t
        return t
    }

    static func lookup(_ key: String, _ args: [String], lang: LKLanguage) -> String {
        guard lang == .en, let done = table(.en)[key] else { return fill(key, args) }
        return fill(done, args)
    }

    /// 把 `%@`、`%1$@` 依次换成参数
    static func fill(_ format: String, _ args: [String]) -> String {
        guard !args.isEmpty else { return format }
        var out = "", next = 0
        var s = Substring(format)
        while let r = s.range(of: "%") {
            out += s[..<r.lowerBound]
            let rest = s[r.upperBound...]
            if rest.hasPrefix("@") {
                out += next < args.count ? args[next] : ""
                next += 1
                s = rest.dropFirst()
            } else if let d = rest.first, d.isNumber, rest.dropFirst().hasPrefix("$@"), let i = d.wholeNumberValue {
                out += i - 1 < args.count && i >= 1 ? args[i - 1] : ""
                s = rest.dropFirst(3)
            } else {
                out += "%"
                s = rest
            }
        }
        return out + s
    }
}

/// `T("还有 \(n) 件")` 的参数：记下原文（插值处是 `%@`）和插进来的值
public struct LKText: ExpressibleByStringInterpolation, Sendable {
    public var key: String
    public var args: [String]

    public init(stringLiteral value: String) { key = value; args = [] }

    public init(stringInterpolation: Interpolation) { key = stringInterpolation.key; args = stringInterpolation.args }

    public struct Interpolation: StringInterpolationProtocol {
        var key = ""
        var args: [String] = []
        public init(literalCapacity: Int, interpolationCount: Int) {}
        public mutating func appendLiteral(_ literal: String) { key += literal }
        public mutating func appendInterpolation<V>(_ value: V) { key += "%@"; args.append(String(describing: value)) }
    }
}

/// 界面上的字：中文原文进，当前语言的字出
public func T(_ text: LKText) -> String { L10n.lookup(text.key, text.args, lang: L10n.current) }

/// 别处发来的字（核心给的权限名、说明）：表里有就译，没有照原样
public func TData(_ text: String) -> String { L10n.lookup(text, [], lang: L10n.current) }

extension String {
    /// 核心发来的字和中文原文比：中文界面时是原文，英文界面时核心已经译过（`luoke_agent/i18n.outgoing`）
    func isWord(_ zh: String) -> Bool { self == zh || self == T(LKText(stringLiteral: zh)) }
}
