# EVIDENCE · 声称即对账

## 声称即对账表

| 产品声称 | 证据类型 | 如何复现 | 预期结果 |
| --- | --- | --- | --- |
| scan：Django（含抽象基类继承）与 SQLAlchemy（__tablename__）模型清单、字段数、关系概览 | 功能实测 | python chajin.py scan /path/to/project | 模型清单与字段数与项目实际一致 |
| graph：外键/一对一/多对多/relationship 全覆盖，输出文本边列表或 mermaid erDiagram | 功能实测 | python chajin.py graph /path/to/project | 关系边与代码声明一致 |
| migration-risk：数据丢失操作排前，NOT NULL 加列/改列标锁表风险 | 边界实测 | python chajin.py migration-risk /path/to/project | DeleteModel/RemoveField/RunSQL/RunPython 排前 |
| 红蓝自攻 25 项全绿；92 模型项目实测峰值 6.8MB / 0.94s | 自测脚本＋性能实测（README 口径） | python3 test_chajin.py | 全部通过，退出码 0 |

> 性能与规模数字以本机重跑为准；本表不承诺跨机一致的具体数值。

## 一键复现

```bash
pip install chajin
python3 test_chajin.py
```

## 回链

维护者站点与成果总册：[huodouai.com](https://huodouai.com)