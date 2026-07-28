# RP Arena 开发文档

面向后续开发者(含 AI 助手)的代码地图与约定。当前版本 v2.2.0-alpha.1。

## 总体结构

当前为 `rp_arena.py`（Flask Core）+ `provider_catalog.py` / `catalog/`（统一渠道与模型目录 Module）+ `desktop_launcher.py`（Windows 启动/生命周期 Adapter）+ `frontend/`（Vue 3 + TypeScript）+ Vite 构建链 + `updater.py`（Python 启动版独立更新与回滚进程）。开发时 Vite 提供 HMR 并把相对 `/api/*` 代理给 Flask；生产与 Release 提交固定名的 `static/dist/app.js`、`static/dist/app.css`，仍由 Flask 直接提供并附带 `APP_VERSION` 查询参数。**Node.js 只用于开发和 CI；Windows EXE 不需要 Python，Python 启动版仍保留内置更新和回滚**；改 Vue/TS/CSS 源码后需重新构建生产产物，改 Python Core 或目录 JSON 必须重启进程。

运行期数据统一在 `data/`(全部 gitignore)。源码/Python 启动版默认以项目根为可写目录，Windows portable 版默认以 EXE 同级目录为可写目录，Windows 安装版默认以 `%LOCALAPPDATA%\RP Arena` 为可写目录；三种方式都可在「通用」选择新的专用目录并迁移。打包资源始终只读。存储位置指针优先保存在程序目录，不可写时才退回默认 AppData；它不含密钥或会话。import 模块本身无落盘副作用;`initialize_runtime()` 启动流程依次执行存储根检查、`migrate_data_layout()`(把旧版顶层的 config.json/configs/state/usage/logs 整体搬入,新旧同存时不合并)、运行期目录创建与文件日志初始化:

```
data/config.json          # 当前活动配置(= 当前方案),含密钥
data/configs/<方案>.json   # 命名方案快照,含密钥
data/state/<方案>/<会话id>.json   # 对话历史,按方案隔离
data/usage/events.jsonl    # 追加式用量账本,独立于会话清除操作
data/logs/rp_arena.log    # RotatingFileHandler 5MB×3
.updates/            # Release 下载、最近两份程序备份、更新日志(更新器路径,不迁移)
```

评审导出不再落盘:`GET /api/export` 在内存打包 zip 直接下载。

## 服务端(rp_arena.py)按文件顺序

