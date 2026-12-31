"""Run a daily batch. Private data never enters the public Actions summary."""
import argparse
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import inbox, mail, notify, sources
from .core import company_key, identities, select, title_key, window
from .report import render

ROOT = Path(__file__).resolve().parent.parent


def load(path, default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def config(market, custom):
    base = load(ROOT / 'settings.json', {}).get(market, {})
    override = custom.get(market, {})
    cfg = {**base, **override, 'country': market}
    cfg['owners'] = {**base.get('owners', {}), **override.get('owners', {})}
    if 'areas' in override and 'priority' not in override:
        cfg['priority'] = []
    if not all(k in cfg for k in ('sources', 'timezone', 'kinds')):
        raise ValueError('Missing country settings')
    for key in ('priority', 'areas', 'sources', 'kinds', 'exclude_areas', 'keywords', 'mail_hosts'):
        if not isinstance(cfg.get(key, []), list):
            raise ValueError('Expected list')
    return cfg


def excluded(j, records):
    for record in records:
        if company_key(j['company']) != company_key(record['company']):
            continue
        if not record.get('id') and not record.get('title'):
            return True
        if record.get('id') and str(record['id']) == str(j.get('id')):
            return True
        if record.get('title') and title_key(j['title']) == title_key(record['title']):
            return True
    return False


def shortlist(rows, cfg, day, history, seen, secret, warn, repeat=False):
    candidates = []
    for row in rows:
        try:
            job = select(row, cfg, day)
            if job and not excluded(job, cfg.get('applied', [])) and not mail.applied(job, history):
                candidates.append(job)
        except (ValueError, KeyError, TypeError, AttributeError):
            warn('输入记录', '字段不完整')
    result, current = [], set()
    for j in sorted(candidates, key=lambda x: x['rank']):
        keys = {hmac.new(secret, s.encode(), hashlib.sha256).hexdigest() for s in identities(j)}
        if current & keys:
            continue
        current.update(keys)
        status = 1 if j['pending'] else 2
        if not repeat and any(seen.get(k, [0, 0])[1] >= status for k in keys):
            continue
        result.append(j)
        for k in keys:
            seen[k] = [day.toordinal(), status]
    return result


def import_rows(path, warn):
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        if line.strip():
            try:
                yield json.loads(line)
            except ValueError:
                warn('JSONL', '格式错误')


def save(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(text, encoding='utf-8')
    temp.replace(path)


def encrypt(path, secret):
    subprocess.run(['node', str(ROOT / 'seeker/lock.mjs'), str(path)], input=secret,
                   check=True, env={'PATH': os.environ['PATH']})


def run():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--market', default='DE', type=str.upper)
    parser.add_argument('--date', type=date.fromisoformat, help='local date ending at 09:00')
    parser.add_argument('--input', type=Path, action='append', default=[])
    parser.add_argument('--offline', action='store_true', help='use JSONL only')
    parser.add_argument('--all', action='store_true', help='include previously shown jobs')
    parser.add_argument('--preview', action='store_true', help='do not change history')
    args = parser.parse_args()
    market = args.market
    if not re.fullmatch('[A-Z]{2}', market):
        parser.error('Use a two-letter market')
    hosted = os.getenv('GITHUB_ACTIONS') == 'true'
    raw = os.getenv('JOB_CONFIG') or ''
    token = os.getenv('GMAIL_OAUTH') or ''
    secret = (os.getenv('REPORT_PASSWORD') or '').encode()
    delivery = notify.account(os.environ['JOB_MAIL']) if hosted and os.getenv('JOB_MAIL') else None
    private = bool(raw or token or args.input or secret) and (not delivery or bool(secret))
    if hosted and private and (len(secret) < 16 or b'\n' in secret or b'\r' in secret):
        raise ValueError('Private report needs a password of 16+ characters')
    if hosted and args.input:
        raise ValueError('No file inputs in hosted mode')
    custom = json.loads(raw) if raw else ({} if hosted else load(Path('private/config.json'), {}))
    cfg = config(market, custom)
    day = args.date or datetime.now(ZoneInfo(cfg['timezone'])).date()
    start, end = window(day, cfg['timezone'])
    warnings = set()

    def warn(source, code):
        warnings.add(source + ' (' + code + ')')

    rows, history = [], []
    for path in args.input:
        rows.extend(import_rows(path, warn))
    for row in cfg.get('jobs', []):
        rows.append(row)
    if not args.offline:
        rows.extend(sources.collect(cfg, warn))
    credentials = token or (not hosted and Path('private/gmail.json').exists())
    imap = delivery if delivery and delivery[2] and not credentials else None
    use_mail = not args.offline and bool(credentials or imap) and cfg.get('gmail', market == 'DE')
    if use_mail:
        try:
            if imap:
                alerts, history = inbox.scan(imap, cfg, start, end, warn)
            else:
                creds = json.loads(token) if token else load(Path('private/gmail.json'), {})
                alerts, history = mail.scan(creds, cfg, start, end, warn)
            rows.extend(alerts)
        except Exception as exc:
            warn('Gmail', type(exc).__name__)
    if not args.input and not cfg.get('jobs') and not use_mail and (args.offline or not cfg['sources']):
        raise ValueError('No input source')
    file = Path('state') / (market + '.json')
    seen = {k: v for k, v in load(file, {}).items() if day.toordinal() - v[0] <= 60}
    state_key = secret
    if delivery and not state_key:
        state_key = hmac.new(delivery[1].encode(), b'job-seeker:state:v1', hashlib.sha256).digest()
    jobs = shortlist(rows, cfg, day, history, seen, state_key, warn, args.all)
    note = ('已尝试匹配 Gmail 最近 60 天申请记录。' if use_mail else
            '未接入个人邮箱，仅按来源和已配置的记录去重。')
    md, dashboard = render(jobs, cfg, day, warnings, note)
    target = Path('output') / f'{market}-{day}.html'
    save(target, dashboard)
    save(target.with_suffix('.md'), md)
    if hosted:
        if delivery:
            save(notify.OUTBOX, json.dumps(notify.digest(jobs, market, day, warnings, note)))
            md = '个人报告仅通过邮件提供。请查看发送步骤的状态。'
        if private:
            encrypt(target, secret)
            md = '个人报告已加密，请下载本次运行的 artifact。'
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as summary:
            summary.write(md + '\n')
    else:
        print(md)
        print(target)
    if not args.preview:
        save(file, json.dumps(seen))
    if warnings:
        print('部分来源异常，报告已保留。', file=sys.stderr)
        if not rows:
            return 2
    return 0


if __name__ == '__main__':
    if os.getenv('GITHUB_ACTIONS') != 'true':
        sys.exit(run())
    try:
        sys.exit(run())
    except Exception as exc:
        # Never log HTTP URLs, mail data, or configuration from a public runner.
        print('Batch failed:', type(exc).__name__, file=sys.stderr)
        sys.exit(1)
