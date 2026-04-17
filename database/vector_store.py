"""ChromaDB 向量存储 — 地点描述的语义检索"""
import logging
import os
from typing import Optional
import chromadb
from chromadb.config import Settings
from zhipuai import ZhipuAI
from travel.config import Config
from travel.models.schemas import PlaceInfo

logger = logging.getLogger(__name__)


class ZhipuEmbeddingFunction(chromadb.EmbeddingFunction):
    """使用智谱 embedding-3 模型生成向量"""

    def __init__(self, api_key: str, model: str = "embedding-3"):
        self.client = ZhipuAI(api_key=api_key)
        self.model = model

    def __call__(self, input: list[str]) -> list[list[float]]:
        """批量生成 embedding"""
        embeddings = []
        # 智谱 embedding API 单次最多 16 条，分批处理
        batch_size = 16
        for i in range(0, len(input), batch_size):
            batch = input[i : i + batch_size]
            try:
                resp = self.client.embeddings.create(model=self.model, input=batch)
                for item in resp.data:
                    embeddings.append(item.embedding)
            except Exception as e:
                logger.error(f"Embedding 生成失败: {e}")
                # 失败时返回零向量占位，避免索引错位
                embeddings.extend([[0.0] * 2048] * len(batch))
        return embeddings


class VectorStore:
    """ChromaDB 向量存储封装"""

    def __init__(self):
        self.config = Config()
        os.makedirs(self.config.CHROMA_DB_DIR, exist_ok=True)

        self.embedding_fn = ZhipuEmbeddingFunction(
            api_key=self.config.GLM_API_KEY,
            model=self.config.EMBEDDING_MODEL,
        )

        self.chroma_client = chromadb.PersistentClient(
            path=self.config.CHROMA_DB_DIR,
        )

        self.collection = self.chroma_client.get_or_create_collection(
            name=self.config.CHROMA_COLLECTION_NAME,
            embedding_function=self.embedding_fn,
            metadata={"hnsw:space": "cosine"},
        )

        # 文档向量 Collection
        self.doc_collection = self.chroma_client.get_or_create_collection(
            name=self.config.CHROMA_DOC_COLLECTION_NAME,
            embedding_function=self.embedding_fn,
            metadata={"hnsw:space": "cosine"},
        )

        logger.info(
            f"ChromaDB 已初始化: {self.config.CHROMA_DB_DIR}, "
            f"places={self.collection.count()} 条, "
            f"documents={self.doc_collection.count()} 条"
        )

    # ======================== 写入 ========================

    def add_places(self, places: list[PlaceInfo]) -> int:
        """将地点信息写入向量库，返回新增条数"""
        if not places:
            return 0

        ids, documents, metadatas = [], [], []
        for p in places:
            doc_id = f"{p.city}_{p.name}"
            # 组装用于 embedding 的文本
            doc_text = self._place_to_document(p)
            meta = {
                "city": p.city,
                "category": p.category.value,
                "name": p.name,
                "rating": p.rating or 0.0,
            }
            ids.append(doc_id)
            documents.append(doc_text)
            metadatas.append(meta)

        try:
            self.collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
            logger.info(f"ChromaDB upsert {len(ids)} 条记录")
            return len(ids)
        except Exception as e:
            logger.error(f"ChromaDB 写入失败: {e}")
            return 0

    # ======================== 检索 ========================

    def search(
        self,
        query: str,
        city: Optional[str] = None,
        category: Optional[str] = None,
        top_k: int = 10,
    ) -> list[dict]:
        """
        语义检索，返回最相关的地点
        Returns: list of {id, document, metadata, distance}
        """
        conditions = []
        if city:
            conditions.append({"city": city})
        if category:
            conditions.append({"category": category})

        if len(conditions) > 1:
            where_filter = {"$and": conditions}
        elif len(conditions) == 1:
            where_filter = conditions[0]
        else:
            where_filter = {}

        try:
            results = self.collection.query(
                query_texts=[query],
                n_results=min(top_k, self.collection.count() or 1),
                where=where_filter if where_filter else None,
            )

            items = []
            if results and results["ids"] and results["ids"][0]:
                for i, doc_id in enumerate(results["ids"][0]):
                    items.append({
                        "id": doc_id,
                        "document": results["documents"][0][i] if results["documents"] else "",
                        "metadata": results["metadatas"][0][i] if results["metadatas"] else {},
                        "distance": results["distances"][0][i] if results["distances"] else 0,
                    })
            logger.info(f"ChromaDB 检索 '{query[:30]}...' 返回 {len(items)} 条")
            return items
        except Exception as e:
            logger.error(f"ChromaDB 检索失败: {e}")
            return []

    # ======================== 工具 ========================

    @staticmethod
    def _place_to_document(place: PlaceInfo) -> str:
        """将地点信息拼成一段适合 embedding 的文本"""
        parts = [
            f"【{place.category.value}】{place.name}",
            f"城市: {place.city}",
        ]
        if place.address:
            parts.append(f"地址: {place.address}")
        if place.description:
            parts.append(f"推荐理由: {place.description}")
        if place.tags:
            parts.append(f"标签: {', '.join(place.tags)}")
        if place.price_range:
            parts.append(f"价格: {place.price_range}")
        if place.rating:
            parts.append(f"评分: {place.rating}")
        return " | ".join(parts)

    # ======================== 文档 Chunks 写入 ========================

    def add_doc_chunks(self, chunks: list[dict]) -> int:
        """将文档 chunks 写入 travel_documents Collection

        Args:
            chunks: list of {doc_id, chunk_index, text, metadata}
                metadata: {source_file, city, category, title}
        Returns:
            写入条数
        """
        if not chunks:
            return 0

        ids, documents, metadatas = [], [], []
        for c in chunks:
            chunk_id = f"{c['doc_id']}_chunk_{c['chunk_index']}"
            meta = {
                "doc_id": c["doc_id"],
                "chunk_index": c["chunk_index"],
                "title": c.get("metadata", {}).get("title", ""),
                "city": c.get("metadata", {}).get("city", "") or "",
                "category": c.get("metadata", {}).get("category", "综合攻略"),
                "source_file": c.get("metadata", {}).get("source_file", ""),
            }
            ids.append(chunk_id)
            documents.append(c["text"])
            metadatas.append(meta)

        try:
            self.doc_collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
            logger.info(f"ChromaDB 文档 upsert {len(ids)} 个 chunks")
            return len(ids)
        except Exception as e:
            logger.error(f"ChromaDB 文档写入失败: {e}")
            return 0

    def search_documents(
        self,
        query: str,
        city: Optional[str] = None,
        top_k: int = 5,
    ) -> list[dict]:
        """从 travel_documents Collection 检索相关文档片段"""
        where_filter = {}
        if city:
            where_filter["city"] = city

        try:
            count = self.doc_collection.count()
            if count == 0:
                return []
            results = self.doc_collection.query(
                query_texts=[query],
                n_results=min(top_k, count),
                where=where_filter if where_filter else None,
            )
            items = []
            if results and results["ids"] and results["ids"][0]:
                for i, doc_id in enumerate(results["ids"][0]):
                    items.append({
                        "id": doc_id,
                        "document": results["documents"][0][i] if results["documents"] else "",
                        "metadata": results["metadatas"][0][i] if results["metadatas"] else {},
                        "distance": results["distances"][0][i] if results["distances"] else 0,
                    })
            logger.info(f"ChromaDB 文档检索 '{query[:30]}...' 返回 {len(items)} 条")
            return items
        except Exception as e:
            logger.error(f"ChromaDB 文档检索失败: {e}")
            return []

    def delete_doc_chunks(self, doc_id: str):
        """删除某个文档的所有 chunks"""
        try:
            self.doc_collection.delete(where={"doc_id": doc_id})
            logger.info(f"ChromaDB 已删除文档 chunks: doc_id={doc_id}")
        except Exception as e:
            logger.error(f"ChromaDB 删除文档 chunks 失败: {e}")