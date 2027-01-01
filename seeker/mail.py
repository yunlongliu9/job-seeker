"""Read-only Google REST client and pure alert/application parsers."""
import base64
import concurrent.futures
import json
import re
import time
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener, Request

from . import yrd
from .core import company_key, direct, match, norm, title_key, contains, TECH

ROOT = 'https://gmail.googleapis.com/gmail/v1/users/me/messages'
APPLICATION = (r'ihre[rn]? bewerbung|deine[rn]? bewerbung|eingangsbestätigung|bewerbung (als|um|für)|'
               r'absage|vorstellungsgespräch|your application|application (received|for|to|submitted)|'
               r'applied to|interview invitation|thank you for applying|bewerbungseingang|投递成功|申请成功|面试邀请|简历已投递|未通过|感谢您的申请|有关近期申请|感谢您申请')
HISTORY = ('{in:sent in:drafts subject:Bewerbung subject:Bewerbungseingang subject:Absage '
           'subject:Eingangsbestätigung subject:Vorstellungsgespräch subject:application '
           'subject:interview subject:applied subject:applying subject:投递 subject:申请 subject:面试}')
HOSTS = ('linkedin.com', 'indeed.com', 'indeed.de', 'xing.com', 'stepstone.de', 'smartrecruiters.com',
         'greenhouse.io', 'myworkdayjobs.com', 'successfactors.eu', 'jobs.personio.de',
         'softgarden.io', 'jobs.lever.co', 'jobs.ashbyhq.com', 'jobs.siemens.com', 'jobs.fau.de',
         'careers.tencent.com', 'chinahr.com', 'zhipin.com', '51job.com', 'zhaopin.com')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def google(url, token=None, fields=None):
    data = urlencode(fields).encode() if fields else None
    headers = {'Authorization': 'Bearer ' + token} if token else {}
    for delay in (0, 1, 4):
        time.sleep(delay)
        try:
            with build_opener(NoRedirect).open(Request(url, data, headers), timeout=25) as r:
                return json.load(r)
        except HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or delay == 4:
                raise
        except (URLError, TimeoutError):
            if delay == 4:
                raise


def ids(query, token):
    page = ''
    visited = set()
    while True:
        params = dict(q=query, maxResults=500, pageToken=page) if page else dict(q=query, maxResults=500)
        response = google(ROOT + '?' + urlencode(params), token)
        yield from (row['id'] for row in response.get('messages', []))
        page = response.get('nextPageToken')
        if not page:
            return
        if page in visited:
            raise ValueError('repeated page')
        visited.add(page)


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('style', 'script', 'head'):
            self.skip += 1
        if tag == 'a' and not self.skip:
            self.lines.append(dict(attrs).get('href') or '')

    def handle_endtag(self, tag):
        if tag in ('style', 'script', 'head'):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip:
            self.lines.extend(' '.join(t.split()) for t in data.splitlines() if t.strip())


def parse(raw):
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    lines = []
    for part in msg.walk():
        if part.get_content_type() not in ('text/plain', 'text/html') or part.get_filename():
            continue
        data = part.get_content()
        if part.get_content_type() == 'text/html':
            parser = Text()
            parser.feed(data)
            lines.extend(parser.lines)
        else:
            lines.extend(s.strip() for s in data.splitlines() if s.strip())
    return str(msg.get('subject', '')), str(msg.get('from', '')), lines


def job_url(url, extra):
    """No requests to mail links. Accept known job routes or explicitly configured ATS hosts."""
    url = direct(url)
    if not url:
        return ''
    p = urlsplit(url)
    host = p.hostname
    if not any(host == h or host.endswith('.' + h) for h in HOSTS + tuple(extra)):
        return ''
    if host.endswith('linkedin.com'):
        m = re.search(r'/jobs/view/(?:[^/]*-)?(\d{5,})', p.path)
        return 'https://www.linkedin.com/jobs/view/' + m[1] + '/' if m else ''
    if '.indeed.' in '.' + host:
        jk = parse_qs(p.query).get('jk', [''])[0]
        return f'https://{host}/viewjob?jk={jk}' if re.fullmatch('[a-zA-Z0-9]+', jk) else ''
    if not match(r'job|position|stellen|careers|vacanc|posting|offer|/detail/|/apply|career_job_req_id|/[^/]+\d{5}', p.path + '?' + p.query):
        return ''
    if not match(r'\d{3}|[0-9a-f]{8}-|/jobs?/[^/]{8,}|/offer/[^/]{8,}', p.path + '?' + p.query):
        return ''
    return url


