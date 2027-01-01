import base64
import json
import os
import tempfile
import time
import unittest
from contextlib import chdir, redirect_stdout
from io import StringIO
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from seeker import core, inbox, mail, notify, sources
from seeker.__main__ import config, delta_config, run, shortlist
from seeker.report import render

DAY = date(2027, 1, 1)
CN = delta_config({})
POST = dict(company='SAP', title='Backend Developer Intern', country='CN',
            city='上海', id='998877', url='https://example.org/jobs/998877')
DE = dict(POST, country='DE', title='Werkstudent Backend', city='Erlangen',
          id='77777', url='https://example.org/jobs/77777')


def pick(cfg=CN, **changes):
    return core.select({**POST, **changes}, cfg, DAY)


class Delta(unittest.TestCase):
    def test_all_prefectures(self):
        names = ['上海'] + [city for p in ('安徽', '江苏', '浙江') for city in core.REGIONS[p].split()]
        self.assertEqual(len(names), 41)
        for name in names:
            for loc in [name + '市', *core.ALIASES[name]]:
                self.assertIsNotNone(pick(city=loc), loc)
        for loc in ('Hangzhou, Zhejiang, China', 'Hefei', 'Suzhou, Anhui', 'Taicang', '上海浦东新区',
                    'Pudong', 'Kunshan', '义乌', 'Wuhu', 'Minhang', '北京;宁波', 'Jiangsu'):
            self.assertTrue(pick(city=loc), loc)
        for loc in ('北京', '深圳', '武汉', '香港', '中国', 'China', '南京路', 'Shanghai Road, Hong Kong'):
            self.assertIsNone(pick(city=loc), loc)
        self.assertEqual(pick(city='Suzhou, Anhui, China')['city'], '宿州')
        self.assertEqual(pick(city='Taizhou, Zhejiang, China')['city'], '台州')
        self.assertIsNone(pick(city='Beijing;Suzhou', description='实习地点为北京，每周3天'))
        self.assertIsNone(pick(city='Beijing;Suzhou', title='AI 实习生（北京线下实习）'))
        self.assertTrue(pick(city='Beijing;Suzhou', description='工作地点：北京、苏州或远程'))

    def test_positive_evidence(self):
        for org in ('SAP', '博世', 'Siemens', '西门子（中国）有限公司', '采埃孚', '英飞凌', 'BMW Group', 'Aumovio'):
            self.assertTrue(pick(company=org)['german'], org)
        for org in ('Amazon', '微软', '瑞萨电子', 'Apple', 'ASML'):
            self.assertFalse(pick(company=org)['german'])
        self.assertTrue(pick(company='Other', owner='外企'))
        self.assertTrue(pick(company='New company', origin='DE')['german'])
        for org in ('腾讯', 'Syngenta Group', 'Siemens supplier', '外企咨询', 'Unknown'):
            self.assertIsNone(pick(company=org))
        for org in ('梅赛德斯-奔驰', 'Mercedes-Benz', '戴姆勒卡车'):
            self.assertIsNone(pick(company=org, owner='外企'))
        self.assertIsNone(pick(owner='私企背景'))
        self.assertIsNone(pick(delta_config({'CN': {'owners': {'SAP': '国企背景'}}})))
        self.assertTrue(pick(delta_config({'YRD': {'origins': {'Beispiel': 'DE'}}}), company='Beispiel')['german'])

    def test_scopes_and_jobs(self):
        for changes in (dict(title='IT Support Engineer'), dict(title='Senior Cloud Engineer'),
                        dict(title='SAP iXp Intern - HR Talent Program'), dict(title='博士后 AI Research'),
                        dict(title='销售代表 - AI'), dict(active=False), dict(url='https://example.org/jobs'),
                        dict(country='DE'), dict(deadline='2026-12-31')):
            self.assertIsNone(pick(**changes))
        self.assertIsNone(core.select(dict(DE, title='AI Developer Intern'), config('DE', {}), DAY))
        self.assertTrue(core.select(dict(POST, company='腾讯', city='深圳'), config('CN', {}), DAY))
        self.assertTrue(pick(title='AI Agent开发实习生'))
        self.assertTrue(pick(title='Software Engineer (Cloud)'))
        self.assertTrue(pick(title='2027届 数据开发工程师')['pending'])
        self.assertIsNone(pick(title='2026届 数据开发工程师'))

    def test_qualifications(self):
        for desc in ('MS or PhD student in computer science', 'Currently pursuing a Master’s degree',
                     'Pursuing a Bachelor’s or Master’s degree', '在读硕士或博士',
                     'BS/MS/PhD in Computer Science', 'less than 3 years working experience',
                     '0–3 years of experience', '3 years of work experience preferred'):
            self.assertTrue(pick(description=desc), desc)
        for desc in ('3年以上工作经验', '硕士及以上学历（博士优先）', '3 or more years experience building APIs',
                     '3+ years in a software role', '3 years of experience, preferred in automotive',
                     '1-3 年软件编程经验（有 PLC 经验者优先）', 'Master’s degree required'):
            self.assertIsNone(pick(description=desc), desc)
        self.assertIsNone(pick(dict(CN, student=False), description='MS or PhD student in CS'))
        self.assertIsNone(pick(dict(CN, graduation_month='2028-07'), description='预计毕业时间为2026年10月至2027年7月'))
        self.assertIsNone(pick(dict(CN, graduation_month='2028-07'), description='Must be graduating by Jul 2027'))

    def test_availability(self):
        for desc in ('Can commit at least 3 days a week for a minimum of 6 months',
                     'Available 3 or more days per week for a 6-month internship',
                     '能连续实习六个月以上，每周不少于三天的工作量'):
            self.assertEqual(set(pick(description=desc)['pending']), {'每周至少 3 天', '实习至少 6 个月'})
            self.assertIsNone(pick(dict(CN, days_per_week=2), description=desc))
            self.assertFalse(pick(dict(CN, days_per_week=3, months=6), description=desc)['pending'])
        self.assertIsNone(pick(dict(CN, months=3), description='at least six continuous months.'))

    def test_order_and_history(self):
        rows = [dict(POST, company='Amazon', id='7', url='https://example.org/jobs/7'),
                POST, dict(POST, company='思爱普', title=POST['title'] + ' - Shanghai',
                           city='Shanghai', id='8', url='https://example.org/jobs/8')]
        seen = {}
        def select(cfg=CN, history=()):
            return shortlist(rows, cfg, DAY, history, seen, b'key', self.fail)
        self.assertEqual([j['company'] for j in select()], ['SAP','Amazon'])
        self.assertEqual(select(), [])
        seen.clear()
        self.assertEqual([j['company'] for j in select(dict(CN, applied=[{'company':'思爱普'}]))], ['Amazon'])
        seen.clear()
        self.assertEqual([j['company'] for j in select(history=[mail.evidence('Your application', 'SAP', [], [])])], ['Amazon'])
        self.assertNotIn('SAP', json.dumps(seen))

    def test_merged_report(self):
        de = config('DE', {})
        jobs = [core.select(DE, de, DAY), pick(), pick(company='Apple', city='杭州'),
                pick(company='Amazon', description='实习至少6个月')]
        report = notify.digest(jobs, 'DE', DAY, [], 'note', True)
        msg = notify.message(report, 'example@gmail.com')
        self.assertIn('德国与长三角外企', msg['Subject'])
        self.assertIn('3 个匹配 · 1 个待核实', msg['Subject'])
        self.assertEqual([k for k, _ in report['sections']], [
            '德国 · 企业岗位', '长三角 · 德企', '长三角 · 其他外企', '长三角 · 待核实'])
        md, dashboard = render(jobs, dict(de, supplement=CN), DAY, [], 'note')
        self.assertEqual(md.count('[直接申请]'), 4)
        self.assertEqual(dashboard.count('<article '), 4)

    def test_mail_always_has_two_ordered_regions(self):
        de = core.select(DE, config('DE', {}), DAY)
        report = notify.digest([pick(company='Apple'), de, pick(), pick(description='实习至少6个月')],
                               'DE', DAY, [], 'note', True)
        report['sections'].reverse()
        msg = notify.message(report, 'example@gmail.com')
        for mime in ('html', 'plain'):
            body = msg.get_body(mime).get_content()
            top, bottom = body.split('中国岗位（长三角外企）')
            self.assertIn('德国岗位', top)
            self.assertIn('1 个匹配 · 0 个待核实', top)
            self.assertIn(DE['url'], top)
            self.assertNotIn(POST['url'], top)
            self.assertIn('2 个匹配 · 1 个待核实', bottom)
            self.assertNotIn(DE['url'], bottom)
            self.assertLess(bottom.index('SAP'), bottom.index('Apple'))
            self.assertEqual(body.count('https://'), 4)
        self.assertIn('<hr ', msg.get_body('html').get_content())

    def test_empty_and_failed_regions(self):
        for jobs, errors in [([], []), ([pick()], ['German <feed>']), ([], ['长三角 · Chinese feed']),
                             ([], ['Gmail read'])]:
            msg = notify.message(notify.digest(jobs, 'DE', DAY, errors, 'note', True), 'example@gmail.com')
            for mime in ('plain', 'html'):
                top, bottom = msg.get_body(mime).get_content().split('中国岗位（长三角外企）')
                self.assertIn('德国岗位', top)
                self.assertNotIn('Chinese feed', top)
                self.assertNotIn('German', bottom)
                self.assertEqual('今天没有' in top, not errors or errors[0].startswith('长三角'))
                self.assertEqual('今天没有' in bottom, not errors)
                if jobs:
                    self.assertIn(POST['url'], bottom)
                    self.assertIn('German', top)
                    self.assertNotIn('Chinese feed', bottom)
                if errors == ['Gmail read']:
                    self.assertEqual((top + bottom).count('Gmail read'), 1)
            self.assertNotIn('<feed>', msg.get_body('html').get_content())

    def test_recover_sent_links_without_blocking_promotions_or_repeat(self):
        pending = dict(POST, description='实习至少6个月', url='https://example.org/jobs/软件(1)')
        de = core.select(DE, config('DE', {}), DAY)
        report = notify.digest([de, pick(**pending)], 'DE', DAY, [], 'note', True)
        msg = notify.message(report, 'example@gmail.com')
        subject, _, lines = mail.parse(msg.as_bytes())
        delivered = {}
        for labels in (['INBOX'], ['DRAFT']):
            mail.remember_digest(delivered, subject, lines, labels)
        self.assertFalse(delivered)
        mail.remember_digest(delivered, subject + ' · 合并补发', lines, ['SENT'])
        self.assertEqual(delivered, {DE['url']: 2, notify.job_link(pending['url']): 1})
        def replay(job, cfg=CN, repeat=False):
            return shortlist([job], cfg, DAY, [], {}, b'', self.fail, repeat, delivered)
        self.assertFalse(replay(DE, config('DE', {})))
        self.assertFalse(replay(pending))
        self.assertTrue(replay(pending, repeat=True))
        self.assertTrue(replay(dict(pending, description='')))
        self.assertTrue(replay(POST))

    def test_sent_copy_from_both_mail_adapters(self):
        msg = notify.message(notify.digest([pick()], 'DE', DAY, [], 'note', True), 'example@gmail.com')
        raw = msg.as_bytes()
        now = int(time.time())
        cfg = config('DE', {})
        delivered = {}
        client = MagicMock()
        client.select.return_value = ('OK', [])
        with patch.object(inbox.imaplib, 'IMAP4_SSL') as connect, \
                patch.object(inbox, 'folders', return_value={b'\\All': 'all', b'\\Drafts':'drafts', b'\\Sent':'sent'}), \
                patch.object(inbox, 'search', return_value=[b'1']), \
                patch.object(inbox, 'candidates', return_value=[b'1']), \
                patch.object(inbox, 'read_batch', return_value=[(b'ID', now, b'', raw)]):
            connect.return_value.__enter__.return_value = client
            result = inbox.scan(('user', 'test', True), cfg, now-1, now+1, self.fail, delivered)
            self.assertEqual(result, ([], []))
            self.assertEqual(delivered, {POST['url']: 2})
        delivered.clear()
        row = dict(internalDate=now*1000, raw=base64.urlsafe_b64encode(raw).decode(), labelIds=['SENT'])
        with patch.object(mail, 'ids', return_value=['id']), \
                patch.object(mail, 'google', side_effect=[{'access_token':'x'}, row]):
            creds = dict(client_id='', client_secret='', refresh_token='')
            result = mail.scan(creds, cfg, now-1, now+1, self.fail, delivered)
            self.assertEqual(result, ([], []))
            self.assertEqual(delivered, {POST['url']: 2})

    def test_two_markets_one_mail_scan(self):
        lines = ['https://linkedin.com/jobs/view/123456', 'Backend Developer Intern', 'SAP · Shanghai',
                 'https://linkedin.com/jobs/view/998877', 'Werkstudent Cloud', 'Test GmbH · Erlangen',
                 'https://linkedin.com/jobs/view/112233', 'AI算法实习生', '新示例有限公司 · 杭州 · 德企']
        rows = list(mail.alerts(lines, dict(config('DE', {}), supplement=CN)))
        de = [j for j in rows if j['country'] == 'DE']
        cn = [j for j in rows if j['country'] == 'CN']
        self.assertEqual(len(de), 1)
        self.assertEqual(len(cn), 2)
        self.assertTrue(all(core.select(j, CN, DAY)['german'] for j in cn))

    @patch('seeker.notify.deliver')
    @patch('seeker.inbox.scan', return_value=([], []))
    def test_single_delivery_and_state(self, scan, deliver):
        def collect(cfg, warn):
            return [POST] if cfg.get('yrd') else [DE]
        with tempfile.TemporaryDirectory() as root, chdir(root), patch.dict(os.environ, {
            'JOB_MAIL':'example@gmail.com\nabcd efgh ijkl mnop\nSCAN', 'GITHUB_ACTIONS':'true',
            'GITHUB_OUTPUT':'out','GITHUB_STEP_SUMMARY':'summary','REPORT_PASSWORD':'',
            'GMAIL_OAUTH':'','JOB_CONFIG':'','REPEAT':'false'}), patch('seeker.sources.collect', collect), \
                patch('sys.argv', ['seeker', '--market', 'DE', '--yrd', '--date', str(DAY)]):
            self.assertEqual(run(), 0)
            with redirect_stdout(StringIO()):
                notify.run()
                notify.run()
            self.assertEqual(deliver.call_count, 1)
            self.assertEqual(scan.call_count, 1)
            self.assertEqual(len(deliver.call_args.args[0]['sections']), 2)
            self.assertFalse(Path('state/CN.sent').exists())
            self.assertNotIn('SAP', Path('summary').read_text())
            self.assertNotIn('上海', Path('state/DE.json').read_text())
            self.assertEqual(run(), 0)
            self.assertFalse(json.loads(notify.OUTBOX.read_text())['sections'])

    def test_source_data(self):
        rows = [{'id':'xyz','name':'AI Developer Intern','experienceLevel':{'id':'internship'},
                 'location':{'country':'cn','city':'Shanghai'},'company':{'name':'SAP IT Business Systeme'}}]
        details = {'active':True,'applyUrl':POST['url'], 'jobAd':{'sections':{
                  'jobDescription':{'text':'<p>Commit at least six continuous months</p>'}}}}
        with patch.object(sources, 'get', side_effect=[json.dumps({'content':rows,'totalFound':1}),json.dumps(details)]):
            cfg = dict(CN, sources=['smart:SAPITBusinessSysteme'])
            raw = list(sources.collect(cfg, self.fail))[0]
            job = core.select(raw, cfg, DAY)
            self.assertEqual(job['url'], POST['url'])
            self.assertEqual(job['pending'], ['实习至少 6 个月'])
            self.assertTrue(job['german'])

    def test_multiple_siemens_locations(self):
        card = '<article><a href="https://jobs.siemens.com/en_US/externaljobs/JobDetail/12345">AI 实习生</a>Multiple Locations</article>'
        detail = ('<ul class="list list--locations"><li>Shanghai - Shanghai Shi - China</li><li>Munich - BY - Germany</li></ul>'
                  '<a href="https://jobs.siemens.com/en_US/externaljobs/ApplicationMethods?folderId=12345">Apply</a>')
        with patch.object(sources, 'get', side_effect=[card, detail]):
            rows = list(sources.collect(dict(CN, sources=['siemens']), self.fail))
            self.assertEqual(rows[0]['city'], 'Shanghai')

    def test_secondary_failure_keeps_german_jobs(self):
        def collect(cfg, warn):
            if cfg.get('yrd'):
                raise ConnectionError('PRIVATE')
            yield DE
        with tempfile.TemporaryDirectory() as root, chdir(root), patch.dict(os.environ, {
            'JOB_MAIL':'example@gmail.com\nabcd efgh ijkl mnop', 'GITHUB_ACTIONS':'true',
            'GITHUB_OUTPUT':'out', 'GITHUB_STEP_SUMMARY':'summary', 'REPORT_PASSWORD':'',
            'GMAIL_OAUTH':'','JOB_CONFIG':''}), patch('seeker.sources.collect', collect), \
                patch('sys.argv', ['seeker', '--market', 'DE', '--yrd', '--date', str(DAY)]):
            self.assertEqual(run(), 0)
            report = json.loads(notify.OUTBOX.read_text())
            self.assertIn('长三角', report['warnings'][0])
            self.assertNotIn('PRIVATE', str(report))
            self.assertEqual(report['sections'][0][1][0][1], DE['url'])
