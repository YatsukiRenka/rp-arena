# RP Arena 开发文档

面向后续开发者(含 AI 助手)的代码地图与约定。当前版本 v1.2.0。

## 总体结构

当前为零构建、零前端框架:`rp_arena.py`(Flask 服务端)+ `ui.html`(原生 HTML/CSS/JS)+ `updater.py`(独立更新与回滚进程)。前端每次 GET / 时现读文件,**改 ui.html 刷新浏览器即生效;改 rp_arena.py 必须重启进程**。

运行期数据统一在 `data/`(全部 gitignore;`migrate_data_layout()` 在模块导入时把旧版顶层的 config.json/configs/state/usage/logs 整体搬入,新旧同存时不合并):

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
| strip_think | 剥离个别模型泄漏的 `<think>/<thinking>` 块(含未闭合) |
| 配置读写 | `load_cfg/save_cfg`(CFG_LOCK 串行写)、`by_id`(找不到抛 KeyError);`normalize_log_level/apply_log_level` 校正并热切换应用文件日志与 Werkzeug 请求日志等级 |
| build_system | System 拼装:base_prompt 文件 → 世界书注入 → `[用户自定义提示词]`+persona → extra_system(旧字段,兼容)→ replacements 依序整体替换。世界书:`match_type=3 且 key=".+"` 常驻每轮注入;其余按 `_or_`/`_and_` 前缀拆 `@wb@` 关键词,扫描最近 scan_depth 条消息命中注入 |
| think_of | 思维预算档位:off/low(2048)/medium(8192)/high(16384)/custom |
| 三协议调用器 | **统一契约:返回文本增量迭代器,末尾可额外 yield `{'usage':{in,out,think,cache_creation,cache_read}}` 统计 dict**(消费方按 isinstance(dict) 分流)。openai=`/chat/completions`,流式主动请求 `stream_options.include_usage`,不支持该参数的旧中转自动降级重试;anthropic=`/v1/messages`;gemini=统一走 `streamGenerateContent?alt=sse`(官方兼容、部分中转只有这条路由),非流式在内部聚合 |
| anthropic 细节 | `cc_disguise`(默认开):claude-cli UA + x-app + claude-code beta + system 首块 Claude Code 身份句;key 为 `sk-ant-oat` 前缀 → Bearer + oauth beta;模型名含 `[1m]` 或渠道 `ctx1m[模型]` 为真 → 追加 `context-1m-2025-08-07` beta;开思维时 max_tokens 抬到预算之上且不传 temperature |
| list_models | 逐候选路由尝试:先协议原生,失败退 OpenAI 风格 `/v1/models`(Bearer);校验状态码、非 JSON 透出原文、写日志 |
| 配置方案 | `profile` 字段=当前方案名;`snapshot()` 落快照;`s_path` 按 `state/<方案>/` 取会话文件;`migrate_flat_state` 启动时迁移旧平铺文件;/api/profiles 支持 save/new/load/del/rename(rename 连 state 目录一起迁) |
| 用量账本 | 每次成功回复向 `usage/events.jsonl` 追加不含正文的事件(时间/方案/会话/渠道/模型/提示词/usage/耗时/估算);usage 三协议统一口径:`in` = 非缓存输入+缓存创建+缓存命中(openai/gemini 遇中转附带 anthropic 式 cache_creation 时并入总输入)。`/api/usage` 返回 summary(请求数、输入、输出、缓存创建/命中、命中率=`cache_read/cache_known_input`,即只按返回缓存字段的请求计)与 `events` 逐条请求日志(新→旧,默认上限 500,`events_truncated` 报截断数);`POST /api/usage/reset` 清空账本并写 `usage/.reset.json` 标记,reconcile 补写只接受晚于重置时刻的记录;首次启动把旧 state 元数据幂等迁移,旧记录日期以 state 文件 mtime 近似;撤回/清除前先补写异常中断记录;方案重命名原子改写账本归属 |
| 软件更新 | `/api/update/check` 仅在用户点击后读取 GitHub 最新正式 Release;`/api/update/apply` 要求同源自定义标头,重新读取 Release、下载 ZIP、核对大小与 SHA256 后启动独立更新器并退出服务 |
| /api/send | SSE 事件 `{'t':'d'|'retry'|'e'|'done'}`;进流前解析 session/channel/prompt,KeyError → 明确的「配置引用失效」错误事件;per-session threading.Lock;3 次重试(3/6/9s);外发前把消息净化为 `{role,content}`(剥离 meta);成功后先追加用量账本,再把 `meta:{ms,first_ms,usage,usage_event_id,usage_ts}` 存进 assistant 消息,并在 `done.message` 中原样返回已落盘的最终消息 |
| 其他 API | /api/config GET/POST · /api/usage(`profile=*|方案名`、`start/end=YYYY-MM-DD` 的账本聚合,不返回正文)· /api/about(版本/运行环境/隐私状态/AGPL 许可)· /api/models · /api/test_model(非流式 ping,256 tokens)· /api/preview(未保存档案的拼装预览)· /api/file GET/POST(realpath 限制在工具目录内)· /api/sessions · /api/undo · /api/reset · /api/export(GET,同渠道/同模型分组生成 review.md + scores.csv,内存打包 zip 以附件下载,浏览器决定保存位置) |

