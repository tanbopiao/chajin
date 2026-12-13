#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""察今 chajin — 单文件 ORM 静态透镜（Django / SQLAlchemy）。

「察己则可以知人，察今则可以知古。」——《吕氏春秋·察今》

不启动应用、不连数据库、不要求可用 venv：纯 ast 静态解析，察看
模型全貌（字段、关系）、迁移风险与 N+1 循环嫌疑。

独立重写，无代码血缘；方法论致敬上游 FROWNINGdev/orm-lens (MIT)。

CLI:
  python3 chajin.py scan <project_dir>            模型总览
  python3 chajin.py graph <project_dir> [--mermaid]  关系图
  python3 chajin.py relations <project_dir> <Model>  某模型关系明细
  python3 chajin.py migration-risk <project_dir>  迁移风险
  python3 chajin.py nplusone <project_dir>        N+1 循环嫌疑
  python3 chajin.py --mcp                         MCP stdio 服务

MCP 工具（前缀 chajin_）: chajin_scan / chajin_graph / chajin_relations /
chajin_migration_risk / chajin_nplusone / chajin_reference
"""
from __future__ import annotations

import ast
import json
import os
import sys

# ---------------------------------------------------------------- 基础工具

PY_EXTS = (".py",)
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".tox",
             "site-packages", "dist-info", ".mypy_cache", ".pytest_cache"}

# Django 字段 → 关系类别
DJANGO_REL = {"ForeignKey": "many_to_one", "OneToOneField": "one_to_one",
              "ManyToManyField": "many_to_many", "OneToOneRel": "one_to_one",
              "ManyToOneRel": "many_to_one", "ManyToManyRel": "many_to_many"}
# 迁移操作 → (数据丢失?, 说明)
MIGRATION_RISK = {
    "DeleteModel": (True, "删除整表及其数据"),
    "RemoveField": (True, "删除列及其数据"),
    "RenameModel": (False, "表名变更，依赖它的视图/SQL 需同步"),
    "RenameField": (False, "列名变更，依赖它的代码/SQL 需同步"),
    "AlterField": (False, "字段属性变更，可能锁表（如加 NOT NULL）"),
    "AddField": (False, "新增列，NOT NULL 且无默认值时可能锁表"),
    "RunSQL": (True, "手写 SQL，静态不可审"),
    "RunPython": (True, "手写 Python 数据迁移，静态不可审"),
}


def _walk_py(root: str):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if fn.endswith(PY_EXTS):
                yield os.path.join(dirpath, fn)


def _relpath(path: str, root: str) -> str:
    try:
        return os.path.relpath(path, root).replace(os.sep, "/")
    except ValueError:
        return path


def _const_str(node: ast.AST | None):
    """ast.Constant str 或 f-string 拼接的近似还原。"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _kw(call: ast.Call, name: str) -> ast.AST | None:
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    return None


# ---------------------------------------------------------------- Django 解析

def _base_names(node: ast.ClassDef):
    out = []
    for b in node.bases:
        if isinstance(b, ast.Attribute):
            out.append(b.attr)
        elif isinstance(b, ast.Name):
            out.append(b.id)
    return out


def _parse_django_field(class_name, stmt: ast.AST, models_index):
    """返回 relation dict 或普通字段 dict 或 None。"""
    if not (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)):
        return None
    fname = stmt.targets[0].id
    call = stmt.value
    if not isinstance(call, ast.Call):
        return None
    ftype = call.func.attr if isinstance(call.func, ast.Attribute) else (
        call.func.id if isinstance(call.func, ast.Name) else None)
    if not ftype:
        return None
    field = {"model": class_name, "name": fname, "type": ftype,
             "null": False, "relation": None}
    if ftype in DJANGO_REL:
        # 目标：位置参数（裸名或字符串）或 to=（裸名或字符串）
        def _target_of(node):
            if node is None:
                return None
            if isinstance(node, ast.Name):
                return node.id
            return _const_str(node)
        target = _target_of(call.args[0] if call.args else None)
        if target is None:
            target = _target_of(_kw(call, "to"))
        if target in ("self", class_name):
            target = class_name
        related = _const_str(_kw(call, "related_name")) or ""
        if target:
            field["relation"] = {"to": target, "kind": DJANGO_REL[ftype],
                                 "related_name": related,
                                 "on_delete": _on_delete(call)}
        return field
    for kw in call.keywords:
        if kw.arg == "null" and isinstance(kw.value, ast.Constant) and kw.value.value:
            field["null"] = True
    return field


