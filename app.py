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
from datetime import date, timedelta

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


def get_agent() -> TravelAgent:
    """获取全局 Agent 实例 (缓存)"""
    if "agent" not in st.session_state:
        st.session_state.agent = TravelAgent()
    return st.session_state.agent


def main():
    # ========== 标题 ==========
    st.markdown('<div class="main-header">🌏 旅游探索 Agent</div>', unsafe_allow_html=True)
    st.markdown("输入一个城市名，AI 自动帮你找好吃的、好玩的、住哪方便，全部标记在地图上！")

    agent = get_agent()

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

        # ---------- 历史记录 ----------
        st.divider()
        st.markdown("### 📚 历史记录")
        explored_cities = agent.get_explored_cities()
        if explored_cities:
            selected_history = st.selectbox(
                "快速加载已探索城市", ["-- 选择 --"] + explored_cities
            )
            load_btn = st.button("📂 加载历史数据", use_container_width=True)
        else:
            st.caption("暂无历史记录，先探索一个城市吧")
            selected_history = None
            load_btn = False

    # ========== Session State 初始化 ==========
    if "explore_result" not in st.session_state:
        st.session_state.explore_result = None
    if "chat_messages" not in st.session_state:
        st.session_state.chat_messages = []

    # ========== 加载历史数据 ==========
    if load_btn and selected_history and selected_history != "-- 选择 --":
        with st.spinner(f"正在加载 {selected_history} 的历史数据..."):
            result = agent.load_city_from_db(selected_history)
            if result:
                st.session_state.explore_result = result
                st.success(f"已从数据库加载 {selected_history}: {len(result.places)} 个地点")
            else:
                st.warning("未找到历史数据")

    # ========== 探索逻辑 ==========
    if explore_btn and city:
        with st.spinner(f"正在探索 {city}，请稍候..."):
            progress_bar = st.progress(0)
            status_text = st.empty()

            def on_progress(msg: str, pct: float):
                progress_bar.progress(min(pct, 1.0))
                status_text.text(msg)

            try:
                agent_with_cb = TravelAgent(progress_callback=on_progress)
                result = agent_with_cb.explore(city, use_xhs=use_xhs)
                st.session_state.explore_result = result
                # 更新全局 agent 的数据库引用
                st.session_state.agent = agent_with_cb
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

    # ========== 主内容区 — Tab 切换 ==========
    tab_map, tab_plan, tab_chat, tab_list = st.tabs(["🗺️ 地图探索", "📅 行程规划", "💬 智能问答", "📋 推荐列表"])

    result = st.session_state.explore_result

    # ==================== Tab 1: 地图 ====================
    with tab_map:
        if result is None:
            st.info("👆 在左侧输入城市名并点击「开始探索」，或从历史记录加载")
        else:
            # 筛选
            filtered = _filter_places(result.places, show_food, show_attraction, show_hotel)

            st.markdown(f"### 🗺️ {result.city} 探索地图")
            from travel.map_renderer.map_builder import MapBuilder
            map_builder = MapBuilder()
            travel_map = map_builder.build_map(filtered, result.city)
            st_folium(travel_map, width=None, height=550, returned_objects=[])

            # 距离计算
            _render_distance_panel(filtered)

            # 用户评分
            if result.trace_id:
                _render_feedback(result.trace_id, "explore")

    # ==================== Tab 2: 行程规划 ====================
    with tab_plan:
        st.markdown("### 📅 多城市行程规划")
        st.caption("输入多个城市、总天数和出发日期，AI 自动生成详细行程表")

        # 初始化 session state
        if "itinerary" not in st.session_state:
            st.session_state.itinerary = None

        # 输入区
        col_cities, col_days, col_date = st.columns([3, 1, 1])
        with col_cities:
            cities_input = st.text_input(
                "🏙️ 城市列表（逗号分隔）",
                placeholder="例如：上饶, 南昌, 景德镇",
                key="plan_cities",
            )
        with col_days:
            total_days = st.number_input("📆 总天数", min_value=1, max_value=30, value=5, key="plan_days")
        with col_date:
            start_date = st.date_input("🗓️ 出发日期", value=date.today() + timedelta(days=7), key="plan_date")

        plan_btn = st.button("🗓️ 生成行程规划", type="primary", use_container_width=True)

        if plan_btn and cities_input:
            cities_list = [c.strip() for c in cities_input.replace("，", ",").split(",") if c.strip()]
            if not cities_list:
                st.warning("请输入至少一个城市")
            elif total_days < len(cities_list):
                st.warning(f"总天数 ({total_days}) 不能少于城市数 ({len(cities_list)})")
            else:
                status_box = st.empty()
                progress_bar = st.progress(0)
                step_count = {"n": 0, "total": len(cities_list) + 1}

                def on_plan_progress(msg: str):
                    step_count["n"] += 1
                    pct = min(step_count["n"] / (step_count["total"] + 1), 0.95)
                    progress_bar.progress(pct)
                    status_box.info(msg)

                try:
                    itinerary = agent.plan_trip(
                        cities=cities_list,
                        total_days=int(total_days),
                        start_date=start_date.strftime("%Y-%m-%d"),
                        progress_callback=on_plan_progress,
                    )
                    st.session_state.itinerary = itinerary
                    progress_bar.progress(1.0)
                    status_box.success("行程规划生成完成！")
                except Exception as e:
                    st.error(f"行程规划出错: {e}")
                    logging.exception("行程规划出错")

        # 渲染行程结果
        itinerary = st.session_state.itinerary
        if itinerary:
            st.divider()
            # 概览
            st.markdown(f"**🧭 路线:** {'→'.join(itinerary.cities)} | **总天数:** {itinerary.total_days}天 | **出发:** {itinerary.start_date}")
            allocation_text = " / ".join(f"{c} {d}天" for c, d in itinerary.city_days.items())
            st.markdown(f"**📊 天数分配:** {allocation_text}")
            if itinerary.summary:
                st.info(f"💡 {itinerary.summary}")

            st.divider()

            # 每日行程
            for day in itinerary.days:
                with st.expander(f"**Day {day.day_number}** — {day.date} — 📍 {day.city}", expanded=(day.day_number <= 2)):
                    if day.activities:
                        for act in day.activities:
                            icon = {"景点": "🏛️", "美食": "🍜", "住宿": "🏨", "交通": "🚗"}.get(act.category, "📌")
                            st.markdown(f"**{act.time_slot}** {icon} {act.activity}")
                            if act.place_name:
                                st.caption(f"  📍 {act.place_name}")
                    else:
                        st.caption("暂无详细活动安排")
                    if day.hotel:
                        st.markdown(f"🏨 **住宿推荐:** {day.hotel}")
                    if day.notes:
                        st.caption(f"📝 {day.notes}")

            # 行程规划评分
            if itinerary.trace_id:
                _render_feedback(itinerary.trace_id, "plan")

    # ==================== Tab 3: 智能问答 ====================
    with tab_chat:
        st.markdown("### 💬 智能问答 (RAG)")
        st.caption("基于已探索的数据，用自然语言提问，如：\"成都有什么适合带小孩的地方？\"")

        # 聊天历史
        for msg in st.session_state.chat_messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

        # 用户输入
        user_question = st.chat_input("输入你的旅游问题...")
        if user_question:
            # 显示用户消息
            st.session_state.chat_messages.append({"role": "user", "content": user_question})
            with st.chat_message("user"):
                st.markdown(user_question)

            # RAG 回答
            with st.chat_message("assistant"):
                with st.spinner("正在检索和思考..."):
                    try:
                        rag_resp = agent.chat(user_question)
                        st.markdown(rag_resp.answer)
                        st.session_state.chat_messages.append(
                            {"role": "assistant", "content": rag_resp.answer}
                        )
                        # 显示引用来源
                        if rag_resp.source_places:
                            with st.expander(f"📎 参考了 {len(rag_resp.source_places)} 个地点"):
                                for sp in rag_resp.source_places:
                                    st.caption(f"• [{sp.category.value}] {sp.name} - {sp.address}")
                        # 保存 trace_id 用于评分
                        if rag_resp.trace_id:
                            st.session_state["last_rag_trace_id"] = rag_resp.trace_id
                    except Exception as e:
                        err_msg = f"问答出错: {e}"
                        st.error(err_msg)
                        st.session_state.chat_messages.append(
                            {"role": "assistant", "content": err_msg}
                        )

        # RAG 问答评分
        if st.session_state.get("last_rag_trace_id"):
            _render_feedback(st.session_state["last_rag_trace_id"], "rag")

    # ==================== Tab 4: 推荐列表 ====================
    with tab_list:
        if result is None:
            st.info("👆 先探索一个城市")
        else:
            filtered = _filter_places(result.places, show_food, show_attraction, show_hotel)
            st.markdown("### 📋 推荐列表")
            sub_food, sub_attr, sub_hotel = st.tabs(["🍜 美食", "🏛️ 景点", "🏨 住宿"])

            with sub_food:
                _render_place_list([p for p in filtered if p.category == Category.FOOD])
            with sub_attr:
                _render_place_list([p for p in filtered if p.category == Category.ATTRACTION])
            with sub_hotel:
                _render_place_list([p for p in filtered if p.category == Category.HOTEL])


