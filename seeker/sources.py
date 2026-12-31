"""Public listings. No credentials in this module. Each iterator can fail independently."""
import concurrent.futures
import html
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen

from .core import TECH, LOCAL, ALIASES, contains, kind, in_area, match, minimums


def get(url):
    for delay in (0, 1, 3):
        time.sleep(delay)
        try:
            with urlopen(Request(url, headers={'User-Agent': 'JobSeeker/1.0 (daily public listings)'}),
                         timeout=18) as response:
                data = response.read(24_000_001)
                if len(data) > 24_000_000:
                    raise ValueError('oversize')
                return data.decode('utf-8-sig')
        except HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or delay == 3:
                raise
        except (URLError, TimeoutError):
            if delay == 3:
                raise


def clean(text):
    return html.unescape(re.sub(r'<[^>]+>', ' ', html.unescape(text or ''))).strip()


def pages(fetch, start=0, step=None):
    seen = set()
    offset = start
    while True:
        rows, total = fetch(offset)
        if not rows and len(seen) < total:
            raise ValueError('incomplete page')
        before = len(seen)
        for row in rows:
            key = row.get('id') or row['PostId']
            if key not in seen:
                yield row
                seen.add(key)
        if (offset + len(rows) if step is None else len(seen)) >= total:
            return
        if before == len(seen):
            raise ValueError('repeated page')
        offset += step or len(rows)


def siemens(cfg):
    url = 'https://jobs.siemens.com/en_US/externaljobs/SearchJobs/werkstudent'
    visited = set()
    while url:
        if url in visited or not url.startswith('https://jobs.siemens.com/'):
            raise ValueError('pagination')
        visited.add(url)
        body = get(url)
        cards = re.findall(r'<article\b.*?</article>', body, re.S | re.I)
        if not cards:
            if match('no jobs found|no results found', body):
                return
            raise ValueError('no listings markup')
        for card in cards:
            link = re.search(r'<a[^>]+href="([^"]+/JobDetail/(\d+)[^"]*)"[^>]*>(.*?)</a>', card, re.S)
            cities = re.findall(r'class="list-item-jobCity"[^>]*>(.*?)</span>', card)
            if not link or not cities:
                raise ValueError('card')
            if 'Germany' in card or 'Deutschland' in card:
                href = html.unescape(link[1])
                if not href.startswith('https://jobs.siemens.com/'):
                    continue
                title, city = clean(link[3]), ';'.join(map(clean, cities))
                if relevant(title, city, cfg) and kind(title) in cfg['kinds']:
                    yield dict(company='Siemens', title=title, id=link[2], city=city,
                               country='DE', url=href, detail=href)
        links = re.findall(r'<a\b[^>]*href="([^"]+folderOffset=\d+[^"]*)"[^>]*>(.*?)</a>', body, re.S)
        url = next((urljoin(url, html.unescape(href)) for href, label in links
                    if clean(label).lower().startswith('next')), '')
        if url:
            time.sleep(.35)


def relevant(title, city, cfg):
    areas = cfg.get('priority', []) + cfg.get('areas', [])
    return ((not areas or any(in_area(a, city, cfg) for a in areas)) and
            (match(TECH + '|' + LOCAL, title) or any(k.lower() in title.lower() for k in cfg.get('keywords', []))))


def smart(cfg, company='BoschGroup'):
    country = cfg['country']
    base = 'https://api.smartrecruiters.com/v1/companies/' + company + '/postings'

    def fetch(offset):
        args = {'country': country.lower(), 'limit': 100, 'offset': offset}
        if country == 'DE':
            args['q'] = 'Werkstudent'
        d = json.loads(get(base + '?' + urlencode(args)))
        return d['content'], d['totalFound']

    for row in pages(fetch):
        loc = row['location']
        city = loc.get('fullLocation') or loc.get('city') or ''
        if loc.get('country', '').upper() != country or not relevant(row['name'], city, cfg):
            continue
        yield dict(company=row['company']['name'], title=row['name'], city=city, country=country,
                   id=row['id'], url='https://jobs.smartrecruiters.com/' + company + '/' + row['id'],
                   detail=base + '/' + row['id'], remote=True if loc.get('hybrid') or loc.get('remote') else None)


