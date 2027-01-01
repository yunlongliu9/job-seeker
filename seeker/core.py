"""Pure selection rules. No network, mail or persistence here."""
import re
import unicodedata
from datetime import date, datetime, time, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from . import yrd

OWNERS = ('国企背景', '私企背景', '外企')
DEGREES = ['不限', '高中', '大专', '本科', '硕士', '博士']
TECH = (r'cloud|distributed|verteilte|middleware|backend|back.end|full.?stack|software|'
        r'programmier|entwickler|developer|devops|platform engineer|kubernetes|\bbpm\b|'
        r'automati|automatis|prozessdigital|\brpa\b|machine learning|deep learning|\bml\b|'
        r'\b(ai|ki|llm|nlp|mlops|hpc|it|java|python|sql|sap|sre)\b|data (engineer|science|analytics|platform)|'
        r'daten(bank|technik|analyse)|security|cyber|sicherheit|embedded|informatik|'
        r'开发|云计算|云原生|云平台|中间件|分布式|算法|后端|前端|数据|智能|安全工程|网络安全|软件|自动化|运维|测试工程|科研计算|大模型|机器学习|深度学习')
LOCAL = r'elektronik|systemtest|digit[a-z]+|robotik|technische informatik|sensorik|mechatronik'
CORE = r'cloud|distributed|middleware|backend|back.end|software|devops|\b(ai|ki|ml|llm|bpm)\b|data engineer|cyber|security'
ALIASES = {
    'Nürnberg': ['Nuremberg', 'Nuernberg'], 'München': ['Munich', 'Muenchen'],
    'Fürth': ['Fuerth'], 'Würzburg': ['Wuerzburg'], 'Frankfurt am Main': ['Frankfurt', 'Frankfurt/Main'],
    '北京': ['Beijing'], '上海': ['Shanghai'], '南京': ['Nanjing'], '苏州': ['Suzhou'],
    '深圳': ['Shenzhen'], '杭州': ['Hangzhou'], '合肥': ['Hefei'], '广州': ['Guangzhou'],
    '成都': ['Chengdu'], '武汉': ['Wuhan'], '西安': ["Xi'an", 'Xian'], '天津': ['Tianjin'],
    '重庆': ['Chongqing'], '无锡': ['Wuxi'], '长沙': ['Changsha'], '宁波': ['Ningbo'],
    '大连': ['Dalian'], '厦门': ['Xiamen'], '青岛': ['Qingdao'], '济南': ['Jinan'],
    '福州': ['Fuzhou'], '郑州': ['Zhengzhou'], '沈阳': ['Shenyang'], '东莞': ['Dongguan'],
    '芜湖': ['Wuhu'], '常州': ['Changzhou'], '南昌': ['Nanchang'],
}
ALIASES.update({name: forms.split("|") for name, forms in yrd.PLACES.items()})
REGIONS = {
    '河北': '石家庄 唐山 秦皇岛 邯郸 邢台 保定 张家口 承德 沧州 廊坊 衡水 雄安',
    '山西': '太原 大同 阳泉 长治 晋城 朔州 晋中 运城 忻州 临汾 吕梁',
    '山东': '济南 青岛 淄博 枣庄 东营 烟台 潍坊 济宁 泰安 威海 日照 临沂 德州 聊城 滨州 菏泽',
    '河南': '郑州 开封 洛阳 平顶山 安阳 鹤壁 新乡 焦作 濮阳 许昌 漯河 三门峡 南阳 商丘 信阳 周口 驻马店 济源',
    '福建': '福州 厦门 泉州 莆田 三明 漳州 南平 龙岩 宁德',
    '江西': '南昌 景德镇 萍乡 九江 新余 鹰潭 赣州 吉安 宜春 抚州 上饶',
    '辽宁': '沈阳 大连 鞍山 抚顺 本溪 丹东 锦州 营口 阜新 辽阳 盘锦 铁岭 朝阳 葫芦岛',
    '吉林': '长春 吉林 四平 辽源 通化 白山 松原 白城 延边',
    '黑龙江': '哈尔滨 齐齐哈尔 鸡西 鹤岗 双鸭山 大庆 伊春 佳木斯 七台河 牡丹江 黑河 绥化 大兴安岭',
    '陕西': '西安 铜川 宝鸡 咸阳 渭南 延安 汉中 榆林 安康 商洛',
    '四川': '成都 自贡 攀枝花 泸州 德阳 绵阳 广元 遂宁 内江 乐山 南充 眉山 宜宾 广安 达州 雅安 巴中 资阳 阿坝 甘孜 凉山',
    '湖北': '武汉 黄石 十堰 宜昌 襄阳 鄂州 荆门 孝感 荆州 黄冈 咸宁 随州 恩施 仙桃 潜江 天门 神农架',
    '湖南': '长沙 株洲 湘潭 衡阳 邵阳 岳阳 常德 张家界 益阳 郴州 永州 怀化 娄底 湘西',
    '广西': '南宁 柳州 桂林 梧州 北海 防城港 钦州 贵港 玉林 百色 贺州 河池 来宾 崇左',
    '海南': '海口 三亚 三沙 儋州 琼海 文昌 万宁',
    '贵州': '贵阳 六盘水 遵义 安顺 毕节 铜仁 黔西南 黔东南 黔南',
    '云南': '昆明 曲靖 玉溪 保山 昭通 丽江 普洱 临沧 楚雄 红河 文山 西双版纳 大理 德宏 怒江 迪庆',
    '甘肃': '兰州 嘉峪关 金昌 白银 天水 武威 张掖 平凉 酒泉 庆阳 定西 陇南 临夏 甘南',
    '内蒙古': '呼和浩特 包头 乌海 赤峰 通辽 鄂尔多斯 呼伦贝尔 巴彦淖尔 乌兰察布 兴安盟 锡林郭勒 阿拉善',
    '新疆': '乌鲁木齐 克拉玛依 吐鲁番 哈密 昌吉 博尔塔拉 巴音郭楞 阿克苏 克孜勒苏 喀什 和田 伊犁 塔城 阿勒泰 石河子',
    '西藏': '拉萨 日喀则 昌都 林芝 山南 那曲 阿里',
    '宁夏': '银川 石嘴山 吴忠 固原 中卫',
    '青海': '西宁 海东 海北 黄南 海南州 果洛 玉树 海西',

    '安徽': '合肥 芜湖 亳州 蚌埠 淮南 马鞍山 淮北 铜陵 安庆 黄山 滁州 阜阳 宿州 六安 池州 宣城',
    '江苏': '南京 苏州 无锡 镇江 南通 常州 徐州 连云港 淮安 盐城 扬州 泰州 宿迁',
    '浙江': '杭州 宁波 温州 嘉兴 湖州 绍兴 金华 衢州 舟山 台州 丽水',
    '广东': '广州 深圳 珠海 佛山 惠州 东莞 汕头 汕尾 清远 湛江 韶关 肇庆 中山 江门 阳江 茂名 潮州 揭阳 云浮 河源 梅州',
}


