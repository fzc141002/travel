"""RAG 引擎 — 向量检索 + 结构化查询 + LLM 生成回答"""
import logging
from typing import Optional
from zhipuai import ZhipuAI
from travel.config import Config
from travel.models.schemas import PlaceInfo, RAGResponse
from travel.database.db_service import DBService
from travel.database.vector_store import VectorStore

logger = logging.getLogger(__name__)

# --------------- Prompts ---------------

INTENT_PROMPT = """你是一个旅游助手的意图解析器。请从用户问题中提取以下信息，以JSON格式返回:
- city: 城市名 (如未提到返回 null)
- category: 分类 (美食/景点/住宿，如未明确返回 null)
- keywords: 关键词列表

用户问题: {question}

返回纯JSON，不要其他文字:
{{"city": "...", "category": "...", "keywords": [...]}}"""

RAG_ANSWER_PROMPT = """你是一个专业的旅游推荐助手。请根据以下检索到的旅游信息，回答用户的问题。

## 检索到的地点信息
{context}

## 相关旅游攻略
{doc_context}

## 用户偏好
{preferences}

## 用户问题
{question}

要求:
1. 基于检索到的真实数据回答，不要编造不存在的地点
2. 攻略内容作为补充参考，可引用其中的经验和建议
3. 如果检索结果不足以回答，请诚实说明，并给出你的建议
4. 推荐时给出具体的地点名称、地址、推荐理由
5. 结合用户偏好进行个性化推荐
6. 语气友好自然，像一个当地向导在推荐
7. 适当组织排版，使回答清晰易读"""


