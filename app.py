"""
校園揪一下 — 雲端揪團平台
Streamlit 前端 + Google Apps Script API + Google 試算表
"""
import html
import math
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import folium
import requests
import streamlit as st
from streamlit_folium import st_folium
from streamlit_geolocation import streamlit_geolocation

# ================== 主題設定（改這裡就能換主題） ==================
APP_TITLE = "校園揪一下"
APP_ICON = "🎒"
APP_SUBTITLE = "讀書、打球、共乘、面交、吃宵夜 —— 找附近的同學一起來！"

CATEGORIES = [
    "📚 讀書會／專題討論",
    "🏀 球類約戰",
    "🚗 共乘／拼車",
    "♻️ 二手物交換面交",
    "🍜 揪吃飯／宵夜",
]

# 地圖初始中心點：靜宜大學（台中市沙鹿區）
MAP_START = (24.22694, 120.58000)
MAP_ZOOM = 17
TZ = ZoneInfo("Asia/Taipei")

st.set_page_config(page_title=APP_TITLE, page_icon=APP_ICON, layout="wide")


# ================== 讀取 Secrets ==================
def load_secrets():
    try:
        return (str(st.secrets["GAS_WEB_APP_URL"]).strip(),
                str(st.secrets["GAS_API_TOKEN"]).strip())
    except Exception:
        return "", ""


GAS_URL, GAS_TOKEN = load_secrets()
if not GAS_URL or not GAS_TOKEN:
    st.error("尚未設定 GAS_WEB_APP_URL / GAS_API_TOKEN。\n\n"
             "本機請建立 `.streamlit/secrets.toml`；"
             "Streamlit Cloud 請到 App settings → Secrets 貼上。")
    st.stop()


# ================== GAS API ==================
class ApiError(Exception):
    pass


def _parse(resp):
    try:
        data = resp.json()
    except ValueError:
        raise ApiError("GAS 沒有回傳 JSON。請確認部署的「誰可以存取」設為「所有人」，"
                       "且網址是 /exec 結尾。")
    if data.get("status") != "ok":
        raise ApiError(data.get("message", "未知錯誤"))
    return data.get("data")


def api_get(action, **params):
    try:
        resp = requests.get(GAS_URL, params={"action": action, "token": GAS_TOKEN, **params},
                            timeout=20)
    except requests.RequestException as e:
        # 不印出例外內容，避免網址與 token 出現在畫面上
        raise ApiError(f"連線 GAS 失敗（{type(e).__name__}），請稍後再試")
    return _parse(resp)


def api_post(action, payload):
    try:
        resp = requests.post(GAS_URL, json={"action": action, "token": GAS_TOKEN, **payload},
                             timeout=20)
    except requests.RequestException as e:
        raise ApiError(f"連線 GAS 失敗（{type(e).__name__}），請稍後再試")
    return _parse(resp)


@st.cache_data(ttl=30, show_spinner=False)
def fetch_events():
    return api_get("listEvents") or []


@st.cache_data(ttl=30, show_spinner=False)
def fetch_joins():
    return api_get("listJoins") or []


def refresh_data():
    fetch_events.clear()
    fetch_joins.clear()