| 区块 | 要点 |
|---|---|
| 运行根目录 | `_runtime_roots()` 把只读 `RESOURCE_ROOT` 与可写 `HERE` 分开：源码版二者同为仓库根；EXE 安装版资源来自 PyInstaller bundle、数据在 `%LOCALAPPDATA%\\RP Arena`；portable 包通过同级 `portable.flag` 把数据留在解压目录。`_scoped_path` 先读用户素材再回退 bundle samples，`_writable_path` 只写可写根且继续拒绝受管程序文件。 |
| strip_think | 剥离个别模型泄漏的 `<think>/<thinking>` 块(含未闭合) |
| 配置读写 | `load_cfg/save_cfg`(CFG_LOCK 串行写);**活动配置所有写路径统一经 `_save_cfg_locked` 单调递增乐观并发 `rev`**:`GET /api/config` 返回 `rev`,`POST /api/config` 校验客户端 rev,过期返回 409(方案 save/new/load/rename 同样使旧 rev 失效);`by_id`(找不到抛 KeyError);`normalize_log_level/apply_log_level` 校正并热切换日志等级 |
| build_system | System 拼装:base_prompt 文件 → 世界书注入 → `[用户自定义提示词]`+persona → extra_system(旧字段,兼容)→ replacements 依序整体替换。世界书:`match_type=3 且 key=".+"` 常驻每轮注入;其余按前缀拆 `@wb@` 关键词并扫描最近 scan_depth 条消息——`_or_` 任一关键词命中即注入,`_and_` 需全部关键词命中,无前缀视为单关键词 |
| 推理设置兼容 | `legacy_thinking_of` 仅在旧会话尚无渠道专属字段时迁移旧版统一思维预算；新卡片按渠道保存 OpenAI reasoning、Anthropic thinking/effort、Gemini thinking、DeepSeek/Z.AI thinking 与 reasoning effort，OpenAI 兼容渠道不发送厂商私有推理字段 |
| 渠道目录 Module | `provider_catalog.py` 是目录、别名、模型覆盖和安全扩展字段的唯一入口；`catalog/unify_chat_catalog.json` 由固定上游提交确定性生成，硬校验 MIT、71 个预设、353 个模型和 13 类协议。旧 `openai/gemini/deepseek/glm/openai-compatible` 类型只在兼容映射层保留；新配置用 `provider` 绑定预设。 |
| 统一渠道调用器 | **统一契约:返回文本增量迭代器,末尾可额外 yield `{'usage':{in,out,think,cache_creation,cache_read}}` 统计 dict**。`CALLERS` 覆盖 13 个目录协议和 5 个旧类型别名；OpenAI Responses/Chat、Anthropic/Claude Code、Google AI Studio/Vertex/Antigravity/Gemini CLI、GitHub Copilot、OpenAI Codex、xAI Grok Build、Ollama、Zed 都通过独立适配器进入同一消费方。账号型协议当前只消费用户手动提供的 token，不实现 OAuth/设备登录/刷新。 |
| anthropic 细节 | `cc_disguise`(默认开):claude-cli UA + x-app + claude-code beta + system 首块 Claude Code 身份句;key 为 `sk-ant-oat` 前缀 → Bearer + oauth beta;模型名含 `[1m]` 或渠道 `ctx1m[模型]` 为真 → 追加 `context-1m-2025-08-07` beta;开思维时 max_tokens 抬到预算之上且不传 temperature |
| list_models | 目录预设优先返回内置模型列表；动态获取时按协议使用原生模型端点或回退 OpenAI 风格 `/v1/models`，校验状态码、非 JSON 透出原文并写日志 |
| 配置方案 | `profile` 字段=当前方案名;`snapshot()` 落快照;`s_path` 按 `state/<方案>/` 取会话文件;`migrate_flat_state` 启动时迁移旧平铺文件;/api/profiles 支持 save/new/load/del/rename(rename 连 state 目录一起迁) |
| 用量账本 | 每次成功回复向 `usage/events.jsonl` 追加不含正文的事件(时间/方案/会话/渠道/模型/提示词/usage/耗时/估算);全部调用器统一口径:`in` = 非缓存输入+缓存创建+缓存命中(openai/gemini 遇中转附带 anthropic 式 cache_creation 时并入总输入)。`/api/usage` 返回 summary(请求数、输入、输出、缓存创建/命中、命中率=`cache_read/cache_known_input`,即只按返回缓存字段的请求计)与 `events` 逐条请求日志(新→旧,默认上限 500,`events_truncated` 报截断数);`POST /api/usage/reset` 清空账本并写 `usage/.reset.json` 标记,reconcile 补写只接受晚于重置时刻的记录;首次启动把旧 state 元数据幂等迁移,旧记录日期以 state 文件 mtime 近似;撤回/清除前先补写异常中断记录;方案重命名原子改写账本归属 |
| 软件更新 | `/api/update/check` 仅在用户点击后读取 GitHub Release;默认读取最新正式版，用户在「关于」显式允许 Beta 后才读取正式/Beta 中版本最高的 Release，偏好保存在浏览器本地；版本比较遵循 SemVer，稳定版不会被带入 Beta。Python 启动版可由 `/api/update/apply` 下载源码 ZIP、核对大小/SHA256 后启动独立更新器；冻结 EXE 只显示 Release 链接，必须由新版 installer/portable 包升级，绝不能把源码 ZIP 应用到 EXE。 |
| /api/send | SSE 事件 `{'t':'d'|'retry'|'e'|'done'}`;进流前解析 session/channel/prompt,KeyError → 明确的「配置引用失效」错误事件;per-session threading.Lock;3 次重试(3/6/9s);每次发送先解析并冻结渠道预设、模型默认值和扩展字段，重试不重新读取变化中的目录/配置；外发前把消息净化为 `{role,content}`(剥离 meta);成功后先追加用量账本,再把 `meta:{ms,first_ms,usage,usage_event_id,usage_ts}` 存进 assistant 消息,并在 `done.message` 中原样返回已落盘的最终消息 |
| 其他 API | /api/config GET/POST · `/api/catalog`(轻量预设目录) · `/api/catalog/model`(模型解析结果) · /api/usage(`profile=*|方案名`、`start/end=YYYY-MM-DD` 的账本聚合,不返回正文)· /api/about(版本/运行环境/隐私状态/AGPL 许可)· /api/models · /api/test_model(非流式 ping,256 tokens)· /api/preview(未保存档案的拼装预览)· /api/file GET/POST(realpath 限制在工具目录内)· /api/sessions(全部会话) · `/api/sessions/<id>`(单卡恢复,不存在返回 404) · /api/undo · /api/reset · /api/export(GET,同渠道/同模型分组生成 review.md + scores.csv,内存打包 zip 以附件下载,浏览器决定保存位置) |

