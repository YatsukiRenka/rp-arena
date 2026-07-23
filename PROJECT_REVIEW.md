# RP Arena 完整项目审查报告（二次）

**范围**：整仓架构与代码质量，不是 diff 审查  
**基线**：上一版审查 + 维护者注解（`dabdd7d`）及落地修复（`d39e069`、`b4466a1`）  
**版本**：`2.1.0-beta.3`（工作区未发布改动见 CHANGELOG「未发布」）  
**审查日期**：2026-07-23  
**验证**：

| 检查 | 结果 |
|---|---|
| `python -m unittest discover -s tests` | **83/83 通过** |
| `python updater.py --validate-manifest` | **通过** |
| import 副作用 | 仅 `NullHandler`，文件日志与迁移不在 import 期执行 |
| 行数（物理行） | `rp_arena.py` ≈ **2141**，`updater.py` ≈ **457** |

---

## 0. 二次审查方法与结论摘要

### 0.1 方法

1. 通读带维护者注解的上一版 `PROJECT_REVIEW.md`，按「已修复 / 不采纳 / 更正 / 搁置」逐条对照代码。  
2. 阅读 `CHANGELOG`「未发布」、`test.yml`、`rp_arena.py` 配置/校验/启动路径、`arena.ts` 的 `postConfig`、删除方案 UI 文案。  
3. 复现关键竞态：`/api/profiles` 写盘后，持旧 `rev` 的 `/api/config` 是否仍能覆盖。  
4. 全量测试 + 清单校验。

### 0.2 总览

| 类别 | 结论 |
|---|---|
| 上一版高价值修复 | **已扎实落地**：配置结构校验、乐观 `rev`、日常 CI 对齐发版、3.9/3.12 矩阵、import 无落盘副作用 |
| 维护者安全更正 | **大体成立**：跨源读密钥被 SOP+无 CORS 阻断；DNS rebinding 被 Host 守卫挡住；JSON Content-Type 对破坏性 POST 是硬预检墙 |
| 维护者「不采纳」 | 多数合理；见 §3.3 对残余与表述精度的补充 |
| 新发现残留 | **`/api/profiles` 写 `config.json` 不 bump `rev`**，可绕过乐观并发（§3.2） |
| 文档漂移 | `DEVELOPMENT.md` 仍写「模块导入时 migrate」，实际已迁到 `__main__` |

**一句话**：上一轮审查推动的修复质量高、理由大多经得起推敲；当前最大新增问题是 **rev 只护住了 `/api/config` 一条写路径**，方案切换/另存仍可与多标签编辑打架。

---

## 1. 项目画像（更新）

| 维度 | 当前事实 |
|---|---|
| 定位 | 本地多模型角色扮演并行对比台 |
| 后端 | `rp_arena.py` 单文件 Flask ≈ 2141 行 |
| 更新器 | `updater.py` ≈ 457 行 |
| 前端 | Vue 3 + TS + Vite；`static/dist/` 入库 |
| 依赖 | `flask` + `requests`；用户机无需 Node |
| 许可 | AGPL-3.0-only |
| 信任模型 | **默认回环本机服务**；同源 UI 持有完整配置（含密钥）；跨源网页默认不能读响应也不能发 JSON 写操作 |
| 测试 | **83** 项（含 `ConfigApiTests` 7 项） |
| CI | frontend job（typecheck + build + dist diff）+ backend job（3.9/3.12 + 测试 + 清单校验） |

文档体系仍强：`README` / `DEVELOPMENT` / `CHANGELOG` / 发版流水线齐全。审查协作文件 `PROJECT_REVIEW.md` 已 `export-ignore`，不进 Release ZIP 与受管清单——正确。

---

## 2. 上一轮发现处置台账

### 2.1 已修复（代码与测试均核对）

| 原项 | 实现要点 | 验证 |
|---|---|---|
| 配置多标签互相覆盖 | `GET` 返回 `rev`；`POST /api/config` 校验 `rev`，过期 **409**；前端 `postConfig` 写回 `rev` 并在 409 时 `refresh` | 测试 `test_stale_rev_is_rejected_with_409` 等；代码路径存在 |
| 配置结构校验过浅 | `_validate_config`：三大列表、对象成员、id 非空唯一、渠道 type ∈ `CALLERS` | 4 项拒绝 + 1 项合法保存 |
| 日常 CI 弱于发版 | `test.yml` 双 job：dist 可复现 + 清单校验 + Py 3.9/3.12 | 文件内容确认 |
| Python 3.9 承诺落空 | 矩阵 + `from __future__ import annotations`（usage 测试） | 维护者说明合理；本机当前解释器跑通 83 |
| import 落盘副作用 | 迁移/建目录/文件日志移入 `__main__` | import 后 logger 为 `NullHandler` |
| 删除方案 UI 未提示保留历史 | `GeneralSettings.vue` 确认文案写明 `state/` 保留 | 已读代码 |
| 清单漏登 hardening 测试 | `update_manifest` + 日常校验 | `--validate-manifest` 通过 |