# ================== 工具函式 ==================
def haversine_km(lat1, lng1, lat2, lng2):
    """Haversine 公式：兩點經緯度的球面直線距離（公里）"""
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlmb = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def to_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_start(s):
    try:
        return datetime.strptime(str(s).strip(), "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    except ValueError:
        return None


def gmaps_url(dest_lat, dest_lng, orig_lat=None, orig_lng=None):
    url = f"https://www.google.com/maps/dir/?api=1&destination={dest_lat},{dest_lng}"
    if orig_lat is not None and orig_lng is not None:
        url += f"&origin={orig_lat},{orig_lng}"
    return url


def now_tw():
    return datetime.now(TZ)


# ================== 側邊欄：出發位置 ==================
with st.sidebar:
    st.header("📍 我的出發位置")
    loc_mode = st.radio("定位方式", ["瀏覽器目前位置", "手動輸入座標"], key="loc_mode")

    if loc_mode == "瀏覽器目前位置":
        st.caption("按下方按鈕，並在瀏覽器跳出的視窗按「允許」。")
        geo = streamlit_geolocation()
        if geo and geo.get("latitude") is not None and geo.get("longitude") is not None:
            st.session_state.browser_loc = (float(geo["latitude"]), float(geo["longitude"]))
        if "browser_loc" in st.session_state:
            user_lat, user_lng = st.session_state.browser_loc
            st.success(f"已取得定位：{user_lat:.5f}, {user_lng:.5f}")
        else:
            user_lat, user_lng = MAP_START
            st.warning("尚未取得定位，暫時以地圖中心點計算距離。"
                       "若無法授權，請改用「手動輸入座標」。")
    else:
        base = st.session_state.get("browser_loc", MAP_START)
        user_lat = st.number_input("緯度", min_value=-90.0, max_value=90.0,
                                   value=float(base[0]), format="%.6f", key="manual_lat")
        user_lng = st.number_input("經度", min_value=-180.0, max_value=180.0,
                                   value=float(base[1]), format="%.6f", key="manual_lng")

    st.divider()
    if st.button("🔄 重新整理活動", use_container_width=True):
        refresh_data()
        st.rerun()
    st.caption("☁️ 資料來源：Google 試算表（雲端模式）")


# ================== 標題與提示訊息 ==================
st.title(f"{APP_ICON} {APP_TITLE}")
st.caption(APP_SUBTITLE)

# 固定佔一個位置，避免訊息出現/消失時版面位移，導致展開區被收起
flash_box = st.empty()
if "flash" in st.session_state:
    flash_box.success(st.session_state.pop("flash"))

# ================== 讀取資料 ==================
try:
    raw_events = fetch_events()
    raw_joins = fetch_joins()
except ApiError as e:
    st.error(f"讀取活動失敗：{e}")
    st.stop()

joins_by_event = {}
for j in raw_joins:
    joins_by_event.setdefault(j.get("event_id"), []).append(j.get("nickname", ""))

now = now_tw()
events = []
for ev in raw_events:
    lat, lng = to_float(ev.get("lat")), to_float(ev.get("lng"))
    if lat is None or lng is None:
        continue
    try:
        capacity = int(ev.get("capacity", 0))
    except ValueError:
        capacity = 0
    names = joins_by_event.get(ev.get("event_id"), [])
    start_dt = parse_start(ev.get("start_time"))
    events.append({
        **ev,
        "lat": lat,
        "lng": lng,
        "capacity": capacity,
        "joined": names,
        "full": len(names) >= capacity,
        "past": bool(start_dt and start_dt < now),
        "distance": haversine_km(user_lat, user_lng, lat, lng),
    })


# ================== 報名處理 ==================
def join_error(ev, msg):
    """報名失敗：記下訊息後重新整理，讓該活動的展開區保持打開並顯示錯誤"""
    st.session_state.join_msg = (ev["event_id"], msg)
    st.toast(f"❌ {msg}")
    st.rerun()


def handle_join(ev, nickname):
    nick = nickname.strip()
    if not nick:
        join_error(ev, "請輸入暱稱")
    if nick.lower() == str(ev.get("host", "")).strip().lower():
        join_error(ev, "你是主揪，不用報名自己的團喔")
    if nick.lower() in [n.strip().lower() for n in ev["joined"]]:
        join_error(ev, f"暱稱「{nick}」已經報名過這個活動了")
    if len(ev["joined"]) >= ev["capacity"]:
        join_error(ev, "名額已滿，無法報名")
    try:
        api_post("joinEvent", {"event_id": ev["event_id"], "nickname": nick})
    except ApiError as e:
        # GAS 端的第二道檢查（例如剛好被別人搶走最後一個名額）
        refresh_data()
        join_error(ev, f"報名失敗：{e}")
    refresh_data()
    st.session_state.flash = f"✅ {nick} 成功報名「{ev['title']}」！"
    st.rerun()


def render_card(ev):
    n, cap = len(ev["joined"]), ev["capacity"]
    with st.container(border=True):
        st.markdown(f"#### {ev['title']}")
        st.markdown(f"**{ev.get('category', '')}**　🕒 {ev.get('start_time', '')}　"
                    f"👤 主揪：{ev.get('host', '')}")
        st.markdown(f"📍 {ev.get('place_name', '')}　📏 直線距離 **{ev['distance']:.2f} 公里**")
        status = "　🈵 已額滿" if ev["full"] else ""
        status += "　⌛ 已結束" if ev["past"] else ""
        st.progress(min(n / cap, 1.0) if cap else 1.0, text=f"已報名 {n}/{cap} 人{status}")
        if ev.get("note"):
            st.caption(f"📝 {ev['note']}")
        st.link_button("🧭 Google Maps 導航",
                       gmaps_url(ev["lat"], ev["lng"], user_lat, user_lng))

        msg = None
        pending = st.session_state.get("join_msg")
        if pending and pending[0] == ev["event_id"]:
            msg = st.session_state.pop("join_msg")[1]

        with st.expander(f"👥 報名名單（{n} 人）／我要報名", expanded=msg is not None):
            if msg:
                st.error(msg)
            if ev["joined"]:
                st.write("、".join(ev["joined"]))
            else:
                st.caption("還沒有人報名，快來搶頭香！")

            if ev["past"]:
                st.info("活動已結束，無法報名")
            elif ev["full"]:
                st.warning("名額已滿")
            else:
                with st.form(key=f"join_{ev['event_id']}", clear_on_submit=True):
                    nick = st.text_input("你的暱稱", max_chars=20, placeholder="例：小明")
                    if st.form_submit_button("🙋 我要報名"):
                        handle_join(ev, nick)


# ================== 分頁 ==================
if st.session_state.pop("go_find", False):
    st.session_state.page = "🔍 找活動"

# 用 radio 當分頁：重新執行（例如點地圖）後仍會停在同一頁
page = st.radio("頁面", ["🔍 找活動", "➕ 我要開團"], horizontal=True,
                label_visibility="collapsed", key="page")
st.divider()

# ---------- 找活動 ----------
if page == "🔍 找活動":
    f1, f2, f3 = st.columns([2, 3, 1.3])
    max_km = f1.slider("距離篩選（公里內）", 0.5, 30.0, 5.0, 0.5)
    chosen_cats = f2.multiselect("活動類別", CATEGORIES, default=CATEGORIES)
    show_past = f3.checkbox("顯示已結束", value=False)

    filtered = [
        ev for ev in events
        if ev["distance"] <= max_km
        and (ev.get("category") in chosen_cats or not chosen_cats)
        and (show_past or not ev["past"])
    ]
    filtered.sort(key=lambda e: e["distance"])

    col_list, col_map = st.columns([3, 2], gap="large")
    with col_list:
        st.subheader(f"活動清單（{len(filtered)} 筆）")
        if not filtered:
            st.info("這個範圍內沒有活動，試著把距離滑桿拉大，或到「我要開團」建立一個！")
        for ev in filtered:
            render_card(ev)

    with col_map:
        st.subheader("活動地圖")
        overview = folium.Map(location=[user_lat, user_lng], zoom_start=14)
        folium.Marker([user_lat, user_lng], tooltip="我的位置",
                      icon=folium.Icon(color="red", icon="user", prefix="fa")).add_to(overview)
        folium.Circle([user_lat, user_lng], radius=max_km * 1000,
                      color="#e4572e", fill=True, fill_opacity=0.05).add_to(overview)
        for ev in filtered:
            popup = (f"<b>{html.escape(ev['title'])}</b><br>"
                     f"{html.escape(ev.get('place_name', ''))}<br>"
                     f"{len(ev['joined'])}/{ev['capacity']} 人・{ev['distance']:.2f} km")
            folium.Marker([ev["lat"], ev["lng"]], tooltip=ev["title"],
                          popup=folium.Popup(popup, max_width=250),
                          icon=folium.Icon(color="gray" if ev["full"] else "blue",
                                           icon="users", prefix="fa")).add_to(overview)
        dlat = max_km / 111.0
        dlng = max_km / (111.0 * max(math.cos(math.radians(user_lat)), 0.01))
        overview.fit_bounds([[user_lat - dlat, user_lng - dlng], [user_lat + dlat, user_lng + dlng]])
        st_folium(overview, height=520, use_container_width=True,
                  returned_objects=[], key="overview_map")

# ---------- 我要開團 ----------
else:
    st.subheader("① 在地圖上點選聚會地點")
    picked = st.session_state.get("picked")

    pick_map = folium.Map(location=list(MAP_START), zoom_start=MAP_ZOOM)
    if picked:
        folium.Marker(list(picked), tooltip="聚會地點",
                      icon=folium.Icon(color="green", icon="flag", prefix="fa")).add_to(pick_map)
    out = st_folium(pick_map, height=430, use_container_width=True,
                    returned_objects=["last_clicked"], key="pick_map")
    click = (out or {}).get("last_clicked")
    if click:
        new_click = (round(click["lat"], 6), round(click["lng"], 6))
        # 只處理「新的」點擊，避免開團成功清空後又被舊的點擊帶回來
        if new_click != st.session_state.get("last_click"):
            st.session_state.last_click = new_click
            st.session_state.picked = new_click
            st.rerun()

    if picked:
        st.success(f"已選擇聚會地點座標：{picked[0]}, {picked[1]}")
    else:
        st.info("👆 請先在地圖上點一下聚會地點，才能送出開團。")

    st.subheader("② 填寫活動資訊")
    if "default_start" not in st.session_state:
        st.session_state.default_start = (now_tw() + timedelta(hours=1)).replace(
            minute=0, second=0, microsecond=0)
    default_start = st.session_state.default_start

    with st.form("create_form"):
        title = st.text_input("活動名稱 *", max_chars=40, placeholder="例：資料庫期末考讀書會")
        c1, c2 = st.columns(2)
        category = c1.selectbox("活動類別 *", CATEGORIES)
        host = c2.text_input("主揪暱稱 *", max_chars=20, placeholder="例：阿哲")
        c3, c4, c5 = st.columns(3)
        ev_date = c3.date_input("日期 *", value=default_start.date(), min_value=now_tw().date())
        ev_time = c4.time_input("時間 *", value=default_start.time(), step=900)
        capacity = c5.number_input("報名名額（不含主揪）*", min_value=1, max_value=50, value=4)
        place_name = st.text_input("地點／地標名稱 *", max_chars=40, placeholder="例：圖書館 3F 討論室")
        note = st.text_area("備註", max_chars=200, placeholder="例：請自備筆電，會一起刷考古題")
        submitted = st.form_submit_button("🚀 送出開團", type="primary")

    if submitted:
        start_dt = datetime.combine(ev_date, ev_time).replace(tzinfo=TZ)
        errors = []
        if not picked:
            errors.append("請先在地圖上點選聚會地點")
        if not title.strip():
            errors.append("請填寫活動名稱")
        if not host.strip():
            errors.append("請填寫主揪暱稱")
        if not place_name.strip():
            errors.append("請填寫地點／地標名稱")
        if start_dt <= now_tw():
            errors.append("活動時間必須在現在之後")

        if errors:
            for msg in errors:
                st.error(msg)
        else:
            try:
                api_post("createEvent", {
                    "title": title.strip(),
                    "category": category,
                    "host": host.strip(),
                    "start_time": start_dt.strftime("%Y-%m-%d %H:%M"),
                    "place_name": place_name.strip(),
                    "lat": picked[0],
                    "lng": picked[1],
                    "capacity": int(capacity),
                    "note": note.strip(),
                })
            except ApiError as e:
                st.error(f"開團失敗：{e}")
            else:
                refresh_data()
                st.session_state.pop("picked", None)
                st.session_state.pop("default_start", None)
                st.session_state.flash = f"🎉 「{title.strip()}」開團成功！"
                st.session_state.go_find = True
                st.rerun()
