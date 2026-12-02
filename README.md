# Agent Context Bridge

[中文](README.md) | [English](README.en.md)

一个面向长期、多 Agent 协作任务的 Codex Skill。它将紧凑的任务状态与可追溯的原始证据分层保存，并生成可在不同模型或 Agent 之间传递的上下文交接包。

它解决的实际问题是：一个编码或研究任务可能跨越多个上下文窗口、多个 Agent，甚至多个模型提供方。聊天界面不应是唯一事实来源；项目内的 `.agent-memory/` 才是。

## 能力

- **滚动工作上下文**：每次只使用当前任务状态、相关近期事件和长期记忆。
- **原始历史可追溯**：事件以追加方式保存，任何摘要都可回查证据。
- **带版本的协作**：worker 报告记录它读取的状态版本，过期报告不能静默合并。
- **跨模型交接**：Codex、DeepSeek 或其他 Agent 可使用相同的 JSON 交接包和报告格式。
- **受保护的 DeepSeek 分析适配器**：只有显式传入 `--allow-upload` 才会外发；疑似凭据和 `agent_private` 记忆会先被拦截。

内置 DeepSeek API 适配器是无工具的分析请求：它无法读取项目文件、执行命令或修改代码。需要让被委派 Agent 操作工作区时，请使用 Orca 的 DeepSeek Harness 等 Agent 运行时。

## 环境要求

- Python 3.10 或更高版本；本地记忆流程仅使用标准库。
- 通过 Git 安装时需要 Git。
- 可选：使用 `scripts/dispatch_deepseek.py` 时需要 `DEEPSEEK_API_KEY`。

## 安装到 Codex

### 让 Agent 一键安装（推荐）

仓库发布后，在 Codex 中直接输入：

```text
请安装这个 skill：https://github.com/wangyear/agent-context-bridge/tree/main/skills/agent-context-bridge
```

Codex 会使用 skill installer 将该目录安装到本地 skills 目录。也可以显式调用：

```text
使用 $skill-installer 从 wangyear/agent-context-bridge 的 skills/agent-context-bridge 安装 skill。
```

### 手动安装

克隆仓库后，将 skill 目录复制到 Codex 的 skills 目录：

```powershell
git clone https://github.com/wangyear/agent-context-bridge.git
Copy-Item -Recurse .\agent-context-bridge\skills\agent-context-bridge "$env:USERPROFILE\.codex\skills\agent-context-bridge"
```

macOS/Linux：

```bash
git clone https://github.com/wangyear/agent-context-bridge.git
mkdir -p ~/.codex/skills
cp -R agent-context-bridge/skills/agent-context-bridge ~/.codex/skills/agent-context-bridge
```

若新 skill 没有立即被发现，请重启或重新加载 Codex 会话。可显式输入 `$agent-context-bridge` 调用，也可直接描述“长上下文交接”“多 Agent 共享记忆”等任务。

## 在 Codex 对话中使用

最简单的用法是在 Codex 对话中直接描述任务，不需要手动运行脚本。

### 开始一个长期任务

```text
使用 $agent-context-bridge 管理这个长期任务。
任务目标是……；请建立共享记忆并记录当前决策。
```

### 对话变长时压缩上下文

```text
使用 $agent-context-bridge 压缩当前任务上下文。
保留目标、已完成工作、关键决策、未解决问题和下一步。
```

### 交给 DeepSeek

```text
使用 $agent-context-bridge 为 DeepSeek 生成交接包。
让它审查当前实现，但不要修改文件；返回结构化报告。
```

### 接收并合并 DeepSeek 报告

```text
使用 $agent-context-bridge 校验并合并 DeepSeek 的报告。
```

skill 会在项目根目录维护：

```text
.agent-memory/
├── state.json       # 当前目标、进度、决策与待办
├── events.jsonl     # 原始事件与工具结果
├── memories.jsonl   # 可跨会话复用的长期事实
└── handoffs/        # 给其他 Agent 或模型的精简交接包
```

## 快速开始

在项目根目录初始化任务级存储：

```powershell
python <skill-path>/scripts/memory_context.py init --root .
```

然后在 `.agent-memory/state.json` 中写入任务目标与约束，并生成受 token 预算限制的交接包：

```powershell
python <skill-path>/scripts/memory_context.py handoff `
  --root . `
  --recipient deepseek `
  --question "审查当前任务，并给出下一项安全行动。" `
  --token-budget 6000
```

审查 worker 返回的报告后，合并经过批准的结果：

```powershell
python <skill-path>/scripts/memory_context.py merge-report `
  --root . `
  --worker deepseek `
  --report .\deepseek-report.json
```

合并操作会检查报告中的 `based_on_version`。如果其他协调者已经更新了 `state.json`，它会拒绝合并，而不是覆盖更新后的状态。

## 使用 DeepSeek

### DeepSeek Harness / Agent 运行时

将交接包 JSON 的路径交给拥有项目访问权限的 DeepSeek Agent，并要求它返回 `worker-report-v1` JSON。数据契约和报告格式见 [references/contract.md](references/contract.md)。

### DeepSeek API 分析请求

先在本地检查目标，不发送网络请求：

```powershell
python <skill-path>/scripts/dispatch_deepseek.py `
  --handoff .\.agent-memory\handoffs\<handoff>.json `
  --output .\deepseek-report.json `
  --dry-run
```

配置 `DEEPSEEK_API_KEY` 后，显式确认外发：

```powershell
python <skill-path>/scripts/dispatch_deepseek.py `
  --handoff .\.agent-memory\handoffs\<handoff>.json `
  --output .\deepseek-report.json `
  --allow-upload
```

脚本会拒绝包含疑似凭据字段、疑似凭据值或 `agent_private` 记忆的交接包。返回的报告在其引用的证据被人工或协调者核实前，都应视为未验证内容。

## 存储结构

```text
.agent-memory/
├── state.json       # compact operational truth and CAS version
├── events.jsonl     # append-only source events and worker reports
├── memories.jsonl   # durable facts and decisions with provenance
└── handoffs/        # bounded, provider-neutral context packets
```

完整数据契约、冲突处理规则和报告格式见 [skills/agent-context-bridge/references/contract.md](skills/agent-context-bridge/references/contract.md)。

## 如何衡量效果

`handoff` 会写入 `context_budget.estimated_tokens`，该值以 `JSON 字符数 ÷ 4` 作保守估算。可以将它与包含所有事件和记忆的完整包对比，衡量估算的输入上下文缩减量。

该值不是模型提供方的计费 token。生产环境应额外记录实际 `input_tokens`、缓存 token、摘要生成成本和首 token 延迟。

## 测试

运行本地、无网络的测试套件：

```powershell
python -m unittest discover -s tests -v
```

测试覆盖交接包预算、私有记忆过滤、外发确认、报告 schema 校验、BOM 兼容、报告合并和过期版本拒绝。它们不会调用外部模型 API。

## 开源协议

本项目采用 [MIT License](LICENSE) 发布。
