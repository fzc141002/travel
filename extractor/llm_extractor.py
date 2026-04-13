"""LLM 结构化信息提取器 - 使用 GLM/DeepSeek 从原始搜索结果中提取地点信息"""
import json
import logging
from typing import Optional
from zhipuai import ZhipuAI
from travel.config import Config
from travel.models.schemas import RawSearchResult, PlaceInfo, Category

logger = logging.getLogger(__name__)

EXTRACTION_PROMPT = """你是一个旅游信息提取助手。请从以下搜索结果中提取具体的地点信息。

城市: {city}
搜索分类: {category_cn}

搜索结果列表:
{search_results_text}

请从上述内容中提取所有可识别的具体地点（餐厅、景点、酒店等），以JSON数组格式返回。
每个地点包含以下字段:
- name: 地点名称（必填）
- category: 分类，只能是 "美食"、"景点"、"住宿" 之一（必填）
- address: 详细地址，尽可能包含城市+区+路+门牌号（如不确定可以写 "{city}" + 大致位置）
- description: 推荐理由，简短一句话
- rating: 评分（0-5，如无法判断写 null）
- tags: 标签数组，如 ["小吃", "网红", "老字号"]
- price_range: 价格区间，如 "人均50-80元"（如无法判断写 null）

要求:
1. 只提取有明确名称的具体地点，不要提取泛泛的描述
2. 每条搜索结果可能包含多个地点，请全部提取
3. 地址尽量详细，至少包含城市名
4. 如果搜索结果信息不足，可以根据你的知识补充地址信息
5. 返回纯JSON数组，不要包含其他文字

返回格式示例:
[
  {{
    "name": "张老二凉粉",
    "category": "美食",
    "address": "{city}锦江区春熙路XX号",
    "description": "当地人推荐的老字号，凉粉Q弹爽滑",
    "rating": 4.5,
    "tags": ["小吃", "老字号"],
    "price_range": "人均15-30元"
  }}
]
"""

CATEGORY_CN_MAP = {
    "food": "美食",
    "attraction": "景点",
    "hotel": "住宿",
}


class LLMExtractor:
    """使用 LLM 从原始搜索结果中提取结构化地点信息"""

    def __init__(self):
        self.config = Config()
        self.client = ZhipuAI(api_key=self.config.GLM_API_KEY)
        self.model = self.config.LLM_MODEL

    def extract_places(
        self, city: str, category: str, raw_results: list[RawSearchResult]
    ) -> list[PlaceInfo]:
        """
        从原始搜索结果中提取结构化地点信息
        Args:
            city: 城市名
            category: 分类 (food/attraction/hotel)
            raw_results: 原始搜索结果列表
        Returns:
            结构化的地点信息列表
        """
        if not raw_results:
            return []

        category_cn = CATEGORY_CN_MAP.get(category, "旅游")

        # 构造搜索结果文本
        search_text_parts = []
        for i, r in enumerate(raw_results, 1):
            part = f"[{i}] 标题: {r.title}\n    摘要: {r.snippet}\n    来源: {r.platform} ({r.url})"
            if r.full_content:
                part += f"\n    正文: {r.full_content[:500]}"
            search_text_parts.append(part)

        search_results_text = "\n\n".join(search_text_parts)

        prompt = EXTRACTION_PROMPT.format(
            city=city,
            category_cn=category_cn,
            search_results_text=search_results_text,
        )

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "你是一个专业的旅游信息结构化提取助手，只返回JSON数据。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=4096,
            )

            content = response.choices[0].message.content.strip()
            places = self._parse_llm_response(content, city, category, raw_results)
            logger.info(f"LLM 从 {len(raw_results)} 条搜索结果中提取出 {len(places)} 个地点")
            return places

        except Exception as e:
            logger.error(f"LLM 提取失败: {e}")
            return []

    def _parse_llm_response(
        self, content: str, city: str, category: str, raw_results: list[RawSearchResult]
    ) -> list[PlaceInfo]:
        """解析 LLM 返回的 JSON"""
        # 清理可能的 markdown 代码块包裹
        if content.startswith("```"):
            content = content.split("\n", 1)[1] if "\n" in content else content[3:]
        if content.endswith("```"):
            content = content[:-3]
        content = content.strip()

        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            # 尝试找到 JSON 数组
            start = content.find("[")
            end = content.rfind("]") + 1
            if start >= 0 and end > start:
                try:
                    data = json.loads(content[start:end])
                except json.JSONDecodeError:
                    logger.error(f"无法解析 LLM 返回的 JSON: {content[:200]}")
                    return []
            else:
                logger.error(f"LLM 返回内容中找不到 JSON 数组: {content[:200]}")
                return []

        places = []
        category_enum = {"美食": Category.FOOD, "景点": Category.ATTRACTION, "住宿": Category.HOTEL}

        # 构建 URL 映射，尽量为提取出的地点匹配原始链接
        source_urls = {r.title: (r.url, r.platform, r.image_urls) for r in raw_results}

        for item in data:
            try:
                cat_str = item.get("category", CATEGORY_CN_MAP.get(category, "美食"))
                cat_enum = category_enum.get(cat_str, Category.FOOD)

                # 尝试匹配原始链接
                source_url = ""
                source_platform = ""
                image_url = None
                for title, (url, platform, imgs) in source_urls.items():
                    if item.get("name", "") in title or title in item.get("name", ""):
                        source_url = url
                        source_platform = platform
                        image_url = imgs[0] if imgs else None
                        break

                # 如果没匹配到，使用第一条结果的链接
                if not source_url and raw_results:
                    source_url = raw_results[0].url
                    source_platform = raw_results[0].platform

                place = PlaceInfo(
                    name=item["name"],
                    category=cat_enum,
                    address=item.get("address", city),
                    city=city,
                    description=item.get("description", ""),
                    rating=item.get("rating"),
                    image_url=image_url,
                    source_url=source_url,
                    source_platform=source_platform,
                    tags=item.get("tags", []),
                    price_range=item.get("price_range"),
                )
                places.append(place)
            except Exception as e:
                logger.debug(f"解析地点失败: {e}, item={item}")
                continue

        return places