def window(day, zone):
    end = datetime.combine(day, time(9), ZoneInfo(zone))
    return int((end - timedelta(days=1)).timestamp()), int(end.timestamp())


def norm(value):
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', str(value)).casefold())


def company_key(name):
    return norm(re.sub(r'\s+(?:gmbh(?: & co\.? kg)?|ag|inc\.?|ltd\.?)$', '', name.strip(), flags=re.I))


def title_key(name):
    return norm(re.sub(r'\(?[wmf]/[wmf]/[dx]\)?', '', name, flags=re.I))


def match(pattern, value):
    return bool(re.search(pattern, value, re.I))


def contains(city, value):
    city = re.sub(r'(?<=[\u4e00-\u9fff])[省市]$', '', city.strip())
    for name in [city] + ALIASES.get(city, []):
        if not name:
            continue
        if name == 'Frankfurt' and match('Frankfurt.*Oder', value):
            continue
        if name.isascii() or not match('[一-鿿]', name):
            if match(r'(?<!\w)' + re.escape(name) + r'(?!\w)', value):
                return True
        elif name in value and not re.search(re.escape(name) + r'(?:路|街道|大道|大街|路口)', value):
            return True
    return False


def in_area(area, location, cfg):
    # A slash in a configured Chinese target is a conjunction, e.g. 上海/浦东新区.
    if cfg['country'] == 'CN' and '/' in area:
        return all(in_area(part, location, cfg) for part in area.split('/'))
    key = area.removesuffix('省')
    extra = cfg.get('regions', {}).get(key, REGIONS.get(key, '').split())
    if cfg.get('yrd'):
        extra = extra + yrd.EXTRA.get(key, '').split()
    citypart = re.split(r'[区县]', location, 1)[0].split('市', 1)[0]
    return contains(area, location) or any(contains(c, citypart) for c in extra)