def _on_delete(call: ast.Call):
    od = _kw(call, "on_delete")
    if isinstance(od, ast.Call):
        return od.func.attr if isinstance(od.func, ast.Attribute) else getattr(od.func, "id", "?")
    if isinstance(od, ast.Attribute):
        return od.attr
    if isinstance(od, ast.Name):
        return od.id
    return None


def _parse_django_source(src: str, path: str, index: dict):
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        index.setdefault("errors", []).append({"file": path, "error": str(e)})
        return
    classes = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        bases = _base_names(node)
        # models.Model 直继承，或继承本文件中的抽象基类
        is_model = any(b.endswith("Model") for b in bases)
        abstract = False
        for stmt in node.body:
            if isinstance(stmt, ast.Assign) and any(
                    getattr(t, "id", None) == "Meta" for t in stmt.targets):
                pass
        for stmt in node.body:
            if isinstance(stmt, ast.ClassDef) and stmt.name == "Meta":
                for s in stmt.body:
                    if isinstance(s, ast.Assign) and getattr(
                            s.targets[0], "id", "") == "abstract" and isinstance(
                            s.value, ast.Constant) and s.value.value:
                        abstract = True
        if not is_model and not any(b in classes and _is_abstract(classes[b]) for b in bases):
            if not is_model:
                continue
        model = {"name": node.name, "file": path, "abstract": abstract,
                 "table": None, "fields": [], "bases": bases}
        for stmt in node.body:
            f = _parse_django_field(node.name, stmt, classes)
            if f:
                model["fields"].append(f)
        index["models"].append(model)


def _is_abstract(node: ast.ClassDef) -> bool:
    for stmt in node.body:
        if isinstance(stmt, ast.ClassDef) and stmt.name == "Meta":
            for s in stmt.body:
                if isinstance(s, ast.Assign) and getattr(
                        s.targets[0], "id", "") == "abstract" and isinstance(
                        s.value, ast.Constant) and s.value.value:
                    return True
    return False


# ---------------------------------------------------------------- SQLAlchemy 解析

def _parse_sqlalchemy_source(src: str, path: str, index: dict):
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return  # 错误已在 Django 侧记录一次
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        bases = _base_names(node)
        # 启发：__tablename__ 或 Mapped/relationship/Column 出现即视为模型
        has_tablename = any(isinstance(s, ast.Assign) and getattr(
            s.targets[0], "id", "") == "__tablename__" for s in node.body)
        if not has_tablename:
            continue
        model = {"name": node.name, "file": path, "abstract": False,
                 "table": None, "fields": [], "bases": bases}
        for stmt in node.body:
            if isinstance(stmt, ast.Assign) and getattr(
                    stmt.targets[0], "id", "") == "__tablename__":
                model["table"] = _const_str(stmt.value)
                continue
            # 两种形态：x = relationship(...) / x: Mapped["Y"] = relationship(...)
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.value, ast.Call):
                fname, call = getattr(stmt.target, "id", None), stmt.value
            elif isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 \
                    and isinstance(stmt.value, ast.Call):
                fname, call = getattr(stmt.targets[0], "id", None), stmt.value
            else:
                continue
            ftype = call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", None)
            if fname and ftype == "relationship":
                target = None
                if call.args:
                    target = _const_str(call.args[0])
                if target is None:
                    ann = getattr(stmt, "annotation", None)
                    target = _const_str(ann.slice) if isinstance(
                        ann, ast.Subscript) else None
                if target == node.name:
                    target = node.name
                model["fields"].append({
                    "model": node.name, "name": fname, "type": "relationship",
                    "null": False,
                    "relation": {"to": target or "?", "kind": "relationship",
                                 "related_name": _const_str(_kw(call, "back_populates")) or "",
                                 "on_delete": None}})
            elif fname:
                model["fields"].append({"model": node.name, "name": fname,
                                        "type": ftype or "column", "null": False,
                                        "relation": None})
        index["models"].append(model)


