import base64
import json
import os
import tempfile
import unittest
from datetime import date
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

from seeker import core, mail, sources
from seeker.__main__ import config, shortlist, excluded, import_rows, ROOT
from seeker.report import render

DAY = date(2026, 12, 31)
DE = config('DE', {})
CN = config('CN', {})
JOB = dict(company='Test AG', title='Werkstudent Backend (w/m/d)', city='Erlangen', country='DE',
           url='https://example.org/jobs/12345', id='12345')
CHINA = {**JOB, 'title': '后端开发', 'city': '上海市浦东新区', 'country': 'CN', 'owner': '私企背景'}


def pick(cfg=CN, **changes):
    return core.select({**(CHINA if cfg['country'] == 'CN' else JOB), **changes}, cfg, DAY)


class Filters(unittest.TestCase):
    def test_dst(self):
        for d, length in [(date(2026, 3, 29), 23), (date(2026, 10, 25), 25), (DAY, 24)]:
            s, e = core.window(d, DE['timezone'])
            self.assertEqual(e - s, length * 3600)

    def test_geo(self):
        cfg = config('CN', {'CN': {'areas': ['上海/浦东新区', '安徽省', '江苏省/南京']}})
        for city in ('上海市浦东新区', '合肥市高新区', 'Hefei', 'Nanjing, Jiangsu', '亳州'):
            self.assertTrue(pick(cfg, city=city), city)
        for city in ('上海市徐汇区', '上海市南京路', '苏州', '南京路', '深圳'):
            self.assertIsNone(pick(cfg, city=city), city)

    def test_germany(self):
        for change in (dict(company='Mercedes-Benz AG'), dict(city='Hamburg'),
                       dict(title='Praktikum Cloud'), dict(title='Werkstudent Helpdesk IT'),
                       dict(title='Werkstudent im technischen Vertrieb Robotik'),
                       dict(city='München', remote=False), dict(deadline='2026-12-30')):
            self.assertIsNone(pick(DE, **change))
        self.assertTrue(pick(DE, city='München')['pending'])
        self.assertEqual(pick(DE, city='Hamburg, Köln, Nürnberg')['city'], 'Nürnberg')
        self.assertTrue(pick(DE, title='Studentische Hilfskraft KI'))

    def test_only_china_groups(self):
        cfg = config('FR', {'FR': dict(timezone='Europe/Paris', kinds=['student'], sources=[])})
        job = pick(cfg, country='FR', city='Paris', title='Working Student Software', owner='外企')
        self.assertNotIn('外企', render([job], cfg, DAY, [], 'x')[0])

    def test_ownership(self):
        self.assertIn('企业背景', pick(owner=None)['pending'])
        self.assertEqual(pick(company='腾讯', owner=None)['owner'], '私企背景')
        self.assertEqual(pick(company='Syngenta Group', owner=None)['owner'], '国企背景')
        self.assertEqual(pick(company='Bosch Group', owner=None)['owner'], '外企')

    def test_experience(self):
        for text in ['两年以上工作经验', '3年以上 Java 开发经验', '4+ years of software engineering experience',
                     '本科及以上学历，3年以上开发经验，熟悉K8s优先', '硕士及以上学历']:
            self.assertIsNone(pick(description=text), text)
        self.assertTrue(pick(description='本科及以上学历，3年开发经验优先'))
        self.assertIsNone(pick(title='高级后端开发'))

    def test_cohorts(self):
        cfg = dict(CN, graduation=2028, fresh=True, graduation_month='2028-07')
        self.assertTrue(pick(cfg, title='2027-2028届 Java 开发'))
        self.assertIsNone(pick(cfg, title='2027届 Java 开发'))
        self.assertTrue(pick(title='2027届 Java 开发')['pending'])
        self.assertIsNone(pick(cfg, description='2027年3月至2028年4月毕业'))

    def test_student(self):
        self.assertIsNone(pick(dict(CN, student=False), description='在校生'))
        self.assertIsNone(pick(dict(CN, days_per_week=2), description='每周至少3天'))
        self.assertIsNone(pick(dict(CN, months=3), description='实习期6个月'))
        self.assertTrue(pick(dict(CN, months=6), description='实习期6个月'))

    def test_skills(self):
        cfg = dict(CN, skills=['Java', 'SQL'], majors=['软件工程'])
        self.assertIsNone(pick(cfg, description='专业仅限化学、物理'))
        self.assertIsNone(pick(cfg, description='必须掌握Python'))
        self.assertTrue(pick(cfg, requires={'majors': ['计算机', '软件工程'], 'skills': ['java']}))

    def test_direct(self):
        for url in ('http://a.de/jobs/1', 'https://a.org/jobs', 'https://x.de/jobs/search',
                    'javascript:alert(1)', 'https://user@a.de/jobs/2', 'https://127.0.0.1/jobs/123'):
            self.assertFalse(core.direct(url))
        self.assertEqual(core.direct('https://a.de/job?postId=123&utm_source=x'), 'https://a.de/job?postId=123')

    def test_report_and_escaping(self):
        jobs = [pick(company='X</b><script>alert()</script>', owner=v) for v in core.OWNERS]
        md, dashboard = render(jobs, CN, DAY, [], '')
        self.assertNotIn('<script>alert', dashboard)
        self.assertNotIn('</b>', md)
        self.assertEqual(md.count('[直接申请]'), 3)
        self.assertNotIn('新增岗位为 0', render([], DE, DAY, ['error'], '')[0])


