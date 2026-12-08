"""评测程序共用的「只观察、不计分」的数：界面语言（`LUOKE_LANG`，经 `luoke_agent.i18n.lang()`）跟着跑时，
给人看的那一栏里汉字占多少、因为太长被丢掉的有几条。不进硬性条目和软分，中文档的判分不因它变。

汉字比例是粗算：那一栏里的汉字 ÷（汉字 + 拉丁字母），数字、标点、空格不算；输入里原样有的一串汉字
（人名、机构名、应用名、文件名、引用的原文）尽量不算，只认整串照抄的，改了一个字的照样算进去。只用标准库。"""
from __future__ import annotations

import re
from typing import Iterable, Optional, Tuple

HAN = re.compile(r"[㐀-䶿一-鿿豈-﫿]+")
LATIN = re.compile(r"[A-Za-z]")


def han_ratio(pairs: Iterable[Tuple[str, str]]) -> Optional[float]:
    """[(模型写的那一栏, 给它的输入)] → 汉字比例（0～1）；一个字母、一个汉字都没有是 None"""
    han = latin = 0
    for text, source in pairs:
        han += sum(len(run) for run in HAN.findall(text or "") if run not in (source or ""))
        latin += len(LATIN.findall(text or ""))
    return round(han / (han + latin), 3) if han + latin else None
