# U校园自动化助手 · 全链路架构设计

> 阶段 0 交付物。依据 docs/U校园启动提示词.md 与参考项目
> reference/ulearning-helper（优学院作业助手，README/HANDOFF/youxueyuan_reply.py 已通读）。
> 架构变更需回写本文档。

## 1. 总体架构

核心模式沿袭参考项目（已实测验证）：**真实浏览器持久化会话 + API 直连 + 真实节奏模拟 + 服务器端/落盘双 checkpoint + 保守防风控**。

```
┌────────────────────────────────────────────────────────────┐
│ uc.py (CLI: login / recon / study / quiz / status)          │
├────────────┬───────────────┬───────────────┬───────────────┤
│ uc_browser │ uc_api        │ uc_study      │ uc_quiz       │
│ 会话/登录/  │ API 直连客户端 │ 心跳模拟刷进度 │ 做题+dry-run  │
│ Cookie固化 │ (recon后填充)  │ +断点续跑     │ +GLM兜底      │
├────────────┴───────────────┴───────────────┴───────────────┤
│ uc_common.py: config/state.json/日志/节奏/进度落盘           │
│ ai_providers.py: GLM→DeepSeek (自参考项目复用)              │
├─────────────────────────────────────────────────────────────┤
│ browser_data/  Playwright 持久化 profile (登录态,勿删)       │
│ docs/  design/progress/recon/state.json/answers/quiz_review │
└─────────────────────────────────────────────────────────────┘
```

数据流：`login` 固化 Cookie → `recon` 抓包+逆向产出接口清单 → `study`/`quiz` 用同一会话直连 API + 驱动真实页面 → 状态落盘 `docs/state.json` → `dashboard` 读状态文件 + tail 日志。

## 2. 目录结构

```
D:\英语U校园自动刷题脚本\
├── uc.py               CLI 入口(subcommand 分发)
├── uc_common.py        配置加载、state.json 读写、rnd/sleep_log、日志前缀约定
├── uc_browser.py       open_browser / 登录检测 / Cookie 固化 / 网络抓包监听
├── uc_api.py           UcApi 类(基于 requests;接口路径 recon 后填充)
├── uc_study.py         study: 课程/单元/节点树 → 心跳模拟 → 断点续跑
├── uc_quiz.py          quiz: 拉题 → 答案(API直供优先, GLM 兜底) → dry-run/commit
├── recon_dump/         recon 抓包产物(请求样本、前端 JS chunk)
├── ai_providers.py     复用参考项目(已验证)
├── dashboard.py/.html  阶段 5 实现(模式照抄参考项目: stdlib http.server + 轮询 tail)
├── config.json         course_id / llm.providers / pace / unipus 域名配置
├── browser_data/       Playwright persistent profile(msedge channel)
├── docs/               本文档 + progress.md + recon.md + state.json + answers.json + quiz_review.md
├── tests/              冒烟测试(纯逻辑不开浏览器 + 在线只读)
└── reference/ulearning-helper/   参考项目(只读,不改动)
```

## 3. 关键设计决策(含理由)

### 3.1 Windows 适配(参考项目按 macOS 写)
| 参考项目写法 | 本项目替代 | 理由 |
|---|---|---|
| `shutil.which("google-chrome")` / `/Applications/...` | Playwright `channel="msedge"`(本机已装 Edge,无 Chrome) | 系统浏览器免下载内核,登录态与真实用户一致 |
| `pgrep -f` / `pkill -P` (dashboard) | `tasklist /FI` / `taskkill /PID /T /F`(或 psutil) | Windows 无 procps |
| `/tmp/*.log` | `docs/logs/` | Windows 无 /tmp;日志集中便于 tail |
| AppleScript/pywebview 桌面壳 | 不做,浏览器访问 dashboard | 通宵任务是 CLI 优先,桌面壳是 macOS 特性 |

### 3.2 无人值守纪律(绝不 input())
参考项目 `prepare_session`/`cmd_login` 里的 `input("按回车 > ")` **全部不采用**。
替代方案:
- `uc login`:打开浏览器到登录页 → **轮询** `looks_logged_in`(Cookie 证据优先、URL/login 页排除、localStorage 兜底),间隔 5s,最长 40 分钟,期间打印倒计时。检测到登录立即 `persist_session_cookies()` 固化并回验。
- 通宵运行中一切等待 = 轮询循环;状态/日志实时落盘,进程被杀可重启续跑。

### 3.3 登录态与 Cookie 固化(照抄参考项目已验证逻辑,域名换 unipus)
- `browser_data/` persistent context + 系统浏览器 channel → 登录一次固化 30 天。
- 固化规则:`expires in (-1,0)` 且 name 匹配 `authorization|token|userinfo` 的会话 Cookie → 改写 `expires=now+30d, secure=True, sameSite=None`,**其余属性原样保留**;改写前备份到 `docs/cookies_backup.json`,改写后立即用 API 调用验证,失败回滚备份。
- 属性修复 `repair_cookie_attributes`:全部 unipus 域 Cookie 统一 `SameSite=None; Secure=True` 重写(优学院踩过的跨子域失效坑)。
- 鉴权:API 客户端遍历 `ctx.cookies()` 拼 `Cookie` 头 + 提取 token 放 `Authorization`(recon 确认 U校园实际用哪个头/是否需要 UA-AUTHORIZATION 类附加头)。