class History(unittest.TestCase):
    def test_dedup(self):
        jobs = [JOB, dict(JOB, url='https://b.de/jobs/22222', title='Werkstudent Backend'),
                dict(JOB, id='999', url='https://b.de/jobs/33333'),
                dict(JOB, company='Another', url='https://b.de/jobs/44444')]
        state = {}
        run = lambda: shortlist(jobs, DE, DAY, [], state, b'pass', self.fail)
        self.assertEqual(len(run()), 2)
        self.assertEqual(run(), [])
        self.assertNotIn('Werkstudent', json.dumps(state))

    def test_recheck(self):
        seen = {}
        for pending in (['details'], []):
            self.assertTrue(shortlist([dict(JOB, checks=pending)], DE, DAY, [], seen, b'', self.fail))

    def test_applied(self):
        self.assertTrue(excluded(JOB, [{'company': 'Test GmbH'}]))
        self.assertFalse(excluded(JOB, [{'company': 'Test AG', 'id': 42}]))
        self.assertTrue(excluded(JOB, [{'company': 'Test', 'id': 12345}]))
        for subject in ['Ihre Bewerbung', 'Application received', 'Vorstellungsgespräch']:
            record = mail.evidence(subject, 'Test', ['Vielen Dank'], [])
            self.assertTrue(mail.applied(JOB, [record]))
        self.assertFalse(mail.evidence('Job Alert', 'Test', ['Application received'], []))

    def test_mail_paging(self):
        with patch.object(mail, 'google', side_effect=[{'messages':[{'id':'a'}], 'nextPageToken':'2'},
                                                       {'messages':[{'id':'b'}]}]):
            self.assertEqual(list(mail.ids('q', 'key')), ['a','b'])

    def test_mail_boundary(self):
        msg = EmailMessage()
        msg['Subject'] = 'Job alert'
        msg.set_content('<a href="https://de.linkedin.com/jobs/view/123456?trk=f">Werkstudent Cloud</a><p>ABC GmbH · Erlangen</p>', subtype='html')
        def api(url, *args, **kwargs):
            if 'oauth2' in url:
                return {'access_token': 'x'}
            return dict(internalDate=url.split('/')[-1].split('?')[0], raw=base64.urlsafe_b64encode(msg.as_bytes()).decode())
        with patch.object(mail, 'google', api), patch.object(mail, 'ids', return_value=['999','1000','1999','2000']):
            jobs, _ = mail.scan(dict(client_id='',client_secret='',refresh_token=''), DE, 1, 2, self.fail)
        self.assertEqual(len(jobs), 2)
        self.assertEqual(jobs[0]['company'], 'ABC GmbH')
        self.assertEqual(jobs[0]['url'], 'https://www.linkedin.com/jobs/view/123456/')

    def test_unknown_host(self):
        self.assertFalse(mail.job_url('https://linkedin.com.example.org/jobs/123456', []))

    def test_pagination_loop(self):
        with self.assertRaises(ValueError):
            list(sources.pages(lambda _: ([{'id': '1'}], 5)))

    def test_source_isolation(self):
        warnings = []
        cfg = dict(DE, sources=['siemens','broken'])
        card = '<article><a href="https://jobs.siemens.com/en_US/externaljobs/JobDetail/12345">Werkstudent Cloud</a><span class="list-item-jobCity">Erlangen</span>Germany</article>'
        with patch.object(sources, 'get', return_value=card):
            self.assertEqual(len(list(sources.collect(cfg, lambda *x: warnings.append(x)))), 1)
        self.assertEqual(len(warnings), 1)

    def test_examples(self):
        examples = list(import_rows(ROOT / 'examples/jobs.jsonl', self.fail))
        selected = shortlist(examples, CN, DAY, [], {}, b'', self.fail)
        self.assertEqual(len(selected), 4)
        self.assertEqual({x['owner'] for x in selected}, set(core.OWNERS))
