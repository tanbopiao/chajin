# AGENTS.md — 给智能体的仓库说明

**chajin**：察今 chajin——察己则可以知人，察今则可以知古。538 行纯标准库，零依赖，峰值内存个位数 MB。功能思路参考 FROWNINGdev/orm-lens（MIT），独立重写无代码血缘。

## 仓库结构

- `chajin.py（单文件主体：ast 解析＋四能力＋MCP）`
- `test_chajin.py（红蓝自攻 25 项）`
- `pyproject.toml`
- `server.json`

## 常用命令

```bash
pip install chajin
python chajin.py scan /path/to/project        # 模型总览
python chajin.py graph /path/to/project       # 关系图（文本边列表或 mermaid erDiagram）
python chajin.py migration-risk /path/to/project   # 迁移风险
python chajin.py nplusone /path/to/project    # N+1 嫌疑
```

## 自检

```bash
python3 test_chajin.py
```

## 约定

- 修改代码后先跑自检再提交；自检命令见上。
- 只注入缺失项，已有内容只增不改不删。
- 公开仓不含凭据、内部标识与数据目录；push 前核对 `git status`。

## 归属与上游

功能思路参考 FROWNINGdev/orm-lens（MIT）；独立重写，无代码血缘。

## 给智能体的提示

- 本仓定位与用法以 README 为准；接入步骤见 `docs/agent-setup.md`；声称与对账见 `docs/EVIDENCE.md`。