### 3.4 recon 方案(两路并进)
1. **被动抓包**:Playwright `page.on("response")` 全量收集 JSON 响应(方法/URL/状态/payload 样本)落 `recon_dump/capture_*.json`;用户手动打开课程一个单元,脚本挂机记录。
2. **主动逆向**:下载课程页面的 webpack chunk JS 到 `recon_dump/js/`,grep 接口路径与 payload 字面量(参考项目验证过的高效路径);Python 侧直连请求验证,**不在页面里发跨域写请求(CORS 会拦)**。
3. 产出 `docs/recon.md`:节点结构接口、心跳接口、题目接口、提交接口、**题目返回是否直接含正确答案**(重点)、验证码/风控触发条件。

### 3.5 风控策略(宁慢勿快,U校园比优学院严)
- 心跳:recon 确认心跳格式后按**真实节奏**模拟(间隔、时长、进度递增规律照真实客户端),绝不瞬间拉满;若心跳与真实播放强绑定(像优学院 studyrecord/heartbeat 防刷),则**驱动真实播放器 1x 播放**,脚本只等待+翻页+保存。
- 节奏常量(pace,可 config 覆盖):文本页停留 5~15s / 长文 25~45s / 跨节 30~50s / 答题思考 3~9s / quiz 提交间隔 30~50s;所有等待走 `sleep_log` 单行倒计时。
- 同一时间只开一个学习页;同一会话不被多进程共用(进程级互斥锁文件 `docs/.session.lock`)。
- 写操作(上报进度/提交答案)先 dry-run 验证 payload,再 commit;`[save] 返回:2` 类风控信号 → 立即休息 60s+。

### 3.6 断点续跑
- `docs/state.json`:课程树镜像(单元→节点→课件,含 `complete` 以平台返回为准)、`last_run` 摘要、`answers.json`(题目→答案缓存,同题复用)。
- 每完成一个节点:刷新该节点进度(单节点级增量请求)+ `save_state()`。任何时刻被杀,重启后从第一个未完成节点继续;同一节点连续 3 次卡住 → 重扫;重扫仍卡 → 本地标记 `_skipped` 跳过并记录(防死循环,参考项目防卡死模式)。

### 3.7 quiz 答案策略与 dry-run/commit
1. recon 确认接口直接返回正确答案 → 直接采用(优学院经验,重点验证)。
2. 否则 GLM 兜底(`config.json llm.providers`,复用 ai_providers.py;未配 key → 跳过该题并记录)。
3. `uc quiz --unit N` **默认 dry-run**:题目+拟提交答案+依据写 `docs/quiz_review.md`,不发任何写请求;`--commit` 才真实提交,逐题/逐份间隔 30~50s 随机。
4. 答案缓存 `docs/answers.json`(题干 hash → 答案+来源+时间),跨次复用。

### 3.8 日志约定(沿袭参考项目前缀,便于 dashboard tail)
裸 print 到 stdout + tee 到 `docs/logs/<cmd>_<时间>.log`;前缀:`[login]` `[recon]` `[api!]` `[wait]` `[study]` `[save]` `[quiz]` `[ok]` `[skip]` `[error]`;`docs/progress.md` 记决策/坑/修复(早间唯一读品)。

## 4. 各阶段实施要点

| 阶段 | 命令 | 要点 | 验收 |
|---|---|---|---|
| 0 design | — | 本文档 | — |
| 1 login | `uc login` | 轮询登录(≤40min)→固化→`repair_cookie_attributes`→API 冒烟验证 | 用固化会话独立进程可读用户信息 |
| 2 recon | `uc recon` | 抓包挂机+chunk 逆向;**先验证再写死**,不照搬优学院接口假设 | recon.md 覆盖启动提示词列的全部问题 |
| 3 study | `uc study --unit N` | 按心跳接口真实节奏模拟;`--max-nodes`/`--loop` 可选 | 1 个单元真实上报并平台核对 |
| 4 quiz | `uc quiz --unit N [--dry-run]` | 默认 dry-run;`--commit` 才提交(限 1 次真实) | quiz_review.md 产出 |
| 5 dashboard | `python dashboard.py` | stdlib http.server + 轮询 tail(参考项目模式);Windows 进程检测用 tasklist | 页面显示进度/成绩,可一键 dry-run |
| 6 tests | `python -m pytest tests/ -v`(或 unittest) | 纯逻辑(节奏/状态/答案解析/CLI 分发)+在线只读(会话有效性/课程树拉取,标记 skip-if-no-session) | 全绿 |

## 5. 风险清单(启动提示词要求,持续更新)
1. **登录二次验证**:若发现每次登录都要滑块/短信 → Cookie 续期升为最高优先级(recon 后决定方案;当前假设首次人工登录后可长期复用)。
2. **心跳伪造风险**:U校园若有行为心跳(鼠标/焦点),纯 API 心跳可能被判定异常 → 回退"真实播放器驱动"路线。
3. **口语录音题**:参考 17kouyu 虚拟麦克风思路(oral.py),本轮先跳过记 `manual_pages`。
4. **限流**:报错(如 code=2)→ 30~50s 随机退避,连续 3 次 → 休眠 5 分钟。
5. 验证码:ddddocr 自动识别(需 `pip install ddddocr`,recon 确认形态后安装),失败则该操作跳过记录,不阻塞整夜任务。