## 前端（Vue 3 + TypeScript）

- 边界：组件不直接散落 fetch；`frontend/src/api/client.ts` 统一 JSON 错误、POST 和 SSE 解码，`stores/arena.ts` 隐藏 Flask `/api/*`、活动请求、会话刷新和配置保存。后端 API 是前后端之间的稳定 seam。
- 状态：`arena.state` 保存会话、配置、方案、活动发送、临时用户消息和流式文本；组件通过 store 方法执行 CRUD。活动发送期间刷新只更新配置与方案，会话刷新延后到流结束，避免覆盖流式 UI；单卡失败恢复与撤回只读取 `/api/sessions/<id>`。
- 消息：`lib/markdown.ts` 先安全转义再做轻量 Markdown（围栏/行内代码、标题、粗斜体、删除线、引用、列表、分隔线和 HTTP(S) 链接）；`MessageBubble.vue` 负责复制与 token/耗时明细。
- 发送：`api/client.ts::streamSession` 处理 CRLF/LF SSE 分块；store 使用 `AbortController` 中止、处理 `d/retry/e/done` 事件，并以 40ms 的共享刷新节拍合并跨卡增量，成功时直接采用 `done.message`，失败时回退刷新对应会话。各卡流式 Markdown 仍以 120ms 节拍呈现，但最终提交进入共享逐帧队列，每次只更新一张卡，并把下一帧留给黏底滚动后再处理下一张卡，避免群发时多张卡同时重建 Markdown DOM。
- 组件：主页拆为 `AppHeader`、`SessionGrid`、`SessionCard`、`BroadcastDock`；设置按通用、渠道、提示词、用量和关于拆分。渠道/档案 id 重命名仍同步更新所有卡片引用；游戏卡与方案导入导出、文件编辑、提示词预览、模型测试和软件更新均保留。
- 样式：现阶段继续复用 `static/css/{tokens,app,settings}.css`，由 Vite 汇总为单个 `static/dist/app.css`；组件保留既有 class 契约，视觉重构可在不碰 API/store 的情况下单独进行。圆角层级统一由 `--radius-control/card/shell/popover`（10/16/18/14px）管理；`--radius-pill` 只用于徽标、状态点等真正的胶囊/圆形语义。主页网格内容区与顶部、底部浮动栏共用 `--shell-max` 和 `--shell-gutter` 的水平边界。
- 响应式：`SessionGrid.vue` 通过 `ResizeObserver` 缓存网格和群发栏尺寸，并结合视口高度计算列数和双行卡片高度；测得的群发栏高度还会写入网格 CSS 变量，使底部留白随多行群发输入同步增长并始终保留至少 28px 的内容间隔。CSS 继续处理桌面、窄屏、触摸、减少动态、减少透明度和高对比度偏好。
- 长历史：每张卡初始只挂载最近 80 条消息；顶部“加载更早消息”每次再展开 80 条，并用展开前后的 `scrollHeight` 差保持当前阅读锚点。用户在流式期间上滚时，完成消息追加会同步扩大当前可见计数，使窗口起点与阅读内容不前移；仍在底部时则维持固定窗口并继续跟随。此窗口只影响 DOM 呈现，store 和服务端仍保留完整历史，发送、撤回、导出不截断数据。

