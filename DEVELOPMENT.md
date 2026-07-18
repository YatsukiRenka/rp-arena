# RP Arena 开发文档

面向后续开发者(含 AI 助手)的代码地图与约定。当前版本 v1.1.2。

## 总体结构

零构建、零前端框架:`rp_arena.py`(Flask 单文件服务端,约 860 行)+ `ui.html`(单文件前端,原生 JS,约 650 行)。前端每次 GET / 时现读文件,**改 ui.html 刷新浏览器即生效;改 rp_arena.py 必须重启进程**。

运行期数据目录(全部 gitignore):

```
config.json          # 当前活动配置(= 当前方案),含密钥
configs/<方案>.json   # 命名方案快照,含密钥
state/<方案>/<会话id>.json   # 对话历史,按方案隔离
exports/<时间戳>/    # 评审导出(review.md 合并全文 + scores.csv)
logs/rp_arena.log    # RotatingFileHandler 5MB×3
```

## 服务端(rp_arena.py)按文件顺序

| 区块 | 要点 |
|---|---|
| strip_think | 剥离个别模型泄漏的 `<think>/<thinking>` 块(含未闭合) |
| 配置读写 | `load_cfg/save_cfg`(CFG_LOCK 串行写)、`by_id`(找不到抛 KeyError);`normalize_log_level/apply_log_level` 校正并热切换应用文件日志与 Werkzeug 请求日志等级 |
| build_system | System 拼装:base_prompt 文件 → 世界书注入 → `[用户自定义提示词]`+persona → extra_system(旧字段,兼容)→ replacements 依序整体替换。世界书:`match_type=3 且 key=".+"` 常驻每轮注入;其余按 `_or_`/`_and_` 前缀拆 `@wb@` 关键词,扫描最近 scan_depth 条消息命中注入 |
| think_of | 思维预算档位:off/low(2048)/medium(8192)/high(16384)/custom |
| 三协议调用器 | **统一契约:返回文本增量迭代器,末尾可额外 yield `{'usage':{in,out,think}}` 统计 dict**(消费方按 isinstance(dict) 分流)。openai=`/chat/completions`;anthropic=`/v1/messages`;gemini=统一走 `streamGenerateContent?alt=sse`(官方兼容、部分中转只有这条路由),非流式在内部聚合 |
| anthropic 细节 | `cc_disguise`(默认开):claude-cli UA + x-app + claude-code beta + system 首块 Claude Code 身份句;key 为 `sk-ant-oat` 前缀 → Bearer + oauth beta;模型名含 `[1m]` 或渠道 `ctx1m[模型]` 为真 → 追加 `context-1m-2025-08-07` beta;开思维时 max_tokens 抬到预算之上且不传 temperature |
| list_models | 逐候选路由尝试:先协议原生,失败退 OpenAI 风格 `/v1/models`(Bearer);校验状态码、非 JSON 透出原文、写日志 |
| 配置方案 | `profile` 字段=当前方案名;`snapshot()` 落快照;`s_path` 按 `state/<方案>/` 取会话文件;`migrate_flat_state` 启动时迁移旧平铺文件;/api/profiles 支持 save/new/load/del/rename(rename 连 state 目录一起迁) |
| /api/send | SSE 事件 `{'t':'d'|'retry'|'e'|'done'}`;进流前解析 session/channel/prompt,KeyError → 明确的「配置引用失效」错误事件;per-session threading.Lock;3 次重试(3/6/9s);外发前把消息净化为 `{role,content}`(剥离 meta);成功后把 `meta:{ms,first_ms,usage}` 存进 assistant 消息 |
| 其他 API | /api/config GET/POST · /api/usage(当前方案聚合,不返回正文)· /api/about(版本/运行环境/隐私状态/AGPL 许可)· /api/models · /api/test_model(非流式 ping,256 tokens)· /api/preview(未保存档案的拼装预览)· /api/file GET/POST(realpath 限制在工具目录内)· /api/sessions · /api/undo · /api/reset · /api/export(同渠道/同模型分组生成单一 review.md + scores.csv) |

## 前端(ui.html)

