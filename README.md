<!-- mcp-name: io.github.tanbopiao/chajin -->

> 察己则可以知人，察今则可以知古。——《吕氏春秋·察今》

**单文件 ORM 静态透镜**：不启动应用、不连数据库、不要求可用 venv，纯 ast 静态解析，察看 Django / SQLAlchemy 项目的模型全貌——字段、关系图、迁移风险、N+1 循环嫌疑。

538 行纯标准库 Python，零依赖，峰值内存个位数 MB。

## 它做什么

| 能力 | 说明 |
|---|---|
| `scan` | 模型总览：Django（含抽象基类继承）与 SQLAlchemy（`__tablename__`）模型清单、字段数、关系概览 |
| `graph` | 关系图：文本边列表或 mermaid `erDiagram`，外键 / 一对一 / 多对多 / relationship 全覆盖 |
| `relations` | 某模型的全部关系：显式外向 + 被指向的反向（含 `related_name`） |
| `migration-risk` | Django 迁移风险：数据丢失操作（DeleteModel / RemoveField / RunSQL / RunPython）排前，NOT NULL 加列 / 改列标锁表风险 |
| `nplusone` | N+1 循环嫌疑（启发式）：for 循环遍历 queryset 后访问关系属性，提示 select_related / selectinload / prefetch_related |

## 开始前准备（授权与密钥指引）

- **无需任何凭据**：不联网、不连数据库、不需要 API key 或账号授权，纯本地静态解析；
- **环境要求**：Python 3.6+（纯标准库，无需 pip 安装任何东西）；
- **准备一个项目目录**：指向含 Django `models.py` 或 SQLAlchemy 声明式模型的代码目录即可；
- **验证跑通**：先跑 `python3 test_chajin.py`（25 项自测全过即环境就绪），再拿自己的项目跑一次 `scan`；
- **数据边界**：只读取你指定的目录，分析结果只输出到终端，不回传任何数据。

## 快速开始

### 直接跑

```bash
python3 chajin.py scan /path/to/project
python3 chajin.py graph /path/to/project --mermaid
python3 chajin.py migration-risk /path/to/project
python3 chajin.py nplusone /path/to/project
```

### 作为 MCP 服务（JSON-RPC 2.0 over stdio，零依赖）

```bash
python3 chajin.py --mcp
```

六个工具，全部 `chajin_` 前缀：`chajin_scan` / `chajin_graph` / `chajin_relations` / `chajin_migration_risk` / `chajin_nplusone` / `chajin_reference`。标准 MCP 握手（`initialize` → `tools/list` → `tools/call`）即可调用。

### 作为库

```python
import chajin
idx = chajin.scan_project("/path/to/project")     # 模型索引
chajin.model_relations(idx, "Book")               # 某模型关系
chajin.migration_risk("/path/to/project")         # 迁移风险
chajin.nplusone(idx, "/path/to/project")          # N+1 嫌疑
```

## Agent 一键接入

```bash
pip install chajin
```

- 自装手册：[docs/agent-setup.md](docs/agent-setup.md)
- 技能卡：[SKILL.md](SKILL.md)

## 方法论来源（理念致谢）

本项目的**功能思路**参考上游 [FROWNINGdev/orm-lens](https://github.com/FROWNINGdev/orm-lens)（MIT，原 django-orm-lens）：为 Django 与 SQLAlchemy 提供不启动应用的静态模型洞察，并以 MCP 服务面向 AI 智能体。

**独立重写，无代码血缘**：上游约 8.5 万行 Python（含测试），覆盖 Django/SQLAlchemy/JPA/TypeORM/Eloquent/GORM/Sequelize/Drizzle/EF Core 九种 ORM、VS Code 扩展、Docker、CI 集成与 SARIF 输出；本项目只取其核心场景——模型关系图、迁移风险、N+1 检测——提炼为 538 行纯标准库 Python 算子，全部代码为独立实现。

## 与上游的取舍

| | 上游 orm-lens | 察今 chajin |
|---|---|---|
| 形态 | PyPI 包 + VS Code 扩展 + Docker + GitHub Action | 单文件 22KB，零依赖 |
| ORM 覆盖 | Django/SQLAlchemy/JPA/TypeORM/Eloquent/GORM/Sequelize/Drizzle/EF Core | 只做 Django + SQLAlchemy |
| N+1 分析 | 查询级深度分析（select 相关性推断） | 循环变量关系属性访问的启发式 |
| 运行成本 | 需安装依赖 | 按需直调，92 模型项目实测峰值 6.8MB / 0.94s |

上游广度大、生态全；察今只取「不启动应用察看模型」这一件事，换来的是零部署成本与确定性输出。需要编辑器侧边栏、ER 图渲染与 CI 门禁请用上游。

## 如实边界

- 只识别 `models.Model` 直继承、本文件抽象基类继承、含 `__tablename__` 的 SQLAlchemy 声明式模型；字符串引用跨模块解析（`"app.Model"`）不做跨文件展开；
- N+1 是**启发式**：只标循环体内访问关系属性的嫌疑点，不追踪 queryset 的实际执行计划，误报与漏报都可能；
- 迁移风险基于操作类型与 `null=False` 关键字的静态判断，不模拟数据库方言的锁表行为；
- SQLAlchemy 只解析 `relationship()` 显式声明，不回填 `backref` 隐式反向。

## 自测

```bash
python3 test_chajin.py   # 红蓝自攻 25 项：解析/关系/迁移/N+1/MCP 往返/边界
```

## 许可

MIT。功能思路归功于上游 orm-lens 项目；代码为本项目独立实现。
