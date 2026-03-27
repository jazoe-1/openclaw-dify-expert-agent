# OpenClaw Dify Expert Agent

[简体中文](./README.md) | [English](./README.en.md)

OpenClaw Dify Expert Agent 是一个面向 OpenClaw 的特化能力层，用来把“探索一次，多次复用”落到真实的 Dify 工作流构建、验证、发布和复用上。

它的目标不是帮你手写 DSL，而是让 OpenClaw 直接基于真实 Dify 能力面进行规划与执行：

- 探索真实 Dify 工作流节点、工具、知识库、数据源插件
- 根据任务自动选择复用已有工作流，或新建工作流
- 在真实 Dify 中构建并运行工作流，而不是只生成配置文本
- 对结果做质量门禁，而不是把“能跑通”当成成功
- 将通过验证的能力沉淀为可复用工作流，或作为 OpenClaw skill 的固定能力

这个项目适合这样的场景：

- 你希望 OpenClaw 直接操控 Dify，而不是反复生成和修 DSL
- 你希望一次探索后，把能力固化成可复用资产
- 你希望后续可以用更小的模型复用已有能力，而不是每次都让大模型重新探索
- 你希望项目可以迁移到别的机器、别的 OpenClaw 环境、别的 Dify 部署中继续使用

## 当前定位

当前版本已经可以作为一个独立 skill 发布和使用，但更准确的产品定位是：

- 可投入实际使用的 `v1 / RC`
- 不是“所有 Dify 环境、所有第三方生态都已完全验证”的通用 GA 产品

原因很简单：

- 项目已经具备完整闭环：探索、构建、验证、调优、发布、发布后认证、复用、失败后重建
- 单元测试和真实回归都已经跑过
- 但复杂已发布工作流的稳定性仍然会受 Dify 运行时差异影响，尤其是某些本地 Docker 部署

## 核心能力

### 1. 真实 Dify 控制，而不是 DSL 拼接

项目优先通过真实 Dify API 和真实节点能力构建工作流，尽量避免手写 DSL 带来的版本适配问题。

这意味着：

- 更少的 DSL 格式错误
- 更贴近当前 Dify 部署的真实节点能力
- 更容易验证“这个工作流真的能跑”

### 2. OpenClaw 规划驱动的构建与复用

路由不再只是关键词匹配。

系统会结合：

- 任务描述
- 运行时输入
- 已探索的 Dify 能力面
- 已注册的工作流资产
- OpenClaw 生成的规划摘要、意图标签、策略提示

来决定是：

- 复用已有已发布工作流
- 基于蓝图新建工作流
- 在质量失败后升级结构或切换蓝图

### 3. 动态图编译

新增了独立的工作流编译层，用来在“蓝图”与“最终图”之间插入一层可调度决策。

当前已经支持的动态编译决策包括：

- 长文本任务：
  - `direct`
  - `chunked_reduce`
- 知识库任务：
  - `single_query`
  - `expanded_query`
- 复杂工作流：
  - `standard`
  - `stability_certified`

这样做的目的不是把 OpenClaw 的脑子写死，而是：

- 让 OpenClaw 保持自由规划
- 让执行层对明显不合理的结构做约束
- 把“适合长期复用的结构”固化下来

### 4. 结果优先的质量门禁

这个项目的质量门禁主要看结果，而不是单纯看工作流有没有创建成功。

默认重点检查：

- 工作流是否真实执行成功
- 输出是否真正解决任务
- 输出是否对中文用户友好
- 是否有证据暴露
- 是否有核验痕迹
- 是否满足结构化输出要求

对于复杂能力，还会额外要求：

- 知识证据
- 时间证据
- HTTP 检查证据

### 5. 结构级自动调优

项目现在不再只做提示词层面的补丁。

当质量门禁失败时，系统可以优先尝试：

- 扩展知识库检索查询，而不是立即升模型
- 把长文本从直接处理切换为分块归并
- 升级蓝图到更强执行合同
- 强化结构化输出约束
- 在必要时再升级模型档位

### 6. 发布后稳定性认证

“草稿运行通过”不等于“发布后可稳定复用”。

为了解决这个问题，系统新增了发布后认证机制：

- 工作流发布后，会再次通过 published runtime 做真实验证
- 只有通过认证的工作流，才适合作为稳定可复用资产
- 认证失败的工作流会被生命周期治理逻辑阻止复用

这一步是为了避免出现：

- draft 能跑，published 反而超时
- 已发布能力看起来存在，实际复用时不稳定

