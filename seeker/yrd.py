"""The Yangtze Delta supplement shares the German report and its delivery history."""
import re
import unicodedata

PROVINCES = ['上海', '江苏', '浙江', '安徽']
# Every prefecture, plus smaller workplaces often listed without a prefecture.
PLACES = {
    '上海': 'Shanghai', '江苏': 'Jiangsu', '浙江': 'Zhejiang', '安徽': 'Anhui',
    '南京': 'Nanjing', '苏州': 'Suzhou', '无锡': 'Wuxi', '镇江': 'Zhenjiang',
    '南通': 'Nantong', '常州': 'Changzhou', '徐州': 'Xuzhou', '连云港': 'Lianyungang',
    '淮安': "Huaian|Huai’an|Huai'an", '盐城': 'Yancheng', '扬州': 'Yangzhou',
    '泰州': 'Taizhou', '宿迁': 'Suqian',
    '杭州': 'Hangzhou', '宁波': 'Ningbo', '温州': 'Wenzhou', '嘉兴': 'Jiaxing',
    '湖州': 'Huzhou', '绍兴': 'Shaoxing', '金华': 'Jinhua', '衢州': 'Quzhou',
    '舟山': 'Zhoushan', '台州': 'Taizhou', '丽水': 'Lishui',
    '合肥': 'Hefei', '芜湖': 'Wuhu', '亳州': 'Bozhou', '蚌埠': 'Bengbu',
    '淮南': 'Huainan', '马鞍山': "Maanshan|Ma'anshan|Ma’anshan", '淮北': 'Huaibei',
    '铜陵': 'Tongling', '安庆': 'Anqing', '黄山': 'Huangshan', '滁州': 'Chuzhou',
    '阜阳': 'Fuyang', '宿州': 'Suzhou', '六安': "Luan|Lu'an|Lu’an", '池州': 'Chizhou',
    '宣城': 'Xuancheng', '昆山': 'Kunshan', '太仓': 'Taicang', '常熟': 'Changshu',
    '张家港': 'Zhangjiagang', '江阴': 'Jiangyin', '宜兴': 'Yixing', '丹阳': 'Danyang',
    '吴江': 'Wujiang', '义乌': 'Yiwu', '慈溪': 'Cixi', '余姚': 'Yuyao',
    '海宁': 'Haining', '平湖': 'Pinghu', '嘉善': 'Jiashan', '桐乡': 'Tongxiang',
    '萧山': 'Xiaoshan', '余杭': 'Yuhang', '临平': 'Linping', '浦东': 'Pudong',
    '闵行': 'Minhang', '张江': 'Zhangjiang', '松江区': 'Songjiang District',
    '嘉定': 'Jiading', '青浦': 'Qingpu', '奉贤': 'Fengxian', '临港新片区': 'Lingang New Area',
}
EXTRA = {
    '江苏': '昆山 太仓 常熟 张家港 江阴 宜兴 丹阳 吴江',
    '浙江': '义乌 慈溪 余姚 海宁 平湖 嘉善 桐乡 萧山 余杭 临平',
    '上海': '浦东 闵行 张江 松江区 嘉定 青浦 奉贤 临港新片区',
}
# The generic term "SAP" appears in every SAP iXp title, including HR and sales.
TECH = re.compile(
    r'cloud|distributed|middleware|back[ -]?end|front[ -]?end|full[ -]?stack|software|devops|'
    r'infrastructure|platform engineer|kubernetes|automation|automated test|test development|'
    r'machine learning|deep learning|artificial intelligence|computer vision|'
    r'(?<![a-z])(?:ai|genai|ml|aiops|mlops|llm|nlp|bpm|rpa|sre|it|hpc|devsecops|ci/cd|'
    r'java|python|sql|c\+\+|sdk|firmware|golang|abap)(?![a-z])|'
    r'\bdeveloper\b|application engineer(?:ing)? intern|data (?:engineer|scien|analy|platform|infrastructure)|'
    r'database|cyber|information security|security engineer|embedded|quantitative developer|'
    r'云计算|云原生|云平台|中间件|分布式|算法|后端|前端|全栈|数据|智能体|人工智能|'
    r'信息安全|网络安全|软件|自动化|运维|测试开发|计算机视觉|嵌入式|研发效能|科研计算|'
    r'大模型|机器学习|深度学习|应用开发|平台开发|系统开发|数字化|程序员', re.I)
EXCLUDE = re.compile(
    r'博士后|post[ -]?doc|设备维护|嵌入式电子|标定工程师|售前|销售|业务拓展|商务拓展|工艺开发|保安|桌面支持|客户经理|产品经理|技术支持专员|'
    r'\b(?:sales|presales|account executive|solution advisor|talent program|recruiter|'
    r'physical security|desktop support|it support|business development|help ?desk|data center technician|maintenance engineer|product developer apparel)\b', re.I)
