# RP Arena

多模型角色扮演并行测试台 —— 在一个页面里让任意多个 LLM 同时跑同一场角色扮演,横向对比提示词方案,导出对话做人工评审。

A local web arena for benchmarking roleplay prompts across multiple LLMs side by side.

![](https://img.shields.io/badge/python-3.9+-blue) ![](https://img.shields.io/badge/deps-flask%20%2B%20requests-green) [![](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)

## 它解决什么问题

调角色扮演提示词(角色卡/世界书/框架提示词)时,你需要知道:

- 同一套提示词在 Claude / GPT / Gemini / Z.AI / DeepSeek / 其他开源模型上表现差多少?
- 改动一段提示词(比如删掉某条协议、换一种人设写法)前后效果差多少?
- 多轮对话之后,模型会不会越说越多、人设会不会崩?

RP Arena 把这些做成并排卡片:一次群发开局,然后逐卡独立对话,最后一键导出全部对话(带评分槽)做人工评审。

## 效果图

<img width="3085" height="1837" alt="image" src="https://github.com/user-attachments/assets/4b0a963c-b058-4b0d-9ee2-00ea37afc594" />

## 特性

- **统一渠道目录**:内置 `vscode-unify-chat-provider` 的 71 个渠道预设、353 个模型定义和 13 类协议适配，覆盖 OpenAI、Anthropic/Claude Code、Google AI Studio/Vertex/Antigravity/Gemini CLI、GitHub Copilot、OpenAI Codex、xAI Grok Build、Ollama、Zed 及常见中转；端点、凭据、模型和渠道特有字段可逐渠道配置。
- **配置方案**:多套完整配置(渠道/提示词/卡片 = 一张游戏卡)命名保存,顶栏一键切换;各方案对话历史相互隔离,切换时自动保存;支持新建/另存/重命名/删除,以及导出为独立 JSON 文件与导入。
- **流式输出**(默认开,可按卡片关闭),卡片按渠道显示官方原生的推理设置,不再把不同厂商的推理机制混成同一个“思维预算”。
- **消息体验**:双边消息 Markdown 渲染,AI 流式回复期间即时排版;回复完成后复制按钮、token 与耗时统计立即可用。点击统计可查看输入/输出/思考、缓存创建/命中 token、缓存命中率、总耗时和首字延迟——token 优先取上游 usage,缺失时本地估算并标注。长对话初始只加载最近 80 条消息,向上滚动可逐段加载更早历史,不影响发送、撤回和导出。
- **世界书触发模拟**:`.+` 常驻条目每轮注入,其余条目按关键词扫描最近 N 条消息命中才注入——复现常见角色卡平台的行为。
- **提示词档案 + 替换规则**:框架文件 + 世界书 + 直填的自定义提示词(人设/额外规则)拼装成 System;替换规则逐条「查找 → 替换」编辑,依序作用于拼装结果,不改源文件即可做 A/B 消融、删协议、改措辞等变体;带拼装预览。
- **游戏卡 JSON 导入/导出**:提示词档案可直接从风月平台格式的游戏卡 JSON 提取 `pre_prompt` 与世界书,也可按模板骨架导出(非消息体字段留空)。
- **可视化配置与响应式布局**:渠道(含逐模型连通性测试)、提示词、卡片布局和 Debug / Info / Warning / Error 日志等级全部在页面「设置」里完成;顶栏、卡片、设置、统计和关于页会自动适配桌面与移动端宽度。
- **用量统计、关于与安全更新**:用独立本地账本按全部或单个配置方案、任意日期区段汇总请求数、输入、输出、缓存创建、缓存命中和缓存命中率,并展示逐条请求日志(时间/卡片/渠道/模型/提示词/token/耗时);清空会话不会清除历史用量,「清空记录」按钮可手动重置全部账本。关于页显示版本、运行环境与本地隐私说明,并以 Markdown 展示 GitHub Release 更新说明,支持手动检查、校验和安装。
- **合并评审导出**:全部会话写入一个 `review.md`,按同渠道/同模型自动组成提示词对照组;每组带独立 `REVIEW_BLOCK`、盲化候选、逐轮完整上下文、评分表与文末身份映射,另附 `scores.csv` 汇总表。
- **Claude Code 伪装与 1M 上下文**(可选):anthropic 渠道可携带 Claude Code 客户端特征头,兼容仅放行 Claude Code 流量的中转;`sk-ant-oat` OAuth token 自动切换 Bearer 授权;模型列表中逐模型勾选 1M 上下文(附带 `context-1m-2025-08-07` beta 头,模型名含 `[1m]` 时恒开)。
- **账号型渠道的 Alpha 边界**:GitHub Copilot、OpenAI Codex、Claude Code、Google Antigravity/Gemini CLI、xAI Grok Build 与 Zed 已接入请求协议和特有字段，但当前只接受你已经取得的访问令牌及必要账号字段，不会代替官方客户端执行 OAuth、设备登录、令牌刷新或订阅授权。
- 日间/夜间主题,会话状态落盘,本地日志(`logs/`),发送失败的错误与重试信息保留在卡片上便于排查。

## 快速开始

### Windows 用户（推荐，无需安装 Python）

在 GitHub Release 中按下表选择一个文件下载：

| 文件 | 适用场景 | 使用方式 |
|---|---|---|
| `rp-arena-vX.Y.Z-windows-installer.exe` | 大多数 Windows 用户 | 双击安装；桌面与开始菜单会创建快捷方式。 |
| `rp-arena-vX.Y.Z-windows-portable.zip` | 不想安装、希望放在 U 盘或独立文件夹 | 解压后双击 `RP Arena.exe`。配置与记录会保存在该文件夹。 |
| `rp-arena-vX.Y.Z-python.zip` | 已经有 Python 3.9+ 的用户 | 解压后双击「安装依赖并启动.bat」。 |

Windows EXE 会自动打开浏览器中的 RP Arena 页面，同时保留一个小的「正在运行」窗口；关闭该窗口即可停止本机服务。安装版首次运行默认把配置、密钥、会话和日志放在 `%LOCALAPPDATA%\RP Arena\data\`；可随时从「设置 → 通用」迁移到 D 盘或任意专用目录，卸载程序不会删除这些数据。

### 将本地数据移到 D 盘或其他位置

首次启动后，打开「设置 → 通用 → 本地数据目录」，选择或输入一个新的专用文件夹（例如 D:\RP Arena Data），再点「迁移并重启」。程序会复制配置、API 密钥、会话、用量、日志、自定义素材和更新缓存；随后关闭「RP Arena 正在运行」窗口并重新打开程序。新目录成功启动后，旧副本才会自动清理。

请选择空的专用文件夹，不要直接选择磁盘根目录，也不要选择当前数据目录的父/子目录。portable 版如果改到外部目录，数据将不再随解压文件夹移动；用自定义配置文件启动的高级用法不支持从设置页迁移。

### Python 启动版

```bash
pip install flask requests
python rp_arena.py        # 首次运行自动从 config.example.json 生成 data/config.json
```

打开 http://127.0.0.1:7860 →「设置 → 渠道」填入你的 base_url 和 api_key,对每个模型点「测试」确认连通,然后回主页:

1. 顶部「群发」输入开场描述,发到所有卡片;
2. 每张卡片独立回复、撤销(↩)、重roll(清空⟲后重发);
3. 「导出全部」直接下载一个 zip(内含 `review.md` 合并评审文件与 `scores.csv`),保存位置由浏览器决定;人工可在一个文件中浏览,AI 评审时建议每次只读取一个 `REVIEW_BLOCK`。

`samples/` 内置了一套最小示例(框架提示词 / 世界书 / 用户角色 / 消融变体),开箱即可体验完整流程;替换成你自己的文件即可正式使用。Python 启动 ZIP 中也提供「启动 RP Arena.bat」与「安装依赖并启动.bat」，无需手动输入命令。

### 前端开发

从 v2.0.0 起，前端使用 Vue 3、TypeScript 与 Vite。Windows EXE 与普通 Python 使用均**不需要 Node.js**：Release 已包含 Vue 生产构建。只有修改前端源码时才需要 Node.js 20.19+ 或 22.12+：

```bash
# 终端 1：Flask API
python rp_arena.py

# 终端 2：Vue HMR 开发页（首次可用 npm install，之后用 npm ci）
npm ci
npm run dev             # http://127.0.0.1:5173，/api 自动代理到 7860

npm run typecheck       # TypeScript / Vue SFC 类型检查
npm run build           # 生成 static/dist/app.js 与 app.css
```

若后端不在默认地址，可在启动 Vite 前设置 `VITE_BACKEND_TARGET`。生产构建使用固定文件名并提交进仓库，因此 Flask、Release ZIP、内置更新器和回滚流程都不需要在用户机器上调用 npm。

## 更新

Windows EXE 安装版和 portable 版当前通过下载新版 Release 升级：安装版运行新版 `windows-installer.exe` 覆盖安装即可；portable 版解压到新目录后保留原先在「通用」里选定的数据目录（默认时为旧目录的 `data/` 与 `assets/`）。Python 启动版继续支持下面的页面内置更新。

### Python 启动版关于页一键更新

从包含内置更新器的版本开始,打开「设置 → 关于」:

1. 默认点「检查更新」查看最新正式版、更新说明和安装包大小；若希望试用预发布版，先勾选旁边的「允许 Beta 更新」。此偏好只保存在当前浏览器，切换后需要重新检查版本。
2. 有新版本时点「下载并更新」;当前设置会先保存,安装包通过 GitHub 提供的 SHA256 摘要校验后才会执行。
3. 服务自动退出,独立更新器备份受管程序文件、安装新版本并重新启动。
4. `/api/about` 健康检查通过后页面自动刷新;安装或启动失败时,更新器自动恢复旧程序文件并重新启动旧版本。

更新器只替换 `update_manifest.json` 声明的程序文件,不会覆盖或上传 `data/`(配置、密钥、会话、用量)、`.venv/`、自定义 `assets/` 以及旧版顶层数据目录。最近两份程序备份保存在 `.updates/backups/`,排错日志在 `.updates/updater.log`。Windows 更新时会打开一个新的服务窗口,之后仍可在该窗口按 `Ctrl+C` 停止服务。

检查更新只在你点击按钮后访问 GitHub,不会发送配置、密钥、会话或用量统计。Windows EXE 版可以检查版本并跳转到 Release，但不会把源码 ZIP 应用到 EXE；请选择对应的新安装器或 portable 包。

### 手动更新

手动更新前先在运行 RP Arena 的终端按 `Ctrl+C` 停止服务。建议备份以下本地数据:

- `data/`:当前配置与 API 密钥(`data/config.json`)、命名方案(`data/configs/`)、对话历史(`data/state/`)、用量账本(`data/usage/`)全在这一个目录里;`data/logs/` 通常不必保留。
- 自己添加并被提示词档案引用的文件,例如 `assets/` 下的提示词和世界书。
- 旧版本升级而来的安装可能还有顶层 `exports/` 等历史目录,按需保留。

### 使用 Git 克隆的安装

在项目目录执行:

```bash
git pull --ff-only
python -m pip install -r requirements.txt
python rp_arena.py
```

运行前可用 `git status` 检查自己是否修改过代码或示例文件;有本地改动时先自行备份或提交,再更新。若浏览器仍显示旧界面,使用 `Ctrl+F5` 强制刷新。

### 使用 Python 启动 ZIP 的安装/更新

1. 下载 `rp-arena-vX.Y.Z-python.zip` 并解压到一个新目录，不要直接用整个压缩包覆盖旧目录。
2. 从旧目录复制 `data/` 整个目录(旧版布局则复制 `config.json`、`configs/`、`state/`、`usage/`,新版本启动时会自动迁入 `data/`),以及自己添加的提示词/世界书文件到新目录。
3. 不要用旧版的 `rp_arena.py`、`templates/`、`static/` 或 `config.example.json` 覆盖新版本。
4. 双击「安装依赖并启动.bat」，或在新目录执行 `python -m pip install -r requirements.txt` 后运行 `python rp_arena.py`。
5. 确认配置、历史和界面正常后,再删除旧目录。

现有配置与历史会由新版本直接读取;程序不会在更新时主动删除这些本地数据。

## 卸载

1. Windows 安装版：先关闭「RP Arena 正在运行」窗口，再在 Windows「已安装的应用」中卸载 RP Arena。若也要清除密钥、会话和日志，先在「设置 → 通用」确认当前本地数据目录；未迁移过时它是 `%LOCALAPPDATA%\RP Arena\`。
2. Windows portable 版：先关闭运行窗口；如需保留数据，备份「设置 → 通用」显示的本地数据目录（默认是解压目录的 `data/` 与 `assets/`），随后删除整个解压目录。
3. Python 启动版：在运行终端按 `Ctrl+C` 停止服务；如需保留数据，先备份 `data/` 与自定义提示词/世界书文件，随后删除项目目录即可。
4. Python 版如果依赖安装在 RP Arena 专用虚拟环境中，直接删除 `.venv/` 即可；如果曾全局安装且确定没有其他 Python 项目使用它们，可执行 `python -m pip uninstall flask requests`。
5. 若要清除最后一项浏览器偏好，删除 `http://127.0.0.1:7860` 的站点数据；其中只保存日间/夜间主题。

## 配置说明

`data/config.json` 为当前活动方案,主要字段均可在页面里编辑;命名方案的快照存于 `data/configs/<方案名>.json`:

| 块 | 字段 |
|---|---|
| 顶层 | `port` `profile` `log_level`(`DEBUG`/`INFO`/`WARNING`/`ERROR`) |
| `channels` | `id` `type` `provider`(71 个内置预设之一) `base_url` `api_key` `auth_type` `models[]` `project` `location` `account_id` `api_format` `extra_headers` `extra_body` `model_options`；旧 `openai`/`gemini`/`deepseek`/`glm`/`openai-compatible` 类型继续兼容 |
| `prompts` | `id` `base_prompt_file` `worldbook_file` `persona`(直填自定义提示词) `scan_depth` `replacements[["查找","替换"],...]` |
| `sessions` | `id` `channel` `model` `prompt` `params{temperature,max_tokens,stream,…渠道专属推理字段}` |

顶层 `profile` 字段记录当前方案名,对话历史存于 `data/state/<方案名>/`。

### 渠道、模型与特有字段

新建渠道时可直接选择内置预设；页面会自动带入协议类型、官方地址、凭据种类和该预设声明的模型。目录包含以下 13 个协议类型：

`openai-responses`、`openai-chat-completion`、`anthropic`、`claude-code`、`google-ai-studio`、`google-vertex-ai`、`google-antigravity`、`google-gemini-cli`、`github-copilot`、`openai-codex`、`xai-grok-build`、`ollama`、`zed`。

卡片会按模型目录合并默认 `temperature`、`top_p`、`top_k`、输出上限、推理/摘要/服务等级/verbosity 等字段。渠道、模型和卡片还可分别追加安全的 `extra_headers` / `extra_body`；认证标头、消息、模型、工具等结构字段由后端保留，不能借此覆盖。

| 类型 | 新建时预填的官方 `base_url` | 卡片专属设置 |
|---|---|---|
| OpenAI | `https://api.openai.com/v1` | Responses API 的 `reasoning.effort` 与 `reasoning.mode` |
| Anthropic | `https://api.anthropic.com` | adaptive/disabled/manual thinking、展示方式、`output_config.effort`、旧模型手动 token 预算 |
| Gemini | `https://generativelanguage.googleapis.com` | Interactions/GenerateContent、`thinking_level`、`thinking_summaries` 或旧接口的 `thinkingBudget` |
| Deepseek | `https://api.deepseek.com` | `thinking.type`、`reasoning_effort`(`high`/`max`)；启用思考时自动省略 `temperature` |
| Z.AI | `https://api.z.ai/api/paas/v4` | `thinking.type` 与 `reasoning_effort`（后者仅 GLM-5.2 及以上）；旧 `type: "glm"` 配置仍可直接读取 |
| OpenAI兼容 | 手动填写 | 仅通用 Chat Completions 参数，不自动发送厂商私有推理字段 |

切换渠道类型时，地址为空或仍是原类型的官方地址，才会替换为目标类型的官方地址；任何其他已填地址都会原样保留。旧卡片里的 `thinking_mode` / `thinking_budget` 仍可读取；在卡片参数中保存后会迁移为当前渠道的专属字段。

`GET /api/catalog` 返回轻量渠道目录，`GET /api/catalog/model?channel=<渠道id>&model=<模型id>` 返回合并后的模型默认值。完整目录来自 `smallmain/vscode-unify-chat-provider` 固定提交 `834a9df34d9e172d7bf9e37182073da5793beef5`；来源与 MIT 许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

世界书 JSON 格式见 `samples/sample_worldbook.json` 内注释,兼容常见「世界书模板」导入格式。

## 目录

```
rp_arena.py            # 服务端(单文件 Flask)
provider_catalog.py     # 渠道/模型目录解析、兼容别名与安全字段合并
catalog/                # 固定上游提交生成的渠道/模型目录
desktop_launcher.py     # Windows EXE 启动/单实例/退出状态窗口
frontend/              # Vue 3 + TypeScript 源码与 Vite 开发入口
  └─ src/api/          #   Flask JSON/SSE 适配层
  └─ src/stores/       #   会话、配置、方案与流式状态
  └─ src/components/   #   主界面及按领域拆分的设置组件
templates/index.html   # Flask 生产挂载入口
static/css/            # 主题、主界面和设置样式源码
static/dist/           # 已提交的 Vite 生产构建(app.js/app.css)
package.json           # HMR、类型检查和生产构建命令
vite.config.ts         # /api 开发代理与固定名产物配置
updater.py             # 独立安装、健康检查与回滚进程
update_manifest.json   # Release ZIP 的受管程序文件清单
packaging/             # PyInstaller、portable ZIP 与 Inno Setup 构建脚本
requirements-build.txt # 仅 CI/维护者使用的 EXE 构建依赖
THIRD_PARTY_NOTICES.md  # 第三方目录来源与许可证声明
config.example.json    # 配置模板
samples/               # 最小示例提示词
tests/                 # 单元测试
data/                  # 全部运行期数据(gitignore,含密钥)
  ├─ config.json       #   当前活动方案
  ├─ configs/          #   命名配置方案快照
  ├─ state/            #   会话历史,按方案分目录
  ├─ usage/            #   追加式用量账本,独立于会话历史
  └─ logs/             #   运行日志
.updates/              # 更新下载、程序备份与更新日志(gitignore)
```

源码/Python 启动版默认把数据放在项目目录；Windows portable 版默认放在解压后的 `RP Arena/data/`；Windows 安装版首次默认放在 `%LOCALAPPDATA%\RP Arena\data/`。三种方式都可从「设置 → 通用」迁移到自选专用目录，且都不会把运行数据打进 Release 包。

## 注意

- 仅监听 `127.0.0.1`,面向本机使用;`data/` 下的活动配置与方案快照均含密钥,已在 `.gitignore` 中排除,请勿提交;「导出所选」得到的方案文件同样含密钥,请勿外传。若用 `--host` 绑定非回环地址,同网段任何客户端都能读取配置(含密钥)并使用你的渠道——启动时会打印警告,仅在完全可信的网络中这样做。
- 首次升级到独立用量账本时,程序会把现有会话中的统计元数据迁入 `usage/`。旧消息没有单独保存发送日期,因此其日期区段按对应会话文件的最后修改日近似归档。
- 缓存统计取自上游 usage,不会根据提示词长度猜测。各渠道统一口径:输入 = 非缓存输入 + 缓存创建 + 缓存命中;OpenAI 兼容接口通常只返回缓存命中,Anthropic 可返回缓存创建与命中,Gemini 通常只返回缓存命中。命中率只按返回了缓存字段的请求计算;完全不返回缓存字段的中转计入"缓存未知"。升级前已经保存的旧 usage 不含缓存字段,无法追溯恢复。
- 各家第三方中转对参数支持不一(如 `reasoning_effort`),报错信息会原样透传到卡片和日志里。
- 渠道目录声明的是协议、端点、模型和参数支持，不等于自动获得对应服务权限；账号型渠道仍需手动提供有效令牌，且上游若变更私有协议可能需要更新本 Alpha 适配。

## 许可证

Copyright (C) 2026 Yatsuki Renka

除非文件另有说明,本项目以 [GNU Affero General Public License v3.0 only](LICENSE) 发布。你可以使用、修改、分发和商业使用本项目,但分发衍生版本或通过网络向用户提供修改版服务时,必须依照 AGPL-3.0-only 向相应用户提供完整对应源码并保留同一许可证。

如需在不遵守 AGPL 开源义务的情况下进行闭源集成或发布,请通过 [GitHub](https://github.com/YatsukiRenka) 与作者另行协商授权。
