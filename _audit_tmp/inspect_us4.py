import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _intraday as I
st, s = I.call('/api/state?account=us')
print('pendingReview items:')
for p in s.get('pendingReview') or []:
    print(json.dumps(p, ensure_ascii=False))
print('--- _tech for candidates')
for c in ['usTME','usVZ','usAVGO','usSHOP','usNET','usCMCSA']:
    try:
        t = I._tech(c)
        print(c, json.dumps(t, ensure_ascii=False)[:500])
    except Exception as e:
        print(c, 'ERR', e)