def kind(title):
    for k, p in [('research', r'hiwi|studentische.*hilfskraft|student assistant|科研助理'),
                 ('student', r'werkstudent|werkstudierende|working.student|student worker'),
                 ('intern', r'实习|intern(ship)?\b|praktik'),
                 ('campus', r'应届|校招|校园招聘|20\d\d\s*届|new grad|graduate program')]:
        if match(p, title):
            return k
    return 'regular'


def direct(url):
    try:
        p = urlsplit(url.strip())
        if (p.scheme != 'https' or not p.hostname or '.' not in p.hostname or p.username
                or p.port not in (443, None) or re.search(r'[\s<>\\"]', url)
                or re.fullmatch(r'[\d.]+', p.hostname) or not re.fullmatch('[a-z0-9.-]+', p.hostname)
                or p.hostname.endswith(('.internal', '.local'))):
            return ''
        params = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                  if not k.lower().startswith(('utm_', 'trk', 'trackingid', 'fbclid'))]
        path = p.path.rstrip('/')
        if match(r'/(?:search|jobs/search|jobs/results|redirect|login|unsubscribe)(?:/|$)', path):
            return ''
        if path.lower() in ('', '/jobs', '/careers', '/job', '/apply', '/stellenangebote', '/karriere'):
            if not any(k.lower() in ('jk', 'jobid', 'id', 'positionid', 'postid', 'career_job_req_id') and v
                       for k, v in params) and not re.search('jobs?/.{3}', p.fragment):
                return ''
        return urlunsplit(('https', p.netloc, p.path, urlencode(params), p.fragment))
    except ValueError:
        return ''


def identities(j):
    org = company_key(j['company'])
    keys = {'url:' + j['url']}
    if j.get('id'):
        keys.add('id:' + org + ':' + norm(j['id']))
    if j.get('title') and j.get('city'):
        city = next((name for name in ALIASES if contains(name, j['city'])), j['city'])
        title = j['title']
        if j.get('region') == 'YRD':
            names = [city, *ALIASES.get(city, [])]
            for name in names:
                title = re.sub(r'\s*[-–—,，]\s*' + re.escape(name) + r'\s*$', '', title, flags=re.I)
        keys.add('job:' + org + ':' + title_key(title) + ':' + norm(city))
    return keys


