"""多城市行程规划引擎
输入多个城市 + 总天数 + 出发日期 → LLM 智能分配天数 → 生成每日详细行程
"""
import json
import logging
from datetime import datetime, timedelta
from zhipuai import ZhipuAI
from travel.config import Config
from travel.models.schemas import (
    PlaceInfo, Category, TripItinerary, ItineraryDay, ItineraryActivity,
)

logger = logging.getLogger(__name__)

# ==================== Prompts ====================

DAY_ALLOCATION_PROMPT = """你是一个专业的旅行规划师。请根据以下各城市的旅游资源情况，合理分配总共 {total_days} 天的游玩时间。

各城市资源摘要:
{city_summaries}

分配规则:
1. 景点和美食越多的城市应分配更多天数
2. 城市间移动需要预留半天交通时间（算在出发城市内）
3. 每个城市至少分配1天
4. 所有城市天数之和必须等于 {total_days}
5. 城市顺序按地理位置就近排列，减少往返

请返回纯JSON，格式如下（天数可以是整数或0.5的倍数）:
{{"city_order": ["城市A", "城市B", ...], "allocation": {{"城市A": 2, "城市B": 1.5, ...}}}}"""

ITINERARY_PROMPT = """你是一个专业的旅行规划师。请根据以下信息生成详细的每日行程安排。

## 行程信息
- 城市顺序: {city_order}
- 天数分配: {allocation}
- 出发日期: {start_date}
- 总天数: {total_days}

## 各城市可选地点
{places_detail}

## 要求
1. 每天安排 上午、下午、晚上 三个时段的活动
2. 每天至少安排 1-2 个景点 + 2-3 顿餐饮（早/午/晚）
3. 每天推荐一个住宿地点
4. 城市切换时，注明交通方式和预计用时
5. 活动描述简洁具体（如"游览三清山，建议走南清园→西海岸栈道"）
6. 合理安排节奏，不要太赶

请返回纯JSON数组，每个元素格式:
{{
  "day_number": 1,
  "date": "2026-05-01",
  "city": "上饶",
  "activities": [
    {{"time_slot": "上午", "activity": "...", "place_name": "...", "category": "景点"}},
    {{"time_slot": "上午", "activity": "...", "place_name": "...", "category": "美食"}},
    {{"time_slot": "下午", "activity": "...", "place_name": "...", "category": "景点"}},
    {{"time_slot": "晚上", "activity": "...", "place_name": "...", "category": "美食"}}
  ],
  "hotel": "推荐住宿名称",
  "notes": "备注"
}}"""

SUMMARY_PROMPT = """请用2-3句话总结以下多城市旅行行程的亮点:
城市: {cities}
天数: {total_days}天
天数分配: {allocation}

简要总结:"""


