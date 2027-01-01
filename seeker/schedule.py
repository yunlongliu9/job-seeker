"""Plan recurring work by the clock at the runner, including delayed triggers."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ZONES = {'DE': 'Europe/Berlin', 'CN': 'Asia/Shanghai'}


def plan(event, enabled, requested, now):
    if event == 'schedule':
        selected = {v.strip().upper() for v in (enabled or 'DE').split(',')}
        if not selected or not selected <= ZONES.keys():
            raise ValueError('JOB_MARKETS must be DE, CN or DE,CN')
    else:
        selected = {requested or 'DE'}
        if not selected <= ZONES.keys():
            raise ValueError('Invalid market')
    work = []
    for market, zone in ZONES.items():
        local = now.astimezone(ZoneInfo(zone))
        if market in selected and (event != 'schedule' or local.hour >= 9):
            work.append({'market': market, 'day': local.date().isoformat()})
    return work


def due(market, day, mode, state):
    marker = state / (market + ('.done' if mode == 'public' else '.sent'))
    return not marker.exists() or marker.read_text().strip() != day


if __name__ == '__main__':
    items = plan(os.environ['GITHUB_EVENT_NAME'], os.getenv('ENABLED'), os.getenv('REQUESTED'),
                 datetime.now(timezone.utc))
    print('Eligible markets at runner start:', items)
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as out:
        print('items=' + json.dumps(items, separators=(',', ':')), file=out)