- 全局:`S`(会话+历史)`CFG`(配置)`PROFS`(方案列表);`refresh()` 三者并取。
- 渲染:`render()` 全量(保留滚动位置与输入草稿),`renderCard(i)` 单卡局部重绘(卡内下拉改动只走这个,避免页面弹顶)。
- 消息:`md()` 轻量 markdown(先 esc 再替换;代码块/行内码/标题/粗斜体/引用/列表/hr);每条消息 mfoot 带复制按钮;AI 消息带「N tok · X.Xs」,点开 `metaPop` 明细浮窗;发送失败信息存 `S[i].err`,随卡片重绘保留,下次成功清除。
- 发送:`send()` 读 SSE;流结束后若既无 done 也无 e 事件 → 按「服务端无有效响应」处理(对应 500 等非 SSE 响应)。
- 设置:通用页可调整布局和日志等级;渠道 `drawCh`/提示词 `drawPr` 均为折叠卡片(`CH_OPEN`/`PR_OPEN` 状态,键=id);**改渠道/档案 id 走 `chRename`/`prRename`,引用它的卡片自动跟随**;替换规则为逐条「查找→替换」行编辑;`importCard`/`exportCard` 对接风月平台游戏卡 JSON(`CARD_TPL` 为模板骨架,导入提取 `pre_prompt`+`world_book` 写入 assets/);方案管理 `profAct`/`exportProf`/`importProf`/`renameProf`。
- 用量/关于:`loadUsage()` 读取 `/api/usage`,把上游精确 usage 与字符数估算分栏展示;`loadAbout()` 读取 `/api/about`,不暴露路径、密钥或消息正文,并显示 `AGPL-3.0-only`、版权声明与完整许可证入口。
- 注意:`esc()` 不转义单引号——模板串里给 HTML 属性拼值时只用双引号包裹。

## 配置字段速查

见 README「配置说明」。补充:`log_level` 缺省或非法值按 `INFO` 处理,保存配置或切换方案时立即生效;`sessions[].params.stream` 缺省视为 true;`prompts[].persona_file`/`extra_system` 为已废弃但仍生效的兼容字段,界面不再展示。

## 发布流程

1. 更新 `CHANGELOG.md`:版本段内**新增在前、修复在后,有序列表;每个列表项只记录一项面向用户的功能变更或修复**。
2. 中文 commit → `git tag -a vX.Y.Z` → `git push origin main vX.Y.Z`。
3. `git archive --format=zip -o rp-arena-vX.Y.Z.zip vX.Y.Z`(只含跟踪文件,天然无密钥;打包前核对无 config/configs/state)。
4. GitHub REST API 建 release(tag_name/name/body=changelog 摘要)并上传 zip 资产。
5. release notes 末尾链接 CHANGELOG.md。

## MCP 方向(暂不内置)

MCP 对“让 AI 自己读取测试矩阵、检查配置并执行测试”有价值,但不适合直接并入当前主进程。模型调用会产生费用并写入会话历史,而现有 `/api/config` 还包含明文 API 密钥;在权限边界完成前开放自动调用,风险高于便利性。

建议后续以**可选的本地 stdio MCP 进程**单独实现,而不是先开放网络型 Streamable HTTP:

1. 第一阶段只提供脱敏配置摘要、会话列表、用量统计等只读资源,以及 `validate_config`、`preview_prompt` 一类不调用模型的工具。
2. 第二阶段再加入 `test_model`、`run_turn`、`reset_session` 等操作;默认关闭,要求独立测试方案、渠道/模型白名单、单次调用上限和明确确认。
3. MCP 层永不返回 `api_key`,也不接收或转发并非签发给它的访问令牌。
4. `readOnlyHint`、`destructiveHint`、`openWorldHint` 等工具注解只用于向客户端说明意图;费用限制、写入隔离和确认必须由服务端确定性执行。

这样能保留 AI 自动化测试的价值,又不会让一次误调用污染正式历史或产生无上限费用。当前新增的 `/api/usage` 与 `/api/about` 可作为后续只读适配层的稳定边界。协议依据见 [MCP Architecture](https://modelcontextprotocol.io/docs/learn/architecture)、[Tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) 与 [Security Best Practices](https://modelcontextprotocol.io/docs/tutorials/security/security_best_practices)。

## 已知限制 / 待办想法

- openai 渠道流式 usage 依赖中转是否回传(未主动传 `stream_options.include_usage`,怕部分中转 400);缺失时前端按字符数/2 估算并标注。
- `/api/test_model` 不重试;拥挤中转(503)需手动多点几次。
- 导出评审的「AI 行数」按 `**` 开头行统计,只适配对白格式。
- 未模拟平台的 `pre_text`/`post_text` 用户消息包裹。
- 端口固定单实例:**启动前确认 7860 无旧进程监听**(Windows 允许双绑定,旧进程会抢走请求,极难排查——已踩过)。