## 更新器(updater.py)

- `update_manifest.json` 是 Release 的完整受管文件白名单;ZIP 中所有文件必须登记,且清单明确拒绝配置、会话、用量账本、导出、日志、自定义素材、虚拟环境和 Git 元数据路径。
- 主进程只负责重新读取最新 Release、下载和核对 GitHub 资产 SHA256;独立进程等待旧 PID 完全退出后才替换文件,避免 Windows 旧实例抢占端口。
- 更新前备份旧/新清单涉及的全部现存路径;写入使用同目录临时文件加 `os.replace`;旧版受管但新版移除的文件也先备份再删除。
- `requirements.txt` 内容变化时才运行 pip;新服务必须在限定时间内从 `/api/about` 返回目标版本,否则终止新服务、恢复备份并重启旧版本。**回滚只覆盖受管程序文件,不撤销已执行的 pip 安装**——依赖面刻意极小以压低该风险;引入可能不兼容的依赖变更前,需先设计环境级回滚。
- Python 启动版在 Windows 使用独立可见控制台承载更新后的服务，方便继续用 `Ctrl+C` 停止；其他平台把独立更新过程的控制台输出写入 `.updates/updater-console.log`。冻结 EXE 不调用该更新器，避免 `sys.executable + updater.py` 的源码假设失效。

## Windows 桌面发行

- `desktop_launcher.py` 是一个深 Module：其 Interface 是解析现有 CLI 参数、`initialize_runtime()`、启动 loopback Core、等待 `/api/about`、打开默认浏览器并提供“打开/退出”状态窗口；Vue 页面、SSE 与业务逻辑全部仍在 Core 内。再次双击会复用已有 RP Arena 实例，关闭状态窗口会停止本地服务。
- `packaging/build_windows.py` 以 PyInstaller `onedir --windowed` 构建 `RP Arena.exe`，显式携带模板、静态生产产物、样例、渠道目录、配置模板、更新清单与第三方声明。不要改为 onefile：资源定位、portable 数据与安装器覆盖更新都依赖稳定的目录布局。
- `packaging/windows_package.py` 从干净 onedir 目录生成 `windows-portable.zip`，写入 `portable.flag` 以选择同级数据目录，并拒绝把 `data/`/`.updates/` 打进包。`packaging/windows/rp-arena.iss` 生成每用户 Inno Setup 安装器；它默认把程序文件安装到 `%LOCALAPPDATA%\Programs\RP Arena`、数据放在 `%LOCALAPPDATA%\RP Arena`，用户随后可从通用设置迁移到 D 盘或任意专用目录。
- `packaging/smoke_windows.py` 用 `--headless --no-browser` 启动冻结 EXE，轮询 `/api/about` 后清理临时 portable 数据；日常 Windows CI 与标签发布都必须运行它。

## 可迁移本地数据目录

storage_location.py 是这项能力的深 Module。它的 Interface 只有：解析当前资源/程序/数据根、准备一次 copy/switch 迁移、在下一次成功启动后清理旧副本；调用方不应自行拼接数据根或指针路径。其本地文件系统依赖可由临时目录替代测试。