**关于「加锁 vs 版本号」**：维护者更正成立。主竞态是**客户端整份覆盖**，服务端包一层 `CFG_LOCK` 挡不住两个标签各持旧快照。乐观 `rev` 是正确主方案；`/api/config` 内仍用锁串行读-比-写，二者互补。

### 2.2 不采纳 / 更正——二次审查裁决

| 原项 | 维护者立场 | 二次裁决 |
|---|---|---|
| 「任意网页 GET 密钥」 | 跨源读不到响应；本机进程可直接读盘 | **同意更正**。原表述把「网络可达」与「浏览器跨源可读」混为一谈。有效剩余是：**绑定非回环后，同网任意客户端等同持钥**。 |
| CSRF 水位不一 | JSON 必预检、无 CORS 必失败 | **同意机制判断**。补充：`_json_body()` 在非 JSON 时返回 `{}`，多数写端点因缺字段早退；`usage/reset` 与 `update/apply` 额外显式门槛是纵深，不是唯一防线。统一自定义头**无安全增量**的判断成立。 |
| `/api/file` GET 白名单 | 破坏自建提示词目录用法；跨源不可读 | **同意不强制白名单**。残留：同源扩展/恶意书签脚本仍可读程序树文本；与「密钥本来就在 `/api/config`」同权，不新增最高危面。 |
| 清 `LOCKS` | 收益低且有锁对象替换风险 | **同意维持**。 |
| 全局上游并发闸 | 本地单用户 + 长推理合法 | **同意不做硬闸**。 |
| README 强化 `--host` 警告 | README 冻结；威胁表述有误 | **部分同意**。跨源浏览器威胁确实被夸大；但 **`--host 0.0.0.0` = 局域网明文 API 密钥服务** 仍真实。冻结 README 是流程选择，风险本身未消失（建议关于页/启动横幅，不依赖 README 解冻）。 |
| 后端/前端大拆分 | 触发条件明确；import 已铺路 | **同意搁置策略**。触发条件可操作。 |
| SessionCard 过重 | 降为 P2 维护债 | **同意降级**：无错误输出，是可演化性债。 |
| 前端/语义测试弱 | 认可，待 vitest 决策 | **同意**；仍是最大测试盲区。 |

### 2.3 搁置项（状态未变，仍合理）

- 拆 `rp_arena.py` / `SessionCard.vue`（有触发条件）  
- vitest / `markdown.ts` / `build_system` 世界书语义单测  
- 未来非本机访问时的鉴权 + 密钥脱敏 + file 读收紧  

---

## 3. 安全审查（更新威胁模型）

### 3.1 修正后的威胁模型

| 攻击者 | 能力 | 当前防护结果 |
|---|---|---|
| 跨源恶意网页 → `http://127.0.0.1:7860` | 可发起请求，**默认读不到响应**；带 `application/json` 的写触发预检失败 | **挡得住**（SOP + 无 CORS + Host 守卫反 rebinding） |
| 同源页面（正常 UI 或未来 XSS） | 完整读写配置、发送、改文件 | **等同用户本人**——正确 |
| 本机其他进程 | 读 `data/config.json`、连端口 | **OS 信任边界**，HTTP 层无法替代 |
| 局域网客户端（用户 `--host` 非回环） | 完整 API，含密钥与烧 token | **无第二道闸**——产品选择，需用户知情 |

### 3.2 新发现 / 残留问题

#### P2 — `/api/profiles` 写活动配置不 bump `rev`（乐观并发漏洞）

**现象（已本地复现）**：

1. 磁盘配置 `rev=5`, `profile=a`  
2. 方案路径 `save_cfg`（模拟 new/load/save-as）写入 `profile=b` 但 **保留 `rev=5`**  
3. 仍持 `rev=5` 且内容为旧 `profile=a` 的客户端 `POST /api/config` → **200**，磁盘被盖回 `a`，`rev` 才变为 6  

即：**多标签场景下，「标签 B 切换/新建方案」可被「标签 A 稍后保存设置」静默撤销。**

**根因**：`rev` 只在 `api_config_set` 递增；`api_profiles_act` 的 `save` / `new` / `load` / `rename(当前)` 走 `save_cfg`，不参与版本协议。

