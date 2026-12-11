# -*- coding: utf-8 -*-
"""反向自检：确认两道门禁真的会拦住错误（跑完自动还原）。"""
import shutil
import subprocess
import sys
import os
import re
import hashlib

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
P = 'localization/txt/CHS/System/Aeons.chs'
PC = 'localization/txt/CHS/System/Core.chs'


def run(args):
    r = subprocess.run([sys.executable, '-B', '-I'] + args, capture_output=True,
                       text=True, encoding='utf-8', errors='replace')
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def show(out):
    for l in out.splitlines():
        if 'ERROR' in l or 'FAIL' in l or l.strip().startswith('★'):
            print('      |', re.sub(r'[^\x20-\x7e]', '?', l))


def sha(p):
    return hashlib.sha1(open(p, 'rb').read()).hexdigest()[:12]


bak, bakc = P + '.negtest', PC + '.negtest'
shutil.copy2(P, bak)
shutil.copy2(PC, bakc)
base_p, base_c = sha(P), sha(PC)
try:
    # 1) 回填不一致：只改 .chs 的译文，CSV 不动
    d = open(P, 'rb').read().decode('gbk')
    open(P, 'wb').write(d.replace('从何入手', 'XXXXX', 1).encode('gbk'))
    rc, out = run(['script/loc_audit.py'])
    print('GATE1 回填不一致      exit=%d -> %s' % (rc, '拦住 FIRES' if rc else '漏放行 MISS!'))
    show(out)
    shutil.copy2(bak, P)

    # 2) 引号被吞：把 .chs 里以 ' 开头的译文首字符去掉（CSV 仍以 ' 开头）
    d = open(PC, 'rb').read().decode('gbk')
    # 找一行：值部分以单引号开头  ->  Key='%s' ...
    m = re.search(r"(=[ ]{0,2})(')", d)
    if m:
        d = d[:m.start(2)] + d[m.end(2):]
        open(PC, 'wb').write(d.encode('gbk'))
        rc, out = run(['script/loc_audit.py'])
        print('GATE1b 首引号被吞    exit=%d -> %s' % (rc, '拦住 FIRES' if rc else '漏放行 MISS!'))
        show(out)
        shutil.copy2(bakc, PC)
    else:
        print('GATE1b 未找到以引号开头的值，跳过')

    # 3) 断行风险：剥掉书页行的所有断点
    d = open(P, 'rb').read().decode('gbk')
    i = d.index('[JE_')
    k = d.index('Lines[0]=', i)
    e = d.index('\n', k)
    d = d[:k] + d[k:e].replace(' &n ', '').replace(' ', '') + d[e:]
    open(P, 'wb').write(d.encode('gbk'))
    rc, out = run(['script/verify_journal_breaks.py', '--chs', P, '--glyph-w', '18'])
    print('GATE2 超宽空行        exit=%d -> %s' % (rc, '拦住 FIRES' if rc else '漏放行 MISS!'))
    show(out)
finally:
    shutil.copy2(bak, P)
    shutil.copy2(bakc, PC)
    os.remove(bak)
    os.remove(bakc)
    print('还原：Aeons %s==%s  Core %s==%s' % (sha(P), base_p, sha(PC), base_c))
