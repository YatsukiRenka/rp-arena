# 更新日志

本项目更新记录。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/),版本遵循[语义化版本](https://semver.org/lang/zh-CN/)。

## [1.0.0] - 2026-07-17

### 新增

1. **Claude 1M 上下文开关**:anthropic 渠道的模型列表中,每个模型「测试」按钮前新增 `1m` 勾选框。模型名自带 `[1m]` 的恒定开启(勾选并禁用);普通模型名可自行勾选,勾选后为该模型的请求附带 `context-1m-2025-08-07` beta 头,状态按模型名存于渠道的 `ctx1m` 字段。

### 修复

1. **Gemini 渠道「测试」及非流式请求报 400**:部分第三方中转只实现了 `alt=sse` 流式路由,非流式的 `generateContent` 会被拒(`Missing or invalid 'alt' query parameter`)。现统一走 `streamGenerateContent?alt=sse`,非流式场景在内部把流聚合为整段返回,对 Google 官方端点与中转均兼容。
2. **「从上游获取」模型列表报 `Extra data: line 1 column 5 (char 4)`**:上游返回纯文本 `404 page not found` 被当作 JSON 解析所致。`list_models` 现先校验状态码、对非 JSON 响应透出原文片段,并把成败写入日志;gemini / anthropic 渠道在原生路由失败后自动回退到 OpenAI 风格 `/v1/models`(Bearer 鉴权),兼容只认 Bearer 的中转。
