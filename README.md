# RP Arena

多模型角色扮演并行测试台 —— 在一个页面里让任意多个 LLM 同时跑同一场角色扮演,横向对比提示词方案,导出对话做人工评审。

A local web arena for benchmarking roleplay prompts across multiple LLMs side by side.

![](https://img.shields.io/badge/python-3.9+-blue) ![](https://img.shields.io/badge/deps-flask%20%2B%20requests-green)

## 它解决什么问题

调角色扮演提示词(角色卡/世界书/框架提示词)时,你需要知道:

- 同一套提示词在 Claude / GPT / Gemini / 国产模型上表现差多少?
- 改动一段提示词(比如删掉某条协议、换一种人设写法)前后效果差多少?
- 多轮对话之后,模型会不会越说越多、人设会不会崩?

RP Arena 把这些做成并排卡片:一次群发开局,然后逐卡独立对话,最后一键导出全部对话(带评分槽)做人工评审。

## 效果图

<img width="2532" height="2259" alt="1" src="https://github.com/user-attachments/assets/e17d9629-f595-49c5-ac91-8bd765c212de" />

## 特性

- **三协议渠道**:OpenAI 兼容 `/chat/completions`、Claude 原生 `/v1/messages`、Gemini 原生 `streamGenerateContent`(自动兼容仅实现 SSE 路由的中转);端点/密钥逐渠道自定义,支持第三方中转。
- **配置方案**:多套完整配置(渠道/提示词/卡片 = 一张游戏卡)命名保存,顶栏一键切换;各方案对话历史相互隔离,切换时自动保存;支持新建/另存/重命名/删除,以及导出为独立 JSON 文件与导入。
- **流式输出**(默认开,可按卡片关闭),支持思维预算(自动映射 `reasoning_effort` / `thinking.budget_tokens` / `thinkingConfig.thinkingBudget`)。
- **消息体验**:双边消息 markdown 渲染;每条消息一键复制原文;AI 消息显示消耗 token 与耗时,点击弹出明细(输入/输出/思考 token、总耗时、首字延迟)——token 优先取上游 usage 统计,缺失时本地估算并标注。
- **世界书触发模拟**:`.+` 常驻条目每轮注入,其余条目按关键词扫描最近 N 条消息命中才注入——复现常见角色卡平台的行为。
- **提示词档案 + 替换规则**:框架文件 + 世界书 + 直填的自定义提示词(人设/额外规则)拼装成 System;替换规则逐条「查找 → 替换」编辑,依序作用于拼装结果,不改源文件即可做 A/B 消融、删协议、改措辞等变体;带拼装预览。
- **游戏卡 JSON 导入/导出**:提示词档案可直接从风月平台格式的游戏卡 JSON 提取 `pre_prompt` 与世界书,也可按模板骨架导出(非消息体字段留空)。
- **可视化配置**:渠道(含逐模型连通性测试)、提示词、卡片布局全部在页面「设置」里完成;卡片增删、换渠道/模型/提示词直接在卡片上操作。
- **合并评审导出**:全部会话写入一个 `review.md`,按同渠道/同模型自动组成提示词对照组;每组带独立 `REVIEW_BLOCK`、盲化候选、逐轮完整上下文、评分表与文末身份映射,另附 `scores.csv` 汇总表。
- **Claude Code 伪装与 1M 上下文**(可选):anthropic 渠道可携带 Claude Code 客户端特征头,兼容仅放行 Claude Code 流量的中转;`sk-ant-oat` OAuth token 自动切换 Bearer 授权;模型列表中逐模型勾选 1M 上下文(附带 `context-1m-2025-08-07` beta 头,模型名含 `[1m]` 时恒开)。
- 日间/夜间主题,会话状态落盘,本地日志(`logs/`),发送失败的错误与重试信息保留在卡片上便于排查。

## 快速开始

```bash
pip install flask requests
python rp_arena.py        # 首次运行自动从 config.example.json 生成 config.json
```

打开 http://127.0.0.1:7860 →「设置 → 渠道」填入你的 base_url 和 api_key,对每个模型点「测试」确认连通,然后回主页:

1. 顶部「群发」输入开场描述,发到所有卡片;
2. 每张卡片独立回复、撤销(↩)、重roll(清空⟲后重发);
3. 「导出全部」得到 `exports/<时间戳>/review.md` 合并评审文件与 `scores.csv`;人工可在一个文件中浏览,AI 评审时建议每次只读取一个 `REVIEW_BLOCK`。

`samples/` 内置了一套最小示例(框架提示词 / 世界书 / 用户角色 / 消融变体),开箱即可体验完整流程;替换成你自己的文件即可正式使用。

## 配置说明

`config.json` 为当前活动方案,三大块(全部可在页面里编辑);命名方案的快照存于 `configs/<方案名>.json`:

| 块 | 字段 |
|---|---|
| `channels` | `id` `type`(openai/anthropic/gemini) `base_url` `api_key` `models[]` `cc_disguise` `ctx1m{模型名:true}`(后两项仅 anthropic) |
| `prompts` | `id` `base_prompt_file` `worldbook_file` `persona`(直填自定义提示词) `scan_depth` `replacements[["查找","替换"],...]` |
| `sessions` | `id` `channel` `model` `prompt` `params{temperature,max_tokens,stream,thinking_mode,thinking_budget}` |

顶层 `profile` 字段记录当前方案名,对话历史存于 `state/<方案名>/`。

世界书 JSON 格式见 `samples/sample_worldbook.json` 内注释,兼容常见「世界书模板」导入格式。

## 目录

```
rp_arena.py            # 服务端(单文件 Flask)
ui.html                # 前端(单文件,无构建)
config.example.json    # 配置模板
samples/               # 最小示例提示词
configs/               # 命名配置方案快照(gitignore,含密钥)
state/                 # 会话历史,按方案分目录(gitignore)
exports/               # 导出结果(gitignore)
logs/                  # 运行日志(gitignore)
```

## 注意

- 仅监听 `127.0.0.1`,面向本机使用;`config.json` 与 `configs/` 方案快照均含密钥,已在 `.gitignore` 中排除,请勿提交;「导出所选」得到的方案文件同样含密钥,请勿外传。
- 各家第三方中转对参数支持不一(如 `reasoning_effort`),报错信息会原样透传到卡片和日志里。