### 7. 面向中文用户的默认输出

项目默认倾向：

- 简体中文节点标题与描述
- 简体中文输出
- 更适合中文用户的结构化答案

如果任务没有明确要求英文，系统会优先尝试生成对中文用户更自然的结果。

## 已支持的能力范围

当前项目已经支持或验证过以下几类工作流能力：

- 最小 LLM 工作流
- HTTP 服务工作流
- 工具工作流
- 知识库问答工作流
- 长文本分析工作流
- 复杂组合工作流
- 高级节点验证套件
  - iteration
  - loop
  - native knowledge-retrieval

组件能力层也已经覆盖这些方向：

- 相似问生成
- 阅读理解问答
- 文档解析
- 表格抽取
- ASR
- TTS
- 长文本分析
- OCR
- 公文格式
- 多轮改写

这些组件不是都默认用“纯提示词”解决，而是按任务边界拆分成：

- 纯 Dify 工作流
- 可替换 HTTP 服务
- 可绑定工具能力

## 不只是适配本机

这个项目从设计上就不是只给当前机器用的。

它支持迁移到：

- 新机器
- 新的 OpenClaw 环境
- 新的 Dify 地址
- 不同的 Docker / 服务拓扑

迁移原则：

- 环境变量优先
- OpenClaw 路径可显式配置
- Dify 地址与认证可显式配置
- 已探索记忆和已注册工作流元数据可导出/导入
- skill 安装清单会在目标机器重新生成

## 仓库结构

```text
src/openclaw_dify_expert_agent/
  domain/            领域模型与执行合同
  application/       应用层编排与核心用例
  infrastructure/    OpenClaw / Dify / 本地运行时适配器
  interfaces/        CLI 入口
skills/
  dify-workflow-builder/
tests/
docs/
examples/
```

## 快速开始

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -U pip
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\ocde bootstrap --install-skill
.venv\Scripts\ocde health --json
```

如果健康检查通过，说明：

- OpenClaw 运行时可访问
- Dify 登录与资源探测可访问
- 项目基础环境已具备

## 常用环境变量

### OpenClaw

- `OPENCLAW_REPO_PATH`
- `OPENCLAW_WORKSPACE_PATH`
- `OPENCLAW_CONFIG_PATH`
- `OPENCLAW_CLI_COMMAND`
- `OPENCLAW_HOME`
- `OPENCLAW_STATE_DIR`

### Dify

- `DIFY_BASE_URL`
- `DIFY_CONSOLE_TOKEN`
- `DIFY_EMAIL`
- `DIFY_PASSWORD`
- `DIFY_WORKFLOW_SERVICE_API_BASE_URL`
- `DIFY_WORKFLOW_BLOCK_CATALOG_PATH`
- `DIFY_EXTRA_WORKFLOW_BLOCK_TYPES`

说明：

- 如果 Dify 工作流中的 HTTP 节点需要从容器内部访问 Dify 服务，请优先设置 `DIFY_WORKFLOW_SERVICE_API_BASE_URL`
- 标准 Docker Compose 部署通常优先使用 `http://api:5001`

## 核心命令

### 1. 健康检查

```powershell
.venv\Scripts\ocde health --json
```

### 2. 刷新探索记忆

```powershell
.venv\Scripts\ocde refresh-exploration-memory --json
```

### 3. 查看蓝图

```powershell
.venv\Scripts\ocde list-blueprints --json
```

### 4. 规划任务路由

```powershell
.venv\Scripts\ocde plan-task-route `
  --task "请分析这个上传文档并用简体中文输出关键结论、风险和后续动作。" `
  --validation-query "请用简体中文总结这份文档的关键结论、风险和后续动作。" `
  --file .\tmp\business_doc_b.txt `
  --model-profile balanced_text `
  --json
```

### 5. 执行专家任务

```powershell
.venv\Scripts\ocde run-expert-task `
  --task "请分析这个上传文档并用简体中文输出关键结论、风险和后续动作。" `
  --app-name "OCDE 中文长文本分析" `
  --validation-query "请用简体中文总结这份文档的关键结论、风险和后续动作。" `
  --file .\tmp\business_doc_b.txt `
  --model-profile balanced_text `
  --published-certification-mode auto `
  --json
```

### 6. 清理测试工作流

```powershell
.venv\Scripts\ocde cleanup-test-workflows --prefix "ocde-real-" --json
```

## 重要参数说明

### `run-expert-task`

常用参数：

