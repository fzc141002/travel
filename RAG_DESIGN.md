# 数据库 & RAG 模块设计文档

## 一、目标

为旅游探索 Agent 构建**完整的知识输入体系**和智能检索能力：

1. **SQLite** — 保存结构化地点数据、查询历史、用户偏好、文档元信息
2. **ChromaDB** — 多 Collection 向量存储，支持地点语义检索 + 攻略文档检索
3. **RAG 引擎** — 多路检索（结构化 + 地点向量 + 文档向量）+ 用户偏好注入 + LLM 生成

---

## 二、知识来源全景图

系统的 RAG 知识有 **三大来源**，各有不同的入库方式：

```
┌─────────────────────────────────────────────────┐
│              RAG 知识来源全景                       │
├─────────────────────────────────────────────────┤
│                                                   │
│  来源 A: 在线探索数据 (已实现)                       │
│    explore(城市) → 爬虫 → LLM提取 → PlaceInfo      │
│    → SQLite places 表 + ChromaDB travel_places     │
│                                                   │
│  来源 B: 用户偏好 (存储已实现，输入待完善)             │
│    用户主动设置 / 对话中自动提取                       │
│    → SQLite user_preferences 表                    │
│    → RAG 问答时注入 Prompt                          │
│                                                   │
│  来源 C: 外部文档导入 (待建设)                       │
│    用户上传旅游攻略 (txt/md/pdf)                     │
│    → 文档切分 → ChromaDB travel_documents            │
│                                                   │
└─────────────────────────────────────────────────┘
```

---

## 三、来源 A — 在线探索数据 (已实现)

### 3.1 入库流程

```
explore(城市)
  → 爬虫搜索 (SerpAPI/DuckDuckGo/小红书)
  → LLM 提取 PlaceInfo JSON
  → 地理编码
  → SQLite places 表 (UPSERT by name+city)
  → ChromaDB travel_places Collection (UPSERT by city_name)
```

### 3.2 向量文档格式

每条 PlaceInfo 拼接为一段文本后 embedding：

```
【美食】火锅店 | 城市: 成都 | 地址: xxx | 推荐理由: xxx | 标签: 川菜, 辣 | 价格: 人均80 | 评分: 4.5
```

### 3.3 SQLite places 表

```sql
CREATE TABLE IF NOT EXISTS places (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    category        TEXT NOT NULL,          -- 美食/景点/住宿
    city            TEXT NOT NULL,
    address         TEXT DEFAULT '',
    description     TEXT DEFAULT '',
    rating          REAL,
    image_url       TEXT,
    source_url      TEXT DEFAULT '',
    source_platform TEXT DEFAULT '',
    tags            TEXT DEFAULT '[]',      -- JSON array
    latitude        REAL,
    longitude       REAL,
    price_range     TEXT,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(name, city)
);
```

---

## 四、来源 B — 用户偏好

### 4.1 现有能力

SQLite `user_preferences` 表以 key-value 存储，RAG 问答时自动读取并注入 Prompt：

```sql
CREATE TABLE IF NOT EXISTS user_preferences (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    pref_key   TEXT NOT NULL UNIQUE,
    pref_value TEXT NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### 4.2 偏好分类与推荐 key

| pref_key | 说明 | pref_value 示例 |
|----------|------|-----------------|
| `口味偏好` | 饮食口味、忌口 | `喜欢辣的、川菜为主、不吃海鲜` |
| `预算范围` | 人均消费水平 | `人均 80-200 元` |
| `出行方式` | 交通偏好 | `自驾游，需要停车位` |
| `同行人` | 出行人员构成 | `带 5 岁小孩，需亲子友好` |
| `住宿偏好` | 住宿类型偏好 | `偏好民宿，不住青旅，预算 300-600/晚` |
| `兴趣标签` | 旅游兴趣方向 | `历史古迹、自然风光、摄影、徒步` |
| `体力等级` | 可承受的运动量 | `中等，每天步行 1.5 万步以内` |
| `饮食禁忌` | 过敏/宗教/素食 | `素食主义、花生过敏` |
| `旅行风格` | 节奏偏好 | `休闲慢游，不要太赶` |

### 4.3 输入方式 (三种)

**方式 1: 代码直接写入** (最快验证)

```python
from travel.database.db_service import DBService
db = DBService()
db.set_preference("口味偏好", "喜欢辣的，川菜为主，不吃海鲜")
db.set_preference("预算范围", "人均 80-200 元")
db.set_preference("同行人", "带小孩，需亲子友好")
```

**方式 2: Streamlit 侧边栏 UI** (待实现)

在 `app.py` 侧边栏添加偏好设置面板，用户直接在界面填写保存。

**方式 3: 对话自动提取** (待实现)

在 RAG 问答过程中，LLM 自动从用户发言中提取偏好并存入：
```
用户: "我不吃辣，带着老人旅游"
→ 自动提取: 口味偏好=不吃辣, 同行人=带老人
→ db.set_preference(...)
```

### 4.4 偏好生效范围

| 功能 | 是否使用偏好 | 说明 |
|------|-------------|------|
| RAG 问答 | 已生效 | 偏好注入 Prompt 的 `{preferences}` 字段 |
| 行程规划 | 待接入 | 应注入 itinerary_planner 的 Prompt |
| 城市探索 | 待接入 | 可影响搜索关键词和结果排序 |

---

## 五、来源 C — 外部文档导入 (核心新增设计)

### 5.1 场景说明

用户有自己收集的旅游攻略（小红书笔记、游记文章、PDF 旅行指南等），希望灌入系统作为 RAG 的知识来源。这些文档的特点：
- **非结构化**: 不是标准的 PlaceInfo，而是自由文本
- **信息密度不均**: 一篇攻略可能覆盖多个地点、多个维度
- **长度差异大**: 从 200 字的短笔记到 5000+ 字的详细游记

### 5.2 整体流程

```
用户上传文档 (txt / md / pdf / 粘贴文本)
    │
    ▼
