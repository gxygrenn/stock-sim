# -*- coding: utf-8 -*-
import json

def r41(delta, r1, vol, ret20, pct):
    joined = "+".join(r1)
    return ("R41/R24 拦截：近20日已涨%d%%>25%%，R24 双豁免（当日双确认/行业催化）一律失效，按涨幅透支 HOLD；"
            "R1 命中 %d/6 项（%s）不得推翻；当日+%.1f%%、量比%.2f。"
            "下一轮复核阈值：20日涨幅回落至25%%以下且当日动能与量能双确认。"
            "R1命中:%s【R24涨幅透支:20日+%d%% 豁免失效(R41)】") % (ret20, len(r1), joined, pct, vol, joined, ret20)

cands = {
    "sz002017": (6.0, ["多头排列", "相对强度高"], 0.67, 83, 6.8),
    "sz002472": (5.9, ["多头排列", "相对强度高"], 0.33, 28, 3.8),
    "sz002724": (5.4, ["多头排列", "相对强度高", "20日新高", "阳线突破"], 0.81, 33, 10.0),
    "sh688315": (5.4, ["相对强度高"], 0.48, 16, 4.4),
    "sh603915": (5.4, ["多头排列", "相对强度高"], 0.23, 38, 4.4),
    "sh603926": (5.4, ["多头排列", "相对强度高"], 0.28, 71, 2.5),
}
order = ["sz002017", "sz002472", "sz002724", "sh688315", "sh603915", "sh603926"]
out = []
for acc in ("cn_conservative", "cn_aggressive"):
    for code in order:
        delta, r1, vol, ret20, pct = cands[code]
        if code == "sh688315":
            note = ("R1 未达：δ%.1f 但 6 项强势分量仅命中 1 项（相对强度高），均线非多头、未创20日新高，"
                    "当日+%.1f%%、量比%.2f 无放量确认；R24 未触发（20日+%d%%）；R41 不适用；可下额度充足非瓶颈。"
                    "下一轮复核阈值：分量≥2 项且量比≥1.2 放量突破再评。R1未达:仅1项【R1未达:相对强度高 1/5】") % (delta, pct, vol, ret20)
            conf = 70
        else:
            note = r41(delta, r1, vol, ret20, pct)
            conf = 80 if len(r1) >= 4 else 78
        assert len(note) <= 400, (code, len(note))
        out.append({"account": acc, "code": code, "verdict": "HOLD", "confidence": conf,
                    "action": "hold", "ruleSet": "R-set-v32",
                    "metrics": {"delta": delta, "r1": r1, "r1Count": len(r1),
                                "volRatio": vol, "ret20": ret20, "pct": pct},
                    "note": note})
json.dump(out, open("_reviews.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(out), max(len(o["note"]) for o in out))
for o in out[:2]:
    print(o["code"], o["note"])
