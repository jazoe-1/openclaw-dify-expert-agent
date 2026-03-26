# 系统性可行性优化方案

## 1. 问题本质

当前插件之前会产出“不合理工作流”，根因不是提示词写得不够多，而是系统链路里缺少一层独立的“任务可行性约束”：

1. `task -> OpenClaw 规划` 之间没有把任务规模、上下文长度、批处理特征显式结构化。
2. `规划 -> 蓝图选择` 之间没有硬性校验“这个蓝图是否真的适合这种任务规模”。
3. `蓝图 -> 模型选择` 之间没有上下文窗口和任务规模的联动。
4. `构建 -> 发布` 之间只有结果质量评估，没有策略层面的前置拦截。

所以系统会出现这种典型错误：

1. 用户说“几十万 token 长文档”。
2. OpenClaw 给出一些方向性建议。
3. 路由层没有硬约束。
4. 最终仍可能走 `minimal` 或者等价的单轮直答路径。
5. 小模型虽然能在验证样例上跑通，但真实任务不可扩展。

这不是单个 prompt 的问题，而是整个编排链缺少“规模感知”和“能力边界”。

## 2. 本次已落地的架构

### 2.1 新增独立可行性层

新增：

- `src/openclaw_dify_expert_agent/domain/feasibility.py`
- `src/openclaw_dify_expert_agent/application/services/task_feasibility_profiler.py`
- `src/openclaw_dify_expert_agent/application/services/blueprint_constraint_registry.py`
- `src/openclaw_dify_expert_agent/application/services/strategy_guard.py`

职责拆分如下：

1. `TaskFeasibilityProfilerService`
   - 估算请求 token、源数据 token、批处理规模提示。
   - 识别是否必须 `chunking / retrieval / iteration`。
   - 判断“小模型能否直接吃完整输入”。
   - 产出独立的 `TaskFeasibilityProfile`。

2. `BlueprintConstraintRegistryService`
   - 给每类蓝图定义能力契约，而不是只靠关键词。
   - 约束内容包括：
     - 支持的 workload scale
     - 直输安全上限
     - 是否通过 retrieval 支持大输入
     - 是否通过 iteration 支持批处理
     - 首选模型档位

3. `StrategyGuardService`
   - 对 OpenClaw 规划结果做约束收敛。
   - 在路由阶段过滤明显不合理的蓝图和复用工作流。
   - 在构建阶段做最终拦截，禁止把不合理策略真正下发给 Dify。

### 2.2 路由链已改造成“先画像，再规划，再守卫”

`TaskRouterService` 现在的顺序是：

1. 先生成 `TaskFeasibilityProfile`
2. 把 profile 喂给 `OpenClawRoutePlannerService`
3. 用 `StrategyGuardService` 矫正 OpenClaw 规划
4. 只在“策略兼容”的蓝图/已发布工作流里打分
5. 输出时携带：
   - `feasibility_summary`
   - `feasibility_warnings`
   - `feasibility_profile`

这意味着：

1. 长文本任务不会再被 `minimal` 蓝图误选。
2. 明确要求复用时，只会复用“策略兼容”的工作流。
3. 即使 OpenClaw 给了错误偏好，也会被守卫层纠正到最近可行方案。

### 2.3 构建阶段新增前置拦截

`ExpertTaskExecutorService` 在真正构建前会再次校验：

1. 当前蓝图是否支持该任务规模。
2. 当前蓝图是否支持 retrieval / chunking / iteration。
3. 当前模型档位是否需要被自动上调。

如果不满足，直接返回：

- `Infeasible workflow strategy: ...`

不会再出现“构建成功但根本不适合真实任务”的情况。

### 2.4 模型选择开始接入任务上下文约束

`LLMModelSelectionService` 现在支持读取：

- `feasibility_profile`
- `build_strategy`
- Dify 模型返回的 `context_size / max_input_tokens`

模型排序不再只看名字像不像小模型，而会额外考虑：

