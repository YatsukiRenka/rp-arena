# Alpha 渠道扩展交接

最后更新：2026-07-28

工作分支：`alpha`

目标版本：`2.2.0-alpha.1`

基线提交：`3e965e070c66fb5619bbe8a320a20f63e156cb59`（v2.1.0）

上游参考：`smallmain/vscode-unify-chat-provider@834a9df34d9e172d7bf9e37182073da5793beef5`

> 当前提交是可跨设备继续开发的中间检查点，不是可发布版本。

## 已完成

- 从上游目录生成并内置了 71 个渠道预设、353 个模型、13 类渠道协议和 214 条渠道—模型关联。
- 新增可重复执行的目录导入脚本、目录解析模块、安全的 `extra_headers` / `extra_body` 合并与逐模型覆盖。
- 已实现 13 类协议的后端适配入口：
  - `openai-responses`
  - `openai-chat-completion`
  - `anthropic`
  - `claude-code`
  - `google-ai-studio`
  - `google-vertex-ai`
  - `google-antigravity`
  - `google-gemini-cli`
  - `github-copilot`
  - `openai-codex`
  - `xai-grok-build`
  - `ollama`
  - `zed`
- 已加入渠道目录 API、前端渠道预设选择、模型默认参数与渠道特有参数编辑。
- GLM 新渠道已按要求命名为 Z.AI，默认地址为 `https://api.z.ai/api/paas/v4`。
- 账号型渠道当前采用手动 token / access token 模式，不包含上游 VS Code 扩展的 OAuth、设备登录或刷新令牌流程。
- 发送前会解析并冻结渠道、模型和请求参数快照，重试不会读取中途变化的配置。
- 已补充上游来源、MIT 许可归属和第三方通知。

## 最近一次已通过的验证

以下验证在新增“只允许导入迁移、禁止原地升级”的要求之前完成；当前检查点代码未在该新边界下重新验证：

- `npm run typecheck`
- `npm run build`
- `python -m unittest discover -s tests`：148 项通过
- `python updater.py --validate-manifest --version 2.2.0-alpha.1`
- 重新运行目录导入脚本后，生成的 catalog 与已提交版本逐字节一致

## 必须继续完成

用户最新确认的兼容与升级边界：

1. 运行时只接受上面的 13 个新渠道类型，不再直接接受：
   - `openai`
   - `gemini`
   - `deepseek`
   - `glm`
   - `openai-compatible`
2. 旧版本导出的 `.rparena.json` 必须可以导入，并在导入时自动转换渠道类型、Z.AI 信息及旧会话参数。
3. 旧版数据目录不能被 Alpha 静默原地升级。用户必须：
   - 在旧版中导出配置方案；
   - 独立安装或解压 Alpha；
   - 在 Alpha 中导入旧版导出文件。
4. 关于页在 Python、portable、installer 三种发行方式下都只允许检查版本并跳转 GitHub Release，不允许应用内下载覆盖更新。
5. Alpha Release 不应发布旧更新器会识别的 canonical `rp-arena-vX.Y.Z.zip`；只发布明确命名的 Python、portable 和 installer 资产。

当前代码仍保留旧渠道运行时别名以及 Python 应用内更新路径，这两部分尚未按上述边界删除，不能发布。

## 推荐继续顺序

1. 在 `provider_catalog.py` 增加旧导出文件迁移函数，同时把 `SUPPORTED_CHANNEL_TYPES` 收窄为 13 类。
2. 在 `rp_arena.py` 的 profile import 入口调用迁移函数；新导出文件写入 schema/version 元数据。
3. 启动与 profile load 时拒绝未迁移的旧活动配置，并提供“旧版导出 → 新版导入”的明确错误。
4. 删除后端 `CALLERS` 和前端类型/选项中的 5 个旧渠道；将 `glm_*` 新字段统一改为 `zai_*`。
5. 禁用 `/api/update/apply`，修改关于页、release workflow、release notes 与更新测试。
6. 更新 README、CHANGELOG、DEVELOPMENT、示例配置和测试。
7. 重新执行完整前后端验证、Windows 打包 smoke、manifest/archive 检查，并在 `review/` 写最终审查记录。

## 关于页更新现状

- 当前 portable 和 installer：支持关于页检查更新与打开 GitHub Release，不支持应用内安装。
- 当前 Python 启动版：仍支持应用内应用更新。
- 目标 Alpha：三种发行方式都改为“检查 + 跳转”，不支持原地更新。
