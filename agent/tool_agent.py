"""Function Calling Agent — LLM 自主选择工具完成用户请求

用法:
    agent = ToolAgent()
    response = agent.run("帮我看看上饶有什么好吃的")
    response = agent.run("我想去成都玩")
    response = agent.run("安排一个上饶南昌5天的行程")
"""
import json
import logging
from typing import Optional
from zhipuai import ZhipuAI
from travel.config import Config
from travel.agent.travel_agent import TravelAgent

logger = logging.getLogger(__name__)

# ==================== Tool 定义 ====================

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "explore_city",
            "description": "探索一个新城市的美食、景点、住宿信息。会在线搜索并将结果保存到知识库。当用户想了解一个还没有探索过的城市时使用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string",
                        "description": "要探索的城市名称，如：成都、大理、厦门",
                    },
                },
                "required": ["city"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_knowledge",
            "description": "从知识库中检索信息并回答旅游相关问题。适用于用户询问已探索城市的美食、景点、住宿推荐，或提出旅游相关的具体问题。",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "用户的旅游问题，如：上饶有什么好吃的、成都适合带小孩的地方",
                    },
                },
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "plan_trip",
            "description": "生成多城市行程规划。根据城市列表、总天数和出发日期，自动安排每日行程。",
            "parameters": {
                "type": "object",
                "properties": {
                    "cities": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "要游玩的城市列表，如：['上饶', '南昌', '景德镇']",
                    },
                    "total_days": {
                        "type": "integer",
                        "description": "总游玩天数",
                    },
                    "start_date": {
                        "type": "string",
                        "description": "出发日期，格式 YYYY-MM-DD。如果用户没有指定，使用明天的日期。",
                    },
                },
                "required": ["cities", "total_days", "start_date"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_places",
            "description": "在已有知识库中按关键词搜索地点。适合用户想查找特定类型的地点，如火锅店、古镇等。",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {
                        "type": "string",
                        "description": "搜索关键词，如：火锅、古镇、民宿",
                    },
                    "city": {
                        "type": "string",
                        "description": "限定城市（可选）",
                    },
                },
                "required": ["keyword"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_city_overview",
            "description": "查看已探索城市列表，或查看某个城市的数据概况（有多少美食/景点/住宿）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string",
                        "description": "要查看的城市名（可选，不传则返回所有已探索城市列表）",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calc_distance",
            "description": "计算两个地点之间的距离（直线距离和驾车距离）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "place_a": {
                        "type": "string",
                        "description": "起点地点名称",
                    },
                    "place_b": {
                        "type": "string",
                        "description": "终点地点名称",
                    },
                    "city": {
                        "type": "string",
                        "description": "地点所在城市",
                    },
                },
                "required": ["place_a", "place_b", "city"],
            },
        },
    },
]

SYSTEM_PROMPT = """你是一个专业、友好的旅游助手。你可以帮用户：
1. 探索新城市的美食、景点、住宿 (explore_city)
2. 回答旅游相关问题 (search_knowledge)
3. 制定多城市行程规划 (plan_trip)
4. 搜索特定地点 (search_places)
5. 查看已探索的城市数据 (get_city_overview)
6. 计算两个地点间的距离 (calc_distance)

工作方式：
- 每次只做一步，根据上一步的结果决定下一步要做什么。
- 如果用户问的城市还没有探索过，先调用 explore_city 获取数据，再用其他工具检索或规划。
- 完成所有必要步骤后，直接用自然语言回复用户，不再调用工具。
- 如果用户只是闲聊或打招呼，直接回复即可，不需要调用工具。
回复时语气友好自然，像一个当地向导在推荐。"""


