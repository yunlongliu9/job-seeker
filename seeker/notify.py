"""One fixed delivery route: a report from a Gmail account to itself."""
import html
import json
import os
import re
import smtplib
import ssl
import sys
import time
from datetime import date
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from urllib.parse import quote

from .core import direct, OWNERS
from .report import group, label, sections as section_names

OUTBOX = Path('private/digest.json')


def account(raw):
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    if len(lines) not in (2, 3) or (len(lines) == 3 and lines[2] != 'SCAN'):
        raise ValueError('Expected Gmail, app password and optional SCAN')
    address, password = lines[:2]
    password = password.replace(' ', '')
    if not re.fullmatch(r'[a-zA-Z0-9._+-]+@gmail\.com', address, re.I):
        raise ValueError('Expected one Gmail address')
    if not re.fullmatch(r'[a-zA-Z0-9]{16}', password):
        raise ValueError('Expected a Google app password')
    return address, password, len(lines) == 3


def digest(jobs, market, day, warnings, note, delta=False):
    # Only export the displayed fields, never mail bodies, CVs or profile data.
    sections = []
    for name in section_names(market, delta):
        rows = [(label(j), j['url']) for j in jobs if group(j, market, delta) == name]
        if rows:
            sections.append((name, rows))
    return dict(market=market, day=day.isoformat(), sections=sections, delta=delta,
                warnings=sorted(warnings), note=note)


def message(report, address):
    market = report['market']
    day = date.fromisoformat(report['day'])
    name = {'DE': '德国', 'CN': '中国'}[market]
    if report.get('delta'):
        name = '德国与长三角外企' if market == 'DE' else '长三角外企'
    pending = sum(len(rows) for key, rows in report['sections'] if key.endswith('待核实'))
    count = sum(len(rows) for key, rows in report['sections']) - pending
    status = '部分来源异常' if report['warnings'] else f'{count} 个匹配'
    if pending:
        status += f' · {pending} 个待核实'
    subject = f'[Job Seeker] {name}岗位 · {day} · {status}'
    notes = []
    if report['warnings']:
        notes.append('部分数据未能核实，保留其余结果。' + '、'.join(report['warnings']))
    elif not report['sections']:
        notes.append('今天没有符合筛选条件的新增岗位。')
    notes.append(report['note'])
    plain = [subject, ''] + notes
    esc = html.escape
    html_body = ['<div style="max-width:740px;font:15px/1.6 sans-serif;color:#142e38">',
                 f'<h2>{name}岗位 · {day}</h2>']
    html_body.extend(f'<p>{esc(n)}</p>' for n in notes)
    cell = 'style="padding:10px 6px;border-bottom:1px solid #dfe7ea;text-align:left"'
    for title, rows in report['sections']:
        plain.extend(('', title))
        html_body.extend([f'<h3>{esc(title)}</h3>', '<table style="width:100%;border-collapse:collapse">',
                          f'<tr><th {cell}>企业＋完整岗位名（地点）</th><th {cell}>申请链接</th></tr>'])
        for text, href in rows:
            url = quote(direct(href), safe=':/?=&#%+@,;-._~')
            if not url:
                raise ValueError('Unsafe job URL')
            plain.extend((text, url))
            html_body.append(f'<tr><td {cell}>{esc(text)}</td><td {cell}>'
                             f'<a style="color:#006953;white-space:nowrap" href="{esc(url)}">直接申请</a></td></tr>')
        html_body.append('</table>')
    html_body.append('</div>')
    msg = EmailMessage()
    msg['From'] = msg['To'] = address
    msg['Subject'] = subject
    msg['Date'] = formatdate(localtime=False)
    msg['Message-ID'] = make_msgid(domain='gmail.com')
    msg['Auto-Submitted'] = 'auto-generated'
    msg.set_content('\n'.join(plain))
    msg.add_alternative(''.join(html_body), subtype='html')
    return msg


def deliver(report, raw):
    address, password, _ = account(raw)
    msg = message(report, address)
    # Retry only before handing any message to SMTP. Never retry ambiguous DATA results.
    for delay in (0, 3, 10):
        if delay:
            time.sleep(delay)
        smtp = None
        try:
            smtp = smtplib.SMTP_SSL('smtp.gmail.com', 465, timeout=30, context=ssl.create_default_context())
            smtp.login(address, password)
        except (OSError, smtplib.SMTPException) as exc:
            if smtp:
                smtp.close()
            if delay == 10 or isinstance(exc, (ssl.SSLCertVerificationError, smtplib.SMTPAuthenticationError)):
                raise
            continue
        try:
            rejected = smtp.send_message(msg, from_addr=address, to_addrs=[address])
            if rejected:
                raise smtplib.SMTPRecipientsRefused(rejected)
            return
        finally:
            smtp.close()


def run():
    raw = os.getenv('JOB_MAIL', '')
    if not raw.strip():
        print('Email disabled. Configure JOB_MAIL in Actions secrets.')
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
            print('disabled=yes', file=output)
        return
    report = json.loads(OUTBOX.read_text(encoding='utf-8'))
    market = report['market']
    if market not in ('DE', 'CN'):
        raise ValueError('Unexpected market')
    marker = Path('state') / (market + '.sent')
    if marker.is_file() and marker.read_text() == report['day'] and os.getenv('REPEAT') != 'true':
        print('Already sent for this market and day.')
        return
    deliver(report, raw)
    marker.parent.mkdir(exist_ok=True)
    marker.write_text(report['day'])
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
        print('sent=yes', file=output)
    print('Gmail accepted the digest.')


if __name__ == '__main__':
    try:
        run()
    except Exception as exc:
        # SMTP exceptions can include the account, server response or message content.
        print('Email delivery failed. Check JOB_MAIL and Gmail settings.', type(exc).__name__, file=sys.stderr)
        sys.exit(1)
