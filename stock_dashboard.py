import datetime
import os
import urllib.parse
import feedparser
import pandas as pd
import streamlit as st
import yfinance as yf
from google import genai

# 1. 頁面基本設定（手機直向最佳化）
st.set_page_config(
    page_title="台股七大核心持股戰情室",
    page_icon="📈",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# 自訂 CSS：強化手機直向閱讀體驗與卡片質感
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.2rem;
        padding-bottom: 2rem;
        padding-left: 0.9rem;
        padding-right: 0.9rem;
        max-width: 600px;
    }
    .stock-card {
        background-color: #1E2129;
        border-radius: 12px;
        padding: 14px 16px;
        margin-bottom: 10px;
        border-left: 5px solid #4B5563;
    }
    .up-card { border-left-color: #EF4444; }
    .down-card { border-left-color: #10B981; }
    .flat-card { border-left-color: #9CA3AF; }
    .stock-title {
        font-size: 1.15rem;
        font-weight: 700;
        color: #F9FAFB;
    }
    .stock-price {
        font-size: 1.35rem;
        font-weight: 800;
    }
    .up-text { color: #EF4444; }
    .down-text { color: #10B981; }
    .flat-text { color: #D1D5DB; }
    .news-box {
        background-color: #161920;
        border-radius: 10px;
        padding: 12px 14px;
        margin-bottom: 10px;
        border: 1px solid #2D333F;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# 2. 七檔核心持股預設清單
DEFAULT_PORTFOLIO = [
    {"code": "8210", "name": "勤誠", "cost": 0.0, "shares": 0, "tag": "AI伺服器機殼"},
    {"code": "2374", "name": "佳能", "cost": 0.0, "shares": 0, "tag": "AI光學/機器人視覺"},
    {"code": "3032", "name": "偉訓", "cost": 71.8, "shares": 1000, "tag": "AI水冷機櫃/電源"},
    {"code": "4585", "name": "達明", "cost": 0.0, "shares": 0, "tag": "協作機器人/AI視覺"},
    {"code": "6285", "name": "啟碁", "cost": 0.0, "shares": 0, "tag": "低軌衛星/網通"},
    {"code": "2327", "name": "國巨", "cost": 0.0, "shares": 0, "tag": "AI被動元件龍頭"},
    {"code": "2395", "name": "研華", "cost": 0.0, "shares": 0, "tag": "邊緣AI/工業電腦"},
]

if "portfolio" not in st.session_state:
    st.session_state.portfolio = DEFAULT_PORTFOLIO.copy()

# 3. 數據與新聞抓取函式
@st.cache_data(ttl=180)
def fetch_stock_quote(code: str):
    """抓取台股上市/上櫃即時與近期收盤資訊"""
    for suffix in [".TW", ".TWO"]:
        ticker = f"{code}{suffix}"
        try:
            stock = yf.Ticker(ticker)
            hist = stock.history(period="5d")
            if not hist.empty and len(hist) >= 1:
                close_price = float(hist["Close"].iloc[-1])
                prev_close = (
                    float(hist["Close"].iloc[-2]) if len(hist) >= 2 else close_price
                )
                change = close_price - prev_close
                pct = (change / prev_close * 100) if prev_close != 0 else 0.0
                volume = int(hist["Volume"].iloc[-1] // 1000)  # 換算為張數
                return {
                    "ticker": ticker,
                    "price": close_price,
                    "prev_close": prev_close,
                    "change": change,
                    "pct": pct,
                    "volume": volume,
                }
        except Exception:
            continue
    return None


@st.cache_data(ttl=600)
def fetch_stock_news(code: str, name: str, max_items: int = 4):
    """透過 Google News RSS 抓取個股最新財經與產業動態"""
    query = urllib.parse.quote(f"{name} {code} 財經 OR 營收 OR 法說 OR 重訊")
    rss_url = f"https://news.google.com/rss/search?q={query}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    feed = feedparser.parse(rss_url)
    items = []
    for entry in feed.entries[:max_items]:
        items.append(
            {
                "title": entry.get("title", ""),
                "link": entry.get("link", ""),
                "published": entry.get("published", "")[:16],
            }
        )
    return items


def generate_ai_briefing(api_key: str, all_news_dict: dict, quotes_dict: dict):
    """呼叫 Gemini 生成七檔持股盤前深度情報簡報"""
    client = genai.Client(api_key=api_key)
    prompt_lines = [
        "你是一位專業的台股產業分析師。請根據以下七檔核心持股的最新報價與近期新聞標題，為投資人整理一份精簡、高含金量的『每日盤前持股動向簡報』。",
        "要求：",
        "1. 逐檔列出重點（勤誠、佳能、偉訓、達明、啟碁、國巨、研華）。",
        "2. 過濾掉無意義的盤中漲跌雜訊，重點提煉『營收公告、重訊布局、新產品量產、法人展望與產業鏈動態』。",
        "3. 若某檔近期無重大新聞，請簡述其當前報價位階與應關注的下一個觀察點（如月營收或法說會）。",
        "4. 使用適合手機閱讀的條列式 Markdown 格式。\n",
    ]

    for stock in st.session_state.portfolio:
        code = stock["code"]
        name = stock["name"]
        q = quotes_dict.get(code)
        price_info = (
            f"最新價 {q['price']:.2f} ({q['pct']:+.2f}%)" if q else "暫無報價"
        )
        news_list = all_news_dict.get(code, [])
        news_text = (
            "\n".join([f"- {n['title']} ({n['published']})" for n in news_list])
            if news_list
            else "- 近期無重點新聞"
        )
        prompt_lines.append(f"### {name} ({code}) | {stock['tag']} | {price_info}\n{news_text}\n")

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents="\n".join(prompt_lines),
    )
    return response.text


# 4. 頁面頂部標題與分頁導覽
st.title("📊 七大核心持股戰情室")
st.caption(f"更新時間：{datetime.datetime.now().strftime('%Y-%m-%d %H:%M')} ｜ 手機直向專屬版")

tab_watch, tab_intel, tab_manage = st.tabs(
    ["📈 即時看盤", "🕵️ 七檔持股每日情報員", "⚙️ 持股與成本設定"]
)

# 預先載入報價資料
quotes_cache = {}
for item in st.session_state.portfolio:
    quotes_cache[item["code"]] = fetch_stock_quote(item["code"])

# ==========================================
# 分頁一：即時看盤
# ==========================================
with tab_watch:
    if st.button("🔄 立即重新整理報價", width="stretch"):
        st.cache_data.clear()
        st.rerun()

    for item in st.session_state.portfolio:
        code = item["code"]
        name = item["name"]
        q = quotes_cache.get(code)

        if q:
            if q["change"] > 0:
                card_cls, txt_cls, arrow = "up-card", "up-text", "▲"
            elif q["change"] < 0:
                card_cls, txt_cls, arrow = "down-card", "down-text", "▼"
            else:
                card_cls, txt_cls, arrow = "flat-card", "flat-text", "—"

            # 損益計算（若有設定成本與股數）
            pnl_html = ""
            if item["cost"] > 0 and item["shares"] > 0:
                pnl = (q["price"] - item["cost"]) * item["shares"]
                pnl_pct = (q["price"] - item["cost"]) / item["cost"] * 100
                pnl_color = "#EF4444" if pnl >= 0 else "#10B981"
                pnl_html = (
                    f"<div style='font-size:0.85rem; color:{pnl_color}; margin-top:4px;'>"
                    f"成本 {item['cost']:.1f} ｜ 損益 {pnl:+,.0f} 元 ({pnl_pct:+.1f}%)</div>"
                )

            st.markdown(
                f"""
                <div class="stock-card {card_cls}">
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                        <div>
                            <span class="stock-title">{name}</span>
                            <span style="color:#9CA3AF; font-size:0.9rem;"> ({code})</span>
                            <div style="color:#60A5FA; font-size:0.8rem; margin-top:2px;">{item['tag']}</div>
                        </div>
                        <div style="text-align:right;">
                            <div class="stock-price {txt_cls}">{q['price']:.2f}</div>
                            <div class="{txt_cls}" style="font-size:0.9rem; font-weight:600;">
                                {arrow} {abs(q['change']):.2f} ({q['pct']:+.2f}%)
                            </div>
                        </div>
                    </div>
                    <div style="display:flex; justify-content:space-between; color:#9CA3AF; font-size:0.8rem; margin-top:6px;">
                        <span>昨收：{q['prev_close']:.2f}</span>
                        <span>成交量：{q['volume']:,} 張</span>
                    </div>
                    {pnl_html}
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.warning(f"⚠️ 無法取得 {name} ({code}) 報價，請稍後再試。")

# ==========================================
# 分頁二：七檔持股每日情報員
# ==========================================
with tab_intel:
    st.subheader("🕵️ 七檔持股盤前深度情報員")
    st.caption("自動彙整勤誠、佳能、偉訓、達明、啟碁、國巨、研華最新動態與冷門重訊")

    # 讀取 API Key（優先讀取 Streamlit Secrets，其次讓使用者在介面輸入）
    secret_key = ""
    try:
        secret_key = st.secrets.get("GEMINI_API_KEY", "")
    except Exception:
        secret_key = os.environ.get("GEMINI_API_KEY", "")

    user_api_key = st.text_input(
        "Gemini API Key（若已設定 Secrets 可留空）",
        value=secret_key,
        type="password",
        placeholder="貼上你的 AIzaSy... 金鑰",
    )

    # 抓取七檔最新新聞
    all_news = {}
    for item in st.session_state.portfolio:
        all_news[item["code"]] = fetch_stock_news(item["code"], item["name"], max_items=3)

    if st.button("🤖 一鍵生成 AI 七檔盤前動向簡報", type="primary", width="stretch"):
        if not user_api_key:
            st.error("請先輸入 Gemini API Key，或在 Streamlit Cloud 的 Secrets 設定 GEMINI_API_KEY。")
        else:
            with st.spinner("情報員正在掃描七檔個股最新動態與重訊並整理簡報..."):
                try:
                    briefing = generate_ai_briefing(user_api_key, all_news, quotes_cache)
                    st.session_state["latest_briefing"] = briefing
                except Exception as e:
                    st.error(f"生成簡報時發生錯誤：{e}")

    if "latest_briefing" in st.session_state:
        st.markdown("---")
        st.markdown(st.session_state["latest_briefing"])
        st.markdown("---")

    st.markdown("### 📰 各股最新原始新聞追蹤（免漏接）")
    for item in st.session_state.portfolio:
        code = item["code"]
        name = item["name"]
        news_items = all_news.get(code, [])
        with st.expander(f"📌 {name} ({code}) — 最新 {len(news_items)} 則動態", expanded=False):
            if news_items:
                for n in news_items:
                    st.markdown(
                        f"""
                        <div class="news-box">
                            <div style="font-size:0.95rem; font-weight:600; margin-bottom:4px;">
                                <a href="{n['link']}" target="_blank" style="color:#93C5FD; text-decoration:none;">
                                    {n['title']}
                                </a>
                            </div>
                            <div style="font-size:0.78rem; color:#9CA3AF;">發布時間：{n['published']}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
            else:
                st.write("目前無最新新聞資料。")

# ==========================================
# 分頁三：持股與成本設定
# ==========================================
with tab_manage:
    st.subheader("⚙️ 調整持股成本與張數")
    for idx, item in enumerate(st.session_state.portfolio):
        with st.expander(f"{item['name']} ({item['code']}) 設定"):
            new_cost = st.number_input(
                "平均成本（元）",
                min_value=0.0,
                value=float(item["cost"]),
                step=0.5,
                key=f"cost_{item['code']}_{idx}",
            )
            new_shares = st.number_input(
                "持有股數（1張 = 1000股）",
                min_value=0,
                value=int(item["shares"]),
                step=1000,
                key=f"shares_{item['code']}_{idx}",
            )
            st.session_state.portfolio[idx]["cost"] = new_cost
            st.session_state.portfolio[idx]["shares"] = new_shares

    st.markdown("---")
    st.subheader("➕ 新增其他追蹤股票")
    col1, col2 = st.columns(2)
    with col1:
        add_code = st.text_input("股票代號", placeholder="例如：2382")
    with col2:
        add_name = st.text_input("股票名稱", placeholder="例如：廣達")
    add_tag = st.text_input("產業標籤", placeholder="例如：AI伺服器代工")

    if st.button("加入清單", width="stretch"):
        if add_code and add_name:
            st.session_state.portfolio.append(
                {
                    "code": add_code.strip(),
                    "name": add_name.strip(),
                    "cost": 0.0,
                    "shares": 0,
                    "tag": add_tag.strip() or "自選追蹤",
                }
            )
            st.success(f"已將 {add_name} ({add_code}) 加入追蹤清單！")
            st.rerun()