# ==================== 辅助函数 ====================

def _render_feedback(trace_id: int, key_prefix: str):
    """渲染用户反馈评分组件"""
    if trace_id is None:
        return
    feedback_key = f"feedback_{key_prefix}_{trace_id}"
    if feedback_key in st.session_state and st.session_state[feedback_key]:
        st.success(f"已提交评分，感谢反馈！")
        return
    st.markdown("---")
    st.markdown("**请为本次结果打分** (用于优化 Agent)")
    col_stars, col_text, col_btn = st.columns([1, 2, 1])
    with col_stars:
        rating = st.select_slider(
            "评分", options=[1, 2, 3, 4, 5], value=4,
            format_func=lambda x: "⭐" * x,
            key=f"rating_{key_prefix}_{trace_id}",
        )
    with col_text:
        feedback_text = st.text_input(
            "反馈意见（可选）", placeholder="哪里做得好？哪里需要改进？",
            key=f"fb_text_{key_prefix}_{trace_id}",
        )
    with col_btn:
        st.write("")  # 对齐
        if st.button("提交评分", key=f"fb_btn_{key_prefix}_{trace_id}", use_container_width=True):
            agent = get_agent()
            agent.db.update_trace_rating(trace_id, rating, feedback_text)
            st.session_state[feedback_key] = True
            st.rerun()


def _filter_places(places: list[PlaceInfo], food: bool, attr: bool, hotel: bool) -> list[PlaceInfo]:
    filtered = []
    for p in places:
        if p.category == Category.FOOD and food:
            filtered.append(p)
        elif p.category == Category.ATTRACTION and attr:
            filtered.append(p)
        elif p.category == Category.HOTEL and hotel:
            filtered.append(p)
    return filtered


def _render_distance_panel(filtered: list[PlaceInfo]):
    geocoded = [p for p in filtered if p.latitude and p.longitude]
    if len(geocoded) < 2:
        return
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


def _render_place_list(places: list[PlaceInfo]):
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


if __name__ == "__main__":
    main()