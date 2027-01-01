"""Static, linkable Seoul boundaries and a zero-based chart with numeric labels."""
from weekly_text import counts, day, pct, short, tone
from search_pages import SEOUL

# Label anchors in the same WGS84 coordinates as the site's district boundaries.
ANCHORS = {
    '강남구': (127.060,37.497), '강동구': (127.148,37.554), '강북구': (127.011,37.643),
    '강서구': (126.826,37.565), '관악구': (126.946,37.465), '광진구': (127.086,37.547),
    '구로구': (126.855,37.495), '금천구': (126.903,37.457), '노원구': (127.076,37.655),
    '도봉구': (127.032,37.667), '동대문구': (127.055,37.583), '동작구': (126.948,37.500),
    '마포구': (126.909,37.558), '서대문구': (126.941,37.579), '서초구': (127.028,37.473),
    '성동구': (127.041,37.551), '성북구': (127.025,37.606), '송파구': (127.116,37.503),
    '양천구': (126.855,37.523), '영등포구': (126.910,37.519), '용산구': (126.983,37.531),
    '은평구': (126.928,37.620), '종로구': (126.978,37.592), '중구': (126.996,37.560),
    '중랑구': (127.095,37.598),
}


def xy(lon, lat):
    return round((lon-126.76)*1650), round((37.705-lat)*2080)


def boundaries(geo):
    paths = {}
    for feature in geo['features']:
        g = feature['properties']['SIG_KOR_NM']
        shape = feature['geometry']
        if shape['type'] != 'Polygon' or g not in SEOUL or g in paths:
            raise ValueError('Invalid district map')
        rings = []
        for ring in shape['coordinates']:
            points = []
            for coord in ring:
                p = xy(*coord)
                if not points or p != points[-1]:
                    points.append(p)
            if len(points) < 3:
                raise ValueError('Missing polygon')
            rings.append('M'+' '.join(f'{x},{y}' for x, y in points)+'Z')
        paths[g] = ''.join(rings)
    if set(paths) != set(SEOUL):
        raise ValueError('Missing Seoul boundary')
    return paths


def region(paths, item):
    links = []
    for g, slug in SEOUL.items():
        x, y = xy(*ANCHORS[g])
        n = item['values'][g]['now']
        label = g[:-1] if len(g) > 2 else g
        desc = f'{g} {pct(n)}'
        depth = 3 if abs(n) >= .15 else 2 if abs(n) >= .05 else 1
        links.append(f'<a href="#{slug}" aria-label="{desc} 분석" data-place="{desc}" '
                     f'class="{tone(n)} depth{depth}"><title>{desc}</title><path d="{paths[g]}"/>'
                     f'<text x="{x}" y="{y}">{label}</text></a>')
    return ('<svg class="seoul" viewBox="-7 -4 715 596" role="group" aria-label="서울 자치구별 변동률 지도">'
            + ''.join(links) + '</svg>')


def legend(item):
    return ''.join(f'<span class="{color}"><i></i>{label} {n}곳</span>'
                   for n, (color, label) in zip(counts(item), [('gain','상승'), ('flat','보합'), ('fall','하락')]))


def trend(item):
    history = item['history']
    scale = max(abs(v['pct']) for v in history) or 1
    cols = []
    for entry in history:
        x, ref = entry['pct'], day(entry['end'])
        h = abs(x)*34/scale
        cols.append(f'<li class="{tone(x)}" style="--h:{h:.2f}%" '
                    f'aria-label="{short(entry["end"])} {pct(x)}">'
                    f'<div><i></i><b>{pct(x).rstrip("%")}</b></div>'
                    f'<time datetime="{ref}">{ref.month}.{ref.day:02d}</time></li>')
    return ('<figure class="trend"><figcaption>서울 매매지수 변동률 <span>최근 8회 · %</span></figcaption>'
            '<ol>'+''.join(cols)+'</ol></figure>')
