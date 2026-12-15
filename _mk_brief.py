import json

ctx = {
    "date": "2026-12-15",
    "intl": {
        "impact": "利空",
        "strength": -2,
        "summary": "隔夜美股高开低走，道指跌1.01%、标普500跌1.15%入调整区间、纳指跌1.18%，费半跌超3%，英伟达跌逾3%创年内收盘新低，Meta跌超4%。美联储上周加息25个基点后官员仍暗示需进一步加息，美元指数涨0.39%报105.92创21个月新高，现货黄金跌1.8%失守3700美元，离岸人民币跌至6.6983。油价因霍尔木兹海峡油轮触雷企稳，WTI微涨0.41%报77.52美元；特朗普称与普京通话愿见俄乌永久停火。外围风险偏好走弱，对A股尤其科技硬件偏空。",
        "items": [
            {"name": "道琼斯", "value": "-1.01%", "note": "收报48499.55点"},
            {"name": "标普500", "value": "-1.15%", "note": "6984.58点，跌入调整区间"},
            {"name": "纳斯达克", "value": "-1.18%", "note": "23308.75点，费半跌超3%"},
            {"name": "美元指数", "value": "105.92 +0.39%", "note": "创21个月新高"},
            {"name": "离岸人民币", "value": "6.6983", "note": "跌123个基点"},
            {"name": "现货黄金", "value": "3665.32 -1.80%", "note": "白银跌4.3%"},
            {"name": "WTI原油", "value": "+0.41%", "note": "77.52美元，布油84.78"},
            {"name": "地缘事件", "value": "霍尔木兹/俄乌", "note": "伊朗称多艘油轮在霍尔木兹触雷起火；特朗普称与普京通话愿见永久停火"}
        ]
    },
    "sentiment": {
        "score": 1,
        "label": "偏暖分化",
        "summary": "12月14日A股三大指数小幅收涨，上证涨0.10%报3632.59点，深成指涨0.60%报10748.88点，创业板指涨0.25%报2322.64点，科创50逆势跌1.10%。两市成交额1.49万亿元，较上周五1.71万亿明显缩量；上涨3450只、下跌1614只，涨停52只、跌停16只，个股普涨但量能不足。板块上乘用车、特钢、文娱用品、焦炭、饲料领涨，旅游及景区、国有大行、半导体、电子化学品领跌。资金面以宽基ETF承接与股票型ETF增量为观察口径，放量确认尚不足。",
        "items": [
            {"name": "上证指数", "value": "3632.59 +0.10%", "note": "窄幅震荡收红"},
            {"name": "深证成指", "value": "10748.88 +0.60%", "note": "创业板指2322.64 +0.25%"},
            {"name": "两市成交额", "value": "1.49万亿", "note": "较上日1.71万亿缩量逾2000亿"},
            {"name": "涨跌家数", "value": "3450/1614", "note": "涨停52只、跌停16只"},
            {"name": "领涨板块", "value": "乘用车/特钢", "note": "文娱用品、焦炭、饲料活跃"},
            {"name": "领跌板块", "value": "半导体/电子化学品", "note": "科创50 -1.10%，旅游及景区回落"}
        ]
    }
}

print("len", len(ctx["intl"]["summary"]), len(ctx["sentiment"]["summary"]))
assert len(ctx["intl"]["summary"]) <= 300 and len(ctx["sentiment"]["summary"]) <= 300
assert 4 <= len(ctx["intl"]["items"]) <= 8 and 3 <= len(ctx["sentiment"]["items"]) <= 6
json.dump(ctx, open("_ctx.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

pool = [
    {"account": "cn_conservative", "code": "sh605189", "action": "reject", "note": "小盘股单日成交额9802万按市值折算换手不低，流动性枯竭证据不足"},
    {"account": "cn_conservative", "code": "sz000026", "action": "reject", "note": "仅凭PE120单一指标判估值过热，未说明基本面恶化或走势，消费板块近期偏强，理由牵强"},
    {"account": "cn_conservative", "code": "sz002017", "action": "approve", "note": "主力净流入2.18亿、60日涨12%≥2%，量价3分，中期转强"},
    {"account": "cn_conservative", "code": "sh600933", "action": "approve", "note": "主力净流入1.52亿、60日涨26%，未过热，趋势健康"},
    {"account": "cn_conservative", "code": "sz000888", "action": "approve", "note": "主力净流入1.46亿、60日涨39%<80%，量价3分，消费文旅强势"},
    {"account": "cn_conservative", "code": "sh603027", "action": "approve", "note": "60日涨5%≥2%、主力净流入0.67亿，score偏低不构成否决"},
    {"account": "cn_conservative", "code": "sh603370", "action": "approve", "note": "主力净流入0.56亿、60日涨9%，60日门槛达标"},
    {"account": "cn_aggressive", "code": "sh603739", "action": "reject", "note": "单日成交额6681万不足以单独判定流动性枯竭，缺亏损或趋势恶化佐证"},
    {"account": "cn_aggressive", "code": "sz002017", "action": "approve", "note": "主力净流入2.18亿、60日涨12%，量价3分"},
    {"account": "cn_aggressive", "code": "sh600933", "action": "approve", "note": "主力净流入1.52亿、60日涨26%，未过热"},
    {"account": "cn_aggressive", "code": "sz000888", "action": "approve", "note": "主力净流入1.46亿、60日涨39%，量价3分，消费文旅强势"},
    {"account": "cn_aggressive", "code": "sh603027", "action": "approve", "note": "60日涨5%≥2%、主力净流入0.67亿，量价0分不单独否决"},
    {"account": "cn_aggressive", "code": "sh603370", "action": "approve", "note": "主力净流入0.56亿、60日涨9%门槛达标"}
]
json.dump(pool, open("_pool.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("pool", len(pool))
