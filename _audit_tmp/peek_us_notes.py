import json, urllib.request

BASE = 'https://stock-sim-us.app.workbuddy.host'
SC = 'sharecode=6R7GBTHXQI'


def g(p):
    u = BASE + p + ('&' if '?' in p else '?') + SC
    return json.load(urllib.request.urlopen(u, timeout=60))


s = g('/api/state?account=us')
st = s.get('state', s)
print('=== reviewLog for CSCO/TME/DIS last entries (full note) ===')
for r in (st.get('reviewLog') or []):
    if r.get('code') in ('usCSCO', 'usTME') and r.get('verdict'):
        print('---', r.get('code'), r.get('verdict'), r.get('confidence'), r.get('ruleSet'), r.get('action'))
        print(r.get('note', '')[:900])

print('=== news for CSCO/TME ===')
for n in (st.get('news') or []):
    txt = json.dumps(n, ensure_ascii=False)
    if 'CSCO' in txt or '思科' in txt or 'TME' in txt or '腾讯音乐' in txt:
        print(txt[:400])