**建议（最小）**：

- 所有写入 `CFG_PATH` 的路径统一 `_bump_and_save(cfg)`（读当前 rev → +1 → 写）  
- 或 `save_cfg` 内部强制递增 rev（并让 GET 始终暴露最新）  
- 前端 `profileAction` 成功后已 `refresh()`，B 标签自己是新的；要防的是 **A 标签陈旧 POST**，必须服务端 bump  

**测试建议**：profile load/new 后，旧 rev 的 config POST 应 409。

#### P2 — `--host` 非回环仍无应用内警示

维护者把文档标为 P3 且冻结 README。从后果严重度看仍是 **「用户一次错误参数 = 密钥与计费面暴露给网段」**。不要求改 README 全文，但启动 `print` / 关于页一行警告成本极低。

#### P3 — 配置校验仍允许缺省/空 `type`

```python
if channel.get('type') and channel['type'] not in CALLERS:
```

缺 `type` 会在运行时被 `caller_for` 当成 `openai`。属宽松默认，不是安全洞，但与「非法 type 立刻 400」不对称；可选要求显式 type。

#### P3 — Host 守卫允许任意 IP 字面量

含非回环 IP。对「绑定 0.0.0.0 后用局域网 IP 访问」是必需的；对「只想本机」不是额外收紧。与产品默认 `127.0.0.1` 一致即可。

### 3.3 仍成立的 hardening（未回退）

- Host 反 DNS rebinding（有测试）  
- `_scoped_path` 分隔符边界（防兄弟目录前缀）  
- file 写：禁 `data/`、`.git`、`.updates`、`node_modules`、manifest 受管文件 + 原子写  
- 提示词/世界书路径沙箱  
- 更新 SHA256 + 清单白名单 + 回滚  
- Markdown escape-first + 仅 http(s) 链接  

---

## 4. 后端代码质量（更新）

### 4.1 相对上一轮的进步

- **乐观并发 + 结构校验** 把配置 API 从「盲写 JSON」提升到有契约  
- **import 无副作用** 显著改善可测试性与库式复用（维护者铺路工作真实有效）  
- 流式 `visible_stream_text`、usage 账本、六渠道 usage 归一仍是长板  

### 4.2 仍存弱点

1. **单文件模块**（2141 行）：拆分触发条件可接受；认知负载仍在。  
2. **写路径版本协议不完整**：见 §3.2 profiles/`save_cfg`。  
3. **类型标注几乎只在 updater/前端**：后端大 dict 配置仍靠纪律。  
4. **日志** 仍混 f-string 与 `%`（低优先）。  
5. **`DEVELOPMENT.md` 过时**：仍写 migrate 在「模块导入时」执行；应改为启动流程（与代码一致）。  
6. **导出 AI 行数启发式**、**test_model 不重试**：文档已知限制，维持。  

### 4.3 `save_cfg` 与 `api_config_set` 双写路径

`api_config_set` 因避免重入锁而直接 `_atomic_write_json`；其它路径用 `save_cfg`。行为分叉使 **rev 语义只挂在一条 API 上**。长期应收敛为单一「持久化配置」函数。

---

## 5. 前端代码质量（更新）

### 5.1 亮点

- `postConfig` 正确处理 `rev` 回写与 409 刷新  
- 分层（client / store / components）未恶化  
- 删除方案确认已提示 state 保留  
- 方案导入导出走 `/api/profiles*`（修复 data/ 迁移后路径问题）  

### 5.2 仍存

| 项 | 级别 | 说明 |
|---|---|---|
| `SessionCard.vue` 体量 | P2 债 | 维护者降级合理；触发条件清晰 |
| 测试仍是源码契约 | P2 | 83 项里前端行为覆盖未实质增加 |
| 409 后仅 `refresh` + throw | P3 | 用户看到失败提示依赖调用方 `notify`；设置页多有 catch，体验可接受 |
| 自研 markdown + `v-html` | P3 | 当前 escape-first 足够；扩 HTML 能力前再评估 |

---

## 6. 更新系统

无回退；仍是工程完成度最高子系统。  
`PROJECT_REVIEW.md` export-ignore 避免污染受管清单——与更新器哲学一致。  

小建议（非阻塞）：关于页区分网络错误 vs 校验失败（上一轮已提，未做，仍低优先）。

---

## 7. 测试与 CI（更新）

### 7.1 覆盖矩阵

