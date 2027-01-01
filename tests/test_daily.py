import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

from seeker.inbox import candidates
from seeker.schedule import due, plan


class Daily(unittest.TestCase):
    def scheduled(self, now, enabled='DE'):
        return plan('schedule', enabled, '', datetime.fromisoformat(now + '+00:00'))

    def test_local_time_and_late_delivery(self):
        self.assertEqual(self.scheduled('2027-01-01T07:51'), [])
        for now in ('2027-01-01T08:00', '2027-01-01T09:32', '2027-07-01T07:00',
                    '2027-03-28T07:00', '2027-10-31T08:00'):
            self.assertEqual(self.scheduled(now), [{'market':'DE', 'day':now[:10]}])
        self.assertEqual(self.scheduled('2027-01-01T08:00', ''), [{'market':'DE','day':'2027-01-01'}])

    def test_both_markets(self):
        self.assertEqual(self.scheduled('2027-01-01T01:00','DE,CN'), [{'market':'CN','day':'2027-01-01'}])
        self.assertEqual(len(self.scheduled('2027-01-01T08:23','DE,CN')), 2)

    def test_manual_runs_before_cutoff(self):
        self.assertEqual(plan('push', '', '', datetime.fromisoformat('2027-01-01T02:00+00:00')),
                         [{'market':'DE','day':'2027-01-01'}])

    def test_retry_after_missed_run_only(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            self.assertTrue(due('DE', '2027-01-01', 'mail', state))
            (state/'DE.sent').write_text('2027-01-01')
            self.assertFalse(due('DE', '2027-01-01', 'mail', state))
            self.assertTrue(due('CN', '2027-01-01', 'mail', state))
            self.assertTrue(due('DE', '2027-01-02', 'mail', state))

    def test_localized_history_and_window(self):
        client = MagicMock()
        items = []
        for i, subject in enumerate(['快递', '感谢您的申请', 'Eingangsbestätigung', 'Your application'], 1):
            items.append((f'1 (UID {i} INTERNALDATE "27-Dec-2026 08:01:00 +0000"'.encode(),
                          ('Subject: ' + subject).encode()))
        client.uid.return_value = 'OK', items
        self.assertEqual(list(candidates(client, [b'1',b'2',b'3',b'4'],1798704000,1798790400,1793606400,self.fail)),
                         [b'2',b'3',b'4'])