SENIOR = re.compile(r'\b(?:sr|expert|architect|distinguished|executive|principal|staff|director|senior|manager|lead)\b|'
                    r'资深|高级|专家|总监|经理|负责人|架构师|主管', re.I)
EXCLUDED_FIRM = re.compile(r'mercedes[\W_]*benz|梅赛德斯|奔驰|戴姆勒|daimler', re.I)


def key(value):
    name = unicodedata.normalize('NFKC', str(value)).casefold().strip()
    name = re.sub(r'(?:\s+(?:ag|se|gmbh|inc\.?|ltd\.?)|(?:\(中国\))?有限公司)$', '', name)
    return re.sub(r'[\W_]+', '', name)


def profile(cn, settings, overrides):
    """Reuse the CN qualifications. The nationwide search remains independently configurable."""
    sites = settings['sites']
    directory = {}
    for origin, companies in settings['employers'].items():
        for names in companies:
            for name in names:
                directory[key(name)] = (names[0], origin, names)
    for name, origin in sites.values():
        directory.setdefault(key(name), (name, origin, [name]))
    for name, origin in overrides.get('origins', {}).items():
        directory[key(name)] = (name, origin, [name])
    cfg = {'student': True, 'studying': '硕士', **cn, **overrides, 'country': 'CN', 'yrd': True,
           'areas': PROVINCES, 'priority': [], 'directory': directory, 'sites': sites,
           'mail_cities': [c for c in PLACES if c not in PROVINCES],
           'sources': overrides.get('sources', list(sites)),
           'owners': {**cn['owners'], **overrides.get('owners', {})},
           'applied': cn.get('applied', []) + overrides.get('applied', []),
           'jobs': cn.get('jobs', []) + overrides.get('jobs', [])}
    return cfg


def technical(title, cfg):
    title = title.replace('_', ' ')
    if EXCLUDE.search(title) or (cfg.get('entry_level') and SENIOR.search(title)):
        return False
    return bool(TECH.search(title) or any(t and t.casefold() in title.casefold() for t in cfg.get('keywords', [])))


def classify(j, cfg):
    """Require positive ownership evidence. Never infer ownership from a job's language."""
    company = j['company']
    if EXCLUDED_FIRM.search(company) or not technical(j['title'], cfg):
        return False
    name, origin, aliases = cfg['directory'].get(key(company), (company, '', [company]))
    origin = origin or j.get('origin', '')
    # Trust an explicit onsite requirement over a board's list of possible cities.
    onsite = re.search(r'(?:实习地点|工作地点|到岗地点)(?:为|在|[：:])\s*([^；;。\n，,]{1,60})',
                       j.get('description', ''))
    if onsite and re.search(r'北京|深圳|广州|成都|武汉|西安|天津|重庆|长沙|青岛|大连|香港', onsite[1]):
        if not any(place in onsite[1] for place in PLACES):
            return False
    if re.search(r'(?:北京|深圳|广州|成都|武汉|西安|天津|重庆|长沙|青岛|大连|香港)(?:线下实习|现场办公|到岗)', j['title']):
        return False
    owners = cfg['owners']
    owner = owners.get(company, owners.get(name, j.get('owner')))
    if owner and owner != '外企':
        return False
    if not owner and (not re.fullmatch('[A-Z]{2}', origin) or origin in ('CN', 'HK', 'MO', 'TW')):
        return False
    if origin in ('CN', 'HK', 'MO', 'TW') or EXCLUDED_FIRM.search(name):
        return False
    j.update(company=name, owner='外企', german=origin == 'DE', region='YRD', aliases=aliases)
    return True