| 区域 | 覆盖度 | 变化 |
|---|---|---|
| 路径/Host/写保护 | 高 | 保持 |
| 配置校验 + rev 竞态（仅 `/api/config`） | **中-高** | **新增** 7 项 |
| profiles 与 rev 交叉 | **无** | **缺口** |
| 用量/缓存/六渠道 | 高 | 保持 |
| 更新器/update API | 高 | 保持 |
| 导出 | 中 | 保持 |
| 前端行为/SSE/markdown | 低 | 未变 |
| `build_system` 世界书语义 | 低 | 未变 |

### 7.2 测试分布（当前）

| 文件 | 测试数 |
|---|---:|
| `test_export.py` | 7 |
| `test_frontend.py` | 5 |
| `test_hardening.py` | **35**（+7 ConfigApi） |
| `test_update_api.py` | 9 |
| `test_updater.py` | 7 |
| `test_usage.py` | 20 |
| **合计** | **83** |

### 7.3 CI

日常门禁已与发版同级（构建可复现 + 清单 + 双 Python）。上一轮「日常放行、打标签才爆」**已关闭**。  
维护者称矩阵抓出 3.9 注解问题——方向正确（本环境未再跑 3.9 解释器，信任 CI 配置与 `from __future__` 修复）。

---

## 8. 产品完整性

与 README 承诺对齐情况不变：六渠道、方案隔离、世界书、替换/预览、评审导出、用量、内置更新均在。  
`pre_text`/`post_text`、主进程 MCP 仍明确不做——正确克制。

---

## 9. 优先级行动清单（二次）

### 建议立刻做

1. **所有 `CFG_PATH` 写入统一 bump `rev`**（至少 `api_profiles_act` 的 save/new/load/rename），并加回归：profile 切换后旧 rev 的 config POST → 409。  
2. **修正 `DEVELOPMENT.md`**：migrate/建目录/文件日志在启动期，不在 import 期；补充 `rev` 乐观并发说明。  
3. **（可选，低成本）** 启动日志：当 `host` 非 loopback 时打印醒目警告（不依赖 README 解冻）。

### 保持搁置（条件不变）

4. 拆后端模块 / SessionCard（触发条件见维护者注）  
5. vitest + markdown / 发送状态机 / 世界书语义测试  
6. 非本机访问时的鉴权与密钥脱敏  

### 明确不做（二次仍同意）

7. 为 CSRF 统一加 `X-Requested-With`（无增量）  
8. file GET 业务白名单（破坏既有用法）  
9. 删除会话时清 `LOCKS`  
10. 全局上游并发硬闸  

---

## 10. 总评（二次打分）

| 维度 | 上一轮 | 本轮 | 说明 |
|---|---:|---:|---|
| 产品聚焦 | 9 | **9** | 未漂移 |
| 文档 | 9 | **8.5** | DEVELOPMENT 与代码小幅漂移；审查响应质量高 |
| 本地安全硬化 | 8 | **8.5** | 威胁模型更干净；非回环警示仍弱 |
| 更新/发布工程 | 9 | **9.5** | 日常 CI 对齐发版 + 清单门禁 |
| 后端可维护性 | 6 | **6.5** | import 铺路 + 配置契约；单文件与双写路径仍在 |
| 前端可维护性 | 7 | **7** | rev 客户端到位；SessionCard 债未动 |
| 测试 adequacy | 7.5 | **8** | +7 配置项；profiles×rev 与前端行为仍缺 |
| 依赖与部署 | 9 | **9** | 保持 |

**综合**：项目在审查闭环上表现优秀——注解分类清楚、修复可测、拒绝项有第一性原理理由，且多数经二次核验成立。  

当前系统性风险排序更新为：

1. **`rev` 协议未覆盖全部配置写路径**（真实多标签正确性 bug，已复现）  
2. **单文件后端 + SessionCard 的可演化性**（有明确触发条件，可继续搁置）  
3. **用户主动非回环绑定时无第二道闸与弱警示**（威胁模型已收窄，但仍是运维真相）  

跨源浏览器「偷密钥/CSRF 烧 token」在当前默认部署下**不再是首要故事**；维护者对此前审查的更正应被采纳进后续讨论。

---

## 11. 审查方法说明

本报告基于：

- 带维护者注解的完整上一版审查全文  
- `d39e069` / `b4466a1` / `dabdd7d` 落地结果  
- `rp_arena.py` 配置 API、profiles、启动路径、file 守卫  
- `frontend/src/stores/arena.ts`、`GeneralSettings.vue`  
- `.github/workflows/test.yml`、`.gitattributes`、`CHANGELOG` 未发布段  
- 全量 83 项 unittest、清单校验、profiles 不 bump rev 的最小复现脚本  