Step 1: 文档解析
    ├─ txt / md → 直接读取文本
    ├─ pdf → PyPDF2 / pdfplumber 提取文本
    └─ 清洗: 去除多余空行/特殊符号
    │
    ▼
Step 2: 元信息提取 (LLM)
    └─ 从文档内容中提取: 涉及城市、主题分类、关键词
    │
    ▼
Step 3: 文档切分
    ├─ 按段落边界分块 (优先)
    ├─ 超长段落按句号/换行二次切分
    └─ 每块 300~800 字 + 前后重叠 100 字
    │
    ▼
Step 4: 向量化入库
    ├─ ChromaDB travel_documents Collection
    ├─ 每个 chunk 携带元信息: 来源文件、城市、分类、chunk序号
    └─ SQLite documents 表记录文档元信息
    │
    ▼
Step 5: (可选) 结构化提取
    └─ LLM 从文档中提取 PlaceInfo → 同步写入 places 表 + travel_places Collection
```

### 5.3 文档切分策略 (核心)

#### 切分原则

1. **语义完整性优先** — 尽量不在一句话中间切断
2. **适中粒度** — 每块 300~800 字，太小丢失上下文，太大稀释相关性
3. **滑动窗口重叠** — 相邻 chunk 重叠 100 字，避免边界信息丢失
4. **保留上下文前缀** — 每个 chunk 前追加文档标题和城市信息

#### 切分算法

```
输入: 原始文档文本 + 元信息 (标题, 城市)

Phase 1: 段落分割
  → 按 "\n\n" (双换行) 分割为段落列表

Phase 2: 段落合并/拆分
  for each 段落:
    if 段落长度 < 100 字:
      → 合并到上一个块
    elif 段落长度 > 800 字:
      → 按句号 "。" / 换行 "\n" 二次拆分
    else:
      → 作为独立块

Phase 3: 滑动窗口组装
  → 相邻块之间保留 100 字重叠
  → 每块前缀: "[文档: {标题}] [城市: {city}] "

Phase 4: 生成 chunk 列表
  → 每个 chunk = {
       doc_id, chunk_index, text,
       metadata: {source_file, city, category, title}
     }
```

#### 切分参数 (可配置)

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `CHUNK_SIZE` | 500 | 目标块大小 (字) |
| `CHUNK_OVERLAP` | 100 | 相邻块重叠 (字) |
| `MIN_CHUNK_SIZE` | 100 | 最小块大小，低于此值合并到相邻块 |
| `MAX_CHUNK_SIZE` | 800 | 最大块大小，超过则强制拆分 |

### 5.4 ChromaDB 多 Collection 设计

```
ChromaDB
├── travel_places      (已有) — 结构化地点数据
│   ├── document: "【美食】火锅店 | 城市: 成都 | ..."
│   └── metadata: {city, category, name, rating}
│
└── travel_documents   (新增) — 外部文档 chunks
    ├── document: "[文档: 成都三日游攻略] [城市: 成都] 第一天建议先去春熙路..."
    └── metadata: {
          source_file: "成都攻略.md",
          doc_id: "doc_xxxx",
          chunk_index: 0,
          city: "成都",          // 可能为 null (未指定城市)
          category: "综合攻略",   // 综合攻略/美食攻略/景点攻略/住宿攻略
          title: "成都三日游攻略",
          author: "用户上传",
          upload_time: "2025-04-15"
        }