class ItineraryPlanner:
    """多城市行程规划器"""

    def __init__(self):
        self.config = Config()
        self.client = ZhipuAI(api_key=self.config.GLM_API_KEY)
        self.model = self.config.LLM_MODEL

    def plan(
        self,
        city_places: dict[str, list[PlaceInfo]],
        total_days: int,
        start_date: str,
    ) -> TripItinerary:
        """
        生成多城市行程规划
        Args:
            city_places: {城市名: 地点列表} — 每个城市的探索结果
            total_days: 总天数
            start_date: 出发日期 YYYY-MM-DD
        """
        cities = list(city_places.keys())
        logger.info(f"开始行程规划: {cities}, {total_days}天, {start_date}")

        # Step 1: 智能分配天数
        city_summaries = self._build_city_summaries(city_places)
        allocation_result = self._allocate_days(city_summaries, total_days)
        city_order = allocation_result.get("city_order", cities)
        city_days = allocation_result.get("allocation", {})

        # 兜底：如果 LLM 返回的分配不合理，均分
        if not city_days or abs(sum(city_days.values()) - total_days) > 0.5:
            logger.warning("LLM 天数分配不合理，使用均分策略")
            avg = total_days / len(cities)
            city_days = {c: round(avg, 1) for c in cities}
            city_order = cities

        logger.info(f"天数分配: {city_days}, 顺序: {city_order}")

        # Step 2: 生成详细行程
        places_detail = self._build_places_detail(city_places, city_order)
        days = self._generate_itinerary(
            city_order, city_days, start_date, total_days, places_detail
        )

        # Step 3: 生成总结
        summary = self._generate_summary(cities, total_days, city_days)

        return TripItinerary(
            cities=city_order,
            total_days=total_days,
            start_date=start_date,
            city_days=city_days,
            days=days,
            summary=summary,
        )

    # ======================== 内部方法 ========================

    def _build_city_summaries(self, city_places: dict[str, list[PlaceInfo]]) -> str:
        """构造各城市资源摘要"""
        parts = []
        for city, places in city_places.items():
            food = [p for p in places if p.category == Category.FOOD]
            attr = [p for p in places if p.category == Category.ATTRACTION]
            hotel = [p for p in places if p.category == Category.HOTEL]
            top_attrs = ", ".join(p.name for p in attr[:5])
            parts.append(
                f"- {city}: 景点{len(attr)}个({top_attrs}), "
                f"美食{len(food)}个, 住宿{len(hotel)}个"
            )
        return "\n".join(parts)

    def _build_places_detail(
        self, city_places: dict[str, list[PlaceInfo]], city_order: list[str]
    ) -> str:
        """构造各城市地点详情文本"""
        parts = []
        for city in city_order:
            places = city_places.get(city, [])
            lines = [f"\n### {city}"]
            for p in places[:20]:  # 每城市最多20个避免 token 过长
                line = f"  - [{p.category.value}] {p.name}"
                if p.address:
                    line += f" ({p.address})"
                if p.description:
                    line += f" - {p.description[:60]}"
                if p.rating:
                    line += f" ⭐{p.rating}"
                lines.append(line)
            parts.append("\n".join(lines))
        return "\n".join(parts)

    def _allocate_days(self, city_summaries: str, total_days: int) -> dict:
        """调用 LLM 智能分配天数"""
        prompt = DAY_ALLOCATION_PROMPT.format(
            city_summaries=city_summaries, total_days=total_days
        )
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "你是专业旅行规划师，只返回JSON。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=512,
            )
            content = self._clean_json(resp.choices[0].message.content.strip())
            result = json.loads(content)
            if not isinstance(result, dict):
                logger.warning(f"LLM 天数分配返回非 dict 类型: {type(result)}")
                return {}
            return result
        except Exception as e:
            logger.error(f"天数分配失败: {e}")
            return {}

    def _generate_itinerary(
        self, city_order: list[str], city_days: dict,
        start_date: str, total_days: int, places_detail: str,
    ) -> list[ItineraryDay]:
        """调用 LLM 生成每日详细行程"""
        allocation_str = ", ".join(f"{c}: {d}天" for c, d in city_days.items())
        prompt = ITINERARY_PROMPT.format(
            city_order="→".join(city_order),
            allocation=allocation_str,
            start_date=start_date,
            total_days=total_days,
            places_detail=places_detail,
        )
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "你是专业旅行规划师，只返回JSON数组。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.5,
                max_tokens=4096,
            )
            content = self._clean_json(resp.choices[0].message.content.strip())
            raw_days = json.loads(content)
            return self._parse_days(raw_days, start_date, total_days)
        except Exception as e:
            logger.error(f"行程生成失败: {e}")
            # 降级：返回空框架
            return self._fallback_days(city_order, city_days, start_date, total_days)

    def _parse_days(self, raw_days: list[dict], start_date: str, total_days: int) -> list[ItineraryDay]:
        """解析 LLM 返回的行程 JSON"""
        base = datetime.strptime(start_date, "%Y-%m-%d")
        days = []
        for i, d in enumerate(raw_days[:total_days]):
            activities = []
            for act in d.get("activities", []):
                activities.append(ItineraryActivity(
                    time_slot=act.get("time_slot", ""),
                    activity=act.get("activity", ""),
                    place_name=act.get("place_name", ""),
                    category=act.get("category", ""),
                ))
            days.append(ItineraryDay(
                day_number=i + 1,
                date=(base + timedelta(days=i)).strftime("%Y-%m-%d"),
                city=d.get("city", ""),
                activities=activities,
                hotel=d.get("hotel", ""),
                notes=d.get("notes", ""),
            ))
        return days

    def _fallback_days(
        self, city_order: list, city_days: dict, start_date: str, total_days: int
    ) -> list[ItineraryDay]:
        """LLM 失败时的降级空框架"""
        base = datetime.strptime(start_date, "%Y-%m-%d")
        days = []
        day_idx = 0
        for city in city_order:
            n = int(city_days.get(city, 1))
            for _ in range(max(n, 1)):
                if day_idx >= total_days:
                    break
                days.append(ItineraryDay(
                    day_number=day_idx + 1,
                    date=(base + timedelta(days=day_idx)).strftime("%Y-%m-%d"),
                    city=city,
                    activities=[],
                    hotel="",
                    notes="行程生成失败，请重试",
                ))
                day_idx += 1
        return days

    def _generate_summary(self, cities: list, total_days: int, city_days: dict) -> str:
        """生成行程总结"""
        allocation_str = ", ".join(f"{c}{d}天" for c, d in city_days.items())
        prompt = SUMMARY_PROMPT.format(
            cities="→".join(cities), total_days=total_days, allocation=allocation_str
        )
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.7,
                max_tokens=256,
            )
            return resp.choices[0].message.content.strip()
        except Exception as e:
            logger.warning(f"总结生成失败: {e}")
            return f"{'→'.join(cities)} {total_days}天行程"

    @staticmethod
    def _clean_json(content: str) -> str:
        """清理 LLM 返回中的 markdown 包裹"""
        if content.startswith("```"):
            content = content.split("\n", 1)[1] if "\n" in content else content[3:]
        if content.endswith("```"):
            content = content[:-3]
        content = content.strip()
        # 尝试找 JSON 数组或对象
        for start_char, end_char in [("[", "]"), ("{", "}")]:
            s = content.find(start_char)
            e = content.rfind(end_char)
            if s >= 0 and e > s:
                return content[s:e + 1]
        return content