迁移的可搬内容固定为 data、assets、.updates 与历史 exports。新目录必须是绝对路径、可写且不会与当前根形成父子关系；同名内容已存在时拒绝合并。迁移先复制到目标暂存目录，写入位置指针并冻结当前进程的写请求；用户关闭后重新启动，Core 能读取新配置后才清理旧副本。自定义配置文件启动、活跃模型回复和软件更新期间拒绝迁移。位置指针不在更新清单中，Python 更新器与 Windows 安装器均不会覆盖它。

通用设置通过专用的存储迁移端点而非普通配置保存端点调用此 Module。Windows 可调用原生文件夹选择器；其他运行环境可输入绝对路径。浏览器自己的目录选择权限不能代替服务端可写路径，不能把 File System Access handle 当作数据根。

## 前端目录与命令

前端源码与生产产物分离：

```
frontend/index.html        # Vite 开发入口
frontend/src/main.ts       # Vue 启动与全局 CSS 导入
frontend/src/api/          # Flask API 与 SSE 适配层
frontend/src/stores/       # 应用状态与领域操作
frontend/src/components/   # 页面和设置领域组件
frontend/src/lib/          # 无 UI 的安全 Markdown 等纯函数
static/css/                # 现有视觉源码，Vite 统一打包
static/dist/app.{js,css}   # 已提交的固定名生产产物
templates/index.html       # Flask 生产入口，只挂载 Vue 和 dist
provider_catalog.py        # 目录、别名、模型默认值与安全字段合并
catalog/unify_chat_catalog.json # 固定上游提交生成的目录快照
vite.config.ts             # HMR 代理与稳定生产输出
tsconfig*.json             # 浏览器源码与 Vite 配置类型检查
```

开发环境先运行 Python 后端，再运行 `npm install`（后续使用 `npm ci`）与 `npm run dev`，访问 Vite 输出的 `http://127.0.0.1:5173`；可用 `VITE_BACKEND_TARGET` 覆盖默认代理目标 `http://127.0.0.1:7860`。提交前运行 `npm run typecheck` 与 `npm run build`，并提交更新后的固定名 dist；CI 会重新构建并以 `git diff --exit-code -- static/dist` 检查可复现性。新增或删除任何非 `.github` 的受管源码/产物都必须同步更新 `update_manifest.json`。

流式与前端性能门禁位于 `tests/perf_stream_gate.mjs`。先在 7860 启动当前生产构建，再用独立用户目录启动 Chromium，附加 `--remote-debugging-port=9236` 并打开该页面，然后运行 `npm run perf:stream`（端口或页面不同时可追加 `-- <调试端口> <页面 URL>`）。门禁不会调用真实模型或写入真实回复：它会临时拦截浏览器 fetch，检查 3 卡×200 条合成历史首屏只挂载 80 条、展开到 160 条以及流完成追加时锚点误差均不超过 2px；在 1920px 宽度检查主页网格与顶部/底部栏四边误差不超过 1px、群发栏扩展后内容间隔不少于 28px及圆角令牌；在 1440×900、4× CPU 下检查单卡 240 个片段/9,360 字的布局次数≤80、主线程任务≤2,000ms、P95 帧间隔≤50ms、rAF 样本数≥30、主动发送重新跟随和跨轮无旧文本；另以 3 卡各 120 个片段的群发场景强制 P95≤50ms、rAF 样本数≥30及最终 Markdown 内容完整。结束时门禁恢复 CPU 限速并清除设备视口覆盖。

## 审查记录规范（强制）

仓库根目录的 `review/` 是项目的持久审查档案。以下规则适用于人类开发者、任何模型、AI Agent、子代理和自动化工具；聊天回复、临时日志或外部会话记录不能代替仓库内归档。