```

### 5.5 SQLite 文档元信息表 (新增)

```sql
CREATE TABLE IF NOT EXISTS documents (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id      TEXT NOT NULL UNIQUE,       -- 唯一标识 doc_{hash}
    title       TEXT NOT NULL,               -- 文档标题
    source_file TEXT DEFAULT '',              -- 原始文件名
    doc_type    TEXT DEFAULT 'text',          -- text / markdown / pdf
    city        TEXT,                         -- 涉及的城市 (可 NULL)
    category    TEXT DEFAULT '综合攻略',      -- 文档分类
    content_preview TEXT DEFAULT '',          -- 前 200 字预览
    chunk_count INTEGER DEFAULT 0,           -- 切分后的 chunk 数量
    char_count  INTEGER DEFAULT 0,           -- 原文总字数
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### 5.6 文档导入方式

**方式 1: 文件上传 (Streamlit UI)**

在 app.py 新增「知识库管理」Tab 或侧边栏区域：
- 支持上传 `.txt` / `.md` / `.pdf` 文件
- 上传后显示预览、自动提取城市/分类
- 用户可修正元信息后确认导入

**方式 2: 文本粘贴**

在 UI 提供文本框，用户直接粘贴攻略内容：
- 输入: 标题 + 正文
- 适合小红书笔记、朋友圈推荐等短内容

**方式 3: CLI / API 批量导入**

```python
from travel.database.doc_loader import DocumentLoader

loader = DocumentLoader()

# 单文件导入
loader.load_file("成都攻略.md", city="成都", category="综合攻略")

# 批量导入目录
loader.load_directory("./my_guides/", city=None)  # city=None 时自动提取

# 直接导入文本
loader.load_text(
    title="朋友推荐的成都美食",
    content="去成都一定要吃...",
    city="成都",
    category="美食攻略",
)
```

---

## 六、升级后的 RAG 检索流程

### 6.1 三路检索架构

```
用户提问: "成都有什么适合带小孩的地方？"
    │
    ▼
Step 1: 意图解析 (LLM)
    → {city: "成都", category: null, keywords: ["带小孩", "亲子"]}
    │
    ▼
Step 2: 三路并行检索
    │
    ├─ 路径 A: ChromaDB travel_places (地点语义检索)
    │   query="成都适合带小孩的地方", filter: city=成都, top_k=10
    │
    ├─ 路径 B: ChromaDB travel_documents (文档语义检索)  ← 新增
    │   query="成都适合带小孩的地方", filter: city=成都, top_k=5
    │
    └─ 路径 C: SQLite places (结构化查询)
        city=成都, keywords=["带小孩", "亲子"]
    │
    ▼
Step 3: 合并去重 + 排序
    → 地点数据优先 + 文档 chunks 补充
    → 最多 15 条上下文
    │
    ▼
Step 4: 构造 Prompt
    │
    ├─ 检索到的地点信息 (结构化)
    ├─ 相关攻略片段 (文档 chunks)  ← 新增
    ├─ 用户偏好 (from user_preferences)
    └─ 用户问题
    │
    ▼
Step 5: LLM 生成回答
```

### 6.2 升级后的 Prompt 模板

```
你是一个专业的旅游推荐助手。请根据以下信息回答用户的问题。

## 检索到的地点信息
{places_context}

## 相关旅游攻略
{documents_context}

## 用户偏好
{preferences}

## 用户问题
{question}

要求:
1. 优先基于检索到的真实数据回答，不要编造
2. 攻略内容作为补充参考，可引用其中的经验和建议
3. 推荐时给出具体地点名称、地址、推荐理由
4. 结合用户偏好进行个性化推荐
5. 语气友好自然，像一个当地向导在推荐
```

---

## 七、模块文件结构 (规划)

```
travel/database/
├── __init__.py
├── db_service.py         # SQLite 操作 (places/query_history/user_preferences/documents)
├── vector_store.py       # ChromaDB 向量存储 (travel_places + travel_documents)
├── rag_engine.py         # RAG 引擎 (三路检索 + 偏好注入 + LLM 生成)
└── doc_loader.py         # [新增] 文档导入器 (解析/切分/入库)
```

---

## 八、与现有模块的集成

### 8.1 TravelAgent 集成

- `explore()` — 探索结果自动存入 SQLite + ChromaDB (已有)
- `chat()` — 升级为三路检索 RAG 问答
- `load_document()` — [新增] 导入外部文档
- `set_user_preference()` — [新增] 便捷设置偏好

### 8.2 Streamlit 界面集成

| 位置 | 功能 |
|------|------|
| 侧边栏「用户偏好」 | 填写/编辑各维度偏好，实时保存 |
| 新 Tab 或侧边栏「知识库」 | 上传文档 / 粘贴文本 / 查看已导入文档列表 |
| 智能问答 Tab | 自动融合三路检索结果 |

---

## 九、后续扩展

- 对话中自动提取偏好 (LLM 从用户发言中识别并存储)
- 文档导入时自动提取 PlaceInfo (丰富结构化数据)
- 多用户支持 (user_id 隔离偏好和文档)
- 文档过期/更新机制 (标记过时的攻略)
- 向量库增量更新与清理
- 支持导入 URL (自动抓取网页内容后切分入库)