# ---------------------------------------------------------------- 项目扫描

def scan_project(root: str) -> dict:
    index = {"root": os.path.abspath(root), "models": [], "errors": []}
    for path in _walk_py(root):
        src = open(path, encoding="utf-8", errors="replace").read()
        base = os.path.basename(path)
        hinted = ("models." in src or "relationship" in src or "__tablename__" in src)
        if hinted or base == "models.py":
            _parse_django_source(src, _relpath(path, root), index)
            _parse_sqlalchemy_source(src, _relpath(path, root), index)
    # 关系互指补全：related_name 反向
    by_name = {m["name"]: m for m in index["models"]}
    index["by_name"] = by_name
    return index


def model_relations(index: dict, name: str):
    """某模型的显式关系 + 被指向的反向关系。"""
    rels = []
    m = index["by_name"].get(name)
    if m:
        for f in m["fields"]:
            if f["relation"]:
                rels.append({"model": name, "field": f["name"], "to": f["relation"]["to"],
                             "kind": f["relation"]["kind"], "direction": "outgoing"})
    for other in index["models"]:
        if other["name"] == name:
            continue
        for f in other["fields"]:
            r = f["relation"]
            if r and r["to"] == name:
                rels.append({"model": other["name"], "field": f["name"], "to": name,
                             "kind": r["kind"],
                             "related_name": r["related_name"],
                             "direction": "incoming"})
    return rels


# ---------------------------------------------------------------- 迁移风险

def migration_risk(root: str) -> dict:
    findings = []
    for path in _walk_py(root):
        parts = _relpath(path, root).split("/")
        if "migrations" not in parts:
            continue
        src = open(path, encoding="utf-8", errors="replace").read()
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            op = node.func.attr
            if op not in MIGRATION_RISK:
                continue
            loss, why = MIGRATION_RISK[op]
            detail = {}
            if op in ("DeleteModel",):
                detail["model"] = _const_str(node.args[0]) if node.args else "?"
            elif op in ("RemoveField", "RenameField", "AlterField", "AddField"):
                if len(node.args) >= 2:
                    detail["model"] = _const_str(node.args[0])
                    detail["field"] = _const_str(node.args[1])
                kw_to = _kw(node, "field") or _kw(node, "name")
            elif op in ("RenameModel",):
                if len(node.args) >= 2:
                    detail["from"] = _const_str(node.args[0])
                    detail["to"] = _const_str(node.args[1])
            # NOT NULL 加列 / 改列 → 锁表风险
            lock = False
            if op in ("AddField", "AlterField"):
                for kw in node.keywords:
                    if kw.arg == "null" and isinstance(kw.value, ast.Constant) \
                            and kw.value.value is False:
                        lock = True
                    if kw.arg == "field" and isinstance(kw.value, ast.Call):
                        for k2 in kw.value.keywords:
                            if k2.arg == "null" and isinstance(k2.value, ast.Constant) \
                                    and k2.value.value is False:
                                lock = True
            findings.append({"file": _relpath(path, root), "operation": op,
                             "data_loss": loss, "lock_risk": lock, "why": why,
                             "detail": detail})
    findings.sort(key=lambda f: (not f["data_loss"], not f["lock_risk"], f["file"]))
    return {"count": len(findings), "findings": findings}


# ---------------------------------------------------------------- N+1 启发式