1. 当前任务到底需要多大上下文。
2. 当前构建路径是不是 retrieval / decomposition 型。
3. 某个模型是否明显装不下该任务。

### 2.5 可复用资产开始记录策略签名

`WorkflowArtifactRecord` 新增：

- `feasibility_signature`
- `feasibility_tags`

后续再次复用时，可以用“任务策略签名”判定兼容性，而不是只看关键词。

## 3. 本次优化解决了什么

已经解决：

1. “长文本/大批量任务被路由到 minimal 单轮工作流”
2. “明明需要知识检索，却让小模型直接吃整份上下文”
3. “明明是批处理/分段任务，却完全没有 iteration / loop 约束”
4. “旧工作流虽然关键词相近，但策略其实不兼容，还被错误复用”
5. “模型选择只看名字，不看上下文窗口”

## 4. 当前边界

这次解决的是“系统不会再默认生成明显不合理的工作流”，但还没有完全解决下面两类更高阶问题：

1. 自动生成更强的分块执行图
   - 目前系统已经能识别“必须分块/必须检索/必须迭代”
   - 但真正的大规模长文本企业场景，仍建议继续补：
     - 分块调度器
     - 分层摘要器
     - 聚合校验器
     - 失败重试与样本抽检

2. 基于结果质量的自动重构
   - 当前已经有质量评估和调优回路
   - 但下一步更应该做：
     - 让 OpenClaw 根据真实输出质量，自动判断是否要把 `knowledge-api` 升级为 `advanced-suite`
     - 让 OpenClaw 自动决定是否增加迭代节点、循环节点、聚合节点

## 5. 下一阶段建议

建议按下面顺序继续升级：

1. `LongDocumentDecompositionService`
   - 专门负责编译“长文本分块 -> 子任务 -> 聚合 -> 证据校验”的企业级工作流。

2. `WorkflowCapabilityEvaluator`
   - 不是只评工作流有没有跑通，而是评：
     - 输出完整性
     - 证据覆盖率
     - 长文本遗漏率
     - 批处理稳定性

3. `OpenClawAdaptiveTuner`
   - 让 OpenClaw 根据真实运行结果，自动决定：
     - 是否升级蓝图
     - 是否插入 chunk / loop / aggregate 节点
     - 是否改成“探索一次，多次复用”的资产

## 6. 本次落地验证

已完成：

1. 新增针对长文本不可行路径的测试
2. 新增策略守卫与上下文感知模型选择测试
3. 全量测试通过：`73 passed`

这次改动的核心不是“把提示词写得更保守”，而是把“任务规模约束”正式变成了系统里的一级对象。后续继续扩展时，OpenClaw 可以更自由地探索，但探索结果必须先经过这层可行性守卫，才能真正进入 Dify 构建与发布链路。

## 7. 进一步抽象后的根因

用户举的“长文本交给 8B 小模型硬吃”只是一个表象。更根本的问题是，系统以前没有把任务建模为“执行契约”。

执行契约至少包含四类约束：

1. 目标类型
   - 生成
   - 检索分析
   - 抽取/结构化
   - 核验/审计
   - 执行/调用外部系统

2. 资源约束
   - 上下文规模
   - 批处理规模
   - 是否必须分块

3. 能力约束
   - 是否必须 grounding
   - 是否必须 verification
   - 是否必须 structured output
   - 是否必须真实 side effect

4. 风险约束
   - 低风险可以容忍自由生成
   - 高风险必须有更强的约束和验证链路

如果系统不先建立这四类约束，就会持续犯同一类错误，只是表现在不同场景里：

1. 长文本任务被错当成普通问答
2. 核验任务被错当成生成任务
3. 抽取任务被错当成总结任务
4. 执行任务被错当成解释任务

本次新增的 `TaskFeasibilityProfile` 和 `StrategyGuardService`，就是把这层“执行契约”正式引入了路由和构建链。
