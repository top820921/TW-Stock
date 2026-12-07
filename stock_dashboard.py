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
def get_stock_data(ticker, period_years="10y"):
    stock = yf.Ticker(ticker)
    hist = stock.history(period=period_years)
    info = stock.info
    return hist, info

@st.cache_data(ttl=3600)
def get_chip_data(stock_no, days=35):
    dl = DataLoader()
    start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    df_inst = dl.taiwan_stock_institutional_investors(stock_id=stock_no, start_date=start_date)
    df_margin = dl.taiwan_stock_margin_purchase_short_sale(stock_id=stock_no, start_date=start_date)
    return df_inst, df_margin

@st.cache_data(ttl=86400)
def get_fundamental_history(stock_no):
    dl = DataLoader()
    start_date = (datetime.now() - timedelta(days=365 * 8)).strftime("%Y-%m-%d")
    df_fin = dl.taiwan_stock_financial_statement(stock_id=stock_no, start_date=start_date)
    df_bs = dl.taiwan_stock_balance_sheet(stock_id=stock_no, start_date=start_date)
    return df_fin, df_bs

@st.cache_data(ttl=1800)
def get_google_news(query, max_items=6):
    encoded_query = urllib.parse.quote(query)
    rss_url = f"https://news.google.com/rss/search?q={encoded_query}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    feed = feedparser.parse(rss_url)
    return feed.entries[:max_items]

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
with st.spinner(f"正在載入 {stock_id} {stock_name} 最新報價與歷史資料..."):
    try:
        hist_df, info_dict = get_stock_data(ticker_symbol, "10y")
        if hist_df.empty and market_suffix == ".TW":
            ticker_symbol = f"{stock_id}.TWO"
            hist_df, info_dict = get_stock_data(ticker_symbol, "10y")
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
    df_tech = hist_df.tail(200).copy()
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