def minimums(text):
    """Only assert explicit requirements. Prefer the structured fields if supplied."""
    text = '。'.join(s for s in re.split(r'[；;。，\n]', text)
                    if not match('优先|加分|preferred|nice.to.have|von vorteil|idealerweise', s))
    req = {}
    degree = re.search(r'(博士|硕士|本科|大专)(?:研究生)?(?:学历|及以上|或以上|学位)', text)
    if degree:
        req['degree'] = degree[1]
    elif match(r'\bph\.?d\.?\b', text) and not match(r'master|bachelor', text):
        req['degree'] = '博士'
    elif match(r"bachelor['’]?s? degree", text):
        req['degree'] = '本科'
    elif match(r"master['’]?s? degree", text):
        req['degree'] = '硕士'
    years = re.findall(r'(?<!\d)(\d{1,2}|[一二两三四五六七八九十])\s*(?:[-~至]\s*\d+)?\s*\+?\s*(?:years?[\u0027’]? (?:[a-zA-Z-]+ ){0,7}experience|年(?:及?以上|[^，。；\n]{0,15}经验))', text, re.I)
    if years:
        req['years'] = max(int(n) if n.isdigit() else '零一二三四五六七八九十'.index(n.replace('两', '二')) for n in years)
    for field, pattern in [('days_per_week', r'每周(?:至少|不低于|到岗|出勤|实习|可到岗|\s)*([1-7])\s*天'),
                           ('months', r'实习(?:期|至少|不少于|时间|连续|\s)*([1-9]\d?)\s*个月')]:
        limit = re.search(pattern, text)
        if limit:
            req[field] = int(limit[1])
    period = re.search(r'(20\d\d)[.年/-](\d{1,2})月?\s*[-~至到—]\s*(20\d\d)[.年/-](\d{1,2})月?(?:之间|期间)?(?:毕业|的毕业)', text)
    if period:
        req['graduation_month'] = [f'{period[1]}-{int(period[2]):02d}', f'{period[3]}-{int(period[4]):02d}']
    cohort = re.search(r'(20\d\d)\s*(?:[-~至、/]\s*(20\d\d))?\s*届', text)
    if cohort:
        req['cohorts'] = list(range(int(cohort[1]), int(cohort[2] or cohort[1]) + 1))
    for keyword, key in [('专业仅限|专业要求[：:]|限以下专业[：:]', 'majors'),
                         ('必须掌握|必备技能[：:]|必须精通', 'skills')]:
        found = re.search('(?:' + keyword + r')([A-Za-z0-9+#、/一-鿿 ]{1,80})', text)
        if found and not match('或|任选|至少一种|之一|相关|等', found[1]):
            req[key] = [v.strip() for v in re.split('[、/]', found[1]) if v.strip()]
    if match('应届毕业生|仅限应届', text):
        req['fresh'] = True
    if match('在校生|在读学生|immatrikuliert|currently enrolled', text):
        req['student'] = True
    return req


def eligibility(j, cfg, day=None):
    if cfg.get('yrd'):
        text, extra = yrd.requirements(j)
        req = minimums(text)
        if 'years' in req and 'years' in extra:
            extra['years'] = max(req['years'], extra['years'])
        req.update(extra)
    else:
        req = minimums(j['title'] + '\n' + j.get('description', ''))
    if j['kind'] in ('student', 'research'):
        req['student'] = True
    if j['kind'] == 'campus':
        req['fresh'] = True
    req.update(j.get('requires', {}))
    pending = []
    if cfg.get('yrd') and day:
        if req.get('cohorts') and not cfg.get('graduation') and max(req['cohorts']) < day.year:
            return None
        if req.pop('major_check', False):
            pending.append('专业是否符合')
        if (j['kind'] == 'regular' and 'years' not in req and not req.get('fresh')
                and not req.get('student') and not req.get('cohorts') and not req.get('graduation_month')
                and not match(r'junior|entry.level|无需经验|经验不限|no (?:prior )?experience', j['title'])):
            pending.append('工作经验要求')
    for field, value in req.items():
        have = cfg.get(field)
        if field == 'cohorts':
            have = cfg.get('graduation')
        if field == 'graduation_month' and have is not None:
            if not value[0] <= have <= value[1]:
                return None
            continue
        if have is None:
            if field == 'graduation_month':
                pending.append('最迟毕业月份 ' + value[1] if value[0] == '0000-01'
                               else '毕业月份 ' + ' 至 '.join(value))
                continue
            if field == 'months':
                pending.append(f'实习至少 {value} 个月')
                continue
            if field == 'days_per_week':
                pending.append(f'每周至少 {value} 天')
                continue
            pending.append({'degree': '最低学历', 'studying': '在读学历', 'years': '工作年限', 'cohorts': '毕业年份',
                            'student': '在读资格', 'fresh': '应届资格', 'majors': '专业',
                            'skills': '必备技能', 'graduation_month': '毕业月份', 'days_per_week': '每周到岗天数', 'months': '实习月数'}.get(field, field) + ' ' + ('、'.join(map(str, value)) if isinstance(value, list) else ('必需' if value is True else str(value))))
        elif field in ('degree', 'studying'):
            if DEGREES.index(have) < DEGREES.index(value):
                return None
        elif field in ('years', 'days_per_week', 'months'):
            if float(have) < float(value):
                return None
        elif field == 'cohorts':
            if int(have) not in value:
                return None
        elif field in ('skills', 'majors'):
            needed, supplied = map(lambda seq: {norm(s) for s in seq}, (value, have))
            if (field == 'skills' and not needed <= supplied) or (field == 'majors' and not needed & supplied):
                return None
        elif have != value:
            return None
    return pending


