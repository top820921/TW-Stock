import streamlit as st
import yfinance as yf
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from FinMind.data import DataLoader
import feedparser
import urllib.parse
from datetime import datetime, timedelta
from google import genai
import json

# 1. 手機直向螢幕最佳化設定
st.set_page_config(page_title="我的台股隨身儀表板", page_icon="📱", layout="centered")

st.markdown("""
    <style>
    .block-container { padding-top: 1.2rem; padding-bottom: 2rem; padding-left: 1rem; padding-right: 1rem; }
    div[data-testid="stMetricValue"] { font-size: 1.35rem; }
    </style>
""", unsafe_allow_html=True)

st.markdown("### 📱 我的台股隨身決策儀表板")

# 2. 預設您的四檔追蹤持股
default_stocks = {
    "8210 勤誠 (成本 750.0 元)": ("8210", "勤誠", ".TW", 750.0, "AI伺服器 液冷機櫃 GB300"),
    "2374 佳能 (成本 71.0 元)":  ("2374", "佳能", ".TW", 71.0,  "機器人視覺 車載鏡頭 光學"),
    "3032 偉訓 (成本 71.8 元)":  ("3032", "偉訓", ".TW", 71.8,  "AI電源 水冷機櫃 散熱"),
    "4585 達明 (成本 311.0 元)": ("4585", "達明", ".TW", 311.0, "協作機器人 人形機器人 Physical AI"),
    "🔍 自訂查詢其他台股...":    ("CUSTOM", "", ".TW", 0.0, "AI伺服器")
}

selected_option = st.selectbox("👇 點擊切換追蹤股票：", list(default_stocks.keys()))

if default_stocks[selected_option][0] == "CUSTOM":
    col_in1, col_in2 = st.columns(2)
    with col_in1:
        stock_id = st.text_input("股票代號（如 3231）：", "3231").strip()
        market_suffix = st.selectbox("市場別：", [".TW (上市)", ".TWO (上櫃)"]).split(" ")[0]
    with col_in2:
        stock_name = st.text_input("股票名稱（如 緯創）：", "緯創").strip()
        my_cost = st.number_input("買進成本（0為無持股）：", min_value=0.0, value=71.8, step=0.5)
    industry_kw = st.text_input("產業新聞關鍵字：", "AI伺服器").strip()
else:
    stock_id, stock_name, market_suffix, default_cost, industry_kw = default_stocks[selected_option]
    my_cost = st.number_input(f"💰 {stock_name} 買進成本價（可手動微調）：", min_value=0.0, value=default_cost, step=0.5)

ticker_symbol = f"{stock_id}{market_suffix}"

# 3. 資料抓取函式
@st.cache_data(ttl=1800)
def get_stock_data(ticker, period_days=180):
    stock = yf.Ticker(ticker)
    hist = stock.history(period=f"{period_days}d")
    info = stock.info
    return hist, info

@st.cache_data(ttl=3600)
def get_chip_data(stock_no, days=35):
    dl = DataLoader()
    start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    df_inst = dl.taiwan_stock_institutional_investors(stock_id=stock_no, start_date=start_date)
    df_margin = dl.taiwan_stock_margin_purchase_short_sale(stock_id=stock_no, start_date=start_date)
    return df_inst, df_margin

@st.cache_data(ttl=1800)
def get_google_news(query, max_items=6):
    encoded_query = urllib.parse.quote(query)
    rss_url = f"https://news.google.com/rss/search?q={encoded_query}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    feed = feedparser.parse(rss_url)
    return feed.entries[:max_items]