1. 每次正式的代码、完整项目、性能、安全、架构、UI/UX、可访问性、依赖或发布审查，都必须在 `review/` 新建一份 Markdown，记录过程和结果后才能声明审查完成。
2. 一次审查只归档一份主记录。多个子代理参与时，由主审查者把各探索轨、复核证据和最终判断合并到同一文件，不为每个子代理制造互相割裂的报告。
3. 文件名使用 `YYYY-MM-DD_HHmm_<版本或unreleased>_<范围>-review.md`；时间统一记录为 `Asia/Hong_Kong`（UTC+08:00）的 ISO 8601 时间。文件正文必须再次注明审查日期、开始/结束或量化窗口、归档时间和应用版本。
4. 审查记录至少包含：审查类型与范围、非目标、分支、完整 commit、远端同步状态、版本号、审查开始前的 worktree 状态、执行者/Agent 组织方式、方法与命令或工具、运行环境、逐步过程、分级发现、`file:line` 或等价证据、量化结果、限制与不确定性、修复建议、验证/验收标准，以及审查是否修改了源码或用户数据。
5. 必须明确本次是“完整当前快照审查”还是“固定基点差异审查”。用户要求完整审查时，应检查当前分支、远端、历史结论和 worktree，并覆盖约定范围内的完整实现，禁止只查看相对 `main` 的变更项。
6. 运行时实验必须写清样本、次数、缓存、视口、CPU/GPU 条件和数据来源；合成数据、推断、条件性风险与真实测量必须分开。涉及模型费用、外部写入或破坏性操作时，继续遵守相应授权边界。
7. 报告不得记录 API key、访问令牌、完整敏感配置、私人消息正文或其他秘密。必须对日志和截图做脱敏；测试使用合成数据时要明确标注。
8. 历史记录不可静默覆盖或回写成“从未发生”。复审、修正或验证修复应新建文件，并链接前一份报告；原报告只允许修复不改变结论的明显排版或失效链接。
9. `review/` 下的报告是受管项目文件。新增报告必须同步加入 `update_manifest.json`，提交前运行清单校验与 `git diff --check`，保证源码归档、Release 和更新包不丢失审查历史。
10. 若审查因权限、环境、设备或用户输入而无法完成，仍应保存当前过程、已确认事实、阻塞点和未验证项，并把状态标为“未完成/受阻”，不得把部分结果表述为完整结论。

## 配置字段速查

见 README「配置说明」。补充:`log_level` 缺省或非法值按 `INFO` 处理,保存配置或切换方案时立即生效;`sessions[].params.stream` 缺省视为 true;`prompts[].persona_file`/`extra_system` 为已废弃但仍生效的兼容字段,界面不再展示。

## 测试环境交付约定

本软件后续每一次功能更改或 Debug 修复都必须同步到用户可访问的测试环境后再交付,不能只停留在源码:

1. 前端改动运行 `npm ci`、`npm run typecheck`、`npm run build`；再运行与改动范围相称的 Python 自动化测试、语法检查和 `git diff --check`。
2. 仅改 `templates/` 或 `static/` 时确认运行实例能读取最新文件并提示浏览器刷新；改 `rp_arena.py`、依赖或启动逻辑时，先确认 7860 端口对应的旧实例，再重启本地测试服务。
3. 请求 `/api/about` 做健康检查,并验证本次涉及的页面或 API 已来自当前工作区版本。
4. 向用户提供测试地址、已同步状态、验证重点和已知限制;用户测试通过前不发布版本。

## 发布流程(GitHub Actions 自动发布)