def select(raw, cfg, day):
    j = dict(raw)
    for k in ('company', 'title', 'city', 'url'):
        j[k] = ' '.join(j[k].split())
        if not j[k]:
            return
    j['url'] = direct(j['url'])
    if not j['url'] or j['country'].upper() != cfg['country']:
        return
    if j.get('deadline') and date.fromisoformat(j['deadline'][:10]) < day:
        return
    if j.get('active') is False or match(r'mercedes[ -]?benz', j['company']):
        return
    if cfg.get('yrd'):
        if not yrd.classify(j, cfg):
            return
        if cfg.get('entry_level') and j.get('experienced'):
            return
    title = j['title']
    j['kind'] = j.get('kind') or kind(title)
    if j['kind'] not in cfg['kinds'] or match(r'help\s?desk|first.level.support|abschlussarbeit|thesis|学位论文', title):
        return
    if cfg['country'] == 'DE' and match(r'\b(vollzeit|full.time)\b', title) and not match('teilzeit|part.time', title):
        return
    locations = re.split(r'\s*(?:[;；、|]| / )\s*', j['city'])
    if cfg['country'] == 'DE':
        locations = [part.strip() for loc in locations for part in re.split(r'(?<=\w)/(?=\w)|,\s*', loc.replace('Frankfurt/Main', 'Frankfurt am Main')) if part.strip()]
    targets = cfg.get('priority', []) + cfg.get('areas', [])
    possible = []
    for loc in locations:
        if any(in_area(a, loc, cfg) for a in cfg.get('exclude_areas', [])):
            continue
        if targets and not any(in_area(a, loc, cfg) for a in targets):
            continue
        local = any(in_area(a, loc, cfg) for a in cfg.get('priority', []))
        munich = cfg['country'] == 'DE' and contains('München', loc)
        if munich and (not match(CORE, title) or j.get('remote') is False):
            continue
        possible.append((not local, munich, loc))
    if not possible:
        return
    secondary, munich, j['city'] = min(possible)
    if match('technischen vertrieb|technical sales|vertriebstechniker|销售代表', title):
        return
    if cfg.get('entry_level') and match(r'资深|高级|专家|总监|经理|负责人|团队主管|架构师|\b(senior|staff|principal|head of|director|manager|lead)\b', title):
        return
    if not (cfg.get('yrd') or match(TECH, title) or (not secondary and match(LOCAL, title))
            or any(norm(k) in norm(title) for k in cfg.get('keywords', []) if norm(k))):
        return
    if any(norm(k) in norm(title) for k in cfg.get('exclude_keywords', []) if norm(k)):
        return
    pending = eligibility(j, cfg, day)
    if pending is None:
        return
    if munich and j.get('remote') is not True:
        pending.append('慕尼黑到岗安排')
    if cfg['country'] == 'CN':
        owner = cfg.get('owners', {}).get(j['company'], j.get('owner'))
        if owner not in OWNERS:
            pending.append('企业背景')
            owner = ''
        j['owner'] = owner
    else:
        j.pop('owner', None)
        j.pop('region', None)
    if j['kind'] == 'intern' and not j.get('requires', {}).get('student') and cfg.get('student') is False:
        pending.append('是否接受非在校生')
    if cfg.get('yrd'):
        j['city'] = yrd.display_place(j['city'])
    j['pending'] = pending + j.get('checks', [])
    j['rank'] = (secondary, bool(j['pending']), j.get('source') == 'mail', j['company'], title)
    if cfg.get('yrd'):
        j['rank'] = (not j['german'], bool(j['pending']), j.get('source') == 'mail',
                     j['kind'] == 'regular', j['company'], title, j['city'], j['url'])
    return j
