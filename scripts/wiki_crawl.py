# -*- coding: utf-8 -*-
"""爬取 undying.fandom.com 全部正文页 -> localization/wiki/

用途（SKILL.md 阶段纪律）：为翻译/一校/二校提供**上下文与专名参订**。
- 每页存两份：`pages/<安全名>.wiki`（wikitext 原文，含 infobox）
                `pages/<安全名>.txt`（纯文本抽取，读上下文用）
- `index.tsv`：标题 -> 文件名 -> 字节数
- 只读公开 MediaWiki API，限速 0.25s/请求，57 页规模一次性抓完。

用法：python -B -I script/wiki_crawl.py
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

API = 'https://undying.fandom.com/api.php'
UA = {'User-Agent': 'CBU-localization-research/1.0 (translation reference; contact: local)'}
OUT = 'localization/wiki'
PAGES = os.path.join(OUT, 'pages')
NAMESPACES_EXCLUDE = ('Main Page', 'Clive Barker\'s Undying Wiki')


def api(params):
    params = dict(params)
    params['format'] = 'json'
    url = API + '?' + urllib.parse.urlencode(params)
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode('utf-8'))
        except Exception as e:
            if attempt == 2:
                raise
            print('  retry %d: %s' % (attempt + 1, e))
            time.sleep(1.5 * (attempt + 1))


def all_titles():
    cont = None
    out = []
    while True:
        p = {'action': 'query', 'list': 'allpages', 'apnamespace': 0, 'aplimit': 500}
        if cont:
            p['apcontinue'] = cont
        d = api(p)
        out += [m['title'] for m in d['query']['allpages']]
        cont = d.get('continue', {}).get('apcontinue')
        if not cont:
            return out


def safe(t):
    return re.sub(r'[\\/:*?"<>|\']+', '_', t).strip()


def fetch(title):
    d = api({'action': 'query', 'prop': 'revisions|extracts', 'rvprop': 'content',
             'rvslots': 'main', 'explaintext': 1, 'titles': title})
    pages = d['query']['pages']
    page = next(iter(pages.values()))
    revs = page.get('revisions') or []
    wikitext = ''
    if revs:
        s = revs[0].get('slots', {}).get('main', {})
        wikitext = s.get('*') or revs[0].get('*') or ''
    extract = page.get('extract', '') or ''
    return wikitext, extract


def main():
    os.makedirs(PAGES, exist_ok=True)
    titles = [t for t in all_titles() if t not in NAMESPACES_EXCLUDE]
    print('待抓页面 %d' % len(titles))
    idx = []
    for i, t in enumerate(titles, 1):
        try:
            wt, ex = fetch(t)
        except Exception as e:
            print('  !! %s 失败 %s' % (t, e))
            continue
        s = safe(t)
        with open(os.path.join(PAGES, s + '.wiki'), 'w', encoding='utf-8',
                  newline='\n') as f:
            f.write('! Title: %s\n! Source: undying.fandom.com (CC-BY-SA, research copy)\n\n%s'
                    % (t, wt))
        with open(os.path.join(PAGES, s + '.txt'), 'w', encoding='utf-8',
                  newline='\n') as f:
            f.write(ex.strip() + '\n')
        idx.append((t, s, len(wt), len(ex)))
        print('  [%2d/%d] %-28s wiki=%-6d txt=%-6d' % (i, len(titles), t[:28], len(wt), len(ex)))
        time.sleep(0.25)

    with open(os.path.join(OUT, 'index.tsv'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('title\tslug\twikitext_bytes\textract_bytes\n')
        for t, s, a, b in idx:
            f.write('%s\t%s\t%d\t%d\n' % (t, s, a, b))
    print('完成 %d 页，索引 %s' % (len(idx), os.path.join(OUT, 'index.tsv')))


if __name__ == '__main__':
    main()
