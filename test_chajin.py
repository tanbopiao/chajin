#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""察今 chajin 红蓝自攻：本地 fixture 仿真 + MCP 往返。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CHAJIN = os.path.join(HERE, "chajin.py")
PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS" if cond else "FAIL"), name, detail if not cond else "")


FIX = """from django.db import models

class TimeStamped(models.Model):
    class Meta:
        abstract = True
    created = models.DateTimeField(auto_now_add=True)

class Author(models.Model):
    name = models.CharField(max_length=100, null=True)

class Book(TimeStamped):
    title = models.CharField(max_length=200)
    author = models.ForeignKey(Author, on_delete=models.CASCADE, related_name="books")
    editor = models.OneToOneField(Author, null=True, on_delete=models.SET_NULL)
    tags = models.ManyToManyField("self", blank=True)

class Reader(TimeStamped):
    name = models.CharField(max_length=100)
    shelf = models.ManyToManyField(Book, related_name="readers")
"""

SA = '''from sqlalchemy.orm import Mapped, relationship
from sqlalchemy import Column, Integer, String
from base import Base

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String(50))
    posts = relationship("Post", back_populates="author")

class Post(Base):
    __tablename__ = "posts"
    id = Column(Integer, primary_key=True)
    author = relationship("User", back_populates="posts")
'''

MIG_OLD = """from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = []
    operations = [
        migrations.CreateModel(name="Legacy", fields=[("id", models.AutoField(primary_key=True))]),
        migrations.RemoveField(model_name="legacy", name="note"),
        migrations.DeleteModel(name="Legacy"),
        migrations.AddField(model_name="book", name="isbn", field=models.CharField(max_length=20, null=False)),
        migrations.AlterField(model_name="book", name="title", field=models.CharField(max_length=500, null=False)),
        migrations.RenameModel(old_name="Old", new_name="New"),
    ]
"""

VIEW = """from .models import Book

def bad_view(request):
    books = Book.objects.filter(title__icontains="x")
    out = []
    for b in books:
        out.append(b.author.name)   # N+1 嫌疑
        out.append(b.title)          # 普通字段，不算
    return out

def good_view(request):
    for t in ["a", "b"]:
        print(t.name)  # 循环变量非模型，且 name 不在关系表
"""

MIG_NEW = """from django.db import migrations

class Migration(migrations.Migration):
    dependencies = [("app", "0001_initial")]
    operations = [migrations.CreateModel(name="Review", fields=[("id", models.AutoField(primary_key=True))])]
"""


def build_fixture(root):
    app = os.path.join(root, "myapp")
    os.makedirs(os.path.join(app, "migrations"))
    open(os.path.join(app, "models.py"), "w").write(FIX)
    open(os.path.join(app, "sa_models.py"), "w").write(SA)
    open(os.path.join(app, "views.py"), "w").write(VIEW)
    open(os.path.join(app, "migrations", "0001_initial.py"), "w").write(MIG_OLD)
    open(os.path.join(app, "migrations", "0002_later.py"), "w").write(MIG_NEW)


