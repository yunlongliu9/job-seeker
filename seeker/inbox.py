"""Optional Gmail IMAP adapter. Read-only and enabled only by a separate SCAN line."""
import imaplib
import re
import ssl
import time
from datetime import datetime, timezone
from email import policy
from email.parser import BytesHeaderParser

from .mail import APPLICATION, evidence, alerts, parse, remember_digest


def folders(client):
    status, data = client.list()
    if status != 'OK':
        raise ValueError('Cannot list folders')
    found = {}
    for entry in data:
        if not isinstance(entry, bytes):
            continue
        match = re.match(rb'\(([^)]*)\) (?:NIL|"[^"]*") (.+)$', entry)
        if match:
            for tag in (b'\\All', b'\\Drafts', b'\\Sent'):
                if tag in match[1].split():
                    found[tag] = match[2]
    return found


def search(client, since):
    # IMAP SINCE is day-granular. Pad the date for server time zones, then
    # compare INTERNALDATE to the exact Unix boundaries in the client.
    start = datetime.fromtimestamp(since - 86400, timezone.utc)
    month = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[start.month - 1]
    status, rows = client.uid('SEARCH', None, 'SINCE', f'{start.day:02}-{month}-{start.year}')
    if status != 'OK':
        raise ValueError('IMAP search failed')
    return sorted(set(rows[0].split())) if rows and rows[0] else []


def candidates(client, ids, start, end, since, warn):
    # Search decoded headers locally. This also handles localized German and
    # Chinese subjects without non-ASCII Gmail IMAP search expressions.
    pattern = re.compile(APPLICATION + r'|bewerbung|application|interview|applied|applying|投递|申请|面试', re.I)
    parser = BytesHeaderParser(policy=policy.default)
    for offset in range(0, len(ids), 150):
        batch = ids[offset:offset+150]
        status, items = client.uid('FETCH', b','.join(batch),
                                   '(UID INTERNALDATE BODY.PEEK[HEADER.FIELDS (SUBJECT)])')
        if status != 'OK':
            warn('Gmail', '邮件标题读取失败')
            yield from batch
            continue
        missing = set(batch)
        for item in items:
            if not isinstance(item, tuple):
                continue
            header, data = item
            uid = re.search(rb'\bUID (\d+)', header)
            parsed = imaplib.Internaldate2tuple(header)
            if uid is None or parsed is None:
                continue
            missing.discard(uid[1])
            when = int(time.mktime(parsed))
            if start <= when < end:
                yield uid[1]
            elif when >= since:
                try:
                    subject = str(parser.parsebytes(data).get('Subject', ''))
                except Exception:
                    yield uid[1]
                    continue
                if pattern.search(subject) and not subject.startswith('[Job Seeker]'):
                    yield uid[1]
        yield from sorted(missing)


def read_batch(client, ids, warn):
    for offset in range(0, len(ids), 10):
        batch = ids[offset:offset+10]
        status, items = client.uid('FETCH', b','.join(batch),
                                   '(UID X-GM-MSGID INTERNALDATE X-GM-LABELS BODY.PEEK[])')
        if status != 'OK':
            warn('Gmail', '读取部分邮件失败')
            continue
        count = 0
        for item in items:
            if not isinstance(item, tuple):
                continue
            header, data = item
            parsed = imaplib.Internaldate2tuple(header)
            mid = re.search(rb'X-GM-MSGID (\d+)', header)
            if parsed is None or mid is None:
                continue
            count += 1
            yield mid[1], int(time.mktime(parsed)), header, data
        if count != len(batch):
            warn('Gmail', '部分邮件缺失')


def scan(account, cfg, start, end, warn, delivered=None):
    address, password, _ = account
    since = int(time.time()) - 60 * 86400
    jobs, history, seen = [], [], set()
    with imaplib.IMAP4_SSL('imap.gmail.com', 993, ssl_context=ssl.create_default_context(), timeout=45) as client:
        client.login(address, password)
        boxes = folders(client)
        if b'\\All' not in boxes:
            warn('Gmail', '未找到所有邮件')
            boxes[b'\\All'] = b'INBOX'
        for tag in (b'\\All', b'\\Drafts', b'\\Sent'):
            if tag not in boxes:
                warn('Gmail', '未找到已发送或草稿文件夹')
                continue
            try:
                if client.select(boxes[tag], readonly=True)[0] != 'OK':
                    raise ValueError('Cannot open mailbox')
                ids = search(client, min(start, since))
                if tag == b'\\All':
                    ids = list(candidates(client, ids, start, end, since, warn))
                for mid, when, header, data in read_batch(client, ids, warn):
                    if mid in seen:
                        continue
                    try:
                        subject, sender, lines = parse(data)
                        labels = []
                        if tag == b'\\Sent' or b'\\Sent' in header:
                            labels.append('SENT')
                        if tag == b'\\Drafts' or b'\\Draft' in header:
                            labels.append('DRAFT')
                        if subject.startswith('[Job Seeker]'):
                            # All Mail can omit the Sent label. In that case let
                            # the dedicated Sent folder establish provenance.
                            if 'SENT' in labels and when >= since:
                                remember_digest(delivered, subject, lines, labels)
                                seen.add(mid)
                            continue
                        seen.add(mid)
                        ev = evidence(subject, sender, lines, labels) if when >= since else None
                        if ev:
                            history.append(ev)
                        elif not labels and start <= when < end:
                            jobs.extend(alerts(lines, cfg))
                    except Exception as exc:
                        warn('Gmail read', type(exc).__name__)
            except Exception as exc:
                warn('Gmail folder', type(exc).__name__)
    return jobs, history