未做项：真实上游联调、浏览器 E2E、在 Python 3.9 解释器上的本地复跑、性能压测。

---

## 附录 A — 复现：profiles 写盘不使旧 rev 失效

```text
给定磁盘 cfg rev=5 profile=a
模拟 /api/profiles 路径 save_cfg({...profile:b, rev:5})
客户端 POST /api/config  body=旧快照(rev=5, profile=a)
→ HTTP 200，磁盘变为 profile=a，rev=6
期望：HTTP 409（若 profiles 写盘已 bump rev）
```

---

# RP Arena 完整项目审查报告（三次）

**范围**：当前 beta 分支的整仓架构、行为正确性、安全边界、测试与发布链；不是只看最近 diff。  
**远端基线**：已执行 git fetch --prune origin beta；本地 beta、origin/beta 均为 dabdd7d10a864b8db2ee180e12ddc15a42c18125。  
**版本**：发布标签仍为 v2.1.0-beta.3；该标签后已有 6 个未发布提交，故本报告以该分支 HEAD 为准。  
**审查日期**：2026-07-23  
**前序记录**：保留上方二次审查原文；本节只记录第三次复核结果和对既有结论的校正。  
**工作区处理**：审查开始时唯一未提交改动就是本文件的二次审查内容；未改动产品源码或生成物，仅在末尾追加本节。

## 0. 结论摘要

当前分支的近期 hardening、CI 和发布清单修复仍然有效：83 项后端测试、清单校验与前端类型检查全部通过，当前 beta 也已和远端同步。

但二次审查里最重要的配置并发问题尚未关闭，而且复核发现它不止会让旧页面覆盖活动方案：方案切换与正在进行的发送可以把“旧方案配置生成的回复”写进“新方案的会话目录”。这直接违背方案历史隔离承诺，应作为下一轮修复的首要对象。

| 优先级 | 结论 |
|---|---|
| **P2** | rev 只保护 POST /api/config；save/load/当前方案 rename 等活动配置写入不会单调推进版本号，陈旧整份配置仍可静默覆盖方案切换。已实测。 |
| **P2** | /api/send 在路由入口捕获配置、在流式生成器内按“当前活动方案”读写 state；切换方案与发送并发时可跨方案写入历史。已在隔离临时数据目录复现。 |
| **P3** | 导入方案绕过与 /api/config 相同的结构校验；无效 JSON 可被保存为快照，直到加载/发送时才以较差的错误形式暴露。 |
| **P3** | 世界书的 _and_ 前缀与 _or_ 走同一个 any(...) 分支；若保留该前缀，其命名语义未实现且没有回归测试。 |
| **P3** | 更新器能回滚受管文件，却不能回滚已经执行的 pip install；依赖变更后的健康检查失败可能留下“旧代码 + 新依赖”环境。 |

没有把“跨源网页默认能读取本机密钥”或“JSON POST 一定可 CSRF”重新列为漏洞：当前默认回环监听、无 CORS 和 JSON 预检的威胁模型判断仍成立。非回环监听仍是明确的、需要用户知情的产品边界，详见 §5。

## 1. 审查方法与验证

### 1.1 基线与历史对照

1. 阅读本文件的二次审查，逐项核对其中的已修复、搁置和残留项。
2. 对比 v2.1.0-beta.3...beta 的 6 个提交：推理参数、端点/原子写 hardening、Actions 升级、全仓审查修复、日常 CI 门禁与审查文档。
3. 重点阅读配置/方案/会话状态路径、世界书、更新器回滚、前端 store、前端测试、工作流与受管清单。
4. 对关键并发断言在临时目录和 Flask test client 中复现；未触碰真实 data/ 或上游模型。

### 1.2 命令验证

| 检查 | 结果 |
|---|---|
| python -m unittest discover -s tests | **83/83 通过**（2.296s） |
| python updater.py --validate-manifest | **通过**：更新清单与待发布文件一致 |
| npm run typecheck | **通过** |
| 版本表面 | rp_arena.py、package.json、update_manifest.json、CHANGELOG.md 均为 2.1.0-beta.3 |
| 远端同步 | fetch 后 HEAD == origin/beta == dabdd7d |

为避免一次只读审查重写已提交的 static/dist/，本地没有运行会写入生产产物的 npm run build；其“重新构建 + dist diff”门禁已存在于日常 CI 和 release 工作流中。

## 2. 二次审查台账复核