class RAGEngine:
    """RAG 检索增强生成引擎"""

    def __init__(self, db_service: Optional[DBService] = None,
                 vector_store: Optional[VectorStore] = None):
        self.config = Config()
        self.db = db_service or DBService()
        self.vs = vector_store or VectorStore()
        self.llm_client = ZhipuAI(api_key=self.config.GLM_API_KEY)
        self.model = self.config.LLM_MODEL

    def chat(self, question: str) -> RAGResponse:
        """
        RAG 问答: 解析意图 → 三路检索 → 生成回答
        """
        # Step 1: 解析用户意图
        intent = self._parse_intent(question)
        city = intent.get("city")
        category = intent.get("category")
        keywords = intent.get("keywords", [])
        logger.info(f"RAG 意图解析: city={city}, category={category}, keywords={keywords}")

        # Step 2: 三路并行检索
        # 2a. 向量语义检索 (地点)
        vector_results = self.vs.search(
            query=question,
            city=city,
            category=category,
            top_k=self.config.RAG_TOP_K,
        )

        # 2b. 向量语义检索 (文档 chunks)
        doc_results = self.vs.search_documents(
            query=question,
            city=city,
            top_k=self.config.RAG_DOC_TOP_K,
        )

        # 2c. SQLite 结构化检索
        sql_places: list[PlaceInfo] = []
        if city:
            sql_places = self.db.get_places_by_city(city, category=category)
        # 关键词补充搜索
        for kw in keywords[:3]:
            sql_places.extend(self.db.search_places(kw, city=city))

        # Step 3: 合并去重 (地点)
        merged = self._merge_results(vector_results, sql_places)
        logger.info(
            f"RAG 检索合并: 向量{len(vector_results)}条 + SQL{len(sql_places)}条 "
            f"→ 去重后{len(merged)}条, 文档{len(doc_results)}条"
        )

        # Step 4: 构造上下文
        context = self._build_context(merged)
        doc_context = self._build_doc_context(doc_results)

        # 获取用户偏好
        prefs = self.db.get_all_preferences()
        pref_text = self._format_preferences(prefs) if prefs else "暂无特殊偏好"

        # Step 5: LLM 生成回答
        answer = self._generate_answer(question, context, doc_context, pref_text)

        # Step 6: 保存查询历史
        self.db.save_query_history(
            city=city or "未知",
            query_type="rag_chat",
            query_text=question,
            result_count=len(merged),
        )

        return RAGResponse(
            question=question,
            answer=answer,
            source_places=merged[:10],
            city=city,
        )

    # ======================== 内部方法 ========================

    def _parse_intent(self, question: str) -> dict:
        """用 LLM 解析用户意图"""
        try:
            resp = self.llm_client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "你是一个意图解析器，只返回JSON。"},
                    {"role": "user", "content": INTENT_PROMPT.format(question=question)},
                ],
                temperature=0.1,
                max_tokens=256,
            )
            import json
            content = resp.choices[0].message.content.strip()
            # 清理 markdown 包裹
            if content.startswith("```"):
                content = content.split("\n", 1)[1] if "\n" in content else content[3:]
            if content.endswith("```"):
                content = content[:-3]
            return json.loads(content.strip())
        except Exception as e:
            logger.warning(f"意图解析失败: {e}")
            return {"city": None, "category": None, "keywords": []}

    def _merge_results(self, vector_results: list[dict],
                        sql_places: list[PlaceInfo]) -> list[PlaceInfo]:
        """合并向量检索和 SQL 检索的结果，去重"""
        seen = set()
        merged: list[PlaceInfo] = []

        # 先放向量检索结果（语义相关性更高）
        for vr in vector_results:
            name = vr.get("metadata", {}).get("name", "")
            city = vr.get("metadata", {}).get("city", "")
            key = f"{city}_{name}"
            if key not in seen and name:
                seen.add(key)
                # 尝试从 SQL 中取完整数据
                full = next((p for p in sql_places if p.name == name and p.city == city), None)
                if full:
                    merged.append(full)
                else:
                    # 用向量数据构造简略 PlaceInfo
                    meta = vr.get("metadata", {})
                    from travel.models.schemas import Category
                    cat_map = {"美食": Category.FOOD, "景点": Category.ATTRACTION, "住宿": Category.HOTEL}
                    merged.append(PlaceInfo(
                        name=name,
                        category=cat_map.get(meta.get("category", ""), Category.FOOD),
                        city=city,
                        description=vr.get("document", ""),
                        rating=meta.get("rating"),
                    ))

        # 再补充 SQL 中独有的
        for p in sql_places:
            key = f"{p.city}_{p.name}"
            if key not in seen:
                seen.add(key)
                merged.append(p)

        return merged[:self.config.RAG_MAX_CONTEXT]

    def _build_context(self, places: list[PlaceInfo]) -> str:
        """将地点列表格式化为 LLM 上下文文本"""
        if not places:
            return "暂无相关地点数据。"
        parts = []
        for i, p in enumerate(places, 1):
            line = f"{i}. 【{p.category.value}】{p.name}"
            if p.address:
                line += f" | 地址: {p.address}"
            if p.description:
                line += f" | {p.description}"
            if p.rating:
                line += f" | 评分: {p.rating}"
            if p.tags:
                line += f" | 标签: {', '.join(p.tags)}"
            if p.price_range:
                line += f" | 价格: {p.price_range}"
            parts.append(line)
        return "\n".join(parts)

    @staticmethod
    def _format_preferences(prefs: dict[str, str]) -> str:
        parts = []
        for k, v in prefs.items():
            parts.append(f"- {k}: {v}")
        return "\n".join(parts) if parts else "暂无特殊偏好"

    @staticmethod
    def _build_doc_context(doc_results: list[dict]) -> str:
        """将文档检索结果格式化为 LLM 上下文"""
        if not doc_results:
            return "暂无相关攻略文档。"
        parts = []
        for i, dr in enumerate(doc_results, 1):
            meta = dr.get("metadata", {})
            title = meta.get("title", "未知文档")
            text = dr.get("document", "").strip()
            if text:
                parts.append(f"[攻略{i}: {title}]\n{text}")
        return "\n\n".join(parts) if parts else "暂无相关攻略文档。"

    def _generate_answer(self, question: str, context: str,
                         doc_context: str, preferences: str) -> str:
        """调用 LLM 生成最终回答"""
        prompt = RAG_ANSWER_PROMPT.format(
            context=context, doc_context=doc_context,
            preferences=preferences, question=question,
        )
        try:
            resp = self.llm_client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "你是一个专业、友好的旅游推荐助手。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.7,
                max_tokens=2048,
            )
            return resp.choices[0].message.content.strip()
        except Exception as e:
            logger.error(f"RAG 生成回答失败: {e}")
            return f"抱歉，生成回答时出错了: {e}"