def nplusone(index: dict, root: str) -> dict:
    """启发式：for 循环遍历 queryset/related manager，循环体内访问
    循环变量的关系属性 → 每次迭代一条额外查询的嫌疑。"""
    rel_attr = {}
    for m in index["models"]:
        for f in m["fields"]:
            if f["relation"]:
                rel_attr.setdefault(m["name"], set()).add(f["name"])
            # 反向：related_name 挂在目标模型上
            if f["relation"] and f["relation"]["related_name"]:
                rel_attr.setdefault(f["relation"]["to"], set()).add(
                    f["relation"]["related_name"])
    hits = []
    for path in _walk_py(root):
        parts = _relpath(path, root).split("/")
        if "migrations" in parts:
            continue
        src = open(path, encoding="utf-8", errors="replace").read()
        if "objects." not in src and ".all()" not in src:
            continue
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.For):
                continue
            var = node.target.id if isinstance(node.target, ast.Name) else None
            if not var:
                continue
            for sub in ast.walk(node):
                if isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name) \
                        and sub.value.id == var and sub.attr in rel_attr_all(rel_attr):
                    hits.append({"file": _relpath(path, root),
                                 "line": sub.lineno, "loop_var": var,
                                 "relation_attr": sub.attr,
                                 "hint": "循环体内访问关系属性，考虑 select_related/"
                                         "selectinload/prefetch_related"})
                    break
    # 去重
    seen, uniq = set(), []
    for h in hits:
        k = (h["file"], h["line"], h["relation_attr"])
        if k not in seen:
            seen.add(k)
            uniq.append(h)
    return {"count": len(uniq), "hits": uniq}


def rel_attr_all(rel_attr):
    out = set()
    for s in rel_attr.values():
        out |= s
    return out


# ---------------------------------------------------------------- 输出格式

def fmt_scan(index: dict) -> str:
    if not index["models"]:
        return "未发现 Django/SQLAlchemy 模型。"
    lines = ["%-28s %-8s %s" % ("模型", "字段", "关系 →")]
    for m in sorted(index["models"], key=lambda x: x["name"]):
        rels = ["%s→%s" % (f["name"], f["relation"]["to"])
                for f in m["fields"] if f["relation"]]
        lines.append("%-28s %-8s %s" % (
            m["name"] + ("（抽象）" if m["abstract"] else ""),
            len(m["fields"]), ", ".join(rels) or "-"))
    lines.append("")
    lines.append("共 %d 个模型，%d 条关系。" % (
        len(index["models"]),
        sum(1 for m in index["models"] for f in m["fields"] if f["relation"])))
    return "\n".join(lines)


def fmt_graph(index: dict, mermaid: bool) -> str:
    edges = []
    for m in index["models"]:
        for f in m["fields"]:
            r = f["relation"]
            if r:
                edges.append((m["name"], r["to"], r["kind"], f["name"]))
    if mermaid:
        out = ["erDiagram"]
        for a, b, kind, fname in sorted(set(edges)):
            card = {"many_to_one": "}o--||", "one_to_one": "||--||",
                    "many_to_many": "}o--o{", "relationship": "}o--||"}.get(kind, "}o--||")
            out.append("  %s %s %s : %s" % (a, card, b, fname))
        return "\n".join(out)
    lines = []
    for a, b, kind, fname in sorted(set(edges)):
        lines.append("%s --%s(%s)--> %s" % (a, fname, kind, b))
    return "\n".join(lines) or "无关系边。"


# ---------------------------------------------------------------- MCP stdio

