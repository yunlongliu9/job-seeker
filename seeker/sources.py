"""Public listings. No credentials in this module. Each iterator can fail independently."""
import concurrent.futures
import html
import json
import re
import time
import threading
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen

from . import yrd
from .core import TECH, LOCAL, ALIASES, contains, kind, in_area, match, minimums


_request = threading.local()


def set_deadline(deadline):
    _request.deadline = deadline


def get(url):
    for delay in (0, 1, 3):
        left = getattr(_request, 'deadline', float('inf')) - time.monotonic() - delay
        if left <= 0:
            raise TimeoutError('feed time budget')
        time.sleep(delay)
        try:
            with urlopen(Request(url, headers={'User-Agent': 'JobSeeker/1.0 (daily public listings)'}),
                         timeout=min(18, left)) as response:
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
    cn = cfg['country'] == 'CN'
    url = 'https://jobs.siemens.com/en_US/externaljobs/SearchJobs/' + ('China' if cn else 'werkstudent')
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
            if not link:
                raise ValueError('card')
            multi = not cities and 'Multiple Locations' in card
            if not cities and not multi:
                raise ValueError('card')
            if multi:
                title, href = clean(link[3]), html.unescape(link[1])
                interesting = (yrd.technical(title, cfg) if cfg.get('yrd') else
                               relevant(title, '', {**cfg, 'priority': [], 'areas': []}))
                if interesting and kind(title) in cfg['kinds'] and href.startswith('https://jobs.siemens.com/'):
                    yield dict(company='Siemens', title=title, id=link[2], city='', country=cfg['country'],
                               url=href, detail=href)
                continue
            if cn:
                # Match cities to their country on multi-location requisitions.
                locations = re.findall(r'<span class="list-item-location">(.*?)class="list-item-jobCountry">([^<]+)', card, re.S)
                cities = [c[1] for place, country in locations if country.strip() == 'China'
                          if (c := re.search(r'class="list-item-jobCity"[^>]*>(.*?)</span>', place))]
            if cities and (cn or 'Germany' in card or 'Deutschland' in card):
                href = html.unescape(link[1])
                if not href.startswith('https://jobs.siemens.com/'):
                    continue
                title, city = clean(link[3]), ';'.join(map(clean, cities))
                if relevant(title, city, cfg) and kind(title) in cfg['kinds']:
                    yield dict(company='Siemens', title=title, id=link[2], city=city,
                               country=cfg['country'], url=href, detail=href)
        links = re.findall(r'<a\b[^>]*href="([^"]+folderOffset=\d+[^"]*)"[^>]*>(.*?)</a>', body, re.S)
        url = next((urljoin(url, html.unescape(href)) for href, label in links
                    if clean(label).lower().startswith('next')), '')
        if url:
            time.sleep(.35)


def relevant(title, city, cfg):
    areas = cfg.get('priority', []) + cfg.get('areas', [])
    if cfg.get('yrd'):
        return yrd.technical(title, cfg) and any(in_area(a, city, cfg) for a in areas)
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
        level = (row.get('experienceLevel') or {}).get('id')
        if cfg.get('yrd') and cfg.get('entry_level') and level in ('mid_senior_level', 'director', 'executive') and kind(row['name']) == 'regular':
            continue
        yield dict(company=row['company']['name'], title=row['name'], city=city, country=country,
                   kind='intern' if level == 'internship' and country == 'CN' else None,
                   id=row['id'], url='https://jobs.smartrecruiters.com/' + company + '/' + row['id'],
                   detail=base + '/' + row['id'], remote=True if loc.get('hybrid') or loc.get('remote') else None)