1. 更新 `APP_VERSION`、`package.json`/`package-lock.json`、`update_manifest.json` 的 `version` 和 `CHANGELOG.md`;版本段内**新增在前、修复在后,有序列表;每个列表项只记录一项面向用户的功能变更或修复,禁止一条合并多个变更**。正式版使用 `X.Y.Z`，测试版使用 `X.Y.Z-beta.N`，早期集成分支可使用 `X.Y.Z-alpha.N`。
2. 本地自查:`npm ci` + `npm run build` + `git diff --exit-code -- static/dist` + `python -m unittest discover -s tests` + `python updater.py --validate-manifest --version X.Y.Z[-beta.N]`。Windows 维护环境还应执行 `python -m pip install -r requirements.txt -r requirements-build.txt`、`python packaging/build_windows.py` 与 `python packaging/smoke_windows.py --exe "build/windows/dist/RP Arena/RP Arena.exe"`。
3. 中文 commit → `git tag -a vX.Y.Z[-beta.N]` → `git push origin <发布分支> vX.Y.Z[-beta.N]`。
4. 推送标签后 `.github/workflows/release.yml` 自动执行:Ubuntu 校验 Node/Python、生产构建、测试、受管清单、`git archive` 和源码 ZIP；Windows 构建并烟测 PyInstaller EXE，再生成 `windows-portable.zip` 和 Inno Setup installer；最后汇总 `rp-arena-vX.Y.Z.zip`（Python 内置更新专用）、`python.zip`、`windows-portable.zip`、`windows-installer.exe` 与 `SHA256SUMS.txt` 创建 Release。`.gitattributes` 用 export-ignore 把 `.github`、`packaging/` 和构建依赖排出源码更新 ZIP，保证它继续与受管清单一致且天然无密钥；带连字符的版本自动标记为 GitHub prerelease。
5. 发布后确认所有资产已生成 GitHub `sha256:` digest（Python 内置更新器拒绝安装无摘要的 canonical ZIP），并在一台未安装 Python 的 Windows 虚拟机中验证安装器与 portable；Action 失败时按日志修复，删除远端标签重打。

## MCP 方向(暂不内置)

MCP 对“让 AI 自己读取测试矩阵、检查配置并执行测试”有价值,但不适合直接并入当前主进程。模型调用会产生费用并写入会话历史,而现有 `/api/config` 还包含明文 API 密钥;在权限边界完成前开放自动调用,风险高于便利性。

建议后续以**可选的本地 stdio MCP 进程**单独实现,而不是先开放网络型 Streamable HTTP:

1. 第一阶段只提供脱敏配置摘要、会话列表、用量统计等只读资源,以及 `validate_config`、`preview_prompt` 一类不调用模型的工具。
2. 第二阶段再加入 `test_model`、`run_turn`、`reset_session` 等操作;默认关闭,要求独立测试方案、渠道/模型白名单、单次调用上限和明确确认。
3. MCP 层永不返回 `api_key`,也不接收或转发并非签发给它的访问令牌。
4. `readOnlyHint`、`destructiveHint`、`openWorldHint` 等工具注解只用于向客户端说明意图;费用限制、写入隔离和确认必须由服务端确定性执行。

这样能保留 AI 自动化测试的价值,又不会让一次误调用污染正式历史或产生无上限费用。当前新增的 `/api/usage` 与 `/api/about` 可作为后续只读适配层的稳定边界。协议依据见 [MCP Architecture](https://modelcontextprotocol.io/docs/learn/architecture)、[Tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) 与 [Security Best Practices](https://modelcontextprotocol.io/docs/tutorials/security/security_best_practices)。

## 已知限制 / 待办想法

- 缓存指标依赖上游 usage:OpenAI 标准字段没有通用的 cache creation,Gemini 普通生成通常也只返回 cached content;中转完全不返回缓存字段时无法反推。`prompt_cache_miss_tokens` 只表示未命中,不能当作缓存创建。升级前旧记录没有保存缓存字段,只能按 0 兼容。
- `/api/test_model` 不重试;拥挤中转(503)需手动多点几次。
- 导出评审的「AI 行数」按 `**` 开头行统计,只适配对白格式。
- 未模拟平台的 `pre_text`/`post_text` 用户消息包裹。
- GitHub Copilot、OpenAI Codex、Claude Code、Google Antigravity/Gemini CLI、xAI Grok Build 与 Zed 等账号型协议仅支持手动令牌；自动 OAuth、设备登录、刷新和订阅授权不在当前 Alpha 范围内。
- 端口固定单实例:**启动前确认 7860 无旧进程监听**(Windows 允许双绑定,旧进程会抢走请求,极难排查——已踩过)。