| 二次审查项 | 第三次结论 | 证据 |
|---|---|---|
| /api/config 的结构校验、409 与回写 rev | **仍有效** | rp_arena.py:1671-1734；相关 7 项 ConfigApiTests 仍通过。 |
| “所有方案动作都没有 bump rev” | **核心结论有效，但需校正细节** | save、load、当前方案 rename 确实可保留/回退 rev；new 不会保留旧 rev，而是漏掉字段并将其重置为 0（rp_arena.py:1855-1862）。两种行为都不满足单调失效协议。 |
| 导入期迁移已移至启动期 | **代码有效，文档仍漂移** | migrate_data_layout() 在主入口执行；但 DEVELOPMENT.md:9 仍写“模块导入时”。 |
| 多卡确认弹窗要卡片本地拥有 | **保持有效** | SessionCard.vue:533-540 的确认状态按组件实例维护；未发现全局队列回归。 |
| CI 应覆盖构建可复现、清单和 Py 3.9 | **已关闭** | .github/workflows/test.yml 含 typecheck/build/dist diff、清单校验及 3.9/3.12 矩阵；本次 3.12 本地验证通过。 |
| 前端行为测试不足 | **仍未关闭** | tests/test_frontend.py 主要断言源码字符串和生产资产存在，未执行 store/SSE/方案切换行为。 |

## 3. 主要发现

### P2 — 活动配置的乐观并发协议没有覆盖方案动作

**证据**

- POST /api/config 在锁内读取当前 rev、拒绝不等 rev 的客户端并写入 current + 1（rp_arena.py:1714-1729）。
- save 将原配置的 profile 改名后直接 save_cfg(cfg)（rp_arena.py:1849-1852）；若旧配置 rev 为 5，写后仍为 5。
- load 从快照读取配置后直接写入（rp_arena.py:1871-1877）；快照里的历史 rev 还能使活动 rev 倒退。
- 当前方案的 rename 也直接 save_cfg(cfg)（rp_arena.py:1921-1924）。
- new 只构造业务字段、漏掉 rev（rp_arena.py:1855-1860），会把活动版本重置为 0。

**最小复现**

~~~text
初始：profile=alpha, rev=5；标签 A 读取完整配置
标签 B：POST /api/profiles {action:"save", name:"beta"}
写后：profile=beta, rev=5
标签 A：携带旧 rev=5 POST /api/config
实际：HTTP 200，profile 被写回 alpha，rev=6
期望：HTTP 409，且 beta 方案切换不被静默撤销
~~~

这次复现使用临时配置目录，输出为：save_status=200, rev_after_save=5, stale_post_status=200, profile_after_stale_post=alpha, rev_after_stale_post=6。

**影响**：这不是普通的文件写入原子性问题，而是多标签整份配置覆盖的用户数据正确性问题；CHANGELOG.md:23 对外承诺的“过期写会被拒绝”在方案操作后不成立。

**建议**：收敛所有 CFG_PATH 写入到唯一内部函数。该函数应在 CFG_LOCK 内读取当前活动 rev、设置 next_rev = current + 1、原子写入并返回新 rev。方案快照可以保留自己的历史 rev，但它绝不能直接成为活动配置的 rev。为 save/new/load/current-rename 分别增加“旧 rev 的 config POST 必须 409”的回归测试。

### P2 — 方案切换与流式发送并发时会跨方案写入历史

README.md:26 承诺“各方案对话历史相互隔离”。现有实现没有把一次发送固定到入口时的方案：

- api_send 在开始时读取 cfg/s/ch/pr（rp_arena.py:2047-2057）。
- 生成器真正运行时才调用 load_state(sid)（rp_arena.py:2059-2069），完成后调用 save_state(sid, st)（rp_arena.py:2118-2121）。
- 二者经过 s_path(sid)，而它每次都通过 cur_profile() 重新读取当前活动配置（rp_arena.py:1023-1027,1047-1059）。

已在临时目录复现：让 /api/send 先捕获 alpha 配置，再在生成器首次迭代前加载 beta；流结束后 alpha 会话仍为空，beta 会话却得到由 alpha 配置发起的 user/assistant 消息。这在真实流式上游较慢、用户或另一标签切换方案时可发生。

**建议**：在 api_send 入口捕获并验证 profile = cur_profile(cfg)，将 profile 或完整 state path 显式传入 load_state/save_state/record_usage，不要在一次请求中隐式重读“当前方案”。同时让方案切换与该固定上下文有清晰的锁或版本边界；至少为“发送中切换方案”加入并发回归测试。

### P3 — 导入方案没有走同一份配置结构校验

_validate_config() 已能拒绝非列表、非对象成员、空/重复 id 和未知渠道类型（rp_arena.py:1671-1696）。但 /api/profiles 的 import 分支只要求三个区块中至少出现一个，随后直接 setdefault 并写入快照（rp_arena.py:1880-1891）；加载分支也不会校验该快照。

