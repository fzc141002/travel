# 旅游探索 Agent — 项目架构文档

## 1. 项目概述

**旅游探索 Agent** 是一个 AI 驱动的旅游助手，输入城市名后自动完成信息搜索、结构化提取、地理编码、地图渲染，并支持 RAG 智能问答和多城市行程规划。

**技术栈：**
- LLM: 智谱 GLM-4-Flash (免费) + embedding-3
- 数据库: SQLite (结构化) + ChromaDB (向量)
- 前端: Streamlit + Folium 交互式地图
- 搜索: SerpAPI / DuckDuckGo + 小红书 (Playwright)
- 地理编码: 高德地图 API + Nominatim (OpenStreetMap)

---

## 2. 目录结构

```
travel/
├── __init__.py                  # 包声明
├── config.py                    # 全局配置（API Key、模型、路径等）
├── app.py                       # Streamlit Web 界面入口
├── main.py                      # CLI 入口（保留）
├── pyproject.toml               # 项目依赖定义
├── requirements.txt             # pip 依赖清单
├── .env                         # 环境变量（API Key 等，不进 git）
│
├── agent/                       # Agent 编排层
│   ├── __init__.py
│   ├── travel_agent.py          # 主 Agent — 编排搜索/提取/编码/存储/问答/规划
│   ├── tool_agent.py            # Function Calling Agent — LLM 自主选择工具
│   └── itinerary_planner.py     # 多城市行程规划引擎
│
├── scraper/                     # 数据采集层
│   ├── __init__.py
│   ├── base.py                  # 爬虫基类 (BaseScraper)
│   ├── web_search.py            # SerpAPI + DuckDuckGo 搜索
│   └── xiaohongshu.py           # 小红书 Playwright 爬虫
│
├── extractor/                   # LLM 提取层
│   ├── __init__.py
│   └── llm_extractor.py         # 用 GLM 从原始搜索结果中提取结构化地点
│
├── geocoder/                    # 地理编码层
│   ├── __init__.py
│   └── geo_service.py           # 高德地图 + Nominatim 地理编码
│
├── map_renderer/                # 地图渲染层
│   ├── __init__.py
│   └── map_builder.py           # Folium 交互式地图构建
│
├── database/                    # 数据持久化层
│   ├── __init__.py
│   ├── db_service.py            # SQLite CRUD (places/query_history/user_preferences/documents)
│   ├── vector_store.py          # ChromaDB 向量存储 (地点 + 文档) + 智谱 Embedding
│   ├── rag_engine.py            # RAG 三路检索增强生成引擎
│   └── doc_loader.py            # 外部文档导入器 (解析/切分/入库)
│
├── models/                      # 数据模型层
│   ├── __init__.py
│   └── schemas.py               # Pydantic 数据模型定义
│
├── utils/                       # 工具库
│   ├── __init__.py
│   └── distance.py              # Haversine 直线距离 + 高德路线规划
│
└── data/                        # 运行时数据（自动创建，不进 git）
    ├── travel.db                # SQLite 数据库文件
    ├── chroma_db/               # ChromaDB 持久化目录
    └── {city}_map.html          # 生成的地图 HTML 文件
```

---

## 3. 核心流程

### 3.1 城市探索流程 (`TravelAgent.explore()`)

```
用户输入城市名
    │
    ▼
Step 1: 搜索采集
    ├─ SerpAPI / DuckDuckGo 搜索 "城市+美食/景点/住宿"
    └─ (可选) 小红书 Playwright 爬虫
    │
    ▼
Step 2: LLM 结构化提取
    └─ GLM-4-Flash 从搜索摘要中提取 PlaceInfo JSON
    │
    ▼
Step 3: 地理编码
    ├─ 高德地图 API (优先)
    └─ Nominatim / OpenStreetMap (降级)
    │
    ▼
Step 4: 地图渲染
    └─ Folium 生成分类图层的交互式 HTML 地图
    │
    ▼
Step 5: 持久化存储
    ├─ SQLite: save_places() (UPSERT 去重)
    ├─ ChromaDB: add_places() (向量 UPSERT)
    └─ SQLite: save_query_history()
    │
    ▼
返回 TravelExploreResult (地点列表 + 地图路径)
```

### 3.2 RAG 智能问答流程 (`RAGEngine.chat()`)

