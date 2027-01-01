"""Generate a two-column bulletin and an offline, searchable dashboard."""
import html
import re
from urllib.parse import quote

from .core import OWNERS


DELTA_GROUPS = ['长三角 · 德企', '长三角 · 其他外企', '长三角 · 待核实']


def sections(country, delta=False):
    if country == 'CN':
        return DELTA_GROUPS if delta else [*OWNERS, '待核实']
    if delta:
        return ['德国 · 企业岗位', '德国 · 科研岗位', '德国 · 待核实', *DELTA_GROUPS]
    return ['企业岗位', '科研岗位', '待核实']


def group(j, country, delta=False):
    if j.get('region') == 'YRD':
        return DELTA_GROUPS[2 if j['pending'] else (0 if j['german'] else 1)]
    if delta and country == 'DE':
        return '德国 · ' + group(j, country)
    if j['pending']:
        return '待核实'
    if country == 'CN':
        return j['owner']
    return '科研岗位' if j['kind'] == 'research' else '企业岗位'


def label(j):
    extra = '、'.join(j['pending'])
    if extra and j.get('owner'):
        extra = ('德企' if j.get('german') else j['owner']) + ' · ' + extra
    return f"{j['company']} · {j['title']}（{j['city']}）" + (' — ' + extra if extra else '')


def md(value):
    return re.sub(r'([\\|\[\]*_~`!])', r'\\\1', html.escape(' '.join(value.split())))


def render(jobs, cfg, day, warnings, note):
    country = cfg['country']
    delta = bool(cfg.get('supplement') or cfg.get('yrd'))
    name = ('德国与长三角外企' if country == 'DE' else '长三角外企') if delta else country
    heading = f'{name} · {day.isoformat()} · 岗位筛选'
    notes = [note]
    if warnings:
        notes.append('部分数据未能核实，保留其余结果。' + '、'.join(sorted(warnings)))
    elif not jobs:
        notes.append('本次已配置来源中符合条件的新增岗位为 0。')
    notes.append('按可识别的硬条件初筛，未写明的要求请查看原帖。')
    markdown = ['# ' + heading, ''] + [md(n) + '\n' for n in notes]
    esc = html.escape
    markup = ['''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-seeker'; base-uri 'none'; form-action 'none'">
<title>Job Seeker</title><style>
body{font:16px/1.6 system-ui,sans-serif;background:#f3f6f7;color:#122c32;margin:0 auto;padding:5vw;max-width:980px}
h1{font-size:clamp(22px,4vw,36px)}h2{font-size:19px;margin:2em 0 .6em}p,small{color:#436167}
input,select{padding:.7em;border:1px solid #b1c6c8;border-radius:8px;font:inherit;max-width:100%;box-sizing:border-box}
header{display:flex;flex-wrap:wrap;gap:10px}input{flex:auto}
article{background:white;border-radius:10px;padding:1em;margin:10px 0;overflow-wrap:anywhere}
article:not([hidden]){display:flex;align-items:center;justify-content:space-between;gap:12px}
a{background:#08675e;color:white;text-decoration:none;padding:.55em .9em;border-radius:6px;white-space:nowrap}
a:hover,a:focus{background:#10473f}small,b{display:block}small{margin-top:5px}
</style><main>''', '<h1>' + heading + '</h1>']
    markup.extend('<p>' + esc(n) + '</p>' for n in notes)
    markup.append('<header><input aria-label="关键词" placeholder="岗位、技术或企业"><select aria-label="地点"><option value="">全部地区</option>')
    markup.extend('<option>' + esc(city) + '</option>' for city in sorted(set(j['city'] for j in jobs)))
    markup.append('</select></header>')
    for name in sections(country, delta):
        rows = [j for j in jobs if group(j, country, delta) == name]
        if not rows:
            continue
        markdown.extend(['## ' + name, '', '| 企业＋完整岗位名（地点） | 具体申请链接 |', '|---|---|'])
        markup.append(f'<section><h2>{name} · <span>{len(rows)}</span></h2>')
        for j in rows:
            url = quote(j['url'], safe=':/?=&#%+@,;-._~')
            markdown.append(f'| {md(label(j))} | [直接申请]({url}) |')
            info = ' · '.join(filter(None, [j['city'], j.get('owner', ''), *j['pending']]))
            markup.append(f"""<article data-city="{esc(j['city'])}"><div><b>{esc(j['company'])}</b>
{esc(j['title'])}<small>{esc(info)}</small></div>
<a rel="noopener noreferrer" target="_blank" href="{esc(url)}">进入岗位 ↗</a></article>""")
        markup.append('</section>')
        markdown.append('')
    markup.append('''</main><script nonce="seeker">
const q=document.querySelector('input'), city=document.querySelector('select');
function refresh(){
  for(const s of document.querySelectorAll('section')){
    let n=0;
    for(const a of s.querySelectorAll('article')){
      a.hidden=(city.value && a.dataset.city!==city.value) || !a.textContent.toLowerCase().includes(q.value.toLowerCase().trim());
      if(!a.hidden)n++;
    }
    s.querySelector('span').textContent=n;s.hidden=!n;
  }
}
q.oninput=city.onchange=refresh;
</script></html>''')
    return '\n'.join(markdown), '\n'.join(markup)
