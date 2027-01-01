import json
import os
import smtplib
import tempfile
import unittest
from contextlib import chdir, redirect_stdout
from io import StringIO
from datetime import date
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

from seeker import inbox, mail, notify
from seeker.__main__ import config, run
from seeker.core import window

TEST = 'someone@gmail.com\nabcd efgh ijkl mnop'
TODAY = date(2026, 12, 31)
POST = dict(title='Werkstudent Backend <test>', company='Test & Co', city='Erlangen', country='DE',
            url='https://example.org/jobs/12345?a=1&b=2', pending=[], kind='student', private_data='PRIVATE-THING')


class Email(unittest.TestCase):
    def test_config(self):
        self.assertEqual(notify.account(TEST), ('someone@gmail.com', 'abcdefghijklmnop', False))
        self.assertTrue(notify.account(TEST + '\nSCAN')[2])
        for bad in ['bad', TEST + '\nattacker@example.org', 'a@gmail.com,b@gmail.com\nabcdefghijklmnop']:
            with self.assertRaises(ValueError):
                notify.account(bad)

    def test_links_and_plaintext(self):
        report = notify.digest([POST], 'DE', TODAY, [], 'note')
        self.assertNotIn('PRIVATE-THING', json.dumps(report))
        msg = notify.message(report, 'example@gmail.com')
        self.assertIn(POST['url'], msg.get_body('plain').get_content())
        markup = msg.get_body('html').get_content()
        self.assertIn('直接申请', markup)
        self.assertNotIn('<test>', markup)
        self.assertIn('a=1&amp;b=2', markup)
        self.assertEqual(msg['To'], msg['From'])
        self.assertIsNone(msg['Bcc'])

    def test_empty_and_failure(self):
        for errors in ([], ['source failed']):
            msg = notify.message(notify.digest([], 'DE', TODAY, errors, 'note'), 'example@gmail.com')
            self.assertEqual('0 个匹配' in msg['Subject'], not errors)
            self.assertEqual('部分来源异常' in msg['Subject'], bool(errors))

    def test_china(self):
        rows = [dict(POST, owner=o) for o in notify.OWNERS]
        report = notify.digest(rows, 'CN', TODAY, [], 'note')
        self.assertEqual([k for k, _ in report['sections']], list(notify.OWNERS))

    @patch('seeker.notify.smtplib.SMTP_SSL')
    def test_single_self_recipient(self, smtp):
        conn = smtp.return_value
        conn.send_message.return_value = {}
        notify.deliver(notify.digest([POST], 'DE', TODAY, [], 'ok'), TEST)
        self.assertEqual(smtp.call_args.args, ('smtp.gmail.com', 465))
        self.assertTrue(smtp.call_args.kwargs['context'].check_hostname)
        self.assertEqual(conn.send_message.call_args.kwargs['to_addrs'], ['someone@gmail.com'])
        self.assertNotIn('abcdefghijklmnop', conn.send_message.call_args.args[0].as_string())

    @patch('seeker.notify.smtplib.SMTP_SSL')
    def test_no_blind_retries(self, smtp):
        smtp.return_value.send_message.side_effect = smtplib.SMTPServerDisconnected()
        with self.assertRaises(smtplib.SMTPServerDisconnected):
            notify.deliver(notify.digest([POST], 'DE', TODAY, [], 'ok'), TEST)
        self.assertEqual(smtp.return_value.send_message.call_count, 1)

    @patch('seeker.notify.deliver')
    @patch('seeker.sources.collect', return_value=[POST])
    @patch('seeker.inbox.scan', return_value=([], []))
    def test_hosted_mail_only(self, imap, collect, deliver):
        for scan in (False, True):
            with redirect_stdout(StringIO()), tempfile.TemporaryDirectory() as root, chdir(root), patch.dict(os.environ, {
                'JOB_MAIL': TEST + ('\nSCAN' if scan else ''), 'GITHUB_ACTIONS': 'true',
                'GITHUB_OUTPUT': 'outputs', 'GITHUB_STEP_SUMMARY': 'summary',
                'REPORT_PASSWORD':'', 'JOB_CONFIG':'', 'GMAIL_OAUTH':'', 'REPEAT':'false'
            }), patch('sys.argv', ['seeker', '--date', str(TODAY)]):
                self.assertEqual(run(), 0)
                self.assertEqual(imap.called, scan)
                self.assertNotIn(POST['company'], Path('summary').read_text())
                self.assertNotIn(POST['company'], Path('state/DE.json').read_text())
                self.assertFalse(list(Path('output').glob('*.locked.html')))
                deliver.side_effect = OSError()
                with self.assertRaises(OSError):
                    notify.run()
                self.assertFalse(Path('state/DE.sent').exists())
                deliver.side_effect = None
                deliver.reset_mock()
                notify.run()
                notify.run()
                self.assertEqual(deliver.call_count, 1)
                self.assertIn('sent=yes', Path('outputs').read_text())

    def test_previous_digest_not_application(self):
        self.assertIsNone(mail.evidence('[Job Seeker] 德国岗位', 'Test', ['Ihre Bewerbung'], ['SENT']))
        ev = mail.evidence('感谢您的申请', '西门子', ['感谢您申请我们的 Werkstudent Backend (123456) 职位。'], [])
        self.assertTrue(mail.applied(dict(POST, company='Siemens', id='123456'), [ev]))

    @patch('seeker.inbox.imaplib.IMAP4_SSL')
    def test_imap_readonly_window(self, factory):
        client = factory.return_value.__enter__.return_value
        client.list.return_value = ('OK', [b'(\\All) "/" "Mail"', b'(\\Sent) "/" "Sent"', b'(\\Drafts) "/" "Drafts"'])
        client.select.return_value = ('OK', [])
        msg = EmailMessage()
        msg['Subject'] = 'Job alert'
        msg.set_content('<a href="https://de.linkedin.com/jobs/view/123456">Werkstudent Cloud</a><p>ABC GmbH · Erlangen</p>', subtype='html')
        def fetch(tag, *args):
            if tag == 'SEARCH':
                self.assertEqual(args[1], 'SINCE')
                return 'OK', [b'1 2' if client.select.call_args.args[0] == b'"Mail"' else b'']
            if 'HEADER.FIELDS' in args[-1]:
                return 'OK', [(f'1 (UID {uid} INTERNALDATE "{day}-Dec-2026 08:00:00 +0000"'.encode(), b'Subject: Job alert')
                              for uid, day in [(1, 30), (2, 31)]]
            self.assertEqual(args[0], b'1')
            self.assertIn('BODY.PEEK[]', args[-1])
            return 'OK', [(f'1 (X-GM-MSGID {day} INTERNALDATE "{day}-Dec-2026 08:00:00 +0000"'.encode(), msg.as_bytes())
                           for day in [30]]
        client.uid.side_effect = fetch
        cfg = config('DE', {})
        jobs, _ = inbox.scan(notify.account(TEST), cfg, *window(TODAY, cfg['timezone']), self.fail)
        self.assertEqual(len(jobs), 1)
        self.assertTrue(all(c.kwargs['readonly'] for c in client.select.call_args_list))

class DirectLink(unittest.TestCase):
    def test_siemens_link_matches_post(self):
        from seeker.sources import enrich
        link = 'https://jobs.siemens.com/en_US/externaljobs/ApplicationMethods?folderId=12345'
        detail = 'https://jobs.siemens.com/en_US/externaljobs/JobDetail/12345'
        with patch('seeker.sources.get', return_value=f'Office/Site only <a href="{link}">Apply</a>'):
            j = dict(detail=detail, id='12345', url=detail)
            enrich(j)
            self.assertFalse(j['remote'])
            self.assertEqual(j['url'], link)
            j = dict(detail=detail, id='23456', url=detail)
            enrich(j)
            self.assertEqual(j['url'], detail)
            self.assertTrue(j['checks'])
