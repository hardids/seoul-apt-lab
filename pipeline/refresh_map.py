"""Rebuild presentation files without changing a previously archived price release."""
import argparse
import datetime as dt
import gzip
import hashlib
import json
from pathlib import Path
import shutil

from forecast_log import snapshot
from map_preview import publish as publish_map
from reader_report import publish as publish_reading
from site_assets import STATIC
from unit_types import write_report

ROOT = Path(__file__).resolve().parent.parent


def verify(blob, expected):
    if hashlib.sha256(blob).hexdigest() != expected:
        raise ValueError("The live bundle no longer matches the requested release")
    data = json.loads(gzip.decompress(blob))
    meta = json.loads((ROOT / 'last-published.json').read_text(encoding='utf8'))
    if data['meta'] != meta or len(meta['counts']) != 25 or len(data['live']) != meta['total']:
        raise ValueError("The current release does not match the repository")
    paths = list((ROOT / 'forecasts').glob(f"*/*/*-{meta['run']}-{meta['attempt']}.json.gz"))
    if len(paths) != 1:
        raise ValueError("Missing or ambiguous archived release")
    archive = json.loads(gzip.decompress(paths[0].read_bytes()))
    if snapshot(data, dt.datetime.fromisoformat(archive['published']), meta['attempt']) != archive:
        raise ValueError("Forecasts do not match the archived publication")
    return data


def refresh(bundle, expected, dest):
    blob = bundle.read_bytes()
    data = verify(blob, expected)
    dest.mkdir(exist_ok=False)
    for name in STATIC + ['market-series.json']:
        shutil.copyfile(ROOT / name, dest / name)
    shutil.copyfile(ROOT / 'last-published.json', dest / 'status.json')
    (dest / 'prices.bin').write_bytes(blob)
    write_report(data, dest)
    publish_reading(data, dest)
    publish_map(data, dest)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('bundle', type=Path)
    cli.add_argument('sha256')
    args = cli.parse_args()
    refresh(args.bundle, args.sha256, ROOT / '_site')