def main():
    tmp = tempfile.mkdtemp(prefix="chajin-fx-")
    try:
        build_fixture(tmp)
        sys.path.insert(0, HERE)
        import chajin

        # 1. scan：Django 模型识别（含抽象基类继承）
        idx = chajin.scan_project(tmp)
        names = {m["name"] for m in idx["models"]}
        check("scan 识别 Django 模型", {"Author", "Book", "Reader"} <= names, str(names))
        check("scan 识别 SQLAlchemy 模型", {"User", "Post"} <= names, str(names))

        # 2. 关系：FK/OneToOne/M2M/自引用/back_populates
        book = next(m for m in idx["models"] if m["name"] == "Book")
        rels = {f["name"]: f["relation"] for f in book["fields"] if f["relation"]}
        check("ForeignKey 目标与 on_delete", rels.get("author", {}).get("to") == "Author"
              and rels["author"]["on_delete"] == "CASCADE", str(rels))
        check("OneToOneField 可空", rels.get("editor", {}).get("to") == "Author", str(rels))
        check("ManyToManyField self 引用", rels.get("tags", {}).get("to") == "Book", str(rels))
        user = next(m for m in idx["models"] if m["name"] == "User")
        urels = {f["name"]: f["relation"] for f in user["fields"] if f["relation"]}
        check("SQLAlchemy relationship + back_populates",
              urels.get("posts", {}).get("to") == "Post"
              and urels["posts"]["related_name"] == "author", str(urels))

        # 3. 反向关系
        incoming = chajin.model_relations(idx, "Author")
        dirs = {(r["model"], r["direction"]) for r in incoming}
        check("反向关系 incoming", ("Book", "incoming") in dirs, str(dirs))

        # 4. 迁移风险：数据丢失 + 锁表
        mr = chajin.migration_risk(tmp)
        ops = [f["operation"] for f in mr["findings"]]
        check("迁移风险含 DeleteModel/RemoveField",
              "DeleteModel" in ops and "RemoveField" in ops, str(ops))
        loss = [f for f in mr["findings"] if f["data_loss"]]
        locks = [f for f in mr["findings"] if f["lock_risk"]]
        check("数据丢失操作排前且非空", loss and loss[0]["data_loss"], str(len(loss)))
        check("NOT NULL 锁表标记", len(locks) >= 2, str(len(locks)))

        # 5. N+1 启发式：命中 bad_view，不误报普通字段
        np = chajin.nplusone(idx, tmp)
        attrs = {(h["relation_attr"]) for h in np["hits"]}
        check("N+1 命中 author 关系", "author" in attrs, str(attrs))
        check("N+1 不误报普通字段 title", "title" not in attrs, str(attrs))

        # 6. graph 两种格式
        g = chajin.fmt_graph(idx, mermaid=False)
        m = chajin.fmt_graph(idx, mermaid=True)
        check("graph 文本边列表", "Book" in g and "--author" in g, g[:100])
        check("graph mermaid erDiagram", m.startswith("erDiagram") and "}o--||" in m, m[:100])

        # 7. MCP 往返：initialize → tools/list → tools/call 全工具
        env = dict(os.environ)
        p = subprocess.run([sys.executable, CHAJIN, "--mcp"],
                           input="\n".join([
                               json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                           "params": {}}),
                               json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                               json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                           "params": {"name": "chajin_scan",
                                                      "arguments": {"root": tmp}}}),
                               json.dumps({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                           "params": {"name": "chajin_migration_risk",
                                                      "arguments": {"root": tmp}}}),
                               json.dumps({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                                           "params": {"name": "chajin_relations",
                                                      "arguments": {"root": tmp, "model": "Author"}}}),
                               json.dumps({"jsonrpc": "2.0", "id": 6, "method": "tools/call",
                                           "params": {"name": "chajin_graph",
                                                      "arguments": {"root": tmp, "mermaid": True}}}),
                               json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                                           "params": {"name": "chajin_nplusone",
                                                      "arguments": {"root": tmp}}}),
                               json.dumps({"jsonrpc": "2.0", "id": 8, "method": "tools/call",
                                           "params": {"name": "chajin_reference", "arguments": {}}}),
                           ]) + "\n",
                           capture_output=True, text=True, env=env, timeout=60)
        lines = [json.loads(l) for l in p.stdout.strip().splitlines() if l.strip()]
        by_id = {r.get("id"): r for r in lines}
        check("MCP initialize 握手", by_id.get(1, {}).get("result", {}).get(
            "serverInfo", {}).get("name") == "chajin", p.stdout[:200])
        tl = by_id.get(2, {}).get("result", {}).get("tools", [])
        check("MCP tools/list 六工具且 chajin_ 前缀",
              len(tl) == 6 and all(t["name"].startswith("chajin_") for t in tl),
              str([t["name"] for t in tl]))
        scan_txt = by_id.get(3, {}).get("result", {}).get("content", [{}])[0].get("text", "")
        check("MCP chajin_scan 往返", "Book" in scan_txt and "Author" in scan_txt, scan_txt[:120])
        mig_txt = by_id.get(4, {}).get("result", {}).get("content", [{}])[0].get("text", "")
        check("MCP migration_risk 往返", "DeleteModel" in mig_txt, mig_txt[:120])
        rel_txt = by_id.get(5, {}).get("result", {}).get("content", [{}])[0].get("text", "")
        check("MCP relations 往返含 incoming", "incoming" in rel_txt, rel_txt[:120])
        g_txt = by_id.get(6, {}).get("result", {}).get("content", [{}])[0].get("text", "")
        check("MCP graph mermaid 往返", "erDiagram" in g_txt, g_txt[:120])
        np_txt = by_id.get(7, {}).get("result", {}).get("content", [{}])[0].get("text", "")
        check("MCP nplusone 往返", "author" in np_txt, np_txt[:120])
        ref_txt = by_id.get(8, {}).get("result", {}).get("content", [{}])[0].get("text", "")
        check("MCP reference 往返", "察今" in ref_txt, ref_txt[:80])

        # 8. CLI 直跑
        r = subprocess.run([sys.executable, CHAJIN, "scan", tmp], capture_output=True, text=True)
        check("CLI scan 直跑 rc=0", r.returncode == 0 and "Book" in r.stdout, r.stderr[:200])

        # 9. 边界：空目录与坏语法不崩
        empty = tempfile.mkdtemp(prefix="chajin-empty-")
        r2 = chajin.scan_project(empty)
        check("空目录不崩", r2["models"] == [])
        bad = tempfile.mkdtemp(prefix="chajin-bad-")
        open(os.path.join(bad, "models.py"), "w").write("class Broken(:\n")
        r3 = chajin.scan_project(bad)
        check("坏语法记录 error 不崩", len(r3["errors"]) == 1 and r3["models"] == [])
        shutil.rmtree(empty); shutil.rmtree(bad)

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n%d/%d 通过" % (len(PASS), len(PASS) + len(FAIL)))
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
