---
name: chajin
description: 单文件 ORM 静态透镜：不启动应用、不连数据库，纯 ast 静态解析 Django/SQLAlchemy 项目的模型全貌——字段、关系图、迁移风险、N+1 循环嫌疑。需要察看 ORM 项目模型结构时使用。
---

# chajin

察今 chajin——察己则可以知人，察今则可以知古。538 行纯标准库，零依赖，峰值内存个位数 MB。功能思路参考 FROWNINGdev/orm-lens（MIT），独立重写无代码血缘。

## 何时使用

- 需要不启动应用、不连数据库地察看 Django/SQLAlchemy 模型清单与关系图
- 需要在迁移前静态评估数据丢失与锁表风险
- 需要标出 N+1 循环嫌疑点（启发式）

## 最小用法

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
