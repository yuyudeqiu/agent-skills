# agent-skills

个人可复用的通用 AI Agent Skills 仓库，兼容 Codex、Antigravity、WorkBuddy 以及任何支持 `SKILL.md` 规范的 Agent 工具。

## 已收录 Skills

| Suite / Skill | 说明 | 文档 |
| --- | --- | --- |
| **`agent-kb`**（`kb-recall` + `kb-save`） | 本地 Markdown 知识库检索与沉淀套件：零依赖、配置驱动、编辑器无关（Obsidian / Quiet / Typora / VS Code 通用），支持查重、脱敏与 `<doc>.assets` 附件约定 | [skills/agent-kb/README.md](skills/agent-kb/README.md) |

## 目录结构

```text
agent-skills/
├── README.md
├── scripts/
│   └── install.sh          # 自动发现所有 SKILL.md 并幂等软链到各端
└── skills/
    └── agent-kb/           # 可独立分享的知识库套件
        ├── README.md
        ├── kb-recall/SKILL.md
        ├── kb-save/SKILL.md
        ├── scripts/kb.py   # 零依赖 CLI：resolve / search / dedup / scan-secrets
        └── templates/      # config / .kb.json / 通用笔记模板
```

## 快速安装

```bash
git clone https://github.com/yuyudeqiu/agent-skills.git
cd agent-skills
chmod +x scripts/install.sh

# 预览将创建的软链接（默认 ~/.agents/skills）
./scripts/install.sh --dry-run

# 同步到本机常用端
./scripts/install.sh --targets all

# 仅安装某个套件（如 agent-kb）
./scripts/install.sh --suite agent-kb --targets agents,codex
```

`install.sh` 遇到已存在的同名非软链目录时会默认跳过并提示，绝不静默覆盖（需要备份替换时可显式加 `--backup`）。

## 新增 Skill / 套件

- **单个 Skill**：放到 `skills/<skill-name>/SKILL.md`
- **一组关联 Skill**：放到 `skills/<suite-name>/<skill-name>/SKILL.md`（可共享 `scripts/`、`templates/` 与独立 `README.md`）

新增后重新运行 `./scripts/install.sh --targets all` 即可幂等补链。
