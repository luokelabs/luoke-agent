import Foundation
#if os(macOS)
import AppKit
#endif

/// 这个包自己写的几个字（确认框的「取消」、读屏念的「正在处理」……）说成什么：宿主有别的语言时换掉，不换就是中文
public enum A2UIWords {
    @MainActor public static var say: (String) -> String = { $0 }
}

/// 按钮上的确认框开着没有。确认框和它底下的弹窗都认 Esc：一次 Esc 只收起确认框，底下的弹窗照这个不跟着关
@MainActor
public enum A2UIConfirm {
    private static var open = 0
    private static var closedBy: TimeInterval?

    static func opened() { open += 1 }

    static func closed() {
        open = max(0, open - 1)
        #if os(macOS)
        closedBy = NSApp?.currentEvent?.timestamp
        #endif
    }

    /// 现在这一下按键是给确认框的：确认框还开着，或者就是这一下刚把它收起来
    public static var takesThisKey: Bool {
        #if os(macOS)
        guard let e = NSApp?.currentEvent, e.type == .keyDown else { return false }
        return open > 0 || closedBy == e.timestamp
        #else
        return false
        #endif
    }
}
