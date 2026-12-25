"""Reproduce an existing deployment with only the presentation and type annotations changed."""
import argparse
import base64
import gzip
import json
from pathlib import Path
import re
import shutil

from site_assets import STATIC
from reader_report import publish as publish_reading
from households import build_households
from subway import build_subway
from locations import apply_locations
from outlook import build_outlook
from unit_types import build_unit_types, coverage, write_report

ROOT = Path(__file__).resolve().parent.parent


def annotate(bundle, status):
    data = json.loads(gzip.decompress(bundle))
    if data['meta'] != status or not status['run'] or len(status['counts']) != 25:
        raise ValueError('The supplied data does not match the deployment record')
    data['unitTypes'] = build_unit_types(data['apts'])
    data['households'] = build_households(data['apts'])
    apply_locations(data)
    data['subway'] = build_subway(data['coords'])
    if 'last' in status:
        macro = json.loads((ROOT/'market-series.json').read_text(encoding='utf8'))
        data['meta']['outlook'] = build_outlook(macro, status['counts'], status['last'])
    raw = json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
    return gzip.compress(raw, compresslevel=6, mtime=0), coverage(data)


def standalone(dest, blob):
    """A single local HTML file. The regular site keeps its normal asset loader."""
    def text(name):
        return (dest / name).read_text(encoding='utf8')

    def encoded(content):
        return base64.b64encode(content).decode('ascii')

    def script(match):
        name = match[1]
        source = text(name)
        if '</script' in source.lower():
            raise ValueError(f'Cannot inline {name}')
        if name == 'app.js':
            source, n = re.subn(r"await fetch\('prices\.bin\?v=\d+',\{cache:'no-cache'\}\)",
                                "new Response(Uint8Array.from(atob($('localData').textContent),c=>c.charCodeAt(0)))",
                                source)
            if n != 1:
                raise ValueError('Review local preview data loader')
        return '<script>\n'+source+'\n</script>'

    html = text('index.html').replace('<title>서울아파트랩', '<title>로컬 미리보기 · 서울아파트랩')
    html = html.replace('href="icon.svg"', 'href="data:image/svg+xml;base64,'+
                        encoded((dest / 'icon.svg').read_bytes())+'"')
    html = re.sub(r'<link rel="stylesheet" href="([\w.-]+\.css)(?:\?v=\d+)?">',
                  lambda m: '<style>'+text(m[1])+'</style>', html)
    html = html.replace('url(font.woff2)', 'url(data:font/woff2;base64,'+
                        encoded((dest / 'font.woff2').read_bytes())+')')
    licenses = '\n'.join(text(f) for f in STATIC if f.endswith('.txt'))
    local = ('<script type="text/plain" id="licenses">'+licenses+'</script>'+
             '<script id="localData" type="application/octet-stream">'+encoded(blob)+'</script>')
    html = html.replace('</head>', local+'</head>')
    html = re.sub(r'<script src="([\w.-]+\.js)(?:\?v=\d+)?"></script>', script, html)
    if '<script src=' in html or 'rel="stylesheet"' in html or 'atob(' not in html:
        raise ValueError('Incomplete standalone preview')
    return html


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path, help='verified prices.bin from the public site')
    parser.add_argument('--dest', type=Path, default=ROOT / '_site')
    args = parser.parse_args()
    dest = args.dest.resolve()
    if dest == ROOT or (dest/'prices.bin').resolve() == args.bundle.resolve():
        parser.error('Use a separate output directory')
    status = ROOT / 'last-published.json'
    blob, counts = annotate(args.bundle.read_bytes(), json.loads(status.read_text(encoding='utf8')))
    dest.mkdir(exist_ok=True, parents=True)
    for asset in STATIC + ['market-series.json']:
        shutil.copyfile(ROOT / asset, dest / asset)
    preview = json.loads(gzip.decompress(blob))
    publish_reading(preview, dest)
    (dest/'status.json').write_text(json.dumps(preview['meta'],ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    (dest / 'prices.bin').write_bytes(blob)
    write_report(preview, dest)
    (dest / '미리보기.html').write_text(standalone(dest, blob), encoding='utf8')
    print(json.dumps(counts, indent=2))


if __name__ == '__main__':
    main()