def greenhouse(cfg, token, company):
    base = 'https://boards-api.greenhouse.io/v1/boards/' + token + '/jobs'
    for row in json.loads(get(base))['jobs']:
        city = row['location']['name']
        if cfg.get('yrd'):
            if not yrd.technical(row['title'], cfg):
                continue
            city = ';'.join(loc.strip() for loc in re.split(r';|, | or | / ', city)
                            if any(in_area(a, loc, cfg) for a in cfg['areas']))
            if not city:
                continue
        elif cfg['country'] == 'CN':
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
        if 'city' in j and not j['city']:
            group = re.search(r'<ul[^>]*list--locations[^>]*>(.*?)</ul>', body, re.S)
            if group:
                suffix = 'China' if j['country'] == 'CN' else 'Germany'
                locations = (clean(t).split(' - ') for t in re.findall(r'<li[^>]*>(.*?)</li>', group[1], re.S))
                j['city'] = ';'.join(t[0] for t in locations if t[-1].strip() == suffix)
        if j.get('country') == 'CN':
            j['description'] = visible_text(body)
            if match('Experience level (?:Experienced|Mid-level) Professional', ' '.join(j['description'].split())):
                j['experienced'] = True
        if 'Office/Site only' in body:
            j['remote'] = False
        return
    if url.startswith('https://jobs.apple.com/'):
        data = apple_data(get(url))['jobDetails']['jobsData']
        if data['jobNumber'] != j['id']:
            raise ValueError('unexpected job')
        j['description'] = data.get('minimumQualifications') or data['description']
        return
    if j.get('source', '').startswith('sf:'):
        body = get(url)
        text = visible_text(body)
        if match('position has been filled|job is no longer available|position has been closed', text):
            j['active'] = False
        elif 'jobdescription' in body or 'itemprop="description"' in body:
            j['description'] = text
        else:
            raise ValueError('job details missing')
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
        parts = d['jobAd']['sections']
        fields = ['qualifications', 'jobDescription'] if j['country'] == 'CN' else ['qualifications']
        j['description'] = '\n'.join(visible_text((parts.get(k) or {}).get('text', '')) for k in fields)
        if not j['description'].strip() and j['country'] == 'CN':
            j['checks'] = ['请核对任职要求']
    elif 'tencent.com/' in url:
        j['description'] += '。' + clean(d['Data']['Requirement'])
    else:
        j['description'] = clean(d['content'])


def collect(cfg, warn):
    def read(name):
        try:
            if name.startswith('greenhouse:'):
                it = greenhouse(cfg, *name.split(':', 2)[1:])
            elif name.startswith('sf:'):
                it = successfactors(cfg, name.split(':', 1)[1])
            elif name.startswith('smart:'):
                it = smart(cfg, name.split(':', 1)[1])
            else:
                it = {'apple': apple, 'amazon': amazon, 'siemens': siemens, 'bosch': smart, 'tencent': tencent, 'chinahr': chinahr}[name](cfg)
            for row in it:
                if name in cfg.get('sites', {}):
                    row['company'], row['origin'] = cfg['sites'][name]
                    row['owner'] = '外企'
                yield dict(row, source=name)
        except Exception as exc:
            warn(cfg.get('sites', {}).get(name, [name.split(':')[0]])[0], type(exc).__name__)

    def expand(j):
        if 'detail' in j:
            try:
                enrich(j)
            except Exception as exc:
                if isinstance(exc, HTTPError) and exc.code in (404, 410):
                    return
                warn(j['company'] if cfg.get('yrd') else j['source'].split(':')[0], type(exc).__name__)
                j['checks'] = ['详情无法核实']
        return j

    deadline = time.monotonic() + 300 if cfg.get('yrd') else float('inf')
    with concurrent.futures.ThreadPoolExecutor(5, initializer=set_deadline, initargs=(deadline,)) as pool:
        listings = [pool.submit(lambda n: list(read(n)), n) for n in cfg['sources']]
        details = []
        for batch in concurrent.futures.as_completed(listings):
            details.extend(pool.submit(expand, j) for j in batch.result())
        for result in details:
            row = result.result()
            if row:
                yield row