这允许诸如 {"channels": ["bad"], "prompts": [], "sessions": []} 的方案文件被导入。随后加载/发送时才会因类型假设崩溃，错误归因不清晰。

**建议**：导入前执行兼容迁移和 _validate_config()，拒绝仍不合格的方案；对成功导入的快照保留正常数据，但在激活时由本节第一个 P2 的统一活动配置写入函数分配新 rev。补一条“无效导入不落盘”的测试。

### P3 — 世界书 _and_ 前缀没有实现其命名语义

DEVELOPMENT.md:28 将 _or_/_and_ 都作为关键词前缀描述；entry_keys() 也显式识别两者（rp_arena.py:203-208）。但 build_system() 对所有返回关键词统一使用 any(kw in recent ...)（rp_arena.py:234-240）。因此 _and_a@wb@b 只要出现 a 或 b 之一就触发。

样例只说明并使用 _or_（samples/sample_worldbook.json:4,23），所以这是低频、未覆盖的语义缺口，而不是已知样例回归。

**建议**：要么对 _and_ 使用 all(...) 并新增 OR/AND/常驻三类测试，要么删除对 _and_ 的识别并把开发文档改成仅支持 OR，避免向后续维护者承诺不存在的能力。

### P3 — 更新回滚不是依赖环境的完整事务

更新器先替换受管文件，再在 requirements.txt 有变化时执行 pip install -r（updater.py:392-395）。若新服务健康检查失败，rollback() 只恢复受管文件（updater.py:238-250,412-437），不会撤回已经发生的 pip 安装。

当前依赖面很小，且这不是已发生的发布故障；不过一旦未来引入不兼容依赖变更，就可能产生“旧程序文件已恢复、Python 环境仍是新依赖”的半回滚状态，削弱 README 所述的失败恢复体验。

**建议**：至少在更新日志中明确该边界；更稳妥的长期方案是受控虚拟环境/可切换环境目录，或在提交文件切换前完成可验证的依赖准备并保留可恢复的环境版本。

## 4. 规范与可维护性审查

### Standards

未发现当前 diff 对 DEVELOPMENT.md 规定的构建产物、清单和发布门禁的硬性违反；近期 CI 修复实际上加强了这些规则的执行。

以下是判断性维护债，不应与功能缺陷混为一谈：

1. call_openai_compatible() 与 _call_vendor_chat_completions() 在 payload、stream_options 回退、SSE 解析、usage 处理和非流式处理上高度重复（rp_arena.py:528-654）。后续修复协议兼容时容易一处漏改。可抽出共享 Chat Completions 核心，保留提供商私有参数为小的 payload hook。
2. SessionCard.vue 中各渠道的参数映射仍分散在多组 switch 与模板条件中（例如 SessionCard.vue:405-445,496-528）。它目前没有错误输出，仍适合按二次审查的触发条件搁置；但新增第七类渠道或多次横切修改时，应优先转成声明式 provider schema/子面板。
3. DEVELOPMENT.md:9 对迁移时机的表述已经落后于代码。它是开发者入口文档，应与当前“启动期、非 import 期”的实现同步。

### Spec

1. **未完全符合**：CHANGELOG.md:23 的 rev 并发保护承诺，见 §3 第一个 P2。
2. **未符合方案隔离承诺**：README.md:26 的方案历史隔离在发送/切换并发下会失效，见 §3 第二个 P2。
3. **语义不一致/含混**：DEVELOPMENT.md:28 的 _and_ 说明与实际 any 匹配不一致，见 §3。

**双轴小结**：规范轴为 **0 项硬性违反、3 项判断性维护债**；规格轴为 **3 项不一致**，其中最严重的是方案操作未纳入 rev 协议和发送时的方案状态串写。两轴不合并排序。

## 5. 安全边界复核

### 默认部署：已验证的有效防护

- 默认启动仍监听 127.0.0.1；Host 守卫拒绝外部域名 Host，防 DNS rebinding（rp_arena.py:177-187）。
- 文件写入禁止 data/、.git/、.updates/、node_modules/ 与受管程序文件，并采用原子写。
- /api/usage/reset 要求 JSON；默认无 CORS 下跨源表单/no-cors 请求不能满足这一条件。
- 更新下载在启动 updater 前校验资产大小和 SHA256；清单与 archive 校验、回滚测试仍通过。
- Markdown 仍是 escape-first，链接只允许 HTTP(S)；本次未发现 v-html 回归。

### 显式非回环监听：仍是 P1 级部署风险，而非默认漏洞