def alerts(lines, cfg):
    yield from market_alerts(lines, cfg)
    if cfg.get('supplement'):
        yield from market_alerts(lines, cfg['supplement'])


def market_alerts(lines, cfg):
    cities = cfg.get('mail_cities', []) + cfg.get('priority', []) + cfg.get('areas', [])
    extra = cfg.get('mail_hosts', [])
    if cfg.get('yrd'):
        extra = extra + ['jobs.apple.com', 'amazon.jobs', 'jobs.sap.com', 'apply.careers.microsoft.com',
                         'jobs.bmwgroup.com', 'jobs.volkswagen-group.com', 'jobs.infineon.com',
                         'careers.abb', 'jobs.51job.com', 'shixiseng.com', 'liepin.com', 'jobs.nvidia.com']
        extra += [site[3:] for site in cfg['sites'] if site.startswith('sf:')]
    for i, line in enumerate(lines):
        for link in re.findall(r'https://[^\s<>"]+', line):
            url = job_url(link.rstrip(').,]'), extra)
            if not url:
                continue
            context = []
            inline = line.replace(link, '').strip(' -:<>')
            if inline:
                context.append(inline)
            for s in lines[i + 1:i + 10]:
                if s.startswith('https://'):
                    if job_url(s, extra) not in ('', url) and context:
                        break
                elif len(s) < 280:
                    context.append(s)
            if cfg.get('yrd'):
                title = next((s for s in context[:3] if yrd.technical(s, cfg)
                              and yrd.key(s) not in cfg['directory']), '')
            else:
                title = next((s for s in context[:3] if match(r'werkstud|working.student|hiwi|hilfskraft|' + TECH, s)), '')
            if not title:
                title = next((s for s in reversed(lines[max(0, i - 3):i])
                              if not s.startswith('http') and match('werkstud|working.student|hilfskraft|校招|实习', s)), '')
            if not title:
                continue
            attrs = [s for s in context if s != title]
            pieces = [p.strip() for s in attrs[:5] for p in re.split(r'\s+[·•|–-]\s+|\s*·\s*', s)]
            if cfg.get('yrd'):
                # Preserve the original location when two cities share their romanization.
                city = next((p for p in pieces if any(contains(c, p) for c in cities)), '')
                if not city:
                    continue
                company = next((p for p in pieces if yrd.key(p) in cfg['directory']), '')
                info = {}
                # Only trust an explicit company-type field in the same card.
                tags = {p.strip('[]【】()（） ') for p in pieces}
                if not company and tags & {'外商独资', '外企', '外资企业', '德企', '德国独资', '德资企业'}:
                    company = next((p for p in pieces if p.endswith(('有限公司', '公司', 'GmbH', 'Inc.', 'Ltd.'))), '')
                    info['owner'] = '外企'
                    if tags & {'德企', '德国独资', '德资企业'}:
                        info['origin'] = 'DE'
                if company:
                    yield dict(company=company, title=title, city=city, country='CN',
                               url=url, source='mail', checks=['核对提醒原文与入口'], **info)
                continue
            city = next((c for c in cities if any(contains(c, s) for s in pieces + [title])), '')
            company = next((p for p in pieces if 1 < len(p) < 100 and not any(contains(c, p) for c in cities)
                            and not match('bewerben|apply|remote|promoted|ago|vor \\d|hybrid|anschauen|details', p)), '')
            if city and company:
                yield dict(company=company, title=title, city=city, country=cfg['country'],
                           url=url, source='mail', checks=['核对提醒原文与入口'])


