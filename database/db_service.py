"""SQLite 数据库服务 — 地点数据 / 查询历史 / 用户偏好 的 CRUD"""
import json
import os
import sqlite3
import logging
from typing import Optional
from travel.config import Config
from travel.models.schemas import PlaceInfo, Category, QueryHistory, UserPreference, AgentTrace

logger = logging.getLogger(__name__)

# ---------- SQL 建表 ----------
_CREATE_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS places (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    category        TEXT NOT NULL,
    city            TEXT NOT NULL,
    address         TEXT DEFAULT '',
    description     TEXT DEFAULT '',
    rating          REAL,
    image_url       TEXT,
    source_url      TEXT DEFAULT '',
    source_platform TEXT DEFAULT '',
    tags            TEXT DEFAULT '[]',
    latitude        REAL,
    longitude       REAL,
    price_range     TEXT,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(name, city)
);

CREATE TABLE IF NOT EXISTS query_history (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    city         TEXT NOT NULL,
    query_type   TEXT DEFAULT 'explore',
    query_text   TEXT DEFAULT '',
    result_count INTEGER DEFAULT 0,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_preferences (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    pref_key   TEXT NOT NULL UNIQUE,
    pref_value TEXT NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS agent_traces (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    trace_type         TEXT NOT NULL,
    user_input         TEXT NOT NULL,
    agent_output       TEXT DEFAULT '',
    intermediate_steps TEXT DEFAULT '',
    result_data        TEXT DEFAULT '',
    user_rating        INTEGER,
    user_feedback      TEXT DEFAULT '',
    duration_ms        INTEGER,
    created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS documents (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id          TEXT NOT NULL UNIQUE,
    title           TEXT NOT NULL,
    source_file     TEXT DEFAULT '',
    doc_type        TEXT DEFAULT 'text',
    city            TEXT,
    category        TEXT DEFAULT '综合攻略',
    content_preview TEXT DEFAULT '',
    chunk_count     INTEGER DEFAULT 0,
    char_count      INTEGER DEFAULT 0,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""


class DBService:
    """SQLite 持久化服务"""

    def __init__(self):
        self.config = Config()
        os.makedirs(os.path.dirname(self.config.SQLITE_DB_PATH), exist_ok=True)
        self.db_path = self.config.SQLITE_DB_PATH
        self._init_db()

    # ======================== 初始化 ========================

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_conn() as conn:
            conn.executescript(_CREATE_TABLES_SQL)
        logger.info(f"SQLite 数据库已初始化: {self.db_path}")

    # ======================== Places CRUD ========================

    def save_places(self, places: list[PlaceInfo]) -> int:
        """批量保存/更新地点, 返回新插入数量"""
        inserted = 0
        with self._get_conn() as conn:
            for p in places:
                try:
                    conn.execute(
                        """INSERT INTO places
                           (name, category, city, address, description, rating,
                            image_url, source_url, source_platform, tags,
                            latitude, longitude, price_range)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(name, city) DO UPDATE SET
                                address=excluded.address,
                                description=excluded.description,
                                rating=excluded.rating,
                                image_url=excluded.image_url,
                                source_url=excluded.source_url,
                                source_platform=excluded.source_platform,
                                tags=excluded.tags,
                                latitude=excluded.latitude,
                                longitude=excluded.longitude,
                                price_range=excluded.price_range,
                                updated_at=CURRENT_TIMESTAMP
                        """,
                        (
                            p.name, p.category.value, p.city, p.address,
                            p.description, p.rating, p.image_url,
                            p.source_url, p.source_platform,
                            json.dumps(p.tags, ensure_ascii=False),
                            p.latitude, p.longitude, p.price_range,
                        ),
                    )
                    inserted += 1
                except Exception as e:
                    logger.debug(f"保存地点失败 [{p.name}]: {e}")
        logger.info(f"SQLite 保存 {inserted}/{len(places)} 个地点")
        return inserted

    def get_places_by_city(self, city: str, category: Optional[str] = None) -> list[PlaceInfo]:
        """按城市(+分类)查询地点"""
        sql = "SELECT * FROM places WHERE city = ?"
        params: list = [city]
        if category:
            sql += " AND category = ?"
            params.append(category)
        sql += " ORDER BY rating DESC NULLS LAST"

        with self._get_conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_place(r) for r in rows]

    def get_all_cities(self) -> list[str]:
        """获取所有已探索过的城市"""
        with self._get_conn() as conn:
            rows = conn.execute("SELECT DISTINCT city FROM places ORDER BY city").fetchall()
        return [r["city"] for r in rows]

    def search_places(self, keyword: str, city: Optional[str] = None) -> list[PlaceInfo]:
        """关键词搜索地点(名称/描述/标签)"""
        sql = "SELECT * FROM places WHERE (name LIKE ? OR description LIKE ? OR tags LIKE ?)"
        kw = f"%{keyword}%"
        params: list = [kw, kw, kw]
        if city:
            sql += " AND city = ?"
            params.append(city)
        sql += " ORDER BY rating DESC NULLS LAST LIMIT 20"

        with self._get_conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_place(r) for r in rows]

    # ======================== Query History ========================

    def save_query_history(self, city: str, query_type: str = "explore",
                           query_text: str = "", result_count: int = 0):
        with self._get_conn() as conn:
            conn.execute(
                "INSERT INTO query_history (city, query_type, query_text, result_count) VALUES (?,?,?,?)",
                (city, query_type, query_text, result_count),
            )

    def get_query_history(self, limit: int = 20) -> list[QueryHistory]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM query_history ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [QueryHistory(id=r["id"], city=r["city"], query_type=r["query_type"],
                             query_text=r["query_text"], result_count=r["result_count"],
                             created_at=r["created_at"]) for r in rows]

    # ======================== User Preferences ========================

    def set_preference(self, key: str, value: str):
        with self._get_conn() as conn:
            conn.execute(
                """INSERT INTO user_preferences (pref_key, pref_value)
                   VALUES (?, ?)
                   ON CONFLICT(pref_key) DO UPDATE SET pref_value=excluded.pref_value,
                   updated_at=CURRENT_TIMESTAMP""",
                (key, value),
            )

    def get_preference(self, key: str) -> Optional[str]:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT pref_value FROM user_preferences WHERE pref_key=?", (key,)
            ).fetchone()
        return row["pref_value"] if row else None

    def get_all_preferences(self) -> dict[str, str]:
        with self._get_conn() as conn:
            rows = conn.execute("SELECT pref_key, pref_value FROM user_preferences").fetchall()
        return {r["pref_key"]: r["pref_value"] for r in rows}

    # ======================== 内部工具 ========================

    @staticmethod
    def _row_to_place(row: sqlite3.Row) -> PlaceInfo:
        cat_map = {"美食": Category.FOOD, "景点": Category.ATTRACTION, "住宿": Category.HOTEL}
        tags = json.loads(row["tags"]) if row["tags"] else []
        return PlaceInfo(
            name=row["name"],
            category=cat_map.get(row["category"], Category.FOOD),
            city=row["city"],
            address=row["address"] or "",
            description=row["description"] or "",
            rating=row["rating"],
            image_url=row["image_url"],
            source_url=row["source_url"] or "",
            source_platform=row["source_platform"] or "",
            tags=tags,
            latitude=row["latitude"],
            longitude=row["longitude"],
            price_range=row["price_range"],
        )

    # ======================== Agent Traces (RL 数据) ========================

    def save_trace(self, trace_type: str, user_input: str, agent_output: str = "",
                   intermediate_steps: str = "", result_data: str = "",
                   duration_ms: int = 0) -> int:
        """保存一条 Agent 交互轨迹，返回 trace id"""
        with self._get_conn() as conn:
            cursor = conn.execute(
                """INSERT INTO agent_traces
                   (trace_type, user_input, agent_output, intermediate_steps,
                    result_data, duration_ms)
                   VALUES (?,?,?,?,?,?)""",
                (trace_type, user_input, agent_output, intermediate_steps,
                 result_data, duration_ms),
            )
            trace_id = cursor.lastrowid
        logger.info(f"Trace 已保存: id={trace_id}, type={trace_type}")
        return trace_id

    def update_trace_rating(self, trace_id: int, rating: int, feedback: str = ""):
        """用户对某次交互打分"""
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE agent_traces SET user_rating=?, user_feedback=? WHERE id=?",
                (rating, feedback, trace_id),
            )
        logger.info(f"Trace {trace_id} 评分更新: {rating}星")

    def get_traces(self, trace_type: str = None, limit: int = 50) -> list[AgentTrace]:
        """获取轨迹记录"""
        sql = "SELECT * FROM agent_traces"
        params: list = []
        if trace_type:
            sql += " WHERE trace_type = ?"
            params.append(trace_type)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self._get_conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [AgentTrace(
            id=r["id"], trace_type=r["trace_type"],
            user_input=r["user_input"], agent_output=r["agent_output"],
            intermediate_steps=r["intermediate_steps"] or "",
            result_data=r["result_data"] or "",
            user_rating=r["user_rating"], user_feedback=r["user_feedback"] or "",
            duration_ms=r["duration_ms"], created_at=r["created_at"],
        ) for r in rows]

    def get_rated_traces(self, min_rating: int = 1) -> list[AgentTrace]:
        """获取有评分的轨迹（用于 RL 训练数据导出）"""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM agent_traces WHERE user_rating >= ? ORDER BY created_at",
                (min_rating,),
            ).fetchall()
        return [AgentTrace(
            id=r["id"], trace_type=r["trace_type"],
            user_input=r["user_input"], agent_output=r["agent_output"],
            intermediate_steps=r["intermediate_steps"] or "",
            result_data=r["result_data"] or "",
            user_rating=r["user_rating"], user_feedback=r["user_feedback"] or "",
            duration_ms=r["duration_ms"], created_at=r["created_at"],
        ) for r in rows]

    # ======================== Documents (文档管理) ========================

    def save_document(self, doc_id: str, title: str, source_file: str = "",
                      doc_type: str = "text", city: str = None,
                      category: str = "综合攻略", content_preview: str = "",
                      chunk_count: int = 0, char_count: int = 0):
        """保存文档元信息"""
        with self._get_conn() as conn:
            conn.execute(
                """INSERT INTO documents
                   (doc_id, title, source_file, doc_type, city, category,
                    content_preview, chunk_count, char_count)
                   VALUES (?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(doc_id) DO UPDATE SET
                        title=excluded.title,
                        city=excluded.city,
                        category=excluded.category,
                        chunk_count=excluded.chunk_count,
                        char_count=excluded.char_count
                """,
                (doc_id, title, source_file, doc_type, city, category,
                 content_preview[:200], chunk_count, char_count),
            )
        logger.info(f"文档已保存: {title} (doc_id={doc_id}, {chunk_count} chunks)")

    def get_all_documents(self) -> list[dict]:
        """获取所有已导入文档的元信息"""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM documents ORDER BY created_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_document(self, doc_id: str):
        """删除文档元信息"""
        with self._get_conn() as conn:
            conn.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
        logger.info(f"文档已删除: doc_id={doc_id}")