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
    t_col2.metric("20日乖離率", f"{bias_20:+.2f}%", f"季線 {curr_ma60:.1f} 元")

    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.04, row_heights=[0.75, 0.25])
    fig.add_trace(go.Candlestick(
        x=df_plot.index, open=df_plot["Open"], high=df_plot["High"],
        low=df_plot["Low"], close=df_plot["Close"], name="K線",
        increasing_line_color="#ef5350", decreasing_line_color="#26a69a"
    ), row=1, col=1)

    fig.add_trace(go.Scatter(x=df_plot.index, y=df_plot["MA5"], line=dict(color="orange", width=1.2), name="5MA"), row=1, col=1)
    fig.add_trace(go.Scatter(x=df_plot.index, y=df_plot["MA20"], line=dict(color="#2962ff", width=1.6), name="20MA(月)"), row=1, col=1)
    fig.add_trace(go.Scatter(x=df_plot.index, y=df_plot["MA60"], line=dict(color="#9c27b0", width=1.6), name="60MA(季)"), row=1, col=1)

    if my_cost > 0:
        fig.add_hline(
            y=my_cost, line_dash="dash", line_color="#ff9800", line_width=1.5,
            annotation_text=f"您的成本 {my_cost}", annotation_position="top left", row=1, col=1
        )

    fig.add_trace(go.Bar(x=df_plot.index, y=df_plot["Volume"] / 1000, name="量(張)", marker_color="#90a4ae"), row=2, col=1)
    fig.update_layout(
        height=440,
        margin=dict(l=5, r=5, t=10, b=10),
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        template="plotly_white"
    )
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

# ================= TAB 2: 基本面 =================
with tab2:
    st.markdown("**📌 估值倍數**")
    f1, f2 = st.columns(2)
    pe = info_dict.get("trailingPE")
    fwd_pe = info_dict.get("forwardPE")
    f1.metric("本益比 (PE)", f"{pe:.1f} 倍" if (pe and 0 < pe < 200) else "N/A")
    f2.metric("預估本益比 (Fwd PE)", f"{fwd_pe:.1f} 倍" if (fwd_pe and 0 < fwd_pe < 200) else "N/A (無有效預估)")

    f3, f4 = st.columns(2)
    pb = info_dict.get("priceToBook")
    div_yield = info_dict.get("dividendYield")
    f3.metric("股價淨值比 (P/B)", f"{pb:.2f} 倍" if pb else "N/A")
    f4.metric("現金殖利率", f"{div_yield:.2f}%" if div_yield else "N/A")

    st.divider()
    st.markdown("**📌 獲利與成長能力**")
    f5, f6 = st.columns(2)
    gm = info_dict.get("grossMargins")
    opm = info_dict.get("operatingMargins")
    f5.metric("毛利率", f"{gm*100:.1f}%" if gm else "N/A")
    f6.metric("營業利益率", f"{opm*100:.1f}%" if opm else "N/A")

    f7, f8 = st.columns(2)
    roe = info_dict.get("returnOnEquity")
    rev_g = info_dict.get("revenueGrowth")
    f7.metric("股東權益報酬率 (ROE)", f"{roe*100:.1f}%" if roe else "N/A")
    f8.metric("近期營收年增率", f"{rev_g*100:.1f}%" if rev_g else "N/A")

# ================= TAB 3: 籌碼面 =================
with tab3:
    st.markdown("**🏦 近 30 日三大法人買賣超（張）**")
    try:
        df_inst, df_margin = get_chip_data(stock_id, days=35)
        if not df_inst.empty:
            df_inst["net_shares"] = (df_inst["buy"] - df_inst["sell"]) / 1000
            pivot_inst = df_inst.pivot_table(
                index="date", columns="name", values="net_shares", aggfunc="sum"
            ).fillna(0)
            st.bar_chart(pivot_inst, height=260)
            with st.expander("📋 查看近 10 日法人買賣超明細表"):
                st.dataframe(pivot_inst.tail(10).sort_index(ascending=False), use_container_width=True)
        else:
            st.info("暫無近期三大法人資料（興櫃或假日未更新）。")

        st.divider()
        st.markdown("**💳 近 30 日融資餘額走勢（張）**")
        if not df_margin.empty and "MarginPurchaseTodayBalance" in df_margin.columns:
            margin_df = df_margin[["date", "MarginPurchaseTodayBalance"]].copy()
            margin_df.columns = ["日期", "融資餘額(張)"]
            margin_df.set_index("日期", inplace=True)
            st.line_chart(margin_df, height=220)
        else:
            st.info("暫無融資餘額資料（興櫃股無信用交易）。")
    except Exception as e:
        st.warning(f"籌碼資料暫時無法取得：{e}")

# ================= TAB 4: AI 即時產業與新聞結構化分析 =================
with tab4:
    # 優先讀取 Streamlit Cloud Secrets 中的 GEMINI_API_KEY，若無則提供手動輸入框
    api_key = st.secrets.get("GEMINI_API_KEY", "")
    if not api_key:
        api_key = st.text_input("🔑 請輸入 Gemini API Key（設定於 Secrets 可免每次輸入）：", type="password")

    # 抓取個股與產業最新即時新聞
    stock_news = get_google_news(f"{stock_name} {stock_id} 股票", max_items=6)
    ind_news = get_google_news(f"{industry_kw} 產業 趨勢", max_items=5)
    all_news = stock_news + ind_news

    if all_news and api_key:
        raw_news_list = [f"- {item.title} ({item.published})" for item in all_news]
        raw_news_text = "\n".join(raw_news_list)

        with st.spinner(f"🤖 AI 正在即時閱讀 {len(all_news)} 則最新新聞並產出分析表..."):
            try:
                ai_result = analyze_news_with_ai(
                    api_key, stock_id, stock_name, my_cost, latest_close, raw_news_text
                )
                # 1. 顯示總體情緒與操作總結卡片
                sentiment = ai_result.get("overall_sentiment", "中性震盪")
                st.info(f"**🎯 綜合消息面判讀：{sentiment}**\n\n{ai_result.get('executive_summary', '')}")

                # 2. 顯示結構化產業與新聞分析表格
                st.markdown("**📊 即時新聞與產業動態整理表**")
                table_data = ai_result.get("table_rows", [])
                if table_data:
                    df_summary = pd.DataFrame(table_data)
                    st.table(df_summary)
            except Exception as e:
                st.warning(f"AI 分析暫時發生錯誤，以下為您顯示原始新聞清單（錯誤原因：{e}）")

    elif not api_key:
        st.warning("💡 尚未偵測到 `GEMINI_API_KEY`。請在上方輸入金鑰，或至 Streamlit Cloud 的 Settings -> Secrets 設定，即可啟用「AI 自動整理分析表格」功能！")

    # 保留原始新聞連結在折疊選單內，方便想看原文時點擊
    with st.expander("📰 點擊展開原始新聞來源連結"):
        for item in all_news:
            st.markdown(f"• **[{item.title}]({item.link})** <small style='color:gray'>({item.published})</small>", unsafe_allow_html=True)