# ================= TAB 2: 基本面 & 歷年本益比查詢 =================
with tab2:
    df_fin, df_bs = pd.DataFrame(), pd.DataFrame()
    capital_billion = None

    # 1. 優先從 FinMind 資產負債表抓「OrdinaryShare / 普通股股本」
    try:
        df_fin, df_bs = get_fundamental_history(stock_id)
        if not df_bs.empty:
            cap_rows = df_bs[df_bs["type"].str.contains("OrdinaryShare|CapitalStock|普通股股本|股本", case=False, na=False)]
            if not cap_rows.empty:
                latest_cap = float(cap_rows.sort_values("date").iloc[-1]["value"])
                if latest_cap > 0:
                    capital_billion = latest_cap / 1e8  # 換算為「億元」
    except Exception:
        pass

    # 2. 若 FinMind 未回傳或為 0，用「總市值 ÷ 最新收盤價 × 10元面額」推算真實股本（避開 sharesOutstanding=0 問題）
    if not capital_billion or capital_billion <= 0:
        mkt_cap = info_dict.get("marketCap")
        shares_out = info_dict.get("sharesOutstanding") or info_dict.get("impliedSharesOutstanding")
        if mkt_cap and mkt_cap > 0 and latest_close > 0:
            est_shares = mkt_cap / latest_close
            capital_billion = (est_shares * 10) / 1e8
        elif shares_out and shares_out > 0:
            capital_billion = (shares_out * 10) / 1e8

    st.markdown("**📌 規模與估值倍數**")
    f0_1, f0_2 = st.columns(2)
    f0_1.metric("股本（普通股）", f"{capital_billion:.2f} 億元" if (capital_billion and capital_billion > 0) else "N/A")
    pb = info_dict.get("priceToBook")
    f0_2.metric("股價淨值比 (P/B)", f"{pb:.2f} 倍" if pb else "N/A")

    f1, f2 = st.columns(2)
    pe = info_dict.get("trailingPE")
    fwd_pe = info_dict.get("forwardPE")
    f1.metric("本益比 (PE)", f"{pe:.1f} 倍" if (pe and 0 < pe < 200) else "N/A")
    f2.metric("預估本益比 (Fwd PE)", f"{fwd_pe:.1f} 倍" if (fwd_pe and 0 < fwd_pe < 200) else "N/A (無有效預估)")

    st.divider()
    st.markdown("**📌 獲利與成長能力**")
    f3, f4 = st.columns(2)
    gm = info_dict.get("grossMargins")
    opm = info_dict.get("operatingMargins")
    f3.metric("毛利率", f"{gm*100:.1f}%" if gm else "N/A")
    f4.metric("營業利益率", f"{opm*100:.1f}%" if opm else "N/A")

    f5, f6 = st.columns(2)
    npm = info_dict.get("profitMargins")
    roe = info_dict.get("returnOnEquity")
    f5.metric("稅後淨利率", f"{npm*100:.1f}%" if npm else "N/A")
    f6.metric("股東權益報酬率 (ROE)", f"{roe*100:.1f}%" if roe else "N/A")

    f7, f8 = st.columns(2)
    div_yield = info_dict.get("dividendYield")
    rev_g = info_dict.get("revenueGrowth")
    f7.metric("現金殖利率", f"{div_yield:.2f}%" if div_yield else "N/A")
    f8.metric("近期營收年增率", f"{rev_g*100:.1f}%" if rev_g else "N/A")

    # -------- 歷年最高股價與本益比區間查詢器 --------
    st.divider()
    st.markdown("**📅 歷年最高股價與本益比（PE）區間查詢**")

    hist_years_df = hist_df.copy()
    hist_years_df.index = pd.to_datetime(hist_years_df.index).tz_localize(None)
    available_years = sorted(hist_years_df.index.year.unique().tolist(), reverse=True)

    selected_year = st.selectbox("選擇查詢年份：", available_years, index=0)
    year_prices = hist_years_df[hist_years_df.index.year == selected_year]

    if not year_prices.empty:
        max_price_val = year_prices["High"].max()
        max_price_date = year_prices["High"].idxmax().strftime("%m/%d")
        min_price_val = year_prices["Low"].min()

        pe_max_str, pe_min_str, pe_avg_str = "N/A", "N/A", "N/A"
        pe_note = "（依該年度各季滾動四季 TTM EPS 計算）"

        try:
            if not df_fin.empty:
                eps_df = df_fin[df_fin["type"] == "EPS"][["date", "value"]].copy()
                eps_df["date"] = pd.to_datetime(eps_df["date"])
                eps_df = eps_df.sort_values("date").drop_duplicates("date")
                eps_df["ttm_eps"] = eps_df["value"].rolling(window=4, min_periods=4).sum()
                eps_df["effective_date"] = eps_df["date"] + pd.Timedelta(days=45)
                eps_valid = eps_df.dropna(subset=["ttm_eps"]).sort_values("effective_date")

                if not eps_valid.empty:
                    merged = pd.merge_asof(
                        year_prices.reset_index().rename(columns={"Date": "trade_date"}).sort_values("trade_date"),
                        eps_valid[["effective_date", "ttm_eps"]],
                        left_on="trade_date",
                        right_on="effective_date",
                        direction="backward"
                    )
                    valid_pe = merged[merged["ttm_eps"] > 0].copy()
                    if not valid_pe.empty:
                        valid_pe["daily_pe_high"] = valid_pe["High"] / valid_pe["ttm_eps"]
                        valid_pe["daily_pe_low"] = valid_pe["Low"] / valid_pe["ttm_eps"]
                        valid_pe["daily_pe_close"] = valid_pe["Close"] / valid_pe["ttm_eps"]

                        pe_max_str = f"{valid_pe['daily_pe_high'].max():.1f} 倍"
                        pe_min_str = f"{valid_pe['daily_pe_low'].min():.1f} 倍"
                        pe_avg_str = f"{valid_pe['daily_pe_close'].mean():.1f} 倍"
                    elif (merged["ttm_eps"] <= 0).any():
                        pe_max_str = pe_min_str = pe_avg_str = "虧損無PE"
                        pe_note = "（該年度滾動四季 EPS 為負值，故不計算本益比）"
        except Exception:
            pass

        if pe_max_str == "N/A":
            curr_eps = info_dict.get("trailingEps")
            if curr_eps and curr_eps > 0:
                pe_max_str = f"{(max_price_val / curr_eps):.1f} 倍"
                pe_min_str = f"{(min_price_val / curr_eps):.1f} 倍"
                pe_avg_str = f"{(year_prices['Close'].mean() / curr_eps):.1f} 倍"
                pe_note = "（新掛牌股缺乏完整四季歷史季報，暫以最新近四季 EPS 估算）"

        y_col1, y_col2 = st.columns(2)
        y_col1.metric(f"{selected_year} 年最高股價", f"{max_price_val:.2f} 元", f"發生於 {max_price_date}（低點 {min_price_val:.1f}）")
        y_col2.metric(f"{selected_year} 年平均本益比", pe_avg_str)

        y_col3, y_col4 = st.columns(2)
        y_col3.metric(f"{selected_year} 年最高本益比", pe_max_str)
        y_col4.metric(f"{selected_year} 年最低本益比", pe_min_str)
        st.caption(pe_note)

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
    api_key = st.secrets.get("GEMINI_API_KEY", "")
    if not api_key:
        api_key = st.text_input("🔑 請輸入 Gemini API Key（設定於 Secrets 可免每次輸入）：", type="password")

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
                sentiment = ai_result.get("overall_sentiment", "中性震盪")
                st.info(f"**🎯 綜合消息面判讀：{sentiment}**\n\n{ai_result.get('executive_summary', '')}")

                st.markdown("**📊 即時新聞與產業動態整理表**")
                table_data = ai_result.get("table_rows", [])
                if table_data:
                    df_summary = pd.DataFrame(table_data)
                    st.table(df_summary)
            except Exception as e:
                st.warning(f"AI 分析暫時發生錯誤，以下為您顯示原始新聞清單（錯誤原因：{e}）")

    elif not api_key:
        st.warning("💡 尚未偵測到 `GEMINI_API_KEY`。請在上方輸入金鑰，或至 Streamlit Cloud 的 Settings -> Secrets 設定，即可啟用「AI 自動整理分析表格」功能！")

    with st.expander("📰 點擊展開原始新聞來源連結"):
        for item in all_news:
            st.markdown(f"• **[{item.title}]({item.link})** <small style='color:gray'>({item.published})</small>", unsafe_allow_html=True)
