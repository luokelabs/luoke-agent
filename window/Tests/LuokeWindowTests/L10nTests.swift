import XCTest
@testable import LuokeWindow

final class L10nTests: XCTestCase {
    func testInterpolationBecomesAKeyAndFillsBack() {
        let n = 3
        let t: LKText = "还有 \(n) 件"
        XCTAssertEqual(t.key, "还有 %@ 件")
        XCTAssertEqual(L10n.lookup(t.key, t.args, lang: .zh), "还有 3 件")
        XCTAssertEqual(L10n.lookup(t.key, t.args, lang: .en), "3 more")
        XCTAssertEqual(L10n.fill("%2$@ / %1$@", ["a", "b"]), "b / a")
        XCTAssertEqual(L10n.lookup("没有译文的字", [], lang: .en), "没有译文的字")   // 没译的照原文
    }

    func testSystemLanguageIsChineseWhenChineseIsAnywhere() {
        XCTAssertEqual(L10n.system(["en-JP", "zh-Hans-JP"]), .zh)
        XCTAssertEqual(L10n.system(["en-US", "ja-JP"]), .en)
        XCTAssertEqual(L10n.system([]), .zh)
    }

    func testTheEnglishTableLoads() {
        XCTAssertEqual(L10n.table(.en)["今天"], "Today")
    }
}
