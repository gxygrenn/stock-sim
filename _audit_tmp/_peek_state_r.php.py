import sys, json
sys.path.insert(0, r'C:/Users/49928/WorkBuddy/2026-09-30-19-04-40')
import _intraday as I

for acc in ['cn_conservative', 'cn_aggressive']:
    st, s = I.call('/api/state?account=' + acc)
    print('=====', acc, st, 'top keys:', list(s.keys()))
    hits = []
    def walk(o, path=''):
        if isinstance(o, dict):
            for k, v in o.items():
                if any(x in k.lower() for x in ['cooldown', 'losing', 'streak', 'halt', 'circuit']):
                    hits.append((path + '/' + k, json.dumps(v, ensure_ascii=False)[:300]))
                if isinstance(v, (dict, list)) and len(path.split('/')) < 4:
                    walk(v, path + '/' + k)
        elif isinstance(o, list):
            for i, v in enumerate(o[:50]):
                if isinstance(v, (dict, list)) and len(path.split('/')) < 4:
                    walk(v, path + '[]')
    walk(s)
    for p, v in hits:
        print(' FOUND', p, v)
    pool = s.get('pool')
    if isinstance(pool, dict):
        print(' pool dict keys:', list(pool.keys())[:15])
        for k, v in pool.items():
            items = v if isinstance(v, list) else (list(v.values()) if isinstance(v, dict) else [])
            for it in items:
                if isinstance(it, dict) and it.get('code') == 'sh600570':
                    print('  POOL', k, json.dumps(it, ensure_ascii=False)[:300])
    elif isinstance(pool, list):
        for it in pool:
            if isinstance(it, dict) and it.get('code') == 'sh600570':
                print('  POOL', json.dumps(it, ensure_ascii=False)[:300])
    for k in ['reviewLog', 'signalLedger']:
        v = s.get(k)
        if isinstance(v, list):
            print(' ', k, 'len', len(v))
            for r in v[-15:]:
                if isinstance(r, dict) and ('600570' in json.dumps(r) or str(r.get('code', '')).endswith('600570')):
                    print('   ', json.dumps(r, ensure_ascii=False)[:500])
    for k in ['market', 'marketCtx', 'market_context', 'index', 'benchmark', 'indices']:
        if k in s:
            v = s[k]
            print('==', k, json.dumps(v, ensure_ascii=False)[:600])
    ctx = s.get('marketContext') or s.get('context')
    if ctx:
        print('== context', json.dumps(ctx, ensure_ascii=False)[:600])
