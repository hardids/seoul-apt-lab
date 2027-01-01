"""Check actual rendered reading pages before the Pages artifact is uploaded."""
from html.parser import HTMLParser
from pathlib import Path
import sys
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as ET

from search_pages import BASE, SEOUL, path_for
from weekly_data import load


class Links(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.hrefs, self.ids, self.canonical = set(), set(), []
        self.ads = self.details = 0
        self.feed(path.read_text(encoding='utf8'))
        self.close()

    def handle_starttag(self, tag, attrs):
        vals = dict(attrs)
        if 'id' in vals:
            self.ids.add(vals['id'])
        if tag == 'a' and vals.get('href'):
            self.hrefs.add(vals['href'])
        if tag == 'link' and vals.get('rel') == 'canonical':
            self.canonical.append(vals.get('href'))
        if tag == 'details':
            self.details += 1
        if ('data-ad-slot' in vals or 'adsbygoogle' in vals.get('class', '').split()
                or (tag == 'script' and ('adsbygoogle' in vals.get('src', '') or
                                         'sponsor.js' in vals.get('src', '')))):
            self.ads += 1


def check(site):
    issue = load(site/'weekly.json')
    snapshots = sorted((site/'weekly').glob('*.json'), reverse=True)
    if (not snapshots or snapshots[0].stem != issue['friday'] or load(snapshots[0]) != issue
            or set(issue['values']) != set(SEOUL) | {'서울'}):
        raise ValueError('Unidentified weekly edition')
    for name in ('weekly.css','weekly.js'):
        if not (site/name).stat().st_size:
            raise ValueError('Empty weekly asset')
    sitemap = ET.parse(site/'sitemap.xml').getroot()
    dates = [node.findtext('{*}lastmod') for node in sitemap if node.findtext('{*}loc') == BASE+'weekly.html']
    if dates != [issue['asof']]:
        raise ValueError('Missing or duplicated weekly URL, or incorrect issue date')

    paths = ['weekly.html'] + [f'weekly/{f.stem}.html' for f in snapshots[1:]]
    mandatory = {'checks','districts','method','trades', *SEOUL.values()}
    for path in paths:
        page = Links(site/path)
        if (page.canonical != [BASE+path] or page.ads or not mandatory <= page.ids or
                page.details != len(SEOUL) or not {'#'+s for s in SEOUL.values()} <= page.hrefs):
            raise ValueError('Invalid weekly article: '+path)
        for href in page.hrefs:
            dest = urljoin(BASE+path, href)
            if dest.startswith(BASE):
                link = urlsplit(dest[len(BASE):]).path
                if link and not (site/link).is_file():
                    raise ValueError('Broken weekly link: '+dest)
        if path == 'weekly.html':
            required = {path_for(g)+'#weekly' for g in SEOUL} | set(paths[1:])
            if not required <= page.hrefs:
                raise ValueError('Missing weekly analysis links')
    for path in ['index.html','report.html','methods.html',*[path_for(g) for g in SEOUL]]:
        page = Links(site/path)
        if (not any(urljoin(BASE+path,h) == BASE+'weekly.html' for h in page.hrefs)
                or (path.startswith('district/') and 'weekly' not in page.ids)
                or (path != 'report.html' and page.ads)):
            raise ValueError('Missing weekly navigation or unexpected ad: '+path)
    print('Verified weekly publication:',issue['asof'],len(paths),'edition(s), 25 districts')


if __name__ == '__main__':
    check(Path(sys.argv[1]))