- `--preferred-language`
- `--quality-threshold`
- `--max-tuning-rounds`
- `--auto-tune / --no-auto-tune`
- `--enable-openclaw-evaluation / --no-enable-openclaw-evaluation`
- `--enable-openclaw-tuning / --no-enable-openclaw-tuning`
- `--long-text-execution-mode`
- `--knowledge-query-mode`
- `--published-certification-mode`

其中：

- `--long-text-execution-mode`
  - `direct`
  - `chunked_reduce`
- `--knowledge-query-mode`
  - `single_query`
  - `expanded_query`
- `--published-certification-mode`
  - `auto`
  - `required`
  - `disabled`

## Skill 安装

项目已经包含实际 skill 包装目录：

- [skills/dify-workflow-builder/SKILL.md](./skills/dify-workflow-builder/SKILL.md)

安装命令：

```powershell
.venv\Scripts\ocde install-skill
```

或者首次初始化时：

```powershell
.venv\Scripts\ocde bootstrap --install-skill
```

安装后的作用是：

- 将当前项目注册为 OpenClaw 可调用的 skill
- 让 OpenClaw 后续能直接复用这套 Dify 专家能力

## 迁移到新机器

推荐步骤：

1. 克隆仓库到新机器
2. 创建新的虚拟环境
3. 安装依赖
4. 配置新的 OpenClaw 与 Dify 环境变量
5. 执行 `ocde health --json`
6. 执行 `ocde install-skill`
7. 如有需要，导入之前导出的 expert-state
8. 先跑一次真实工作流验证，再正式交付使用

示例：

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -U pip
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\ocde health --json
.venv\Scripts\ocde install-skill
```

导出 / 导入专家层状态：

```powershell
.venv\Scripts\ocde export-expert-state --output-path .\runtime\expert-state-bundle.json
.venv\Scripts\ocde import-expert-state --input-path .\runtime\expert-state-bundle.json
```

更完整的迁移说明见：

- [docs/MIGRATION.md](./docs/MIGRATION.md)

## 已验证状态

当前已经完成的验证包括：

- 单元测试全部通过
- 真实 OpenClaw 运行时健康检查通过
- 真实 Dify 登录、应用列表、数据集列表探测通过
- 真实长文本工作流构建通过
- 真实中文结构化输出通过
- 真实 published runtime 认证通过

这说明项目不是停留在“代码结构合理”层面，而是已经完成真实环境回归。

## 当前边界与限制

虽然项目已经可以独立发布为 skill，但仍然有一些你应该明确知道的边界：

### 1. Dify 运行时差异仍然是现实限制

某些 Dify 部署中，复杂工作流在 draft 能通过，但 published runtime 可能更慢甚至超时。

项目已经做了这些防护：

- 发布后认证
- 生命周期治理
- 复用阻断
- 失败后按记录上下文重建

但它不能替代 Dify 本身的运行时稳定性。

### 2. 第三方 / 自定义工具不是“全生态全覆盖”

当前项目可以：

- 探测 builtin / API / workflow / MCP 工具
- 将发现结果纳入探索记忆
- 在已有能力面下尝试构建工作流

但这不等于：

- 所有第三方插件都做过系统级回归
- 所有自定义节点都已经验证了兼容性

更准确的说法是：

- 支持发现与接入
- 不保证所有外部生态都已完全验证

### 3. 这是 OpenClaw 的能力放大器，不是替代品

这个 skill 的职责是：

- 帮 OpenClaw把 Dify 相关探索沉淀下来
- 减少重复探索和重复消耗 token
- 让已验证能力能被后续任务稳定复用

它不是要把 OpenClaw 限死成只能执行固定模板。

原则是：

- 约束执行层
- 不过度约束规划层

## 适合发布成什么版本

如果你要对外发布，我建议当前版本定位为：

- `v1.0.0-rc1`
或
- `v0.9.x`

理由：

- 能力已经闭环
- 已有真实验证
- 可以独立安装与迁移
- 但复杂 published runtime 的稳定性仍然依赖 Dify 侧环境

## 相关文档

- [README.md](./README.md)
- [docs/MIGRATION.md](./docs/MIGRATION.md)
- [skills/dify-workflow-builder/SKILL.md](./skills/dify-workflow-builder/SKILL.md)

## 一句话总结

这是一个让 OpenClaw 直接在真实 Dify 上探索、构建、验证、发布并复用工作流能力的专家层。它的核心价值不是“帮你多写几个提示词”，而是把高成本探索沉淀为可长期复用的真实能力资产。