def visible_text(body):
    body = re.sub(r'<(script|style)\b[^>]*>.*?</\1>', '', body, flags=re.I | re.S)
    body = re.sub(r'<(?:br\b[^>]*|/li|/p|/div)>', '\n', body, flags=re.I)
    return '\n'.join(' '.join(t.split()) for t in clean(body).splitlines() if t.strip())


def successfactors(cfg, host):
    """Read both the row and tile variants of public SuccessFactors sites."""
    if not re.fullmatch(r'[a-z0-9.-]+', host):
        raise ValueError('invalid site')
    base = f'https://{host}/search/?q=&locationsearch=China'
    offset, seen = 0, set()
    while True:
        body = get(base + (f'&startrow={offset}' if offset else ''))
        if match('there are currently no open positions matching', body):
            return
        cards = re.findall(r'<tr class="data-row[^"]*"[^>]*>(.*?)</tr>', body, re.S)
        if not cards:
            cards = re.split(r'<li class="job-tile\s', body)[1:]
        before = len(seen)
        for card in cards:
            a = re.search(r'<a\b[^>]*href="(/[^"]*?job/[^"]+?/(\d+)/)"[^>]*>(.*?)</a>', card, re.S)
            loc = re.search(r'(?:class="jobLocation"|-desktop-section-city-value")>\s*([^<]+)', card)
            if not a or not loc:
                raise ValueError('posting layout')
            if a[2] in seen:
                continue
            seen.add(a[2])
            city, title = clean(loc[1]), clean(a[3])
            if not relevant(title, city, cfg):
                continue
            url = 'https://' + host + html.unescape(a[1])
            yield dict(country='CN', title=title, city=city, id=a[2], url=url, detail=url)
        if before == len(seen):
            raise ValueError('empty or repeated results')
        numbers = {int(n) for n in re.findall(r'[?;\&]startrow=(\d+)', body)}
        nxt = min((n for n in numbers if n > offset), default=None)
        if nxt is None:
            return
        offset = nxt


def amazon(cfg):
    def fetch(offset):
        data = json.loads(get('https://www.amazon.jobs/en/search.json?country=CHN&result_limit=100&offset=' + str(offset)))
        return data['jobs'], data['hits']

    for row in pages(fetch):
        locs = [json.loads(v) if isinstance(v, str) else v for v in (row.get('locations') or [])]
        cities = [loc['city'] for loc in locs if loc.get('countryIso2a') == 'CN' and loc.get('city')]
        if row.get('country_code') == 'CHN' and row.get('city'):
            cities.append(row['city'])
        city = ';'.join(sorted(set(cities)))
        if not relevant(row['title'], city, cfg) or row.get('is_manager'):
            continue
        pid = str(row['id_icims'])
        if not row['job_path'].startswith('/en/jobs/' + pid + '/'):
            raise ValueError('job identifier')
        url = 'https://www.amazon.jobs' + row['job_path']
        yield dict(country='CN', title=row['title'], city=city, id=pid,
                   kind='intern' if row.get('is_intern') else None, url=url,
                   description=visible_text(row.get('basic_qualifications') or ''))


def apple_data(body):
    raw = body.split('window.__staticRouterHydrationData = JSON.parse(', 1)[1]
    return json.loads(json.JSONDecoder().raw_decode(raw)[0])['loaderData']


def apple(cfg):
    base = 'https://jobs.apple.com/en-us/'
    def fetch(page):
        data = apple_data(get(base + 'search?location=china-mainland-CHNC&page=' + str(page)))['search']
        if int(data['page']) != page:
            raise ValueError('unexpected page')
        return [dict(j, id=j['reqId']) for j in data['searchResults']], data['totalRecords']

    for row in pages(fetch, 1, 1):
        city = ';'.join(loc['name'] for loc in row['locations'] if loc.get('countryID') == 'iso-country-CHN')
        if not relevant(row['postingTitle'], city, cfg):
            continue
        url = base + 'details/' + row['reqId'] + '/' + row['transformedPostingTitle']
        yield dict(country='CN', title=row['postingTitle'], city=city,
                   id=row['reqId'], url=url, detail=url)
