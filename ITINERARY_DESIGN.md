# 多城市行程规划 - 设计文档

## 一、功能概述

用户输入：
- **多个城市**（如：上饶、婺源、景德镇）
- **总游玩天数**（如：5天）
- **出发日期**（如：2026-05-01）

Agent 自动完成：
1. 逐个探索每个城市（复用现有 explore 能力，优先从数据库加载）
2. 根据各城市的景点/美食/住宿数量 + 城市间距离，智能分配天数
3. 调用 LLM 生成详细的每日行程表（上午/下午/晚上 + 餐饮 + 住宿）
4. 返回结构化的行程数据，前端以日程表形式展示

---

## 二、核心流程

```
用户输入: cities=["上饶","婺源","景德镇"], total_days=5, start_date="2026-05-01"
     │
     ▼
Step 1: 多城市数据准备
  ├─ 上饶: 已有数据 → 从DB加载
  ├─ 婺源: 无数据 → 调用 explore() 爬取
  └─ 景德镇: 无数据 → 调用 explore() 爬取
     │
     ▼
Step 2: LLM 智能分配天数
  输入: 各城市地点数据摘要 + 总天数
  输出: {上饶: 2天, 婺源: 1.5天, 景德镇: 1.5天}
     │
     ▼
Step 3: LLM 生成每日详细行程
  输入: 各城市地点详情 + 天数分配 + 日期
  输出: 每天的 上午/下午/晚上 安排 + 餐饮 + 住宿
     │
     ▼
Step 4: 结构化输出 + 前端渲染
```

---

## 三、数据模型

```python
class ItineraryActivity(BaseModel):
    time_slot: str       # "上午" / "下午" / "晚上"
    activity: str        # 活动描述
    place_name: str      # 关联地点名称(可选)
    category: str        # 景点/美食/住宿/交通

class ItineraryDay(BaseModel):
    day_number: int      # 第几天
    date: str            # 具体日期 "2026-05-01"
    city: str            # 当天所在城市
    activities: list[ItineraryActivity]
    hotel: str           # 当晚住宿推荐
    notes: str           # 备注(如城市间交通)

class TripItinerary(BaseModel):
    cities: list[str]
    total_days: int
    start_date: str
    city_days: dict[str, float]   # 各城市分配天数
    days: list[ItineraryDay]      # 每日行程
    summary: str                  # 行程总结
```

---

## 四、LLM Prompt 设计

### 4.1 天数分配 Prompt

输入各城市的景点数/美食数/住宿数摘要，让 LLM 判断：
- 景点多的城市多分天
- 考虑城市间交通耗时（半天）
- 返回 JSON: `{"上饶": 2, "婺源": 1.5, "景德镇": 1.5}`

### 4.2 详细行程 Prompt

输入：
- 每个城市的地点详情（名称、地址、分类、描述、评分）
- 天数分配
- 起始日期

输出：每天的 JSON 行程数组

---

## 五、文件结构

```
travel/agent/
├── travel_agent.py         # 新增 plan_trip() 方法
└── itinerary_planner.py    # 行程规划引擎 (新增)
```

---

## 六、前端集成

在 app.py 中新增 **"行程规划"** Tab：

```
┌──────────────────────────────────────────┐
│  📅 行程规划                              │
│                                          │
│  城市: [上饶] [婺源] [景德镇] [+添加]     │
│  总天数: [5]    出发日期: [2026-05-01]    │
│  [🚀 生成行程]                            │
│                                          │
│  ── Day 1 (05-01) 上饶 ──               │
│  🌅 上午: 三清山风景区                     │
│  🍜 午餐: 上饶土菜馆                      │
│  🌄 下午: 灵山风景区                      │
│  🍲 晚餐: 铅山烫粉老店                    │
│  🏨 住宿: 上饶万达嘉华酒店               │
│                                          │
│  ── Day 2 (05-02) 上饶→婺源 ──          │
│  ...                                     │
└──────────────────────────────────────────┘
```

---

## 七、实现步骤

1. 新增 Pydantic 数据模型
2. 实现 ItineraryPlanner 核心引擎
3. TravelAgent 集成 plan_trip() 方法
4. app.py 新增行程规划 Tab
5. 验证测试