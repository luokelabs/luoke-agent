# -*- coding: utf-8 -*-
"""e2e（进程内）：每个工具的每个场景，真核心接上回放，拿窗口会收到的全部（卡片、应用页、状态），按英文界面出口译一遍，
列出给人看的字里还剩的中文。用法：python3 scripts/i18n_e2e.py . <输出.json>（剩下的多是邮件、记忆里的原话，照原样是对的）"""
import contextlib, glob, io, json, os, re, sys
REPO, OUT = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
sys.path.insert(0, REPO); os.chdir(REPO)
from luoke_agent import i18n, replay_tool  # noqa: E402
CJK = re.compile(r"[一-鿿]")
left, total, scen = {}, 0, 0


def walk(o, where, key=None):
    global total
    if isinstance(o, dict):
        for k, v in o.items():
            if k not in i18n.SKIP_KEYS:
                walk(v, where, k)
    elif isinstance(o, list):
        for v in o:
            walk(v, where, key)
    elif isinstance(o, str) and CJK.search(o):
        total += 1
        left.setdefault(o, {"where": where, "key": key, "n": 0})["n"] += 1


for d in sorted(glob.glob(os.path.join(REPO, "fixtures", "luoke-*", "*"))):
    if not os.path.isdir(d):
        continue
    s = replay_tool.Session(d)
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            s.run()
            snap = s.snapshot()
    except Exception as e:
        print("skip", d, e)
        continue
    finally:
        s.close()
    scen += 1
    i18n.set_lang("en")
    walk(i18n.outgoing(snap), os.path.relpath(d, REPO))
    i18n.set_lang("zh")
json.dump({"scenarios": scen, "cjk_strings_after": total, "unique": len(left),
           "left": sorted(({"text": k, **v} for k, v in left.items()), key=lambda x: -x["n"])},
          open(OUT, "w"), ensure_ascii=False, indent=1)
print(scen, total, len(left))