```
用户提问 "上饶有什么好吃的？"
    │
    ▼
Step 1: 意图解析
    └─ LLM 提取 → {city: "上饶", category: "美食", keywords: [...]}
    │
    ▼
Step 2: 三路检索
    ├─ ChromaDB travel_places 向量语义检索 (cosine 相似度)
    ├─ ChromaDB travel_documents 文档语义检索 (攻略 chunks)
    └─ SQLite 结构化查询 (城市+分类+关键词模糊匹配)
    │
    ▼
Step 3: 合并去重
    └─ 地点: 向量结果优先 + SQL 补充 → 最多 15 条
    └─ 文档: 相关攻略片段 → 最多 5 条
    │
    ▼
Step 4: LLM 生成回答
    └─ 地点上下文 + 文档上下文 + 用户偏好 + 问题 → GLM 生成回答
    │
    ▼
返回 RAGResponse (回答 + 引用地点)
```

### 3.3 多城市行程规划流程 (`TravelAgent.plan_trip()`)

```
用户输入: [城市列表] + 总天数 + 出发日期
    │
    ▼
Step 1: 数据准备
    ├─ 已探索城市 → 从 SQLite 加载
    └─ 未探索城市 → 调用 explore() 在线搜索
    │
    ▼
Step 2: LLM 天数分配
    └─ GLM 根据各城市景点/美食数量智能分配天数 + 排列城市顺序
    │
    ▼
Step 3: LLM 生成每日行程
    └─ 输入: 城市顺序 + 天数分配 + 各城市地点详情
    └─ 输出: 每天上午/下午/晚上活动 + 住宿推荐 + 备注
    │
    ▼
Step 4: 生成总结
    └─ LLM 用 2-3 句话概括行程亮点
    │
    ▼
返回 TripItinerary (天数分配 + 每日行程 + 总结)
```

---

## 4. 各模块详解

### 4.1 `config.py` — 全局配置
从 `.env` 读取 API Key，集中管理所有配置项：LLM 模型、搜索模板、数据库路径、RAG 参数、地图瓦片等。

### 4.2 `models/schemas.py` — 数据模型
| 模型 | 用途 |
|------|------|
| `PlaceInfo` | 核心地点模型 (名称/分类/地址/评分/坐标/标签/来源) |
| `RawSearchResult` | 爬虫原始搜索结果 |
| `GeoLocation` | 地理坐标 |
| `DistanceResult` | 两点距离计算结果 |
| `TravelExploreResult` | 城市探索完整结果 |
| `QueryHistory` | 查询历史 |
| `UserPreference` | 用户偏好 |
| `RAGResponse` | RAG 问答响应 |
| `ItineraryActivity` | 单项行程活动 |
| `ItineraryDay` | 单日行程 |
| `TripItinerary` | 完整多城市行程 |
| `AgentTrace` | Agent 交互轨迹 (RL 训练数据) |

### 4.3 `scraper/` — 数据采集
- **BaseScraper**: 抽象基类，定义 `search(city, category)` 接口
- **SerpAPISearcher**: Google 搜索 (需 SERPAPI_KEY)
- **DuckDuckGoSearcher**: 免费备选方案，解析 DDG HTML 页面
- **XiaohongshuScraper**: Playwright 无头浏览器爬取小红书笔记 (可选)

### 4.4 `extractor/llm_extractor.py` — LLM 提取
接收原始搜索结果文本，通过精心设计的 Prompt 让 GLM 提取结构化的 PlaceInfo JSON 数组。自动匹配原始来源 URL。

### 4.5 `geocoder/geo_service.py` — 地理编码
双引擎策略：高德地图 API 优先 → Nominatim 降级。批量处理时为每个地点填充经纬度。

### 4.6 `map_renderer/map_builder.py` — 地图渲染
基于 Folium 生成交互式地图：分类图层 (美食/景点/住宿)、自定义 Popup 弹窗 (图片+评分+标签+来源链接)、高德瓦片底图。

### 4.7 `database/` — 数据持久化
- **db_service.py**: SQLite 五张表 `places` / `query_history` / `user_preferences` / `agent_traces` / `documents`，支持 UPSERT 去重
- **vector_store.py**: ChromaDB 双 Collection (`travel_places` 地点向量 + `travel_documents` 文档向量)，使用智谱 embedding-3 模型 (batch_size=16)，cosine 相似度空间
- **rag_engine.py**: RAG 引擎，意图解析 → 三路检索 (地点向量 + 文档向量 + SQL) → 合并去重 → LLM 生成回答
- **doc_loader.py**: 外部文档导入器，支持 txt/md/pdf 解析、段落级智能切分 (300~800字/块 + 100字重叠)、向量入库

