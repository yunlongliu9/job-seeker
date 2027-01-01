# Job Seeker

Python 3.11+ 的求职筛选器。用 GitHub Actions 定时扫描，或在本机运行。公共数据模式不需要 API Key。可将结果邮件发给自己，不会向企业发信或提交简历。中国按企业背景分组，其他地区使用统一岗位列表。

[运行 Job Seeker](../../actions/workflows/daily.yml) · [筛选配置](settings.json) · [个人配置示例](examples/config.json) · [测试](../../actions/workflows/test.yml)

## 每日邮件

仅需一个 Actions Secret。先开启 Google 两步验证，在 [Google 应用专用密码](https://myaccount.google.com/apppasswords) 创建 Job Seeker 专用密码。在原仓库 [Actions Secrets](../../settings/secrets/actions) 新增名为 `JOB_MAIL` 的 Secret。值为以下两行（替换占位符），可选第三行。

```text
自己的完整 Gmail 地址
Google 生成的 16 位应用专用密码
SCAN
```

- 前两行用于通过 Gmail 加密 SMTP 将报告发给同一账户。仅填这两行时，不通过应用密码读取邮箱。
- 希望同时扫描德国招聘提醒和最近 60 天的投递记录，可在第三行填写大写 SCAN 以授权 IMAP 只读扫描。程序使用只读文件夹和 BODY.PEEK，不改已读状态。IMAP 用标准日期查询、按内部时间筛选并在本地匹配多语言标题。若另设 GMAIL_OAUTH 则优先用只读 API。独立 CN 模式默认不读邮箱。合并日报复用同一次邮箱读取，分别提取两地岗位、核对同一份申请历史。
- 应用专用密码本身不是仅发信权限。务必信任仓库写入者，绝不把密码粘贴到代码、Issues、对话或运行参数。停用时在 Google 账户撤销该密码并删除 Secret。
- 保存后等下次定时运行，或手动 Run workflow 测试。邮件正文直接列出岗位和链接。没有新增也发简报，部分来源失败会标明影响。投递步骤显示 Gmail accepted 表示服务器接收，请再确认收件箱。
- 邮件模式下不公开报告。默认只发邮件，不上传附件。额外设置 REPORT_PASSWORD 才将加密副本作为 artifact 保存。报告生成和邮件发送分步执行。服务器未接受邮件时不更新跨日去重缓存。发送结果不确定时先查已发送邮件，再决定是否手动重跑。
- 同一市场当天成功后再次运行默认不重发，repeat 会强制重发并包含过去展示的结果。记录依赖 Actions 缓存，清理缓存或切换模式后可能重发。不需要任何模型 API。

## GitHub 上直接运行

1. 在 Actions → Job Seeker → Run workflow 选 main、DE 或 CN。勾选 repeat 可以重新列出最近展示过的岗位，仍会排除能识别的已投岗位。
2. 未使用私人模式时，在 Summary 看两列表格，或从 Artifacts 下载 HTML 报告。报告保留 7 天，解压后可离线搜索、按城市筛选和打开岗位。
3. 每天当地 09:00，包括周末。默认只启用 DE 这一份合并日报，含德国与长三角外企。要切换国家，在 Settings → Secrets and variables → Actions → Variables 添加仓库变量 **JOB_MARKETS**，填 DE、CN 或 DE,CN。DE 以 Europe/Berlin 为准，CN 独立全国报告以 Asia/Shanghai 为准。DE,CN 会分别投递两封，独立缓存可能导致两份报告有交集。只需要合并日报时无需添加 CN。调度按 UTC 触发，用当地日期和时区判断是否已到 09:00，德国夏令时自动切换。GitHub 可能延迟启动。09:00 后还有若干补跑机会，若缓存标记显示当日已送达，会在扫描前退出。公开仓库长时间无活动可能暂停定时任务。

**本仓库公开。** 默认报告是公共职位样本，任何人都可以看，不含个人申请状态。不要在仓库、工单、Actions 输入或运行日志填写个人信息。启用私人模式后，运行页面只显示状态。若有加密副本，用浏览器打开下载的 .locked.html，在本机输入密码。密码遗失不能恢复。仅打开自己信任的运行产物。

| GitHub Actions Secret | 内容 |
|---|---|
| REPORT_PASSWORD | 未配置 JOB_MAIL 的私人模式必需。设置独立的随机长密码，至少 16 个字符。 |
| JOB_CONFIG | 私有 JSON，结构见 examples/config.json，按国家覆盖公开默认值。不用重复所有字段。 |
| GMAIL_OAUTH | 可选。只读授权后生成的 private/gmail.json 完整内容。中国默认不调用 Gmail。 |

工作流只允许 main 读取密钥，PR 测试不使用密钥。修改 main 代码的权限等同于有机会访问运行时密钥，请控制写权限。敏感内容不进 Git，也不上传明文报告。托管缓存只有岗位摘要键、日期和状态，私人模式的键用密码做 HMAC。缓存可能被提前清除，更换密码后也会重新出现旧岗位。需要长期保留的投递记录请写入私有 applied。

## 在本地运行

无需安装 Python 第三方库。使用带 IANA 时区数据的 Python，Windows 缺少数据时安装 tzdata。仅托管加密和加密测试需要 Node.js 22+。

```bash
python3 -m seeker --market DE --yrd
python3 -m seeker --market CN --yrd --preview
python3 -m seeker --market CN --all
python3 -m seeker --market CN --offline --input examples/jobs.jsonl --preview
python3 -m unittest discover -v
node tests/roundtrip.mjs
```

结果在 output/ 下，含 .md 和 .html。state/ 保存最近 60 天已展示岗位的摘要。--preview 不写历史，--date YYYY-MM-DD 设定邮箱窗口与资格截止日期，网站始终取当前公开列表，不提供历史快照。--input 可以重复附加多个 JSONL，--offline 仅处理本地输入。示例使用虚构岗位。

## 德国与长三角合并日报

每天一封。上半部分为**德国岗位**，下半部分为**中国岗位（长三角外企）**。两地分别显示匹配、待核实的数量和申请链接。没有新增或某一地的来源异常时保留两个区域，注明各自情况。HTML 和纯文本邮件顺序一致。

启用 Gmail 扫描后，程序还会核对最近 60 天已发送的合并日报，包括手动补发的同格式邮件。仅在内存中按链接核对，待核实转为匹配的岗位会再次列出。日报不算求职申请。手动选择 repeat 可以重看已展示的岗位。

Actions 的 DE 任务使用 `--yrd`。德国岗位仍按原规则筛选。长三角按[国家统计局的范围](https://www.stats.gov.cn/zs/tjws/tjjc/202301/t20230101_1903966.html)覆盖沪苏浙皖全域，按工作地点过滤，支持 41 个城市的中英文地名和部分区县名。只写 China 或远程且没有具体地区的职位不进入清单。明确要求到其他地区线下工作的岗位按正文复核。

- 长三角仅选有外企背景依据的技术岗。先列德企，再列其他外企，待核实岗位单列且同样德企优先。集团背景与合同主体可能不同。排除奔驰集团、常规支持、销售、明显资深岗及明示不满足的要求。
- 范围包括实习、校招、学生和初级社招。默认按已有本科学历、硕士在读、0 年全职经验做初筛。毕业月份、应届资格、每周可到岗天数和实习月数没有默认值，不能确认时在链接旁列出要求。未明确年限的普通社招通常列为待核实。仍需阅读岗位原文判断具体技术和到岗条件。
- `settings.json` 中 `YRD.sites` 维护直接扫描的企业渠道，值为公司显示名和集团所在国。支持西门子中国、SmartRecruiters、SuccessFactors 列表与卡片、Apple、Amazon 和 Greenhouse。每次抓当前公开在招列表，与过去 60 天展示记录比对。长三角网页采集有约五分钟的网络请求预算。限流、超时或网页结构变化时显示受影响的来源，已得到的结果仍会保留。
- `YRD.employers` 提供跨语言企业别名，用于识别提醒和申请记录。它不代表这些企业都有直连渠道。企业列表之外的岗位也可以通过明确标记企业性质的可信邮件或导入记录进入。缺少企业性质依据时跳过。公开渠道和已有提醒无法覆盖所有外企。
- 同一封邮件共用柏林时间窗口、扫描历史和当日发送标记。公众测试不带邮箱或个人配置。使用 `--market DE` 不加参数可单独预演德国，`--market CN --yrd --preview` 可单独预演长三角，`--market CN` 继续保留全国三类企业筛选。
- 可在私有配置中通过 `CN` 指定资格和已投记录，`YRD` 可单独覆盖资格或补充企业来源国。例如 `{"YRD":{"origins":{"示例企业":"DE"},"days_per_week":3,"months":6}}`。导入中国岗位可给出 `owner` 为“外企”，或 `origin` 为已知的境外集团所在国两字母代码。

## 中国筛选

未指定城市时按全国主要大陆工作地初筛。默认是面向入门岗位的示例条件（本科、0 年经验），不是对求职者经历的判断。招聘类别含校招、社招、实习、学生和科研岗位。先将 examples/config.json 复制到 private/config.json，再按实际情况改动或删去示例值。也可在本地直接临时运行：

```bash
JOB_CONFIG='{"CN":{"areas":["合肥","上海/浦东新区","江苏省"],"degree":"硕士","years":1,"entry_level":false}}' python3 -m seeker --market CN --all
```

- areas 与 priority 的并集是允许范围，priority 优先。仅覆盖 areas 时自动清空原 priority。exclude_areas 优先排除。上海/浦东新区要求两者均出现。仅写上海、未提供区名的岗位无法通过区级精筛。地区词典覆盖常见省市及部分英文别名，可在 regions 自定义地域列表。区域匹配基于工作地点文字，不是地图测距。
- degree 取不限、高中、大专、本科、硕士、博士。按到岗时可用学历设置。years 为工作年限，entry_level 排除明显资深和管理岗。student、fresh 为布尔值，graduation 为毕业年份，graduation_month 格式为 YYYY-MM。专业 majors 取交集，明确要求的 skills 须全部满足。days_per_week、months 用于实习到岗要求。
- kinds 可选 regular、campus、intern、research、student。keywords 追加方向，exclude_keywords 排除关键词。支持职业资格等额外结构化字段，岗位 requires 与个人配置同名值逐项比较。
- 国企背景、私企背景、外企按预设集团背景及人工核对的公司名映射。集团背景不等同于劳动合同签约主体或编制。owners 按完整公司名覆盖。缺少企业性质或个人字段的岗位列入“待核实”，不会猜测为私营。非中国岗位丢弃所有制字段。
- 自动识别明确出现的学历、经历、届别等部分硬条件。复杂的专业、语言、户籍、身份、海外学历认证、可替代条件等需回原帖核实。未写明的限制不会被自动补全。对复杂 JD 可将人工确认的条件写入 requires。

## 来源与边界

| 适配器 | 范围 |
|---|---|
| siemens | 西门子公开 Werkstudent 检索页，按下一页遍历 |
| bosch、smart:SyngentaGroup | SmartRecruiters 列表分页及岗位详情，可增加 smart:公司标识 |
| tencent | 腾讯社会招聘技术类公开接口，分页及条件详情，不含独立校招站 |
| chinahr | 新华英才公开职位首页及详情，仅为样本 |
| greenhouse:标识:企业名 | Greenhouse 公开企业列表与详情 |
| Gmail、JSONL | 可选的提醒、申请记录或其他来源补充 |

中国示例将先正达集团按中国中化旗下集团背景映射，参考[中国中化公开资料](https://www.sinochem.com/sinochem/dzyjj/dj77/gzdt/2026/1/I1461417334940893184.html)。企业关系变化时请更新 owners。中国覆盖有限，尤其是校招与国企，不包含登录后才能读取的招聘平台。其他国家可在 private/config.json 加入对应两位代码、timezone、sources、kinds、areas，使用命令行 --market。Greenhouse 对其他国家需配置 country_name。

遇到限流或接口变化时保留其他来源并给出提示，所有数据源均失败时返回非零退出码。优先使用 ATS 的 applyUrl，其次是具体岗位页。不会绕过登录或验证，不保证每个按钮持续有效。采集只读取岗位，不对第三方招聘网站执行提交。

## 可选 Gmail 只读接入

[workflow.md](workflow.md) 仅用于旧版 ChatGPT 任务。GitHub 不继承连接授权，不向企业投递，不访问 Drive，也不单独巡检 FAU 课题组。只读 OAuth 与 SCAN 二选一即可。

1. 在自己的 Google Cloud 项目启用 Gmail API，配置 OAuth 同意屏幕及测试用户，创建桌面应用客户端。将下载的 JSON 放在 private/ 下。
2. 在自己的电脑运行 `python3 -m seeker.oauth private/client.json`，浏览器完成一次只读授权。生成 private/gmail.json 后本地 DE 自动读取。外部应用测试状态下刷新令牌可能很快过期。
3. 若希望托管运行也能查重，先设置 REPORT_PASSWORD，再将该文件原样保存为 GMAIL_OAUTH Secret。切勿提交文件。需要关闭时删除 Secret 并在 Google 账户撤销授权。
4. 按前一天 09:00（含）至当日 09:00（不含）换算时间戳，分页后按 internalDate 毫秒复核。匹配 60 天内的申请确认、拒信、已发件、草稿。公司明确而岗位不可识别时保守排除该公司。启用邮箱时会读取窗口内邮件和查重候选正文，仅在进程内处理。
5. 支持部分 LinkedIn、Indeed、StepStone、XING 和 ATS 的直接岗位链接。复杂跟踪跳转、模板变化及模糊确认信可能漏识别，邮件候选标为待核实。扩充可信域名使用 mail_hosts，中国启用时设置 gmail 为 true 并提供 mail_cities 或 areas。已知记录可手动写 applied，用 company 配 id 或 title，仅写 company 会排除整家公司。

## 维护

- [调度及加密报告](.github/workflows/daily.yml) · [采集](seeker/sources.py) · [筛选](seeker/core.py) · [邮箱](seeker/mail.py) · [报告](seeker/report.py)
- [本地输入样例](examples/jobs.jsonl)每行一个对象，至少提供 country、company、title、city、url。可补充 id、kind、owner、deadline、description、requires、remote、active。多地用分号分隔。只导入可信的具体 HTTPS 岗位入口。
- CI 在推送与 PR 上跑离线测试。main 提交信息带 [live-check] 时额外对德国及中国公开来源做只读预演，不读取私密信息，不更新历史。

main 提交信息带 [yrd-check] 时运行不带密钥的德国和长三角公开来源联合预演，不发送邮件，不写入投递历史。

维护者可在 main 上更新 daily.yml 或 notify.py 且提交信息含 [digest-check] 时触发一次德国日报检查。未配置 JOB_MAIL 时只预演，不推进去重缓存。
