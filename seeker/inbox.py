"""Optional Gmail IMAP adapter. Read-only and enabled only by a separate SCAN line."""
import imaplib
import re
import ssl
import time

from .mail import HISTORY, evidence, alerts, parse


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


def search(client, query):
    # Literals support non-ASCII subjects and avoid interpolating search terms.
    client.literal = query.encode('utf-8')
    status, rows = client.uid('SEARCH', None, 'X-GM-RAW')
    if status != 'OK':
        raise ValueError('IMAP search failed')
    return set(rows[0].split()) if rows and rows[0] else set()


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


def scan(account, cfg, start, end, warn):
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
                ids = set()
                if tag == b'\\All':
                    ids.update(search(client, f'after:{start-1} before:{end}'))
                    query = f'after:{since-1} ' + HISTORY
                else:
                    query = f'after:{since-1}'
                try:
                    ids.update(search(client, query))
                except Exception as exc:
                    warn('Gmail search', type(exc).__name__)
                for mid, when, header, data in read_batch(client, sorted(ids), warn):
                    if mid in seen:
                        continue
                    seen.add(mid)
                    try:
                        subject, sender, lines = parse(data)
                        if subject.startswith('[Job Seeker]'):
                            continue
                        labels = []
                        if tag == b'\\Sent' or b'\\Sent' in header:
                            labels.append('SENT')
                        if tag == b'\\Drafts' or b'\\Draft' in header:
                            labels.append('DRAFT')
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
