# OpenClaw 规划驱动复用架构（2026-03-24）

## 目标

这个插件的目标不是把用户想到的规则直接写进提示词，而是：

- 让 OpenClaw 先识别用户真实意图。
- 让 OpenClaw 根据当前 Dify 资源、已有工作流、运行能力和潜在约束做探索规划。
- 把探索得到的结论固化成可复用的路由签名和工作流资产。
- 后续同类任务优先复用已验证资产，减少再次探索消耗的 token。

## 已落地能力

### 1. OpenClaw 路由规划器

新增服务：

- `src/openclaw_dify_expert_agent/application/services/openclaw_route_planner.py`

职责：

- 接收任务、蓝图、已注册工作流、当前 Dify 资源摘要。
- 调用真实 OpenClaw。
- 产出结构化探索策略，而不是简单关键词匹配结果。

规划输出字段包括：

- `summary`
- `task_type`
- `objective_type`
- `preferred_blueprint_id`
- `preferred_build_strategy`
- `should_reuse_existing`
- `required_inputs`
- `required_capabilities`
- `intent_tags`
- `strategy_hints`
- `risks`
- `recommended_model_profile`

### 2. 路由器改为 OpenClaw 优先、启发式兜底

更新服务：

- `src/openclaw_dify_expert_agent/application/services/task_router.py`

新逻辑：

- 先请求 OpenClaw 生成探索策略。
- 若成功，则优先根据探索策略匹配蓝图和可复用资产。
- 若 OpenClaw 不可用或解析失败，再退回原有启发式关键词路由。

### 3. 探索结论进入可复用资产

更新领域模型：

- `src/openclaw_dify_expert_agent/domain/expert.py`

新增持久化字段：

- `planning_source`
- `planning_summary`
- `intent_tags`
- `strategy_hints`

这些字段会写入 `WorkflowArtifactRecord`，用于后续：

- 更稳定地匹配复用工作流。
- 让小模型或轻量路由器消费上一次探索结论。
- 减少重复探索。

### 4. 执行器会把规划信息注册进专家状态

更新服务：

- `src/openclaw_dify_expert_agent/application/services/expert_task_executor.py`

现在新构建或已复用成功的工作流资产，都能带上当次 OpenClaw 规划结果。

### 5. CLI 已支持安全输出真实结果

更新入口：

- `src/openclaw_dify_expert_agent/interfaces/cli.py`

修复了 Windows `gbk` 控制台在遇到 emoji 或扩展字符时的 JSON 输出崩溃问题，避免真实执行时因为终端编码失败。

## 当前真实验证结果

### 真实规划验证

命令：

```powershell
.venv\Scripts\ocde plan-task-route --task "请分析一批企业长文档，自动判断是否应走知识库、分块总结、外部服务或复用既有工作流，并优先节省后续 token。" --sample-path .\examples\knowledge\ocde-sample-zh.txt --json
```

结果：

- `planning_source=openclaw`
- OpenClaw 给出了：
  - `planning_summary`
  - `intent_tags`
  - `strategy_hints`
  - 推荐蓝图与能力组合

### 真实复用验证

命令：

```powershell
.venv\Scripts\ocde run-expert-task --task "请用一句中文欢迎语回应用户，并让后续同类任务优先复用。" --app-name "OCDE Route Planning Validation 20260324" --validation-query "请用一句中文欢迎语回应用户。" --json
```

结果：

- 路由动作：`reuse_published_workflow`
- 规划来源：`openclaw`
- 已复用资产中已包含：
  - `planning_summary`
  - `intent_tags`
  - `strategy_hints`

## 当前仍未完成的部分

这次完成的是“OpenClaw 驱动规划与复用签名”，还不是“OpenClaw 动态合成任意复杂工作流”的最终形态。

当前仍有明显差距：

- OpenClaw 现在已经负责规划，但构建阶段仍主要落到现有静态蓝图上。
- 也就是说，系统已经从“关键词路由”升级为“OpenClaw 规划路由”，但还没有完全升级为“OpenClaw 动态图编译器”。

下一阶段要做的是：

1. 把 OpenClaw 输出从“选择蓝图”升级为“输出可编译工作流计划”。
2. 让插件把 `intent_tags + strategy_hints + constraints` 编译成 Dify 节点图。
3. 让探索时发现的图模式可以沉淀为新的 reusable skill 或固定工作流模板，而不是只绑定某个现成蓝图。

## 结论

方向已经从“写死提示词规则”转为“OpenClaw 规划驱动 + 探索结果固化 + 后续低成本复用”。

这更符合插件的目标，也更接近你要的形态：

- 首次探索可以重。
- 后续调用可以轻。
- 固化的是探索结论和可复用资产，而不是用户临时想到的规则文本。