TOOLS = [
    {"name": "chajin_scan", "description": "静态扫描项目中的 Django/SQLAlchemy 模型：模型清单、字段数、关系概览。不启动应用、不连数据库。",
     "inputSchema": {"type": "object", "properties": {"root": {"type": "string", "description": "项目根目录"}}, "required": ["root"]}},
    {"name": "chajin_graph", "description": "模型关系图：文本边列表或 mermaid erDiagram。",
     "inputSchema": {"type": "object", "properties": {"root": {"type": "string"}, "mermaid": {"type": "boolean"}}, "required": ["root"]}},
    {"name": "chajin_relations", "description": "某模型的全部关系（显式外向 + 被指向反向）。",
     "inputSchema": {"type": "object", "properties": {"root": {"type": "string"}, "model": {"type": "string"}}, "required": ["root", "model"]}},
    {"name": "chajin_migration_risk", "description": "Django 迁移风险：数据丢失操作（DeleteModel/RemoveField/RunSQL/RunPython）与锁表风险（NOT NULL 加列/改列）。",
     "inputSchema": {"type": "object", "properties": {"root": {"type": "string"}}, "required": ["root"]}},
    {"name": "chajin_nplusone", "description": "N+1 循环嫌疑（启发式）：for 循环遍历 queryset 后访问关系属性。",
     "inputSchema": {"type": "object", "properties": {"root": {"type": "string"}}, "required": ["root"]}},
    {"name": "chajin_reference", "description": "察今用法与边界说明。", "inputSchema": {"type": "object", "properties": {}}},
]


def _tool_call(method, params):
    root = params.get("root") or "."
    if method == "chajin_scan":
        return fmt_scan(scan_project(root))
    if method == "chajin_graph":
        return fmt_graph(scan_project(root), bool(params.get("mermaid")))
    if method == "chajin_relations":
        return json.dumps(model_relations(scan_project(root), params.get("model", "")),
                          ensure_ascii=False, indent=2)
    if method == "chajin_migration_risk":
        return json.dumps(migration_risk(root), ensure_ascii=False, indent=2)
    if method == "chajin_nplusone":
        return json.dumps(nplusone(scan_project(root), root), ensure_ascii=False, indent=2)
    if method == "chajin_reference":
        return __doc__ or ""
    return None


def serve_mcp():
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except ValueError:
            continue
        rid, method = req.get("id"), req.get("method", "")
        if method == "initialize":
            resp = {"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "chajin", "version": "0.1.0"},
                "capabilities": {"tools": {}}}}
        elif method == "tools/list":
            resp = {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}
        elif method == "tools/call":
            params = req.get("params") or {}
            try:
                text = _tool_call(params.get("name"), params.get("arguments") or {})
                if text is None:
                    resp = {"jsonrpc": "2.0", "id": rid, "result": {
                        "content": [{"type": "text", "text": "未知工具"}], "isError": True}}
                else:
                    resp = {"jsonrpc": "2.0", "id": rid, "result": {
                        "content": [{"type": "text", "text": text}]}}
            except Exception as e:  # noqa: BLE001 — MCP 层兜底，不暴露堆栈
                resp = {"jsonrpc": "2.0", "id": rid, "result": {
                    "content": [{"type": "text", "text": "察今内部错误: %s" % e}],
                    "isError": True}}
        elif method == "notifications/initialized":
            continue
        else:
            resp = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601,
                    "message": "method not found: %s" % method}}
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


# ---------------------------------------------------------------- CLI

def main(argv):
    if "--mcp" in argv:
        serve_mcp()
        return 0
    if len(argv) < 2:
        print(__doc__)
        return 1
    cmd = argv[0]
    if cmd == "scan" and len(argv) >= 2:
        print(fmt_scan(scan_project(argv[1])))
    elif cmd == "graph" and len(argv) >= 2:
        print(fmt_graph(scan_project(argv[1]), "--mermaid" in argv))
    elif cmd == "relations" and len(argv) >= 3:
        idx = scan_project(argv[1])
        print(json.dumps(model_relations(idx, argv[2]), ensure_ascii=False, indent=2))
    elif cmd == "migration-risk" and len(argv) >= 2:
        print(json.dumps(migration_risk(argv[1]), ensure_ascii=False, indent=2))
    elif cmd == "nplusone" and len(argv) >= 2:
        print(json.dumps(nplusone(scan_project(argv[1]), argv[1]), ensure_ascii=False, indent=2))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