## 前端(ui.html)

- 全局:`S`(会话+历史)`CFG`(配置)`PROFS`(方案列表);`refresh()` 三者并取。
- 渲染:`render()` 全量(保留滚动位置与输入草稿),`renderCard(i)` 单卡局部重绘(卡内下拉改动只走这个,避免页面弹顶)。
- 消息:`md()` 是安全转义后的逐行轻量 Markdown 解析器(围栏/行内代码、标题、粗斜体、删除线、引用、列表、分隔线和 HTTP(S) 链接);未闭合围栏也会作为代码块显示,适合流式增量重绘。每条消息 mfoot 带复制按钮;AI 消息带「N tok · X.Xs」,点开 `metaPop` 明细浮窗;发送失败信息存 `S[i].err`,随卡片重绘保留,下次成功清除。
- 发送:`send()` 读 SSE,文本增量按动画帧即时重绘 Markdown;收到 `done.message` 后直接写入本地状态并单卡重绘,复制按钮、token、耗时立即可用,不再等待第二次 `/api/sessions`。旧服务端和失败路径仍回退到会话刷新;流结束后若既无 done 也无 e 事件 → 按「服务端无有效响应」处理。
- 设置:通用页可调整布局和日志等级;渠道 `drawCh`/提示词 `drawPr` 均为折叠卡片(`CH_OPEN`/`PR_OPEN` 状态,键=id);**改渠道/档案 id 走 `chRename`/`prRename`,引用它的卡片自动跟随**;替换规则为逐条「查找→替换」行编辑;`importCard`/`exportCard` 对接风月平台游戏卡 JSON(`CARD_TPL` 为模板骨架,导入提取 `pre_prompt`+`world_book` 写入 assets/);方案管理 `profAct`/`exportProf`/`importProf`/`renameProf`。
- 用量/关于:`loadUsage()` 按全部/单方案及起止日期读取 `/api/usage`,汇总瓷砖展示请求数、输入/输出 token、缓存创建/命中 token 与缓存命中率,表格为逐条请求日志(估算行以 `~` 标注、近似日期以 `≈` 标注、缺失字段显示 `—`);`resetUsage()` 确认后调 `POST /api/usage/reset` 清空全部账本;`loadAbout()` 读取 `/api/about`,不暴露路径、密钥或消息正文,并显示 `AGPL-3.0-only`、版权声明与完整许可证入口;更新检查保持手动触发,Release notes 复用 `md()` 渲染,`applyUpdate()` 保存当前配置后才请求安装。
- 响应式:`applyGrid()` 根据视口计算当前可容纳的卡片数,设置中的列数作为上限;CSS 在 900/640/380px 调整顶栏、卡片头、设置弹层、统计表、关于/更新区与文件编辑器,避免窄屏横向溢出。

## 更新器(updater.py)

- `update_manifest.json` 是 Release 的完整受管文件白名单;ZIP 中所有文件必须登记,且清单明确拒绝配置、会话、用量账本、导出、日志、自定义素材、虚拟环境和 Git 元数据路径。
- 主进程只负责重新读取最新 Release、下载和核对 GitHub 资产 SHA256;独立进程等待旧 PID 完全退出后才替换文件,避免 Windows 旧实例抢占端口。
- 更新前备份旧/新清单涉及的全部现存路径;写入使用同目录临时文件加 `os.replace`;旧版受管但新版移除的文件也先备份再删除。
- `requirements.txt` 内容变化时才运行 pip;新服务必须在限定时间内从 `/api/about` 返回目标版本,否则终止新服务、恢复备份并重启旧版本。
- Windows 使用独立可见控制台承载更新后的服务,方便继续用 `Ctrl+C` 停止;其他平台把独立更新过程的控制台输出写入 `.updates/updater-console.log`。

