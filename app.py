"""旅游探索 Agent - Streamlit Web 界面"""
import sys
import os
import logging

# 确保项目根目录在 path 中
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st
from streamlit_folium import st_folium
from travel.agent.travel_agent import TravelAgent
from travel.models.schemas import PlaceInfo, Category
from travel.utils.distance import calculate_distance

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# ========== 页面配置 ==========
st.set_page_config(
    page_title="旅游探索 Agent",
    page_icon="🌏",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ========== 样式 ==========
st.markdown("""
<style>
    .main-header {
        font-size: 2.2rem; font-weight: bold;
        background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
        -webkit-background-clip: text; -webkit-text-fill-color: transparent;
        margin-bottom: 0.5rem;
    }
    .place-card {
        border: 1px solid #e0e0e0; border-radius: 12px; padding: 16px;
        margin-bottom: 12px; background: white;
        box-shadow: 0 2px 4px rgba(0,0,0,0.05);
        transition: transform 0.2s;
    }
    .place-card:hover { transform: translateY(-2px); box-shadow: 0 4px 12px rgba(0,0,0,0.1); }
    .category-badge {
        display: inline-block; padding: 2px 10px; border-radius: 12px;
        color: white; font-size: 12px; font-weight: bold;
    }
    .food-badge { background: #ff9800; }
    .attraction-badge { background: #4caf50; }
    .hotel-badge { background: #2196f3; }
</style>
""", unsafe_allow_html=True)


def main():
    # ========== 标题 ==========
    st.markdown('<div class="main-header">🌏 旅游探索 Agent</div>', unsafe_allow_html=True)
    st.markdown("输入一个城市名，AI 自动帮你找好吃的、好玩的、住哪方便，全部标记在地图上！")

    # ========== 侧边栏 ==========
    with st.sidebar:
        st.header("⚙️ 设置")
        city = st.text_input("🏙️ 输入目的地城市", placeholder="例如：成都、大理、厦门")
        use_xhs = st.checkbox("🔴 启用小红书爬虫", value=False,
                               help="需要安装 Playwright，且可能受反爬限制")
        explore_btn = st.button("🔍 开始探索", type="primary", use_container_width=True)

        st.divider()
        st.markdown("### 📋 筛选")
        show_food = st.checkbox("🍜 美食", value=True)
        show_attraction = st.checkbox("🏛️ 景点", value=True)
        show_hotel = st.checkbox("🏨 住宿", value=True)

    # ========== Session State 初始化 ==========
    if "explore_result" not in st.session_state:
        st.session_state.explore_result = None

    # ========== 探索逻辑 ==========
    if explore_btn and city:
        with st.spinner(f"正在探索 {city}，请稍候..."):
            progress_bar = st.progress(0)
            status_text = st.empty()

            def on_progress(msg: str, pct: float):
                progress_bar.progress(min(pct, 1.0))
                status_text.text(msg)

            try:
                agent = TravelAgent(progress_callback=on_progress)
                result = agent.explore(city, use_xhs=use_xhs)
                st.session_state.explore_result = result
                progress_bar.progress(1.0)
                status_text.text("探索完成！")
                st.success(
                    f"找到 {len(result.places)} 个推荐地点: "
                    f"美食 {len(result.food_places)} | "
                    f"景点 {len(result.attraction_places)} | "
                    f"住宿 {len(result.hotel_places)}"
                )
            except Exception as e:
                st.error(f"探索出错: {e}")
                logging.exception("探索出错")

    # ========== 展示结果 ==========
    result = st.session_state.explore_result
    if result is None:
        st.info("👆 在左侧输入城市名并点击「开始探索」")
        return

    # 筛选
    filtered = []
    for p in result.places:
        if p.category == Category.FOOD and show_food:
            filtered.append(p)
        elif p.category == Category.ATTRACTION and show_attraction:
            filtered.append(p)
        elif p.category == Category.HOTEL and show_hotel:
            filtered.append(p)

    # ========== 地图展示 ==========
    st.markdown(f"### 🗺️ {result.city} 探索地图")
    from travel.map_renderer.map_builder import MapBuilder
    map_builder = MapBuilder()
    travel_map = map_builder.build_map(filtered, result.city)
    st_folium(travel_map, width=None, height=550, returned_objects=[])

    # ========== 距离计算 ==========
    geocoded = [p for p in filtered if p.latitude and p.longitude]
    if len(geocoded) >= 2:
        st.markdown("### 📏 距离计算")
        col1, col2, col3 = st.columns([2, 2, 1])
        place_names = [p.name for p in geocoded]
        with col1:
            from_name = st.selectbox("从", place_names, key="from_place")
        with col2:
            to_name = st.selectbox("到", place_names, index=min(1, len(place_names) - 1), key="to_place")
        with col3:
            calc_btn = st.button("计算距离", use_container_width=True)

        if calc_btn and from_name != to_name:
            place_a = next(p for p in geocoded if p.name == from_name)
            place_b = next(p for p in geocoded if p.name == to_name)
            dist = calculate_distance(place_a, place_b)
            if dist:
                cols = st.columns(3)
                with cols[0]:
                    st.metric("📐 直线距离", f"{dist.straight_distance_km} km")
                with cols[1]:
                    if dist.driving_distance_km:
                        st.metric("🚗 驾车", f"{dist.driving_distance_km} km / {dist.driving_duration_min} min")
                    else:
                        st.metric("🚗 驾车", "未计算")
                with cols[2]:
                    if dist.walking_distance_km:
                        st.metric("🚶 步行", f"{dist.walking_distance_km} km / {dist.walking_duration_min} min")
                    else:
                        st.metric("🚶 步行", "未计算")

    # ========== 推荐列表 ==========
    st.markdown("### 📋 推荐列表")
    tab_food, tab_attraction, tab_hotel = st.tabs(["🍜 美食", "🏛️ 景点", "🏨 住宿"])

    def render_place_list(places: list[PlaceInfo], badge_class: str):
        if not places:
            st.info("暂无推荐")
            return
        for p in places:
            with st.container():
                cols = st.columns([3, 1])
                with cols[0]:
                    coord_text = f"📍 {p.address}" if p.address else ""
                    rating_text = f" | ⭐ {p.rating}" if p.rating else ""
                    price_text = f" | 💰 {p.price_range}" if p.price_range else ""
                    tags_text = " ".join(f"`{t}`" for t in p.tags[:4]) if p.tags else ""

                    st.markdown(f"**{p.name}** {rating_text}{price_text}")
                    if coord_text:
                        st.caption(coord_text)
                    if p.description:
                        st.text(p.description[:100])
                    if tags_text:
                        st.markdown(tags_text)

                with cols[1]:
                    if p.source_url:
                        st.link_button(
                            f"🔗 {p.source_platform or '查看原文'}",
                            p.source_url,
                            use_container_width=True,
                        )

                st.divider()

    with tab_food:
        food_places = [p for p in filtered if p.category == Category.FOOD]
        render_place_list(food_places, "food-badge")

    with tab_attraction:
        attr_places = [p for p in filtered if p.category == Category.ATTRACTION]
        render_place_list(attr_places, "attraction-badge")

    with tab_hotel:
        hotel_places = [p for p in filtered if p.category == Category.HOTEL]
        render_place_list(hotel_places, "hotel-badge")


if __name__ == "__main__":
    main()