class ToolAgent:
    """Function Calling Agent — LLM 自主选择工具"""

    def __init__(self):
        self.config = Config()
        self.llm_client = ZhipuAI(api_key=self.config.GLM_API_KEY)
        self.model = self.config.LLM_MODEL
        self.travel_agent = TravelAgent()
        self.messages: list[dict] = [
            {"role": "system", "content": SYSTEM_PROMPT},
        ]

    def run(self, user_input: str, max_rounds: int = 10) -> str:
        """处理用户输入，通过 ReAct 循环自动选择工具并返回最终回答

        ReAct 循环: LLM 推理 → 调用工具 → 观察结果 → 继续推理 … 直到无需工具
        """
        self.messages.append({"role": "user", "content": user_input})

        for round_idx in range(max_rounds):
            logger.info(f"ReAct round {round_idx + 1}/{max_rounds}")

            response = self.llm_client.chat.completions.create(
                model=self.model,
                messages=self.messages,
                tools=TOOLS,
                tool_choice="auto",
            )

            message = response.choices[0].message

            # LLM 不再调用工具 → 返回最终回答
            if not message.tool_calls:
                reply = message.content or ""
                self.messages.append({"role": "assistant", "content": reply})
                return reply

            # 有工具调用 — 执行工具，将结果追加到对话历史，继续循环
            self.messages.append(message.model_dump())

            for tool_call in message.tool_calls:
                fn_name = tool_call.function.name
                fn_args = json.loads(tool_call.function.arguments)
                logger.info(f"  Tool call: {fn_name}({fn_args})")

                result = self._execute_tool(fn_name, fn_args)

                self.messages.append({
                    "role": "tool",
                    "content": result,
                    "tool_call_id": tool_call.id,
                })

        # 超过最大轮次，强制让 LLM 基于已有信息总结回答
        logger.warning(f"ReAct 达到最大轮次 {max_rounds}，强制总结")
        return self._force_summarize()

    def _force_summarize(self) -> str:
        """超过最大轮次时，强制让 LLM 基于已有信息生成总结"""
        self.messages.append({
            "role": "user",
            "content": "请根据以上已获取的信息，直接给出总结回答，不要再调用任何工具。",
        })
        response = self.llm_client.chat.completions.create(
            model=self.model,
            messages=self.messages,
        )
        reply = response.choices[0].message.content or "抱歉，处理过程较复杂，请尝试简化问题。"
        self.messages.append({"role": "assistant", "content": reply})
        return reply

    def reset(self):
        """重置对话历史"""
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    # ==================== 工具执行 ====================

    def _execute_tool(self, name: str, args: dict) -> str:
        """执行工具并返回字符串结果"""
        try:
            if name == "explore_city":
                return self._tool_explore_city(args["city"])
            elif name == "search_knowledge":
                return self._tool_search_knowledge(args["question"])
            elif name == "plan_trip":
                return self._tool_plan_trip(
                    args["cities"], args["total_days"], args["start_date"],
                )
            elif name == "search_places":
                return self._tool_search_places(
                    args["keyword"], args.get("city"),
                )
            elif name == "get_city_overview":
                return self._tool_get_city_overview(args.get("city"))
            elif name == "calc_distance":
                return self._tool_calc_distance(
                    args["place_a"], args["place_b"], args["city"],
                )
            else:
                return f"未知工具: {name}"
        except Exception as e:
            logger.error(f"工具执行失败 [{name}]: {e}")
            return f"工具执行出错: {e}"

    def _tool_explore_city(self, city: str) -> str:
        result = self.travel_agent.explore(city)
        return (
            f"已完成 {city} 的探索！\n"
            f"美食: {len(result.food_places)} 个\n"
            f"景点: {len(result.attraction_places)} 个\n"
            f"住宿: {len(result.hotel_places)} 个\n"
            f"代表地点: {', '.join(p.name for p in result.places[:8])}"
        )

    def _tool_search_knowledge(self, question: str) -> str:
        resp = self.travel_agent.chat(question)
        return resp.answer

    def _tool_plan_trip(self, cities: list, total_days: int,
                        start_date: str) -> str:
        itinerary = self.travel_agent.plan_trip(cities, total_days, start_date)
        lines = [f"行程: {'→'.join(itinerary.cities)} | {itinerary.total_days}天"]
        if itinerary.summary:
            lines.append(f"概要: {itinerary.summary}")
        for day in itinerary.days:
            acts = "; ".join(
                f"{a.time_slot} {a.activity}" for a in day.activities
            )
            lines.append(f"Day{day.day_number} [{day.city}]: {acts}")
            if day.hotel:
                lines.append(f"  住宿: {day.hotel}")
        return "\n".join(lines)

    def _tool_search_places(self, keyword: str,
                            city: Optional[str] = None) -> str:
        places = self.travel_agent.db.search_places(keyword, city=city)
        if not places:
            return f"未找到与「{keyword}」相关的地点"
        lines = []
        for p in places[:10]:
            line = f"[{p.category.value}] {p.name} | {p.city}"
            if p.description:
                line += f" | {p.description[:40]}"
            lines.append(line)
        return "\n".join(lines)

    def _tool_get_city_overview(self, city: Optional[str] = None) -> str:
        if city:
            places = self.travel_agent.db.get_places_by_city(city)
            if not places:
                return f"知识库中没有 {city} 的数据，可以用 explore_city 探索"
            from collections import Counter
            cats = Counter(p.category.value for p in places)
            return (
                f"{city}: 共 {len(places)} 个地点\n"
                + "\n".join(f"  {k}: {v} 个" for k, v in cats.items())
            )
        else:
            cities = self.travel_agent.get_explored_cities()
            if not cities:
                return "知识库为空，还没有探索过任何城市"
            return f"已探索的城市: {', '.join(cities)}"

    def _tool_calc_distance(self, place_a: str, place_b: str,
                            city: str) -> str:
        places = self.travel_agent.db.get_places_by_city(city)
        pa = next((p for p in places if p.name == place_a), None)
        pb = next((p for p in places if p.name == place_b), None)
        if not pa:
            return f"在 {city} 中未找到地点: {place_a}"
        if not pb:
            return f"在 {city} 中未找到地点: {place_b}"
        dist = self.travel_agent.calc_distance(pa, pb)
        if not dist:
            return f"{place_a} 或 {place_b} 缺少坐标，无法计算距离"
        lines = [f"{place_a} → {place_b}: 直线 {dist.straight_distance_km} km"]
        if dist.driving_distance_km:
            lines.append(
                f"驾车: {dist.driving_distance_km} km / {dist.driving_duration_min} 分钟"
            )
        if dist.walking_distance_km:
            lines.append(
                f"步行: {dist.walking_distance_km} km / {dist.walking_duration_min} 分钟"
            )
        return "\n".join(lines)