## 前端拆分方向

`ui.html` 已超过适合长期维护的单文件规模。下一步优先做**无框架、无构建的等价拆分**,先降低文件耦合,不同时引入 React/Vue、状态库和打包工具:

```
templates/index.html       # 只保留页面语义结构和弹层骨架
static/css/tokens.css      # 主题变量、颜色与尺寸
static/css/app.css         # 主页卡片、消息和通用控件
static/css/settings.css    # 设置、用量、关于和更新界面
static/js/api.js           # fetch/SSE 与统一错误处理
static/js/state.js         # S/CFG/PROFS 和本地 UI 状态
static/js/render.js        # 卡片、消息和 Markdown 渲染
static/js/sessions.js      # 发送、群发、撤回、清空、导出
static/js/settings.js      # 通用、渠道、提示词、方案和文件编辑
static/js/about.js         # 用量、关于、主题和软件更新
static/js/main.js          # 初始化与事件绑定
```

迁移分三次完成:先把内联 CSS 原样移出并做视觉回归;再把 JS 按职责迁为 ES modules,同时把内联 `onclick/onchange` 改成集中事件绑定;最后才根据复用度决定是否引入组件框架。Flask 改用 `templates/` 与内置 `static/`,静态资源 URL 带 `APP_VERSION` 查询参数避免升级后浏览器继续使用旧缓存。每一步都应保持 API 和界面行为不变,并同步更新 `update_manifest.json`。

## 配置字段速查

见 README「配置说明」。补充:`log_level` 缺省或非法值按 `INFO` 处理,保存配置或切换方案时立即生效;`sessions[].params.stream` 缺省视为 true;`prompts[].persona_file`/`extra_system` 为已废弃但仍生效的兼容字段,界面不再展示。

## 测试环境交付约定

本软件后续每一次功能更改或 Debug 修复都必须同步到用户可访问的测试环境后再交付,不能只停留在源码:

1. 运行与改动范围相称的自动化测试、语法检查和 `git diff --check`。
2. 仅改 `ui.html` 时确认运行实例能读取最新文件并提示浏览器刷新;改 `rp_arena.py`、依赖或启动逻辑时,先确认 7860 端口对应的旧实例,再重启本地测试服务。
3. 请求 `/api/about` 做健康检查,并验证本次涉及的页面或 API 已来自当前工作区版本。
4. 向用户提供测试地址、已同步状态、验证重点和已知限制;用户测试通过前不发布版本。

## 发布流程(GitHub Actions 自动发布)

1. 更新 `APP_VERSION`、`update_manifest.json` 的 `version` 和 `CHANGELOG.md`;版本段内**新增在前、修复在后,有序列表;每个列表项只记录一项面向用户的功能变更或修复,禁止一条合并多个变更**。
2. 本地自查:`python -m unittest discover -s tests` + `python updater.py --validate-manifest --version X.Y.Z`。
3. 中文 commit → `git tag -a vX.Y.Z` → `git push origin main vX.Y.Z`。
4. 推送标签后 `.github/workflows/release.yml` 自动执行:测试 → 校验 `APP_VERSION`/受管清单与标签一致 → `git archive` 打 zip(`.gitattributes` 用 export-ignore 把 `.github` 与自身排除出归档,保证归档与受管清单一致且天然无密钥)→ `--check-archive` 核对 → `.github/release_notes.py` 从 CHANGELOG 提取该版本段生成说明(自动附「推荐使用页面内置自动更新」提示与 CHANGELOG 链接)→ 创建 Release 并上传资产。
5. 发布后确认资产已生成 `sha256:` digest(内置更新器拒绝安装无摘要的资产);Action 失败时按日志修复,删除远端标签重打。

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
- 端口固定单实例:**启动前确认 7860 无旧进程监听**(Windows 允许双绑定,旧进程会抢走请求,极难排查——已踩过)。
