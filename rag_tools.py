"""RAG 知识库管理工具脚本

用法:
    cd travel && source .venv/bin/activate

    python rag_tools.py status                          # 查看知识库概况
    python rag_tools.py places 上饶                      # 查看某城市全部地点
    python rag_tools.py places 上饶 美食                  # 查看某城市某分类
    python rag_tools.py search 火锅                      # 关键词搜索
    python rag_tools.py search 火锅 --city 上饶           # 限定城市搜索
    python rag_tools.py vsearch "适合带小孩玩的地方"       # 向量语义搜索
    python rag_tools.py prefs                            # 查看用户偏好
    python rag_tools.py set-pref 口味偏好 "喜辣，不吃海鲜"  # 设置偏好
    python rag_tools.py docs                             # 查看已导入文档
    python rag_tools.py import-file ./guides/攻略.md --city 成都  # 导入文件
    python rag_tools.py import-text "标题" "正文..." --city 成都  # 导入文本
    python rag_tools.py import-dir ./guides/             # 批量导入目录
    python rag_tools.py delete-doc doc_xxxx              # 删除文档
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from travel.database.db_service import DBService
from travel.database.vector_store import VectorStore


def cmd_status():
    db, vs = DBService(), VectorStore()
    cities = db.get_all_cities()
    print(f"已探索城市: {', '.join(cities) if cities else '(空)'}\n")

    import sqlite3
    conn = sqlite3.connect(db.db_path)
    conn.row_factory = sqlite3.Row
    print("=== 地点统计 ===")
    for r in conn.execute("SELECT city, category, COUNT(*) as cnt FROM places GROUP BY city, category ORDER BY city"):
        print(f"  {r['city']} / {r['category']}: {r['cnt']} 个")

    print(f"\n=== 向量库 ===")
    print(f"  地点向量 (travel_places): {vs.collection.count()} 条")
    print(f"  文档向量 (travel_documents): {vs.doc_collection.count()} 条")

    prefs = db.get_all_preferences()
    print(f"\n=== 用户偏好: {len(prefs)} 条 ===")
    for k, v in prefs.items():
        print(f"  {k}: {v}")

    docs = conn.execute("SELECT * FROM documents ORDER BY created_at DESC").fetchall()
    print(f"\n=== 已导入文档: {len(docs)} 条 ===")
    for d in docs:
        print(f"  {d['title']} | {d['chunk_count']} chunks | {d['char_count']} 字 | id={d['doc_id']}")
    conn.close()


def cmd_places(city, category=None):
    db = DBService()
    places = db.get_places_by_city(city, category=category)
    label = f"{city} · {category}" if category else city
    print(f"=== {label}: {len(places)} 条 ===\n")
    for p in places:
        tags = ", ".join(p.tags[:4]) if p.tags else ""
        rating = f"⭐{p.rating}" if p.rating else ""
        price = f"💰{p.price_range}" if p.price_range else ""
        print(f"  {p.name} | {p.address or '无地址'} | {rating} {price} | {tags}")
        if p.description:
            print(f"    → {p.description[:80]}")


def cmd_search(keyword, city=None):
    db = DBService()
    results = db.search_places(keyword, city=city)
    scope = f"(城市={city})" if city else "(全部城市)"
    print(f'搜索 "{keyword}" {scope}: {len(results)} 条\n')
    for p in results:
        print(f"  [{p.category.value}] {p.name} | {p.city} | {p.description[:50]}")


def cmd_vsearch(query, city=None):
    vs = VectorStore()
    print(f'--- 地点语义搜索 ---')
    for r in vs.search(query, city=city, top_k=5):
        meta = r["metadata"]
        print(f'  {meta.get("name","")} ({meta.get("city","")}) | 距离: {r["distance"]:.4f}')
    print(f'\n--- 文档语义搜索 ---')
    for r in vs.search_documents(query, city=city, top_k=3):
        meta = r["metadata"]
        print(f'  [{meta.get("title","")}] {r["document"][:60]}...')


def cmd_prefs():
    db = DBService()
    prefs = db.get_all_preferences()
    if not prefs:
        print("暂无用户偏好")
        return
    for k, v in prefs.items():
        print(f"  {k}: {v}")


def cmd_set_pref(key, value):
    DBService().set_preference(key, value)
    print(f"已设置: {key} = {value}")


def cmd_docs():
    from travel.database.doc_loader import DocumentLoader
    for doc in DocumentLoader().list_documents():
        print(f"  {doc['title']} | {doc['chunk_count']} chunks | {doc['char_count']} 字 | id={doc['doc_id']}")


def cmd_import_file(path, city=None, category="综合攻略"):
    from travel.agent.travel_agent import TravelAgent
    r = TravelAgent().load_document(path, city=city, category=category)
    print(f"导入完成: {r['title']} → {r['chunk_count']} chunks, {r['char_count']} 字")


def cmd_import_text(title, content, city=None, category="综合攻略"):
    from travel.agent.travel_agent import TravelAgent
    r = TravelAgent().load_document_text(title, content, city=city, category=category)
    print(f"导入完成: {r['title']} → {r['chunk_count']} chunks, {r['char_count']} 字")


def cmd_import_dir(dir_path, city=None, category="综合攻略"):
    from travel.agent.travel_agent import TravelAgent
    results = TravelAgent().load_document_directory(dir_path, city=city, category=category)
    print(f"批量导入完成: {len(results)} 个文件")


def cmd_delete_doc(doc_id):
    from travel.database.doc_loader import DocumentLoader
    DocumentLoader().delete_document(doc_id)
    print(f"已删除: {doc_id}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        sys.exit(0)

    cmd = args[0]
    # 提取 --city 和 --category 参数
    city = args[args.index("--city") + 1] if "--city" in args else None
    cat = args[args.index("--category") + 1] if "--category" in args else "综合攻略"
    # 清理 flag 参数
    clean = [a for i, a in enumerate(args) if a not in ("--city", "--category") and (i == 0 or args[i-1] not in ("--city", "--category"))]

    if cmd == "status":       cmd_status()
    elif cmd == "places":     cmd_places(clean[1], clean[2] if len(clean) > 2 else None)
    elif cmd == "search":     cmd_search(clean[1], city=city)
    elif cmd == "vsearch":    cmd_vsearch(clean[1], city=city)
    elif cmd == "prefs":      cmd_prefs()
    elif cmd == "set-pref":   cmd_set_pref(clean[1], clean[2])
    elif cmd == "docs":       cmd_docs()
    elif cmd == "import-file": cmd_import_file(clean[1], city=city, category=cat)
    elif cmd == "import-text": cmd_import_text(clean[1], clean[2], city=city, category=cat)
    elif cmd == "import-dir":  cmd_import_dir(clean[1], city=city, category=cat)
    elif cmd == "delete-doc":  cmd_delete_doc(clean[1])
    else: print(f"未知命令: {cmd}\n"); print(__doc__)