# AI 即時新聞與產業動態結構化分析函式（快取 1 小時避免重複消耗額度）
@st.cache_data(ttl=3600)
def analyze_news_with_ai(api_key, stock_id, stock_name, my_cost, latest_price, raw_news_text):
    client = genai.Client(api_key=api_key)
    prompt = f"""
    你是一位專業的台股產業分析師。請根據以下剛剛抓取到的最新即時新聞標題，針對【{stock_name} ({stock_id})】進行整理與分析。
    目前市價：{latest_price:.2f} 元，投資人持有成本：{my_cost:.2f} 元。

    【最新抓取新聞列表】：
    {raw_news_text}

    請嚴格以 JSON 格式回傳分析結果（不要包含 markdown 標記 ```json），格式如下：
    {{
      "overall_sentiment": "偏多 / 中性震盪 / 偏空（三選一）",
      "executive_summary": "用2~3句話白話總結目前個股與所屬產業的核心動態，並針對投資人成本位階給予簡短操作提醒。",
      "table_rows": [
        {{
          "面向": "例如：營收財報 / 產業趨勢 / 政策風險 / 客戶訂單",
          "最新動態摘要": "將同類新聞濃縮成一句精準重點（25字以內）",
          "多空解讀": "🟢 利多 / 🟡 中性 / 🔴 利空",
          "對股價實質影響": "說明是短線情緒波動，還是2027年實質獲利動能（30字以內）"
        }}
      ]
    }}
    請產出 4 到 5 筆最具代表性的 table_rows，去除重複或無關的雜訊新聞。
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    clean_text = response.text.strip().removeprefix("```json").removesuffix("```").strip()
    return json.loads(clean_text)

# 4. 載入股價數據
with st.spinner(f"正在載入 {stock_id} {stock_name} 最新報價..."):
    try:
        hist_df, info_dict = get_stock_data(ticker_symbol, 180)
        if hist_df.empty and market_suffix == ".TW":
            ticker_symbol = f"{stock_id}.TWO"
            hist_df, info_dict = get_stock_data(ticker_symbol, 180)
    except Exception as e:
        st.error(f"資料載入失敗，請確認代號是否正確：{e}")
        st.stop()

if hist_df.empty:
    st.warning("查無交易資料，請確認股票代號或市場別。")
    st.stop()

# 5. 頂部即時行情與個人損益卡片
latest_close = hist_df["Close"].iloc[-1]
prev_close = hist_df["Close"].iloc[-2]
change = latest_close - prev_close
change_pct = (change / prev_close) * 100

st.divider()
m_col1, m_col2 = st.columns(2)
m_col1.metric("最新收盤價", f"{latest_close:.2f} 元", f"{change:+.2f} ({change_pct:+.2f}%)")
m_col2.metric("今日成交量", f"{int(hist_df['Volume'].iloc[-1] / 1000):,} 張")

if my_cost > 0:
    profit_pct = ((latest_close - my_cost) / my_cost) * 100
    needed_gain = ((my_cost - latest_close) / latest_close) * 100 if latest_close < my_cost else 0.0
    m_col3, m_col4 = st.columns(2)
    m_col3.metric("目前帳面報酬率", f"{profit_pct:+.2f}%", f"成本 {my_cost:.1f} 元", delta_color="normal")
    if needed_gain > 0:
        m_col4.metric("距離解套需上漲", f"+{needed_gain:.2f}%", f"差價 {my_cost - latest_close:.2f} 元", delta_color="inverse")
    else:
        m_col4.metric("持股狀態", "已獲利解套 🎉", f"每股賺 {latest_close - my_cost:.2f} 元")

st.divider()

# 6. 四大分頁
tab1, tab2, tab3, tab4 = st.tabs(["📈 技術線圖", "📊 基本面", "🏦 籌碼面", "🤖 AI產業分析"])

# ================= TAB 1: 技術面 =================
with tab1:
    days_show = st.radio("顯示天數：", [60, 90, 120], index=1, horizontal=True)
    df_tech = hist_df.copy()
    df_tech["MA5"] = df_tech["Close"].rolling(window=5).mean()
    df_tech["MA20"] = df_tech["Close"].rolling(window=20).mean()
    df_tech["MA60"] = df_tech["Close"].rolling(window=60).mean()
    df_plot = df_tech.tail(days_show)

    curr_ma20 = df_plot["MA20"].iloc[-1]
    curr_ma60 = df_plot["MA60"].iloc[-1]
    bias_20 = ((latest_close - curr_ma20) / curr_ma20) * 100

    t_col1, t_col2 = st.columns(2)
    t_col1.metric("月線 (20MA)", f"{curr_ma20:.2f} 元", "站上月線 (轉強)" if latest_close > curr_ma20 else "月線之下 (偏弱)")
    t_col2.metric("20日乖離率
