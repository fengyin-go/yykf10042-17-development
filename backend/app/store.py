"""Durable module records; a write transaction holds its snapshot through validation."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3

from app.seed import SEED_ROWS
from app.scenario import install_s11_scenario


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # 事务上下文：{"db": 连接, "data": {集合名: 记录列表/文档}}
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )
        # 联合归档 S11 开场场景（F18/F19、M16/M17、C18 初版包与原签收），
        # 仅在全新库或缺场景时写入，不覆盖运行期已经产生的归档数据。
        install_s11_scenario(self)

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def transaction(self, *modules: str):
        """一个写事务内读取并在提交时 upsert 多个 JSON 集合。

        联合归档领域需要同时写档案包、签收、待办与维修记录，
        因此除单模块 ``edit`` 外提供多集合事务，避免跨连接写锁。
        """
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            data = {name: self.read(db, name) for name in modules}
            token = self.active.set({"db": db, "data": data})
            try:
                yield data
                for name, records in data.items():
                    db.execute(
                        "INSERT INTO modules(name, records) VALUES (?,?) "
                        "ON CONFLICT(name) DO UPDATE SET records=excluded.records",
                        (name, json.dumps(records, ensure_ascii=False)),
                    )
            finally:
                self.active.reset(token)

    @contextmanager
    def edit(self, module):
        with self.transaction(module) as data:
            yield data[module]

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        active = self.active.get()
        if active is not None:
            db = active["db"]
            data = active["data"]
            if module in data:
                return data[module]
            return self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def overview(self):
        with closing(self.connect()) as db:
            stored = {
                name: json.loads(encoded)
                for name, encoded in db.execute(
                    "SELECT name, records FROM modules"
                )
            }
        # 概览只汇总 18 个通用业务模块与新增的联合归档档案包集合，
        # 签收/正式档案/待办等领域集合不在运营看板里冒充业务模块。
        names = sorted(set(SEED_ROWS) | {"archive"})
        modules = []
        for key in names:
            rows = stored.get(key, [])
            modules.append(
                dict(
                    name=key,
                    created=len(rows),
                    pending=sum(bool(r.get("pending")) for r in rows),
                    abnormal=sum(bool(r.get("abnormal")) for r in rows),
                )
            )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()
