"""文档导入器 — 解析外部旅游攻略, 切分并写入向量库

支持的导入方式:
    loader = DocumentLoader()
    loader.load_file("成都攻略.md", city="成都")
    loader.load_text("标题", "正文...", city="成都")
    loader.load_directory("./guides/")
"""
import hashlib
import logging
import os
import re
from typing import Optional

from travel.config import Config
from travel.database.db_service import DBService
from travel.database.vector_store import VectorStore

logger = logging.getLogger(__name__)


class DocumentLoader:
    """外部文档导入器: 解析 → 切分 → 向量入库"""

    def __init__(self, db: Optional[DBService] = None,
                 vs: Optional[VectorStore] = None):
        self.config = Config()
        self.db = db or DBService()
        self.vs = vs or VectorStore()

    # ======================== 公开 API ========================

    def load_file(self, file_path: str, city: Optional[str] = None,
                  category: str = "综合攻略", title: Optional[str] = None) -> dict:
        """导入单个文件

        Args:
            file_path: 文件路径 (.txt / .md / .pdf)
            city: 涉及的城市, None 则不按城市过滤
            category: 文档分类 (综合攻略/美食攻略/景点攻略/住宿攻略)
            title: 文档标题, 默认取文件名

        Returns:
            {"doc_id": ..., "title": ..., "chunk_count": ..., "char_count": ...}
        """
        if not os.path.isfile(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")

        ext = os.path.splitext(file_path)[1].lower()
        title = title or os.path.splitext(os.path.basename(file_path))[0]

        # 解析文件内容
        if ext == ".pdf":
            content = self._parse_pdf(file_path)
        else:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()

        doc_type = {"txt": "text", ".md": "markdown", ".pdf": "pdf"}.get(ext, "text")

        return self._ingest(
            content=content,
            title=title,
            source_file=os.path.basename(file_path),
            doc_type=doc_type,
            city=city,
            category=category,
        )

    def load_text(self, title: str, content: str,
                  city: Optional[str] = None,
                  category: str = "综合攻略") -> dict:
        """导入纯文本

        Args:
            title: 文档标题
            content: 文档正文
            city: 涉及的城市
            category: 文档分类

        Returns:
            {"doc_id": ..., "title": ..., "chunk_count": ..., "char_count": ...}
        """
        return self._ingest(
            content=content,
            title=title,
            source_file="",
            doc_type="text",
            city=city,
            category=category,
        )

    def load_directory(self, dir_path: str, city: Optional[str] = None,
                       category: str = "综合攻略") -> list[dict]:
        """批量导入目录下所有支持的文件

        Returns:
            list of {"doc_id", "title", "chunk_count", "char_count"}
        """
        if not os.path.isdir(dir_path):
            raise FileNotFoundError(f"目录不存在: {dir_path}")

        results = []
        supported_exts = {".txt", ".md", ".pdf"}
        for fname in sorted(os.listdir(dir_path)):
            ext = os.path.splitext(fname)[1].lower()
            if ext in supported_exts:
                fpath = os.path.join(dir_path, fname)
                try:
                    r = self.load_file(fpath, city=city, category=category)
                    results.append(r)
                    logger.info(f"已导入: {fname} → {r['chunk_count']} chunks")
                except Exception as e:
                    logger.error(f"导入失败 [{fname}]: {e}")
        logger.info(f"批量导入完成: {len(results)}/{len(os.listdir(dir_path))} 个文件")
        return results

    def list_documents(self) -> list[dict]:
        """列出所有已导入的文档"""
        return self.db.get_all_documents()

    def delete_document(self, doc_id: str):
        """删除文档及其所有 chunks"""
        self.vs.delete_doc_chunks(doc_id)
        self.db.delete_document(doc_id)
        logger.info(f"文档及 chunks 已删除: {doc_id}")

    # ======================== 内部流程 ========================

    def _ingest(self, content: str, title: str, source_file: str,
                doc_type: str, city: Optional[str],
                category: str) -> dict:
        """统一入库流程: 清洗 → 切分 → 向量写入 → 元信息保存"""
        # 清洗
        content = self._clean_text(content)
        if not content.strip():
            raise ValueError("文档内容为空")

        # 生成 doc_id
        doc_id = "doc_" + hashlib.md5(
            f"{title}_{source_file}_{content[:200]}".encode()
        ).hexdigest()[:12]

        # 切分
        chunks = self._split_chunks(content, title=title, city=city)

        # 构造带元信息的 chunk 列表
        chunk_records = []
        for i, chunk_text in enumerate(chunks):
            chunk_records.append({
                "doc_id": doc_id,
                "chunk_index": i,
                "text": chunk_text,
                "metadata": {
                    "title": title,
                    "city": city or "",
                    "category": category,
                    "source_file": source_file,
                },
            })

        # 写入向量库
        written = self.vs.add_doc_chunks(chunk_records)

        # 保存文档元信息
        self.db.save_document(
            doc_id=doc_id,
            title=title,
            source_file=source_file,
            doc_type=doc_type,
            city=city,
            category=category,
            content_preview=content[:200],
            chunk_count=written,
            char_count=len(content),
        )

        result = {
            "doc_id": doc_id,
            "title": title,
            "chunk_count": written,
            "char_count": len(content),
        }
        logger.info(f"文档导入完成: {title} → {written} chunks, {len(content)} 字")
        return result

    # ======================== 文本处理 ========================

    @staticmethod
    def _clean_text(text: str) -> str:
        """清洗文本: 去除多余空行、特殊字符"""
        text = re.sub(r"\r\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"[ \t]+\n", "\n", text)
        return text.strip()

    def _split_chunks(self, text: str, title: str = "",
                      city: Optional[str] = None) -> list[str]:
        """核心切分算法: 段落分割 → 合并/拆分 → 滑动窗口重叠 → 添加前缀"""
        chunk_size = self.config.CHUNK_SIZE
        overlap = self.config.CHUNK_OVERLAP
        min_size = self.config.MIN_CHUNK_SIZE
        max_size = self.config.MAX_CHUNK_SIZE

        # Phase 1: 按双换行分段
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]

        # Phase 2: 合并短段落, 拆分超长段落
        blocks: list[str] = []
        buffer = ""
        for para in paragraphs:
            if len(para) < min_size and buffer:
                buffer += "\n" + para
            elif len(para) > max_size:
                if buffer:
                    blocks.append(buffer)
                    buffer = ""
                sub_parts = self._split_long_paragraph(para, max_size)
                blocks.extend(sub_parts)
            else:
                if buffer and len(buffer) + len(para) > chunk_size:
                    blocks.append(buffer)
                    buffer = para
                elif buffer:
                    buffer += "\n\n" + para
                else:
                    buffer = para
        if buffer:
            blocks.append(buffer)

        if not blocks:
            return [text] if text.strip() else []

        # Phase 3: 滑动窗口重叠
        prefix_parts = []
        if title:
            prefix_parts.append(f"[文档: {title}]")
        if city:
            prefix_parts.append(f"[城市: {city}]")
        prefix = " ".join(prefix_parts) + " " if prefix_parts else ""

        chunks = []
        for i, block in enumerate(blocks):
            chunk = prefix + block
            # 追加前一个块的尾部作为重叠上文
            if i > 0 and overlap > 0:
                prev_tail = blocks[i - 1][-overlap:]
                chunk = prefix + "..." + prev_tail + "\n" + block
            chunks.append(chunk)

        return chunks

    @staticmethod
    def _split_long_paragraph(text: str, max_size: int) -> list[str]:
        """按句号/换行拆分超长段落"""
        sentences = re.split(r"(?<=[。！？\n])", text)
        parts, current = [], ""
        for s in sentences:
            if not s.strip():
                continue
            if len(current) + len(s) > max_size and current:
                parts.append(current.strip())
                current = s
            else:
                current += s
        if current.strip():
            parts.append(current.strip())
        return parts if parts else [text]

    @staticmethod
    def _parse_pdf(file_path: str) -> str:
        """解析 PDF 文件, 需要 pdfplumber 或 PyPDF2"""
        try:
            import pdfplumber
            pages = []
            with pdfplumber.open(file_path) as pdf:
                for page in pdf.pages:
                    t = page.extract_text()
                    if t:
                        pages.append(t)
            return "\n\n".join(pages)
        except ImportError:
            pass
        try:
            from PyPDF2 import PdfReader
            reader = PdfReader(file_path)
            pages = []
            for page in reader.pages:
                t = page.extract_text()
                if t:
                    pages.append(t)
            return "\n\n".join(pages)
        except ImportError:
            raise ImportError("解析 PDF 需要安装 pdfplumber 或 PyPDF2: pip install pdfplumber")