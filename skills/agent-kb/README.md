# agent-kb (`kb-recall` + `kb-save`)

一套**纯本地、配置驱动、编辑器无关**的 Markdown 知识库 Agent Skills。无向量数据库、无后台服务、无硬编码路径——可配合 Obsidian、Quiet、Typora、VS Code 使用，也能与 Git、iCloud、Syncthing 等任意同步方式共存。

## 技术方案

采用**三层解耦**设计，做到换产品、换目录、换编辑器、换电脑都无需修改 `SKILL.md`：

1. **Skill 编排层（通用核心）**
   - `kb-recall`：在回答业务规则、跨模块逻辑、升级或疑难排查前，先精准定位 namespace，按优先级检索相关笔记片段并引用路径、`status` 与 `versions`。
   - `kb-save`：仅在用户显式要求时触发，强制执行 **4 步**：定位 → 查重合并 → 脱敏扫描 → 展示摘要确认后写入。
2. **本机注册表（`~/.config/agent-kb/config.json`）**
   - 声明本机挂载了哪些知识库（支持任意多个，不限于 `work` / `personal`），以及代码仓库名/路径到 `(kb, namespace)` 的映射规则。
   - 不提交到 Skill 仓库，避免泄露个人路径或公司信息。
3. **知识库自描述（`<kb_root>/.kb.json`，可选）**
   - 放在知识库根目录，随库迁移或交接。
   - 定义目录布局（`products-and-shared` 或 `flat`）、自定义分类、`exclude_globs`、`assets_pattern`（如 Quiet/Typora 的 `{doc_stem}.assets`）和 Frontmatter 规范。

### 为什么带一个零依赖 `scripts/kb.py`？

仅靠 Prompt 让 Agent 每次自己读配置、展开 `~`、拼 `rg --glob`、查重和肉眼检查密钥既慢又容易漏掉排除目录。`scripts/kb.py`（纯 Python 标准库，无第三方依赖）把这些变成确定性操作：

- `kb.py resolve [--cwd .]`：解析当前仓库的 `AGENTS.md`（`kb_target:`）、`repo_rules`、产品目录与是否 Git 仓
- `kb.py list [--kb <id>] [--namespace <ns>]`：列出目标范围的精简索引（路径、`status`、`versions`、`tags`），用来弥补字面搜索的同义词盲区
- `kb.py search "<query>"`：优先调 `rg`（缺失时自动回退纯 Python 搜索），强制跳过 `exclude_globs` 与 `*.assets/**`，按 `active` > `deprecated`/`superseded` 排序
- `kb.py dedup "<keywords>" --kb <id> --target <dir>`：写入前按文件名、标题、正文关键词查重
- `kb.py scan-secrets [file]`：确定性正则检测密码、Token、API Key、私钥（**只报行号与类型，不回显明文**）

> 若仅复制了 `SKILL.md` 未安装 `kb.py`，两个 Skill 也支持直接回退为 `rg` 手动执行。

## 让 AI Agent 帮你配置（复制即用）

装好仓库后，把下面这段发给 Agent（替换成你的真实目录）：

```text
请帮我完成 agent-kb 套件的本地配置并验证：
1. 使用 ~/.local/share/agent-skills/skills/agent-kb/templates/config.example.json 生成 ~/.config/agent-kb/config.json，把我的知识库路径填进去（例如 work: <路径>，personal: <路径>）
2. 检查每个知识库目录结构，在根目录生成合适的 .kb.json（准确配置 layout、categories、exclude_globs 和 assets_pattern，不要改动我的笔记内容）
3. 运行 python3 ~/.local/share/agent-skills/skills/agent-kb/scripts/kb.py resolve 与 list 验证配置生效
```

## 快速配置（手动）

```bash
# 1. 创建本机注册表
mkdir -p ~/.config/agent-kb
cp skills/agent-kb/templates/config.example.json ~/.config/agent-kb/config.json
# 按需修改各知识库的 path 与 repo_rules

# 2. （可选）在每个知识库根目录放置自描述配置
cp skills/agent-kb/templates/kb.example.json /path/to/your-kb/.kb.json
# 按需调整 categories、exclude_globs 与 assets_pattern
```

也可以用环境变量临时覆盖默认库路径：

- `AGENT_KB_CONFIG`：指定自定义 `config.json` 路径
- `KB_WORK_DIR` / `KB_PERSONAL_DIR`：未配置 `config.json` 时的快捷路径回退

在业务代码仓库根目录的 `AGENTS.md` 中可显式声明目标 namespace（最高优先级）：

```markdown
kb_target: work/products/my-app
```

## 默认知识库约定（可完全通过 `.kb.json` 自定义）

```text
<kb_root>/
├── .kb.json                # 可选：随库迁移的自描述规则
├── products/
│   └── <product>/
│       ├── domain/         # 业务规则、概念、核心链路
│       ├── solutions/      # 问题排查、根因、升级踩坑、FAQ
│       ├── decisions/      # 方案设计、选型对比与取舍
│       └── ops/            # 构建发布、部署运维、接入指引
└── shared/                 # 跨产品通用沉淀（同上 4 类）
```

### 通用 Frontmatter

```yaml
---
product: my-app
type: solution              # 按 .kb.json categories 定义
status: active              # active | deprecated | superseded
versions:                   # 列表，支持区间或 "通用"
  - ">=2.0"
tags:
  - keyword
updated: 2026-12-25
---
```

- 仅管知识有效性，不混入任务管理字段。
- 图片附件建议跟随文档存放（如 `<文档名>.assets/`），通过 `assets_pattern` 在 `.kb.json` 中声明。
- `kb-save` 仅在检测到目标知识库包含 `.git` 时提醒 commit，不强制绑定 Git。