def greenhouse(cfg, token, company):
    base = 'https://boards-api.greenhouse.io/v1/boards/' + token + '/jobs'
    for row in json.loads(get(base))['jobs']:
        city = row['location']['name']
        if cfg['country'] == 'CN':
            places = [loc for loc in city.split(';') if
                      (match(r'\b(China|PRC)\b|中国', loc) or
                       any(contains(c, loc) for c in ALIASES if match('[一-鿿]', c)))]
            if not places:
                continue
            city = ';'.join(places)
        elif cfg['country'] == 'DE':
            if kind(row['title']) not in cfg['kinds']:
                continue
            if not match('Germany|Deutschland', city) and not any(
                    in_area(x, city, cfg) for x in cfg.get('areas', []) + cfg.get('priority', [])):
                continue
        elif not cfg.get('country_name') or not match(re.escape(cfg['country_name']), city):
            continue
        if relevant(row['title'], city, cfg):
            yield dict(company=company, title=row['title'], id=str(row['id']), city=city,
                       url=row['absolute_url'], country=cfg['country'], detail=base + '/' + str(row['id']))


def tencent(cfg):
    base = 'https://careers.tencent.com/tencentcareer/api/post/'

    def fetch(index):
        data = json.loads(get(base + f'Query?language=zh-cn&pageIndex={index}&pageSize=200&categoryId=40001001'))['Data']
        return data['Posts'], data['Count']

    for row in pages(fetch, 1, 1):
        if not row.get('IsValid', True) or row.get('CountryName') != '中国':
            continue
        name, city = row['RecruitPostName'], row['LocationName']
        years = row.get('RequireWorkYearsName') or ''
        if not relevant(name, city, cfg) or minimums(years).get('years', 0) > cfg.get('years', 100):
            continue
        post = str(row['PostId'])
        yield dict(company='腾讯', title=name, id=post, city=city, country='CN',
                   url='https://careers.tencent.com/jobdesc.html?postId=' + post,
                   description=years, detail=base + 'ByPostId?postId=' + post + '&language=zh-cn')


def initial(url):
    return json.JSONDecoder().raw_decode(get(url).split('window.__INITIAL_STATE__=', 1)[1].lstrip())[0]


def chinahr(cfg):
    # The server-rendered front page is a sample, not the entire listing database.
    for row in initial('https://www.chinahr.com/job')['Job']['data']:
        if not relevant(row['jobName'], '', {**cfg, 'priority': [], 'areas': []}):
            continue
        url = 'https://www.chinahr.com/detail/' + row['jobId']
        yield dict(company=row['comName'], title=row['jobName'], city=row['workPlace'],
                   country='CN', id=row['jobId'], url=url, detail=url)


def enrich(j):
    url = j.pop('detail')
    if url.startswith('https://jobs.siemens.com/'):
        body = get(url)
        link = re.search(r'href="(https://jobs\.siemens\.com/[^"]*/ApplicationMethods\?folderId=(\d+))"', body)
        if link and link[2] == j['id']:
            j['url'] = link[1]
        elif match('no longer available|position has been filled|nicht mehr verfügbar', body):
            j['active'] = False
        else:
            j['checks'] = ['请核对申请入口']
        if 'Office/Site only' in body:
            j['remote'] = False
        return
    if 'www.chinahr.com/' in url:
        detail = initial(url)['PositionDetail']['dataDetail']
        info = detail['jobInfo']
        j['active'] = info['jobStatus'] == 1
        j['city'] = ';'.join(a.get('address', '') for a in info['workPlaces']) or info['workCity']
        j['description'] = info['workExp'] + '经验。' + clean(info['jobDesc'])
        if info['degree'] in ('本科', '大专', '硕士', '博士'):
            j['requires'] = {'degree': info['degree']}
        return
    d = json.loads(get(url))
    if 'smartrecruiters.com/' in url:
        j['active'] = d.get('active', True)
        j['url'] = d.get('applyUrl') or d['postingUrl']
        j['description'] = clean(d['jobAd']['sections'].get('qualifications', {}).get('text', ''))
    elif 'tencent.com/' in url:
        j['description'] += '。' + clean(d['Data']['Requirement'])
    else:
        j['description'] = clean(d['content'])


def collect(cfg, warn):
    def read(name):
        try:
            if name.startswith('greenhouse:'):
                it = greenhouse(cfg, *name.split(':', 2)[1:])
            elif name.startswith('smart:'):
                it = smart(cfg, name.split(':', 1)[1])
            else:
                it = {'siemens': siemens, 'bosch': smart, 'tencent': tencent, 'chinahr': chinahr}[name](cfg)
            for row in it:
                yield dict(row, source=name)
        except Exception as exc:
            warn(name.split(':')[0], type(exc).__name__)

    def expand(j):
        if 'detail' in j:
            try:
                enrich(j)
            except Exception as exc:
                if isinstance(exc, HTTPError) and exc.code in (404, 410):
                    return
                warn(j['source'].split(':')[0], type(exc).__name__)
                j['checks'] = ['详情无法核实']
        return j

    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        batches = list(pool.map(lambda n: list(read(n)), cfg['sources']))
        for row in pool.map(expand, (j for batch in batches for j in batch)):
            if row:
                yield row
