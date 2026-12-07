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

# 2. 預設您的四檔追蹤持股（最後一欄為最新普通股股本：億元）
default_stocks = {
    "8210 勤誠 (成本 750.0 元)": ("8210", "勤誠", ".TW", 750.0, "AI伺服器 液冷機櫃 GB300", 12.06),
    "2374 佳能 (成本 71.0 元)":  ("2374", "佳能", ".TW", 71.0,  "機器人視覺 車載鏡頭 光學", 28.82),
    "3032 偉訓 (成本 71.8 元)":  ("3032", "偉訓", ".TW", 71.8,  "AI電源 水冷機櫃 散熱", 11.24),
    "4585 達明 (成本 311.0 元)": ("4585", "達明", ".TW", 311.0, "協作機器人 人形機器人 Physical AI", 11.42),
    "🔍 自訂查詢其他台股...":    ("CUSTOM", "", ".TW", 0.0, "AI伺服器", 0.0)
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
    preset_cap = 0.0
else:
    stock_id, stock_name, market_suffix, default_cost, industry_kw, preset_cap = default_stocks[selected_option]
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
def get_chip_data(stock_no, days=45):
    dl = DataLoader()
    start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    df_inst = dl.taiwan_stock_institutional_investors(stock_id=stock_no, start_date=start_date)
    df_margin = dl.taiwan_stock_margin_purchase_short_sale(stock_id=stock_no, start_date=start_date)
    return df_inst, df_margin

@st.cache_data(ttl=3600)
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

def get_yearly_fundamentals(df_fin, df_bs, info_dict, latest_close, preset_cap, target_year):
    """計算指定年度（整年度或已公布累計）與最新單季的完整財務指標（含原始數值供趨勢分析）"""
    out = {
        "period_tag": f"{target_year}全年",
        "latest_q_tag": "最新單季",
        "rev_b": "N/A", "rev_yoy": "N/A",
        "gm": "N/A", "q_gm": "N/A",
        "opm": "N/A", "q_opm": "N/A",
        "npm": "N/A", "q_npm": "N/A",
        "eps": "N/A", "q_eps": "N/A",
        "cap_b": f"{preset_cap:.2f}億" if preset_cap > 0 else "N/A",
        "bvps": "N/A",
        # 原始數值供自動趨勢判讀
        "num_yoy": None, "num_gm": None, "num_q_gm": None,
        "num_opm": None, "num_q_opm": None, "num_eps": None, "num_q_eps": None
    }

    cap_val = preset_cap if preset_cap > 0 else None
    raw_bv = info_dict.get("bookValue")
    bvps_val = float(raw_bv) if (raw_bv and float(raw_bv) > 0) else None

    try:
        if not df_fin.empty:
            piv = df_fin.pivot_table(index="date", columns="type", values="value", aggfunc="first").sort_index()
            piv.index = pd.to_datetime(piv.index)

            def get_col(df_p, candidates):
                for c in candidates:
                    if c in df_p.columns:
                        return df_p[c]
                return pd.Series(dtype=float, index=df_p.index)

            rev = get_col(piv, ["Revenue"])
            gp = get_col(piv, ["GrossProfit"])
            op_inc = get_col(piv, ["OperatingIncome"])
            net_inc = get_col(piv, ["IncomeAfterTaxes", "NetIncome"])
            eps = get_col(piv, ["EPS"])

            # 1. 最新單季（全資料表最後一季）
            if not piv.empty:
                last_dt = piv.index[-1]
                last_q = (last_dt.month - 1) // 3 + 1
                out["latest_q_tag"] = f"{str(last_dt.year)[2:]}Q{last_q}單季"
                r_last = rev.iloc[-1] if not rev.empty else None
                if pd.notna(r_last) and r_last != 0:
                    if pd.notna(gp.iloc[-1]):
                        v_qgm = (gp.iloc[-1] / r_last) * 100
                        out["q_gm"] = f"{v_qgm:.1f}%"
                        out["num_q_gm"] = v_qgm
                    if pd.notna(op_inc.iloc[-1]):
                        v_qopm = (op_inc.iloc[-1] / r_last) * 100
                        out["q_opm"] = f"{v_qopm:.1f}%"
                        out["num_q_opm"] = v_qopm
                    if pd.notna(net_inc.iloc[-1]):
                        out["q_npm"] = f"{(net_inc.iloc[-1] / r_last) * 100:.1f}%"
                if not eps.empty and pd.notna(eps.iloc[-1]):
                    out["q_eps"] = f"{float(eps.iloc[-1]):.2f}元"
                    out["num_q_eps"] = float(eps.iloc[-1])

            # 2. 指定查詢年度
            yr_df = piv[piv.index.year == target_year]
            if not yr_df.empty:
                q_count = len(yr_df)
                max_q = (yr_df.index[-1].month - 1) // 3 + 1
                out["period_tag"] = f"{target_year}全年" if q_count >= 4 else f"{target_year}Q1~Q{max_q}"

                rev_yr = rev[yr_df.index].sum()
                if pd.notna(rev_yr) and rev_yr > 0:
                    out["rev_b"] = f"{rev_yr / 1e8:.2f}億"

                    prev_yr_df = piv[(piv.index.year == target_year - 1) & (piv.index.month.isin(yr_df.index.month))]
                    if not prev_yr_df.empty:
                        rev_prev = rev[prev_yr_df.index].sum()
                        if pd.notna(rev_prev) and rev_prev > 0:
                            yoy = ((rev_yr - rev_prev) / rev_prev) * 100
                            out["rev_yoy"] = f"{yoy:+.1f}%"
                            out["num_yoy"] = yoy

                    if not gp.empty:
                        v_gm = (gp[yr_df.index].sum() / rev_yr) * 100
                        out["gm"] = f"{v_gm:.1f}%"
                        out["num_gm"] = v_gm
                    if not op_inc.empty:
                        v_opm = (op_inc[yr_df.index].sum() / rev_yr) * 100
                        out["opm"] = f"{v_opm:.1f}%"
                        out["num_opm"] = v_opm
                    if not net_inc.empty:
                        out["npm"] = f"{(net_inc[yr_df.index].sum() / rev_yr) * 100:.1f}%"

                if not eps.empty:
                    eps_yr = eps[yr_df.index].sum()
                    if pd.notna(eps_yr):
                        out["eps"] = f"{float(eps_yr):.2f}元"
                        out["num_eps"] = float(eps_yr)
    except Exception:
        pass

    # 3. 該年度資產負債表（股本與每股淨值）
    try:
        if not df_bs.empty:
            bs_dt = df_bs.copy()
            bs_dt["dt"] = pd.to_datetime(bs_dt["date"])
            bs_yr = bs_dt[bs_dt["dt"].dt.year == target_year]
            bs_target = bs_yr if not bs_yr.empty else bs_dt

            if not cap_val:
                cap_rows = bs_target[bs_target["type"].str.contains("OrdinaryShare|CapitalStock|普通股股本|股本", case=False, na=False)]
                if not cap_rows.empty:
                    c_raw = float(cap_rows.sort_values("dt").iloc[-1]["value"])
                    if c_raw > 0:
                        cap_val = c_raw / 1e8

            if cap_val and cap_val > 0:
                shares = (cap_val * 1e8) / 10.0
                eq_rows = bs_target[bs_target["type"].str.contains("EquityAttributableToOwnersOfParent|TotalEquity|Equity|權益總額|權益總計|股東權益", case=False, na=False)]
                eq_rows = eq_rows[~eq_rows["type"].str.contains("Noncontrolling|非控制|Ratio|率", case=False, na=False)]
                if not eq_rows.empty and shares > 0:
                    last_bs_date = eq_rows["dt"].max()
                    eq_raw = float(eq_rows[eq_rows["dt"] == last_bs_date]["value"].max())
                    if eq_raw > 0:
                        bvps_val = eq_raw / shares
                if not bvps_val or bvps_val <= 0:
                    ast_rows = bs_target[bs_target["type"].str.contains("TotalAssets|資產總計|資產總額", case=False, na=False)]
                    liab_rows = bs_target[bs_target["type"].str.contains("TotalLiabilities|負債總計|負債總額", case=False, na=False)]
                    if not ast_rows.empty and not liab_rows.empty and shares > 0:
                        ast_v = float(ast_rows.sort_values("dt").iloc[-1]["value"])
                        liab_v = float(liab_rows.sort_values("dt").iloc[-1]["value"])
                        if (ast_v - liab_v) > 0:
                            bvps_val = (ast_v - liab_v) / shares
    except Exception:
        pass

    if not cap_val or cap_val <= 0:
        mkt_cap = info_dict.get("marketCap")
        shares_out = info_dict.get("sharesOutstanding") or info_dict.get("impliedSharesOutstanding")
        if mkt_cap and mkt_cap > 0 and latest_close > 0:
            cap_val = ((mkt_cap / latest_close) * 10) / 1e8
        elif shares_out and shares_out > 0:
            cap_val = (shares_out * 10) / 1e8

    if cap_val and cap_val > 0:
        out["cap_b"] = f"{cap_val:.2f}億"

    if not bvps_val or bvps_val <= 0:
        pb = info_dict.get("priceToBook")
        if pb and float(pb) > 0 and latest_close > 0:
            bvps_val = latest_close / float(pb)

    if bvps_val and bvps_val > 0:
        out["bvps"] = f"{bvps_val:.2f}元"

    return out

def build_fundamental_summary(stock_name, yr_data, selected_year, pe_now, pe_min_num, pe_max_num, pb_now):
    """根據財報數據與歷史 PE 區間，自動生成基本面狀態與趨勢分析"""
    bullets = []

    # 1. 營收與成長動能
    yoy = yr_data.get("num_yoy")
    if yoy is not None:
        if yoy >= 20:
            bullets.append(f"**營收動能強勁：** {yr_data['period_tag']}營收年增達 **{yoy:+.1f}%**，業務處於高速擴張期。")
        elif yoy > 0:
            bullets.append(f"**營收穩健成長：** {yr_data['period_tag']}營收年增 **{yoy:+.1f}%**，營運維持正向軌道。")
        else:
            bullets.append(f"**營收動能放緩：** {yr_data['period_tag']}營收年減 **{yoy:.1f}%**，須持續追蹤後續接單回溫狀況。")

    # 2. 獲利結構趨勢（對比最新單季 vs 年度累計）
    q_opm, yr_opm = yr_data.get("num_q_opm"), yr_data.get("num_opm")
    q_gm, yr_gm = yr_data.get("num_q_gm"), yr_data.get("num_gm")
    q_eps = yr_data.get("num_q_eps")
    if q_opm is not None and yr_opm is not None:
        if q_opm > yr_opm + 0.5:
            bullets.append(f"**本業獲利轉強：** {yr_data['latest_q_tag']}營益率（**{q_opm:.1f}%**）優於 {yr_data['period_tag']}水準（{yr_opm:.1f}%），產品組合或規模經濟持續改善。")
        elif q_opm < yr_opm - 1.0:
            bullets.append(f"**利潤率短期承壓：** {yr_data['latest_q_tag']}營益率（**{q_opm:.1f}%**）較 {yr_data['period_tag']}（{yr_opm:.1f}%）略為收斂，留意費用或匯率影響。")
        else:
            bullets.append(f"**獲利結構穩定：** {yr_data['latest_q_tag']}毛利率 **{q_gm:.1f}%**、營益率 **{q_opm:.1f}%**，本業獲利能力維持穩健水準。")
    elif q_eps is not None:
        bullets.append(f"**最新單季獲利：** {yr_data['latest_q_tag']}單季 EPS 為 **{q_eps:.2f} 元**。")

    # 3. 估值位階判讀
    if pe_now and 0 < pe_now < 200 and pe_min_num and pe_max_num and pe_max_num > pe_min_num:
        pos = (pe_now - pe_min_num) / (pe_max_num - pe_min_num)
        if pos <= 0.3:
            zone = "偏低安全區（下緣）"
        elif pos <= 0.7:
            zone = "合理中間區間"
        else:
            zone = "偏高樂觀區（上緣）"
        bullets.append(f"**估值位階評估：** 目前本益比 **{pe_now:.1f} 倍**，對照 {selected_year} 年歷史區間（{pe_min_num:.1f}～{pe_max_num:.1f} 倍）處於**{zone}**。")
    elif pb_now:
        bullets.append(f"**淨值比估值參考：** 目前股價淨值比（P/B）為 **{pb_now:.2f} 倍**，可搭配最新單季 EPS 轉盈進度評估下檔支撐。")

    if not bullets:
        return "目前財報與估值資料仍在彙整中，可切換不同查詢年度觀察歷年獲利變化。"
    return "\n".join([f"• {b}" for b in bullets])

def build_chip_summary(pivot_inst, margin_df):
    """根據三大法人買賣超與融資餘額走勢，自動生成籌碼狀態與趨勢分析"""
    bullets = []

    if not pivot_inst.empty:
        total_daily = pivot_inst.sum(axis=1)
        net_5d = total_daily.tail(5).sum()
        net_20d = total_daily.tail(20).sum()

        # 找出近 20 日買超/賣超主力法人
        sum_by_inst = pivot_inst.tail(20).sum()
        top_buyer = sum_by_inst.idxmax()
        top_buyer_val = sum_by_inst.max()
        top_seller = sum_by_inst.idxmin()
        top_seller_val = sum_by_inst.min()

        if net_5d > 0 and net_20d > 0:
            status = "🟢 短線與波段同步偏多（法人持續吸籌）"
        elif net_5d > 0 and net_20d <= 0:
            status = "🟡 波段調節後短線轉買（籌碼初步止穩）"
        elif net_5d <= 0 and net_20d > 0:
            status = "🟡 波段偏多但短線遇獲利調節（高檔震盪）"
        else:
            status = "🔴 短線與波段同步偏弱（法人連續站在賣方）"

        bullets.append(f"**法人總體動向：** {status}。近 5 日三大法人合計 **{net_5d:+,.0f} 張**，近 20 日累計 **{net_20d:+,.0f} 張**。")

        detail_parts = []
        if top_buyer_val > 50:
            detail_parts.append(f"{top_buyer}買超 {top_buyer_val:,.0f} 張為主力")
        if top_seller_val < -50:
            detail_parts.append(f"{top_seller}調節 {abs(top_seller_val):,.0f} 張")
        if detail_parts:
            bullets.append(f"**法人結構拆解：** 近 20 日以{'，'.join(detail_parts)}。")

    if not margin_df.empty and len(margin_df) >= 2:
        col_m = margin_df.columns[0]
        m_now = margin_df[col_m].iloc[-1]
        m_prev10 = margin_df[col_m].iloc[-min(10, len(margin_df))]
        m_diff = m_now - m_prev10
        if m_diff < -50:
            bullets.append(f"**融資籌碼沉澱：** 近 10 日融資減少 **{abs(m_diff):,.0f} 張**（目前餘額 {m_now:,.0f} 張），浮額清洗有助於籌碼安定。")
        elif m_diff > 100:
            bullets.append(f"**融資餘額增加：** 近 10 日融資增加 **{m_diff:,.0f} 張**（目前餘額 {m_now:,.0f} 張），留意散戶追價或高檔融資浮額。")
        else:
            bullets.append(f"**融資水位平穩：** 目前融資餘額 **{m_now:,.0f} 張**（近 10 日變動 {m_diff:+,.0f} 張），散戶槓桿變化不大。")

    if not bullets:
        return "目前暫無足夠的近期法人與融資序列資料可供判讀。"
    return "\n".join([f"• {b}" for b in bullets])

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

# ================= TAB 2: 基本面（全螢幕貼合雙表格 + 趨勢總結分析） =================
with tab2:
    df_fin, df_bs = pd.DataFrame(), pd.DataFrame()
    try:
        df_fin, df_bs = get_fundamental_history(stock_id)
    except Exception:
        pass

    hist_years_df = hist_df.copy()
    hist_years_df.index = pd.to_datetime(hist_years_df.index).tz_localize(None)
    available_years = sorted(hist_years_df.index.year.unique().tolist(), reverse=True)

    default_idx = 1 if (len(available_years) > 1 and available_years[0] == datetime.now().year) else 0
    selected_year = st.selectbox("📅 選擇查詢年度（同步切換財報與 PE 區間）：", available_years, index=default_idx)

    yr_data = get_yearly_fundamentals(df_fin, df_bs, info_dict, latest_close, preset_cap, selected_year)

    # 計算選定年度最高股價與 PE 區間
    year_prices = hist_years_df[hist_years_df.index.year == selected_year]
    max_price_str, min_price_str = "N/A", "N/A"
    pe_max_str, pe_min_str, pe_avg_str = "N/A", "N/A", "N/A"
    pe_min_num, pe_max_num = None, None
    pe_note = f"※ {selected_year} 年 PE 區間依各季滾動四季（TTM）真實 EPS 計算。"

    if not year_prices.empty:
        max_p = year_prices["High"].max()
        max_d = year_prices["High"].idxmax().strftime("%m/%d")
        min_p = year_prices["Low"].min()
        min_d = year_prices["Low"].idxmin().strftime("%m/%d")
        max_price_str = f"{max_p:.1f}元 ({max_d})"
        min_price_str = f"{min_p:.1f}元 ({min_d})"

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
                        pe_max_num = float((valid_pe['High'] / valid_pe['ttm_eps']).max())
                        pe_min_num = float((valid_pe['Low'] / valid_pe['ttm_eps']).min())
                        pe_max_str = f"{pe_max_num:.1f}倍"
                        pe_min_str = f"{pe_min_num:.1f}倍"
                        pe_avg_str = f"{(valid_pe['Close'] / valid_pe['ttm_eps']).mean():.1f}倍"
                    elif (merged["ttm_eps"] <= 0).any():
                        pe_max_str = pe_min_str = pe_avg_str = "虧損無PE"
                        pe_note = f"※ {selected_year} 年滾動四季 EPS 為負值，故不計算本益比。"
        except Exception:
            pass

        if pe_max_str == "N/A":
            curr_eps = info_dict.get("trailingEps")
            if curr_eps and curr_eps > 0:
                pe_max_num = float(max_p / curr_eps)
                pe_min_num = float(min_p / curr_eps)
                pe_max_str = f"{pe_max_num:.1f}倍"
                pe_min_str = f"{pe_min_num:.1f}倍"
                pe_avg_str = f"{(year_prices['Close'].mean() / curr_eps):.1f}倍"
                pe_note = "※ 新掛牌股缺乏完整四季歷史季報，暫以最新近四季 EPS 估算。"

    pe_now = info_dict.get("trailingPE")
    fwd_pe_now = info_dict.get("forwardPE")
    pb_now = info_dict.get("priceToBook")
    div_now = info_dict.get("dividendYield")

    # 基本面狀態與趨勢總結卡片
    fund_summary = build_fundamental_summary(stock_name, yr_data, selected_year, pe_now, pe_min_num, pe_max_num, pb_now)
    st.info(f"**🧭 {stock_name} 基本面狀態與趨勢分析**\n\n{fund_summary}")

    # 表格 1：年度財報與基本面核心總表
    st.markdown(f"**📊 {yr_data['period_tag']} 財報與基本面總表**")
    fin_rows = [
        {"項目": "營業收入", yr_data["period_tag"]: yr_data["rev_b"], yr_data["latest_q_tag"]: "—"},
        {"項目": "營收年增", yr_data["period_tag"]: yr_data["rev_yoy"], yr_data["latest_q_tag"]: "—"},
        {"項目": "毛利率", yr_data["period_tag"]: yr_data["gm"], yr_data["latest_q_tag"]: yr_data["q_gm"]},
        {"項目": "營益率", yr_data["period_tag"]: yr_data["opm"], yr_data["latest_q_tag"]: yr_data["q_opm"]},
        {"項目": "淨利率", yr_data["period_tag"]: yr_data["npm"], yr_data["latest_q_tag"]: yr_data["q_npm"]},
        {"項目": "EPS", yr_data["period_tag"]: yr_data["eps"], yr_data["latest_q_tag"]: yr_data["q_eps"]},
        {"項目": "股本", yr_data["period_tag"]: yr_data["cap_b"], yr_data["latest_q_tag"]: "—"},
        {"項目": "每股淨值", yr_data["period_tag"]: yr_data["bvps"], yr_data["latest_q_tag"]: "—"},
    ]
    st.table(pd.DataFrame(fin_rows).set_index("項目"))

    # 表格 2：年度股價區間與本益比估值對照表
    st.markdown(f"**📈 {selected_year} 年股價區間與本益比（PE）估值表**")
    val_rows = [
        {
            f"{selected_year}歷史區間": f"最高價：{max_price_str}",
            "目前即時估值": f"本益比：{pe_now:.1f}倍" if (pe_now and 0 < pe_now < 200) else "本益比：N/A"
        },
        {
            f"{selected_year}歷史區間": f"最低價：{min_price_str}",
            "目前即時估值": f"預估PE：{fwd_pe_now:.1f}倍" if (fwd_pe_now and 0 < fwd_pe_now < 200) else "預估PE：N/A"
        },
        {
            f"{selected_year}歷史區間": f"最高PE：{pe_max_str}",
            "目前即時估值": f"淨值比：{pb_now:.2f}倍" if pb_now else "淨值比：N/A"
        },
        {
            f"{selected_year}歷史區間": f"平均PE：{pe_avg_str}／低{pe_min_str}",
            "目前即時估值": f"殖利率：{div_now:.2f}%" if div_now else "殖利率：N/A"
        }
    ]
    st.table(pd.DataFrame(val_rows))
    st.caption(pe_note)

# ================= TAB 3: 籌碼面（含趨勢與目前狀態總結） =================
with tab3:
    try:
        df_inst, df_margin = get_chip_data(stock_id, days=45)
        pivot_inst = pd.DataFrame()
        margin_df = pd.DataFrame()

        if not df_inst.empty:
            df_inst["net_shares"] = (df_inst["buy"] - df_inst["sell"]) / 1000
            pivot_inst = df_inst.pivot_table(
                index="date", columns="name", values="net_shares", aggfunc="sum"
            ).fillna(0)

        if not df_margin.empty and "MarginPurchaseTodayBalance" in df_margin.columns:
            margin_df = df_margin[["date", "MarginPurchaseTodayBalance"]].copy()
            margin_df.columns = ["日期", "融資餘額(張)"]
            margin_df.set_index("日期", inplace=True)

        # 籌碼面狀態與趨勢總結卡片
        chip_summary = build_chip_summary(pivot_inst, margin_df)
        st.info(f"**🧭 {stock_name} 籌碼面狀態與趨勢分析**\n\n{chip_summary}")

        st.markdown("**🏦 近 30 日三大法人買賣超（張）**")
        if not pivot_inst.empty:
            st.bar_chart(pivot_inst.tail(22), height=260)
            with st.expander("📋 查看近 10 日法人買賣超明細表"):
                st.dataframe(pivot_inst.tail(10).sort_index(ascending=False), use_container_width=True)
        else:
            st.info("暫無近期三大法人資料（興櫃或假日未更新）。")

        st.divider()
        st.markdown("**💳 近 30 日融資餘額走勢（張）**")
        if not margin_df.empty:
            st.line_chart(margin_df.tail(22), height=220)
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