def remember_digest(delivered, subject, lines, labels):
    """Recover displayed links from our sent copy, independently of applications."""
    if (delivered is None or 'SENT' not in labels or
            not subject.startswith('[Job Seeker] 德国与长三角外企岗位 · ')):
        return
    status = 0
    for line in lines:
        if line == '待核实':
            status = 1
        elif line in ('企业岗位', '科研岗位', '德企', '其他外企'):
            status = 2
        elif status and line.startswith('https://') and (url := direct(line)):
            # A role can appear in both MIME parts or be confirmed in a later digest.
            delivered[url] = max(delivered.get(url, 0), status)


def evidence(subject, sender, lines, labels):
    if subject.startswith('[Job Seeker]'):
        return
    sample = ' '.join(lines)[:3500]
    if not (match(APPLICATION, subject + ' ' + sample[:450]) or
            (set(labels) & {'SENT', 'DRAFT'} and match('bewerbung|application|申请|投递', subject))):
        return
    if match(r'job alert|jobalarm|jobempfehlung|stellenangebote|jobs für dich|职位推荐', subject):
        return
    return (norm(subject + ' ' + sender + ' ' + sample),
            title_key(subject + ' ' + sample), subject + ' ' + sample[:700] + ' ' + sender)


def applied(j, records):
    org, title = company_key(j['company']), title_key(j['title'])
    aliases = [company_key(s) for s in j.get('aliases', [j['company']])]
    if org == 'siemens':
        aliases.append('西门子')
    for body, titles, short in records:
        if not any(alias and alias in body for alias in aliases):
            continue
        if j.get('region') == 'YRD' and len(org) <= 3:
            # 'SAP' can span two unrelated words once whitespace is stripped.
            if not any(re.search(r'(?<![a-z])' + re.escape(alias) + r'(?![a-z])', short, re.I)
                       for alias in aliases) and not re.search(re.escape(org) + r'(?:com|de|cn)', body):
                continue
        if title in titles or (j.get('id') and len(str(j['id'])) >= 4 and str(j['id']) in body):
            return True
        # A receipt without an identifiable position blocks the entire company.
        if not match(r'(?:werkstudent(?:in)?|working student|engineer|entwickler|developer|实习生|工程师)\s*[^\n]{2,}|'
                     r'(job.id|referenz|req.id|岗位编号)\s*[:#-]?\s*\d{4,}', short):
            return True
    return False


def scan(credentials, cfg, start, end, warn, delivered=None):
    token = google('https://oauth2.googleapis.com/token', fields={
        k: credentials[k] for k in ('client_id', 'client_secret', 'refresh_token')
    } | {'grant_type': 'refresh_token'})['access_token']
    now = max(end, int(time.time()))
    since = now - 60 * 86400
    messages = set()
    for q in (f'after:{start-1} before:{end}', f'after:{since-1} ' + HISTORY):
        try:
            messages.update(ids(q, token))
        except Exception as exc:
            warn('Gmail search', type(exc).__name__)

    def read(mid):
        try:
            row = google(ROOT + '/' + mid + '?format=raw', token)
            when = int(row['internalDate'])
            subject, sender, lines = parse(base64.urlsafe_b64decode(row['raw'] + '==='))
            labels = row.get('labelIds', [])
            if subject.startswith('[Job Seeker]'):
                prior = (subject, lines, labels) if when >= since * 1000 else None
                return [], None, prior
            record = evidence(subject, sender, lines, labels) if when >= since * 1000 else None
            if record or not (start * 1000 <= when < end * 1000):
                return [], record, None
            return list(alerts(lines, cfg)), None, None
        except Exception as exc:
            warn('Gmail read', type(exc).__name__)
            return [], None, None

    jobs, history = [], []
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        for batch, record, prior in pool.map(read, messages):
            jobs.extend(batch)
            if record:
                history.append(record)
            if prior:
                remember_digest(delivered, *prior)
    return jobs, history