### 4.8 `agent/travel_agent.py` — 主 Agent
编排所有模块的中枢：
- `explore(city)` — 完整探索流程
- `chat(question)` — RAG 问答 (三路检索)
- `plan_trip(cities, days, date)` — 多城市行程规划
- `load_document(file_path)` — 导入外部文档到向量库
- `load_document_text(title, content)` — 导入纯文本
- `load_document_directory(dir_path)` — 批量导入目录
- `list_documents()` — 列出已导入文档
- `set_preference(key, value)` — 设置用户偏好
- `load_city_from_db(city)` — 从数据库加载历史数据
- `get_explored_cities()` — 获取已探索城市列表

### 4.9 `agent/tool_agent.py` — Function Calling Agent (ReAct 模式)
基于智谱 GLM function calling 的智能编排层，采用 **ReAct (Reasoning + Acting) 循环**实现多步推理。用户输入自然语言，LLM 自主判断意图并选择工具：

| Tool | 用途 |
|------|------|
| `explore_city` | 在线探索新城市 |
| `search_knowledge` | RAG 知识库问答 |
| `plan_trip` | 多城市行程规划 |
| `search_places` | 关键词搜索地点 |
| `get_city_overview` | 查看城市数据概况 |
| `calc_distance` | 计算两地距离 |

ReAct 交互流程:
```
用户输入
   ↓
┌─────────────────────────────┐
│  LLM 推理（带 tools 参数）    │ ←──┐
└─────────────────────────────┘    │
   ↓                               │
 有 tool_calls?                    │
   ├─ 否 → 返回最终回答            │
   └─ 是 → 执行工具                │
           ↓                       │
         工具结果追加到 messages ───┘
         (最多循环 max_rounds 轮)
```
支持链式推理：LLM 根据上一步工具结果决定下一步调用，例如先 explore_city → 再 search_knowledge。超过最大轮次时通过 `_force_summarize()` 强制生成总结。支持多轮对话。

### 4.10 `agent/itinerary_planner.py` — 行程规划引擎
两阶段 LLM 调用：
1. 天数分配 (根据各城市景点/美食数量智能分配)
2. 详细行程生成 (每天上午/下午/晚上 + 住宿)
内置降级策略：LLM 失败时返回均分的空框架。

### 4.10 `app.py` — Streamlit Web 界面
4 个 Tab：
| Tab | 功能 |
|-----|------|
| 🗺️ 地图探索 | 交互式地图 + 距离计算 + 用户评分 |
| 📅 行程规划 | 多城市输入 + 日期选择 → 日程表 + 用户评分 |
| 💬 智能问答 | RAG 对话式问答 + 引用来源 + 用户评分 |
| 📋 推荐列表 | 分类浏览美食/景点/住宿 |

侧边栏：城市输入、筛选控制、历史记录快速加载。

每个核心功能 Tab 底部集成 **用户反馈评分组件** (1-5 星 + 文字反馈)，评分数据写入 `agent_traces` 表，用于后续 RL 训练。

---

## 5. 数据库设计

### SQLite 表结构

**places 表** — 地点数据 (UNIQUE: name + city)
| 字段 | 类型 | 说明 |
|------|------|------|
| name | TEXT | 地点名称 |
| category | TEXT | 美食/景点/住宿 |
| city | TEXT | 所在城市 |
| address | TEXT | 详细地址 |
| description | TEXT | 推荐理由 |
| rating | REAL | 评分 0-5 |
| latitude/longitude | REAL | 经纬度 |
| tags | TEXT | JSON 标签数组 |
| source_url | TEXT | 来源链接 |

**query_history 表** — 查询记录
| 字段 | 类型 | 说明 |
|------|------|------|
| city | TEXT | 查询城市 |
| query_type | TEXT | explore / rag_chat |
| query_text | TEXT | RAG 问题原文 |
| result_count | INT | 结果数量 |

**user_preferences 表** — 用户偏好
| 字段 | 类型 | 说明 |
|------|------|------|
| pref_key | TEXT | 偏好键 (UNIQUE) |
| pref_value | TEXT | 偏好值 (JSON) |