def requirements(job):
    """Normalize mandatory CN/English clauses before generic eligibility checks."""
    text = job['title'] + '\n' + job.get('description', '')
    text = text.split('博世集团网上招聘数据处理同意声明')[0]
    text = re.sub(r'(?:less than|under|up to) (\d+) years?', 'limited experience', text, flags=re.I)
    text = re.sub(r'([一二两三四五六七八九十])(?=个?月|天)', lambda m: str(
        '零一二三四五六七八九十'.index(m[1].replace('两', '二'))), text)
    text = re.sub(r'(?:每周|一周)(?:现场办公|连续|出勤|工作|实习|到岗|不少于|至少|不低于|可|\s)*([1-7])\s*天', r'每周\1天', text)
    text = re.sub(r'[（(][^()（）\n]{0,80}(?:优先|加分|preferred)[^()（）\n]{0,20}[)）]', '', text, flags=re.I)
    text = re.sub(r',\s*(?=preferred\b|with experience\b)', '；', text, flags=re.I)
    text = re.sub(r'[,，]\s*(?=\d+\s*\+?\s*years?\b)', '；', text, flags=re.I)
    text = re.sub(r'(?<=\d)\s*(?:to|–|—)\s*(?=\d)', '-', text)
    text = re.sub(r'(?<=\d) or more (years?|days?)', r' \1', text, flags=re.I)
    text = re.sub(r'\b(BS|BSc|Bachelor[s’\']*s?)(?:,?\s*(?:or|/|,|and)\s*(?:MS|MSc|PhD|Master[s’\']*s?))+\b',
                  'Bachelor degree', text, flags=re.I)
    text = re.sub(r'(?<!\d)(\d{1,2})\s*年左右[^，。；\n]{0,35}经验', r'\1年经验', text)
    req = {}
    if re.search(r'(?:pursuing|enrolled in|攻读|在读|\b(?:MS|PhD|Master.?s) student\b)', text, re.I):
        req['student'] = True
        if re.search(r'(?:pursuing|enrolled in)[^\n.]{0,32}(?:master|\bMS\b)|\bMS or PhD student|在读硕士|硕士在读', text, re.I):
            req['studying'] = '硕士'
            text = re.sub(r"master[’']?s? degree|\bPh\.?D\.?\b|硕士(?:研究生)?(?:学历|及以上|或以上|学位)", 'student', text, flags=re.I)
    # Omit age limits and optional experience, preserve lower bounds in ranges.
    for clause in re.split(r'[；;。，\n]', text):
        if re.search(r'优先|preferred|nice.to.have|is a plus|years? (?:of age|old)|open to recent graduates', clause, re.I):
            continue
        years = re.search(r'(?<![\d-])(\d{1,2})\s*(?:-\s*\d+)?\+?\s*(?:years?|yrs?)\b(?:[’\']?\s+(?:of|in|experience|professional|work|relevant|hands.on|proven)\b)', clause, re.I)
        if years:
            req['years'] = max(req.get('years', 0), int(years[1]))
    period = re.search(r'毕业(?:时间|日期)?(?:为|在|：|:)?\s*(20\d\d)年(\d{1,2})月\s*(?:至|到|-)\s*(20\d\d)年(\d{1,2})月', text)
    if period:
        req['graduation_month'] = [f'{period[1]}-{int(period[2]):02d}', f'{period[3]}-{int(period[4]):02d}']
    months = 'jan feb mar apr may jun jul aug sep oct nov dec'.split()
    dates = re.search(r'graduat\w*(?:\(d\))? (?:by|during|between) ([a-z]{3})[a-z]* (20\d\d)(?:\s*(?:-|and|to)\s*([a-z]{3})[a-z]* (20\d\d))?', text.lower())
    if dates and dates[1] in months and (not dates[3] or dates[3] in months):
        end = f'{dates[2]}-{months.index(dates[1])+1:02d}'
        req['graduation_month'] = [end, f'{dates[4]}-{months.index(dates[3])+1:02d}'] if dates[3] else ['0000-01', end]
    if job['kind'] == 'intern':
        words = 'zero one two three four five six seven eight nine ten eleven twelve'.split()
        def numeric(m):
            return str(words.index(m[0]))
        numeric_text = re.sub(r'\b(?:' + '|'.join(words) + r')\b', numeric, text.lower())
        for field, regex in [('days_per_week', r'\b([1-7])(?:\s*[-~]\s*[1-7])?\+?\s*days?\s*(?:per|a|/)\s*week'),
                             ('months', r'\b(\d{1,2})(?:\s*-\s*\d{1,2})?\+?[ -]+(?:continuous |consecutive )?months?\b')]:
            found = re.search(regex, numeric_text)
            if found:
                req[field] = int(found[1])
    if re.search(r'(?:电力电子|电气工程|车辆工程|机械设计|工业设计)[^。；\n]{0,20}(?:相关专业|专业在读)', text) and not re.search(
            '计算机|软件工程|人工智能|信息工程|信息技术|理工科', text):
        req['major_check'] = True
    if job['kind'] == 'regular' and re.search(r'recent graduates|应届生|early career|new grad', text, re.I):
        req['fresh'] = True
    return text, req


def display_place(raw):
    parts = [s.strip() for s in raw.split(',') if s.strip()]
    value = ', '.join(dict.fromkeys(s for s in parts if s not in ('China', 'CN', 'SH', 'ZJ', 'JS', 'AH')
                                    and not s.isdigit())) or raw
    # Keep ambiguous romanizations as-is unless the province resolves them.
    if value == 'Shanghai - SW Park':
        return '上海 SW Park'
    if value in ('Taizhou', 'Suzhou'):
        return value
    first = value.split(',')[0].strip()
    for city, names in PLACES.items():
        if first.casefold() in names.casefold().split('|'):
            if first == 'Suzhou' and 'Anhui' in value:
                return '宿州'
            if first == 'Taizhou' and 'Zhejiang' in value:
                return '台州'
            if city in ('江苏', '安徽', '浙江'):
                return value
            if city == '上海' and 'Pudong' in value:
                return '上海浦东'
            if city == '上海' and 'YANGPU' in value:
                return '上海杨浦'
            if city == '闵行':
                return '上海闵行'
            return city if ',' not in value or value.split(',')[-1].strip() in ('Jiangsu', 'Anhui', 'Zhejiang') else value
    return value