当用户以 --host 0.0.0.0 或局域网 IP 启动时，Host 守卫允许 IP 字面量（rp_arena.py:177-187），而应用没有认证：

- GET /api/config 返回带 API key 的完整配置（rp_arena.py:1698-1703）；
- GET /api/file 可读取程序目录内任意文本文件（rp_arena.py:2005-2013）；
- POST /api/update/apply 的自定义标头是意图门槛，不是认证（rp_arena.py:1793-1801）。

因此“手动开放到局域网”仍等价于向该网段暴露高权限本地管理面。此项在默认回环产品模型下不重新计作 P1 缺陷，但应保留醒目的启动期警告；若产品正式支持 LAN 使用，则需要鉴权、密钥脱敏和 file 读范围收紧作为前置条件。

## 6. 测试与发布工程

| 区域 | 结论 |
|---|---|
| 后端安全、用量、更新 | 覆盖较强；83 项测试和清单验证通过。 |
| 配置并发 | 只覆盖 /api/config 自身；没有 profile action × rev，也没有 profile switch × send。 |
| 前端行为 | 类型检查通过，但 tests/test_frontend.py:63-92 仍是源码存在性契约，未覆盖 SSE、Abort、409、方案切换或确认弹窗实际交互。 |
| CI / Release | 日常与发布均有 typecheck、build/dist diff、Python 测试、清单校验和版本/标签校验；本轮未见回退。 |
| Python 最低版本 | 工作流覆盖 3.9/3.12；本机未额外安装 3.9 重跑，仍以 CI 矩阵作为该项证据。 |

下一批最有价值的测试不是扩大字符串断言，而是以临时目录 + Flask client 固化 §3 两个并发复现，并在前端引入最小可行的行为测试（至少覆盖 409 回刷、SSE 终态和方案动作后的 UI 刷新）。

## 7. 优先级行动清单（三次）

1. **P2：统一活动配置持久化与 rev 协议**。覆盖 save/new/load/current-rename，保证活动 rev 单调递增；补陈旧配置 409 回归。
2. **P2：固定一次发送所属 profile/state path**。禁止发送过程中因当前方案改变而改写其他方案；补并发回归。
3. **P3：校验导入方案**。复用或扩展 _validate_config()，在落快照前给用户确定性错误。
4. **P3：决定 _and_ 的产品语义**。实现 AND 并测试，或删掉伪支持和文档表述。
5. **P3：更新 DEVELOPMENT.md**。更正启动期迁移说明，补充活动配置 rev 与 profile 切换的真实边界。
6. **P3：明确更新依赖的回滚策略**。在依赖可能不兼容前完成环境级回滚设计。
7. **保持搁置但设触发条件**：后端单文件、SessionCard 分拆、完整前端测试框架。若新增渠道或并行改动开始频繁波及这些区域，应优先处理。

## 8. 总评（三次）

| 维度 | 二次 | 三次 | 说明 |
|---|---:|---:|---|
| 产品聚焦 | 9 | **9** | 核心定位未漂移。 |
| 文档 | 8.5 | **8** | 开发文档的迁移时机与世界书语义仍有漂移。 |
| 默认本地安全 | 8.5 | **8.5** | hardening 保持有效；非回环仍需显性风险提示。 |
| 更新/发布工程 | 9.5 | **9** | CI/清单非常扎实；依赖环境不是完整回滚事务。 |
| 后端可维护性 | 6.5 | **6** | 单文件之外，配置/状态的隐式“当前方案”耦合已造成可复现正确性问题。 |
| 前端可维护性 | 7 | **7** | 分层和本地确认状态良好；行为测试仍薄。 |
| 测试 adequacy | 8 | **7.5** | 已有测试通过，但两条实际并发路径未被覆盖。 |
| 依赖与部署 | 9 | **9** | 极简依赖与发布版本一致性保持良好。 |

**结论**：项目的审查闭环、CI 和本地安全加固依然高于同类个人工具的平均水平。现在最需要修的不是再加一层泛化抽象，而是把“活动方案”从隐式全局状态变成具备明确版本和请求归属的边界：先让所有配置写入共同遵守 rev，再让一次发送从开始到落盘固定在同一方案。完成这两项后，二次审查留下的最高价值风险才能真正关闭。

## 9. 本次未做项

- 真实上游 API 联调、浏览器 E2E、性能/并发压测。
- 本机 Python 3.9 解释器复跑，以及会改写当前 static/dist/ 的本地生产构建。
- 非回环网络环境的渗透测试；本报告只基于已核对的路由、默认部署模型和代码路径。