**agent_traces 表** — Agent 交互轨迹 (RL 训练数据)
| 字段 | 类型 | 说明 |
|------|------|------|
| trace_type | TEXT | 交互类型: explore / rag_chat / plan_trip |
| user_input | TEXT | 用户原始输入 |
| agent_output | TEXT | Agent 输出摘要 |
| intermediate_steps | TEXT | 中间步骤 JSON (LLM 调用/检索结果) |
| result_data | TEXT | 完整结果 JSON |
| user_rating | INTEGER | 用户评分 1-5, NULL=未评 |
| user_feedback | TEXT | 用户文字反馈 |
| duration_ms | INTEGER | 耗时 (毫秒) |
| created_at | TIMESTAMP | 创建时间 |

> `agent_traces` 是为后续 Agent RL 训练准备的数据收集表。三个核心方法 (`explore` / `chat` / `plan_trip`) 执行时自动写入轨迹，用户可在前端打分，通过 `db.get_rated_traces()` 导出 (input, output, rating) 训练数据。

**documents 表** — 导入的外部文档元信息 (UNIQUE: doc_id)
| 字段 | 类型 | 说明 |
|------|------|------|
| doc_id | TEXT | 唯一标识 doc_{hash} |
| title | TEXT | 文档标题 |
| source_file | TEXT | 原始文件名 |
| doc_type | TEXT | text / markdown / pdf |
| city | TEXT | 涉及城市 (可 NULL) |
| category | TEXT | 综合攻略/美食攻略/景点攻略/住宿攻略 |
| content_preview | TEXT | 前 200 字预览 |
| chunk_count | INTEGER | 切分后的 chunk 数量 |
| char_count | INTEGER | 原文总字数 |

### ChromaDB 向量库
- Collection `travel_places`: 结构化地点数据
  - Embedding: 智谱 embedding-3 (2048 维)
  - 相似度: cosine
  - 文档格式: `【分类】名称 | 城市 | 地址 | 推荐理由 | 标签 | 价格 | 评分`
  - 元数据: city, category, name, rating
- Collection `travel_documents`: 外部攻略文档 chunks
  - 文档格式: `[文档: 标题] [城市: xxx] 正文片段...`
  - 元数据: doc_id, chunk_index, title, city, category, source_file

---

## 6. 启动指南

### 6.1 环境准备

```bash
cd travel

# 创建虚拟环境 (使用 uv)
uv venv
source .venv/bin/activate

# 安装依赖
uv pip install -e ".[dev]"
# 或
uv pip install -r requirements.txt
```

### 6.2 配置 API Key

编辑 `travel/.env` 文件：

```env
# 必填 — 智谱 GLM API Key (免费申请: https://open.bigmodel.cn)
GLM_API_KEY=你的智谱API_Key

# 推荐 — 高德地图 API Key (用于地理编码和距离计算)
AMAP_API_KEY=你的高德API_Key

# 可选 — SerpAPI (Google 搜索，不填则自动使用 DuckDuckGo)
SERPAPI_KEY=your_serpapi_key_here

# 可选 — DeepSeek 备用 LLM
DEEPSEEK_API_KEY=你的DeepSeek_Key
```

### 6.3 启动 Web 应用

```bash
cd travel
source .venv/bin/activate
streamlit run app.py
```

浏览器会自动打开 `http://localhost:8501`。

### 6.4 CLI 命令行模式

```bash
cd travel
source .venv/bin/activate
python -m travel.agent.travel_agent 成都
```

---

## 7. 外部依赖说明

| 依赖 | 版本 | 用途 |
|------|------|------|
| zhipuai | >=2.0 | 智谱 GLM LLM + Embedding API |
| streamlit | >=1.30 | Web 界面框架 |
| streamlit-folium | >=0.18 | Streamlit 内嵌 Folium 地图 |
| folium | >=0.15 | 交互式地图生成 |
| chromadb | >=0.5 | 向量数据库 |
| pydantic | >=2.0 | 数据模型验证 |
| requests | >=2.31 | HTTP 请求 |
| beautifulsoup4 | >=4.12 | HTML 解析 (DuckDuckGo) |
| python-dotenv | >=1.0 | .env 环境变量加载 |
| google-search-results | >=2.4 | SerpAPI 客户端 |
| playwright | >=1.40 | 小红书无头浏览器爬虫 (可选) |
| geopy | >=2.4 | 地理计算工具 |