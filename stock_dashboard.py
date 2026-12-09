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
import base64

# 1. 手機直向螢幕最佳化設定
st.set_page_config(page_title="我的台股隨身儀表板", page_icon="📱", layout="centered")

st.markdown("""
<style>
.block-container { padding-top: 1.0rem; padding-bottom: 2rem; padding-left: 1rem; padding-right: 1rem; }
div[data-testid="stMetricValue"] { font-size: 1.35rem; }
.tv-card {
    background: #f8f9fa;
    border: 1px solid #e0e3eb;
    border-radius: 12px;
    padding: 12px 14px;
    margin-bottom: 10px;
}
.idx-box {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    padding: 8px 10px;
    flex: 1;
}
</style>
""", unsafe_allow_html=True)

# 頂部標題與盤中一鍵即時重整按鈕
top_c1, top_c2 = st.columns([0.72, 0.28])
with top_c1:
    st.markdown("### 📱 台股隨身決策儀表板")
with top_c2:
    if st.button("🔄 更新報價", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

# 2. 資料抓取函式（日內報價快取 60 秒以支援盤中即時查看，並過濾 NaN 避免凌晨出現 nan）
@st.cache_data(ttl=60)
def get_realtime_quote(ticker):
    stock = yf.Ticker(ticker)
    intra = stock.history(period="5d", interval="5m")
    daily_5d = stock.history(period="5d", interval="1d")
    if not intra.empty:
        intra = intra.dropna(subset=["Close"])
    if not daily_5d.empty:
        daily_5d = daily_5d.dropna(subset=["Close"])
    return intra, daily_5d

@st.cache_data(ttl=60)
def get_taiwan_market_indices():
    """抓取加權指數(^TWII)與櫃買指數(^TWOII)即時行情"""
    def fetch_idx(tickers):
        for tk in tickers:
            try:
                t_obj = yf.Ticker(tk)
                intra = t_obj.history(period="5d", interval="5m")
                daily = t_obj.history(period="5d", interval="1d")
                if not intra.empty:
                    intra = intra.dropna(subset=["Close"])
                if not daily.empty:
                    daily = daily.dropna(subset=["Close"])
                if daily.empty and intra.empty:
                    continue
                prev_c = float(daily["Close"].iloc[-2]) if len(daily) >= 2 else float(daily["Open"].iloc[-1])
                op = float(daily["Open"].iloc[-1]) if not daily.empty else float(intra["Open"].iloc[0])
                hi = float(daily["High"].iloc[-1]) if not daily.empty else float(intra["High"].max())
                lo = float(daily["Low"].iloc[-1]) if not daily.empty else float(intra["Low"].min())
                cl = float(daily["Close"].iloc[-1]) if not daily.empty else float(intra["Close"].iloc[-1])
                t_str = daily.index[-1].strftime("%m/%d") if not daily.empty else ""

                if not intra.empty:
                    last_d = intra.index.date[-1]
                    t_intra = intra[intra.index.date == last_d]
                    if not t_intra.empty:
                        op = float(t_intra["Open"].iloc[0])
                        hi = max(hi, float(t_intra["High"].max()))
                        lo = min(lo, float(t_intra["Low"].min()))
                        cl = float(t_intra["Close"].iloc[-1])
                        t_str = t_intra.index[-1].strftime("%H:%M")

                chg = cl - prev_c
                chg_pct = (chg / prev_c) * 100 if prev_c > 0 else 0.0
                return {
                    "open": op, "high": hi, "low": lo, "close": cl,
                    "chg": chg, "chg_pct": chg_pct, "time": t_str, "valid": True
                }
            except Exception:
                continue
        return {"valid": False}

    twii = fetch_idx(["^TWII"])
    twoii = fetch_idx(["^TWOII", "006201.TWO"])
    return twii, twoii

def render_mini_kbar(open_p, high_p, low_p, close_p, w=14, h=30):
    total_r = high_p - low_p
    c = "#d32f2f" if close_p > open_p else ("#2e7d32" if close_p < open_p else "#616161")
    if total_r <= 0:
        return f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="margin-right:6px;"><rect x="2" y="{h//2 - 2}" width="{w-4}" height="4" fill="{c}" rx="1"/></svg>'

    def to_y(v):
        return 2 + ((high_p - v) / total_r) * (h - 4)

    yh, yl, yo, yc = to_y(high_p), to_y(low_p), to_y(open_p), to_y(close_p)
    b_top = min(yo, yc)
    b_h = max(abs(yc - yo), 2.5)
    cx = w / 2
    return (
        f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="margin-right:6px;flex-shrink:0;">'
        f'<line x1="{cx}" y1="{yh:.1f}" x2="{cx}" y2="{yl:.1f}" stroke="{c}" stroke-width="1.6" stroke-linecap="round"/>'
        f'<rect x="3" y="{b_top:.1f}" width="{w-6}" height="{b_h:.1f}" fill="{c}" rx="1"/>'
        f'</svg>'
    )

def render_tw_kbar_svg(open_p, high_p, low_p, close_p):
    total_range = high_p - low_p
    if total_range <= 0:
        color = "#d32f2f" if close_p >= open_p else "#2e7d32"
        label = "紅K" if close_p >= open_p else "綠K"
        return (
            f'<div style="display:inline-flex;flex-direction:column;align-items:center;justify-content:center;margin-right:10px;">'
            f'<svg width="26" height="46" viewBox="0 0 26 46"><rect x="4" y="21" width="18" height="4" fill="{color}" rx="1"/></svg>'
            f'<span style="font-size:10px;font-weight:700;color:{color};line-height:1;">{label}</span></div>'
        )

    def to_y(val):
        return 4 + ((high_p - val) / total_range) * 38

    y_high, y_low, y_open, y_close = to_y(high_p), to_y(low_p), to_y(open_p), to_y(close_p)
    body_top = min(y_open, y_close)
    body_height = max(abs(y_close - y_open), 3.0)

    if close_p > open_p:
        color, label = "#d32f2f", "紅K"
    elif close_p < open_p:
        color, label = "#2e7d32", "綠K"
    else:
        color, label = "#616161", "平盤"

    return (
        f'<div style="display:inline-flex;flex-direction:column;align-items:center;justify-content:center;margin-right:10px;">'
        f'<svg width="26" height="46" viewBox="0 0 26 46">'
        f'<line x1="13" y1="{y_high:.1f}" x2="13" y2="{y_low:.1f}" stroke="{color}" stroke-width="2.2" stroke-linecap="round"/>'
        f'<rect x="6" y="{body_top:.1f}" width="14" height="{body_height:.1f}" fill="{color}" rx="1.5"/>'
        f'</svg>'
        f'<span style="font-size:10px;font-weight:700;color:{color};line-height:1;">{label}</span>'
        f'</div>'
    )

# 3. 頂部即時「上市大盤（加權指數）＋ 上櫃（櫃買指數）」雙欄看板
twii_data, twoii_data = get_taiwan_market_indices()

def format_idx_card(title, data):
    if not data.get("valid"):
        return f'<div class="idx-box"><div style="font-size:12px;font-weight:700;color:#475569;">{title}</div><div style="font-size:13px;color:#94a3b8;margin-top:4px;">暫無報價</div></div>'
    chg = data["chg"]
    pct = data["chg_pct"]
    c = "#d32f2f" if chg > 0 else ("#2e7d32" if chg < 0 else "#424242")
    arr = "▲" if chg > 0 else ("▼" if chg < 0 else "▬")
    k_svg = render_mini_kbar(data["open"], data["high"], data["low"], data["close"])
    return (
        f'<div class="idx-box">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:2px;">'
        f'<span style="font-size:12px;font-weight:700;color:#334155;">{title}</span>'
        f'<span style="font-size:10px;color:#64748b;">{data["time"]}</span>'
        f'</div>'
        f'<div style="display:flex;align-items:center;">'
        f'{k_svg}'
        f'<div>'
        f'<div style="font-size:16px;font-weight:800;color:{c};line-height:1.15;">{data["close"]:,.2f}</div>'
        f'<div style="font-size:11px;font-weight:700;color:{c};">{arr} {chg:+.2f} ({pct:+.2f}%)</div>'
        f'</div></div></div>'
    )

market_row_html = (
    f'<div style="display:flex;gap:8px;margin-bottom:10px;">'
    f'{format_idx_card("🇹🇼 加權(上市)", twii_data)}'
    f'{format_idx_card("🏢 櫃買(上櫃)", twoii_data)}'
    f'</div>'
)
st.markdown(market_row_html, unsafe_allow_html=True)

# 4. 自選股清單管理系統
DEFAULT_WATCHLIST = [
    {"id": "8210", "name": "勤誠", "market": ".TW", "cost": 750.0, "kw": "AI伺服器 液冷機櫃 GB300", "cap": 12.06},
    {"id": "2374", "name": "佳能", "market": ".TW", "cost": 71.0,  "kw": "機器人視覺 車載鏡頭 光學", "cap": 28.82},
    {"id": "3032", "name": "偉訓", "market": ".TW", "cost": 71.8,  "kw": "AI電源 水冷機櫃 散熱", "cap": 11.24},
    {"id": "4585", "name": "達明", "market": ".TW", "cost": 311.0, "kw": "協作機器人 人形機器人 實體AI", "cap": 11.42},
    {"id": "6285", "name": "啟碁", "market": ".TW", "cost": 0.0,   "kw": "低軌衛星 網通 800G交換器", "cap": 48.20},
    {"id": "2327", "name": "國巨", "market": ".TW", "cost": 0.0,   "kw": "AI被動元件 鉭質電容 感測器", "cap": 51.80},
    {"id": "2395", "name": "研華", "market": ".TW", "cost": 0.0,   "kw": "邊緣AI 工業電腦", "cap": 86.40},
]

def sync_watchlist_to_url(wl):
    try:
        raw = json.dumps(wl, ensure_ascii=False, separators=(",", ":"))
        encoded = base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")
        st.query_params["wl"] = encoded
    except Exception:
        pass

if "watchlist" not in st.session_state:
    loaded_wl = None
    if "wl" in st.query_params:
        try:
            decoded = base64.urlsafe_b64decode(st.query_params["wl"].encode("ascii")).decode("utf-8")
            parsed = json.loads(decoded)
            if isinstance(parsed, list) and len(parsed) > 0:
                loaded_wl = parsed
        except Exception:
            loaded_wl = None
    st.session_state.watchlist = loaded_wl if loaded_wl else [dict(item) for item in DEFAULT_WATCHLIST]

watchlist = st.session_state.watchlist

option_labels = []
for item in watchlist:
    cost_txt = f" (成本 {item['cost']:.1f} 元)" if item["cost"] > 0 else " (觀察中)"
    option_labels.append(f"{item['id']} {item['name']}{cost_txt}")
option_labels.append("🔍 臨時查詢其他台股...")

selected_idx = st.selectbox(
    "👇 點擊切換追蹤股票：",
    range(len(option_labels)),
    format_func=lambda i: option_labels[i]
)

with st.expander("⚙️ 管理自選股清單（新增／刪除／修改成本）"):
    st.markdown("**➕ 新增自選股**")
    add_c1, add_c2 = st.columns(2)
    with add_c1:
        new_id = st.text_input("股票代號（如 2330）：", key="wl_new_id").strip()
        new_mkt = st.selectbox("市場別：", [".TW (上市)", ".TWO (上櫃)"], key="wl_new_mkt").split(" ")[0]
    with add_c2:
        new_name = st.text_input("股票名稱（如 台積電）：", key="wl_new_name").strip()
        new_cost = st.number_input("買進成本（0為觀察股）：", min_value=0.0, value=0.0, step=0.5, key="wl_new_cost")
    new_kw = st.text_input("產業新聞關鍵字（選填）：", value="AI 科技", key="wl_new_kw").strip()

    if st.button("✅ 加入自選股清單", use_container_width=True):
        if not new_id or not new_name:
            st.warning("請輸入股票代號與股票名稱！")
        elif any(x["id"] == new_id for x in watchlist):
            st.warning(f"代號 {new_id} 已經在清單中囉！")
        else:
            watchlist.append({
                "id": new_id,
                "name": new_name,
                "market": new_mkt,
                "cost": float(new_cost),
                "kw": new_kw if new_kw else new_name,
                "cap": 0.0
            })
            st.session_state.watchlist = watchlist
            sync_watchlist_to_url(watchlist)
            st.success(f"已將 {new_id} {new_name} 加入清單！（更新瀏覽器書籤即可永久保留）")
            st.rerun()

    st.divider()
    st.markdown("**📋 目前自選股管理（可直接修改成本或刪除）**")
    for idx, item in enumerate(watchlist):
        row_c1, row_c2, row_c3 = st.columns([0.42, 0.36, 0.22])
        with row_c1:
            st.markdown(f"<div style='padding-top:8px;font-size:14px;font-weight:700;'>{item['id']} {item['name']}</div>", unsafe_allow_html=True)
        with row_c2:
            updated_c = st.number_input(
                "成本",
                min_value=0.0,
                value=float(item["cost"]),
                step=0.5,
                key=f"edit_cost_{item['id']}_{idx}",
                label_visibility="collapsed"
            )
            if updated_c != float(item["cost"]):
                watchlist[idx]["cost"] = float(updated_c)
                st.session_state.watchlist = watchlist
                sync_watchlist_to_url(watchlist)
                st.rerun()
        with row_c3:
            if len(watchlist) > 1:
                if st.button("🗑️ 刪除", key=f"del_wl_{item['id']}_{idx}", use_container_width=True):
                    watchlist.pop(idx)
                    st.session_state.watchlist = watchlist
                    sync_watchlist_to_url(watchlist)
                    st.rerun()
            else:
                st.caption("至少留1檔")

    st.divider()
    if st.button("🔄 復原為預設七檔（勤誠/佳能/偉訓/達明/啟碁/國巨/研華）", use_container_width=True):
        st.session_state.watchlist = [dict(item) for item in DEFAULT_WATCHLIST]
        if "wl" in st.query_params:
            del st.query_params["wl"]
        st.rerun()

if selected_idx == len(watchlist):
    col_in1, col_in2 = st.columns(2)
    with col_in1:
        stock_id = st.text_input("股票代號（如 3231）：", "3231").strip()
        market_suffix = st.selectbox("市場別：", [".TW (上市)", ".TWO (上櫃)"], key="tmp_mkt").split(" ")[0]
    with col_in2:
        stock_name = st.text_input("股票名稱（如 緯創）：", "緯創").strip()
        my_cost = st.number_input("買進成本（0為無持股）：", min_value=0.0, value=0.0, step=0.5, key="tmp_cost")
    industry_kw = st.text_input("產業新聞關鍵字：", "AI伺服器", key="tmp_kw").strip()
    preset_cap = 0.0
else:
    curr_item = watchlist[selected_idx]
    stock_id = curr_item["id"]
    stock_name = curr_item["name"]
    market_suffix = curr_item["market"]
    industry_kw = curr_item["kw"]
    preset_cap = curr_item.get("cap", 0.0)
    my_cost = st.number_input(
        f"💰 {stock_name} 買進成本價（可手動微調）：",
        min_value=0.0,
        value=float(curr_item["cost"]),
        step=0.5,
        key=f"main_cost_{stock_id}"
    )

ticker_symbol = f"{stock_id}{market_suffix}"

# 5. 資料抓取與 AI 分析函式（含雙軌加權新聞引擎）
@st.cache_data(ttl=1800)
def get_stock_data(ticker, period_years="10y"):
    stock = yf.Ticker(ticker)
    hist = stock.history(period=period_years)
    if not hist.empty:
        hist = hist.dropna(subset=["Close"])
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
def get_google_news(query, max_items=6, days_limit=14, tag_label="近期動態"):
    dated_query = f"{query} when:{days_limit}d"
    encoded_query = urllib.parse.quote(dated_query)
    rss_url = f"https://news.google.com/rss/search?q={encoded_query}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    feed = feedparser.parse(rss_url)
    cutoff_dt = datetime.now() - timedelta(days=days_limit)
    valid_entries = []
    for entry in feed.entries:
        pub_parsed = getattr(entry, "published_parsed", None)
        if pub_parsed:
            pub_dt = datetime(*pub_parsed[:6])
            if pub_dt < cutoff_dt:
                continue
            entry["tw_date"] = (pub_dt + timedelta(hours=8)).strftime("%Y/%m/%d")
            entry["sort_ts"] = pub_dt.timestamp()
        else:
            entry["tw_date"] = "近期"
            entry["sort_ts"] = 0
        entry["news_tag"] = tag_label
        valid_entries.append(entry)
    valid_entries.sort(key=lambda x: x["sort_ts"], reverse=True)
    return valid_entries[:max_items]

@st.cache_data(ttl=1800)
def get_weighted_stock_news(stock_name, stock_id, industry_kw):
    """雙軌權重抓取：70% 近14天即時動態 + 30% 半年內高權重重大背景"""
    recent_stock = get_google_news(f"{stock_name} {stock_id} 營收 OR 財報 OR 法說 OR 訂單 OR 股票", max_items=5, days_limit=14, tag_label="近期動態")
    recent_ind = get_google_news(f"{industry_kw} 產業 趨勢", max_items=3, days_limit=14, tag_label="近期產業")

    # 半年內重大事件（排除純短線漲跌播報，聚焦結構性大事件）
    major_raw = get_google_news(
        f"{stock_name} {stock_id} 併購 OR 擴廠 OR 認證 OR 訴訟 OR 破產 OR 減資 OR 增資 OR 產能",
        max_items=6, days_limit=180, tag_label="年度重大背景"
    )
    noise_words = ["漲停", "跌停", "盤中", "外資買超", "投信買超", "三大法人", "股價表現"]
    seen_titles = {e.title[:16] for e in (recent_stock + recent_ind)}
    major_filtered = []
    for m in major_raw:
        if m.title[:16] in seen_titles:
            continue
        if any(nw in m.title for nw in noise_words):
            continue
        seen_titles.add(m.title[:16])
        major_filtered.append(m)
        if len(major_filtered) >= 3:
            break

    return recent_stock + recent_ind, major_filtered

@st.cache_data(ttl=3600)
def analyze_news_with_ai(api_key, stock_id, stock_name, my_cost, latest_price, raw_news_text):
    today_str = datetime.now().strftime("%Y/%m/%d")
    client = genai.Client(api_key=api_key)
    prompt = f"""
    你是一位專業的台股產業分析師。今天是 {today_str}。請根據以下「雙軌權重新聞列表（70% 近14天即時動態 ＋ 30% 半年內年度重大背景）」，針對【{stock_name} ({stock_id})】進行整理與分析。
    目前市價：{latest_price:.2f} 元，投資人持有成本：{my_cost:.2f} 元。

    【抓取新聞列表】：
    {raw_news_text}

    請嚴格以 JSON 格式回傳分析結果（不要包含 markdown 標記 ```json），格式如下：
    {{
      "overall_sentiment": "偏多 / 中性震盪 / 偏空（三選一，以近14天營運與營收動態為主）",
      "executive_summary": "用2~3句話白話總結：先講近14天最新營運與產業動態，再簡要說明重大背景事件目前的延續進度（務必標明發生月份），最後針對投資人成本位階給予操作提醒。",
      "table_rows": [
        {{
          "屬性與時間地點": "標明性質、日期與發生地點（例如：🔴 近期・12/08・台灣 或 📌 重大背景・08/05・美國）",
          "面向": "營收財報 / 產業趨勢 / 營運訂單 / 重大事件追蹤",
          "動態摘要": "濃縮成一句精準重點（25字以內）；若為重大背景事件，請說明對年底或明年的後續影響，勿重述當年單日漲跌",
          "多空解讀": "🔴 利多 / 🟡 中性 / 🟢 利空",
          "對股價實質影響": "說明短線催化或中長線實質獲利動能（28字以內）"
        }}
      ]
    }}
    請產出 4 到 5 筆 table_rows（維持約 3 筆近期動態 + 1～2 筆重大背景事件的比例），去除重複雜訊。（依台股習慣，利多用 🔴 紅燈、利空用 🟢 綠燈）
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    clean_text = response.text.strip().removeprefix("```json").removesuffix("```").strip()
    return json.loads(clean_text)

@st.cache_data(ttl=3600)
def analyze_global_events_with_ai(api_key, raw_global_news):
    today_str = datetime.now().strftime("%Y/%m/%d")
    client = genai.Client(api_key=api_key)
    prompt = f"""
    你是一位專門為台股投資人整理晨間國際重點的財經編輯。今天是 {today_str}。請從以下近7日國際新聞標題中，挑選出最可能影響股市與科技投資的 4 到 5 件最新國際大事，用「極簡、白話、好讀」的方式整理。

    【近7日國際新聞列表】：
    {raw_global_news}

    請嚴格以 JSON 格式回傳（不要包含 markdown 標記 ```json），格式如下：
    {{
      "market_mood": "一句話總結今日全球市場風向（25字以內）",
      "events": [
        {{
          "title": "事件精簡標題（15字以內）",
          "time_location": "具體日期・國家或地區（例如：12/09・美國華府）",
          "impact_tag": "🔴 偏多刺激 / 🟢 偏空警戒 / 🟡 中性觀察",
          "summary": "一句白話說明發生什麼事及對台股/科技股的影響（35字以內）"
        }}
      ]
    }}
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    clean_text = response.text.strip().removeprefix("```json").removesuffix("```").strip()
    return json.loads(clean_text)

@st.cache_data(ttl=1800)
def generate_portfolio_intel_briefing(api_key, portfolio_news_text):
    """七檔持股每日盤前情報員深度簡報"""
    today_str = datetime.now().strftime("%Y/%m/%d")
    client = genai.Client(api_key=api_key)
    prompt = f"""
    你是一位專屬的台股首席情報員。今天是 {today_str}。投資人持有七檔核心持股：勤誠(8210)、佳能(2374)、偉訓(3032)、達明(4585)、啟碁(6285)、國巨(2327)、研華(2395)。
    請根據以下剛剛從各財經新聞與公開資訊關鍵字抓回來的「近14天最新標題」，整理一份『每日盤前持股動向簡報』。

    【各檔最新抓取新聞】：
    {portfolio_news_text}

    請嚴格以 JSON 格式回傳（不要包含 markdown 標記 ```json），格式如下：
    {{
      "brief_overview": "用2句話總結今日七檔持股整體消息面重點與產業風向。",
      "stocks": [
        {{
          "code_name": "8210 勤誠",
          "time_location": "具體日期・發生地點（例如：12/08・台灣，無新訊則寫 近期・台灣）",
          "signal": "🔴 利多催化 / 🟡 持平觀察 / 🟢 留意風險",
          "headline": "一句話提煉該股最新實質動態、營收或供應鏈重點（35字以內）；若近兩週無重大新聞則寫『近兩週無重大突發重訊，維持既有出貨節奏，建議追蹤月營收與法說動態』。"
        }}
      ]
    }}
    請確保清單中每一檔股票都有對應一筆整理結果，依台股習慣利多用 🔴、利空用 🟢。
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    clean_text = response.text.strip().removeprefix("```json").removesuffix("```").strip()
    return json.loads(clean_text)
    def get_yearly_fundamentals(df_fin, df_bs, info_dict, latest_close, preset_cap, target_year):
    out = {
        "period_tag": f"{target_year}全年",
        "latest_q_tag": "最新單季",
        "rev_b": "無資料", "rev_yoy": "無資料",
        "gm": "無資料", "q_gm": "無資料",
        "opm": "無資料", "q_opm": "無資料",
        "npm": "無資料", "q_npm": "無資料",
        "eps": "無資料", "q_eps": "無資料",
        "cap_b": f"{preset_cap:.2f}億" if preset_cap > 0 else "無資料",
        "bvps": "無資料",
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

            yr_df = piv[piv.index.year == target_year]
            if not yr_df.empty:
                q_count = len(yr_df)
                max_q = (yr_df.index[-1].month - 1) // 3 + 1
                out["period_tag"] = f"{target_year}全年" if q_count >= 4 else f"{target_year}第1~{max_q}季"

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

def build_technical_summary(df_tech, latest_close, my_cost):
    """新增：技術面均線排列、量價結構與支撐壓力趨勢分析"""
    if df_tech.empty or len(df_tech) < 20:
        return "目前歷史交易日資料不足，暫無法完整判讀技術面均線趨勢。"

    ma5 = df_tech["MA5"].iloc[-1]
    ma20 = df_tech["MA20"].iloc[-1]
    ma60 = df_tech["MA60"].iloc[-1]
    ma20_prev5 = df_tech["MA20"].iloc[-6] if len(df_tech) >= 25 else ma20
    ma20_slope = "翻揚向上" if ma20 > ma20_prev5 else "下彎走平"

    bullets = []
    # 1. 均線架構與波段趨勢
    if pd.notna(ma60):
        if latest_close > ma5 > ma20 > ma60:
            trend = "🔴 強勢多頭排列（短中長期均線全數向上發散）"
        elif latest_close > ma20 and latest_close > ma60:
            trend = "🔴 中多格局確立（站穩月線與季線之上，拉回找買點）"
        elif latest_close > ma20 and latest_close <= ma60:
            trend = "🟡 跌深反彈轉強（已突破月線，正在挑戰季線反壓）"
        elif latest_close <= ma20 and latest_close > ma60:
            trend = "🟡 高檔回測整理（跌破月線轉弱，回測季線中長線支撐）"
        elif latest_close < ma5 < ma20 < ma60:
            trend = "🟢 空頭排列弱勢（均線蓋頭反壓，等待止跌打底訊號）"
        else:
            trend = "🟡 均線糾結築底（短線方向未明，觀察帶量突破方向）"
        bullets.append(f"**均線趨勢架構：** {trend}。目前月線（{ma20:.1f} 元）呈現**{ma20_slope}**，季線位於 **{ma60:.1f} 元**。")
    else:
        pos_txt = "站上月線偏多" if latest_close > ma20 else "位於月線之下整理"
        bullets.append(f"**均線趨勢架構：** 目前股價{pos_txt}（月線 {ma20:.1f} 元，{ma20_slope}）。")

    # 2. 量價配合動能
    vol_5 = df_tech["Volume"].tail(5).mean()
    vol_20 = df_tech["Volume"].tail(20).mean()
    price_5d_chg = latest_close - df_tech["Close"].iloc[-6] if len(df_tech) >= 6 else 0
    if vol_20 > 0:
        vol_ratio = vol_5 / vol_20
        if price_5d_chg > 0 and vol_ratio >= 1.2:
            vp_txt = f"🔴 **價漲量增攻擊**（近 5 日均量為月均量 {vol_ratio:.1f} 倍，買盤推升力道積極）"
        elif price_5d_chg > 0 and vol_ratio < 0.85:
            vp_txt = f"🟡 **價漲量縮背離**（反彈量能僅月均量 {vol_ratio:.1f} 倍，追價意願較謹慎，留意前高反壓）"
        elif price_5d_chg <= 0 and vol_ratio < 0.85:
            vp_txt = f"🟡 **價跌量縮惜售**（量能萎縮至月均量 {vol_ratio:.1f} 倍，賣壓逐步減輕，觀察止穩紅K）"
        else:
            vp_txt = f"🟢 **帶量下殺調節**（近 5 日量能放大至月均量 {vol_ratio:.1f} 倍且收黑，短線籌碼仍待消化）"
        bullets.append(f"**量價動能檢視：** {vp_txt}。")

    # 3. 關鍵支撐、壓力與持股位階
    recent_20 = df_tech.tail(20)
    sup_20 = recent_20["Low"].min()
    res_20 = recent_20["High"].max()
    bias_20 = ((latest_close - ma20) / ma20) * 100
    cost_note = ""
    if my_cost > 0:
        if latest_close >= my_cost:
            cost_note = f"；已站上您的成本（{my_cost:.1f} 元），可沿 5 日或 20 日均線移動停利"
        else:
            cost_note = f"；您的成本（{my_cost:.1f} 元）位於上方，需先帶量突破月線與前高壓力"
    bullets.append(f"**支撐與壓力區間：** 近 20 日低點支撐 **{sup_20:.1f} 元**、波段高點壓力 **{res_20:.1f} 元**（目前月線乖離率 {bias_20:+.1f}%{cost_note}）。")

    return "\n".join([f"• {b}" for b in bullets])

def build_fundamental_summary(stock_name, yr_data, selected_year, pe_now, pe_min_num, pe_max_num, pb_now):
    bullets = []
    yoy = yr_data.get("num_yoy")
    if yoy is not None:
        if yoy >= 20:
            bullets.append(f"**營收動能強勁：** {yr_data['period_tag']}營收年增達 **{yoy:+.1f}%**，業務處於高速擴張期。")
        elif yoy > 0:
            bullets.append(f"**營收穩健成長：** {yr_data['period_tag']}營收年增 **{yoy:+.1f}%**，營運維持正向軌道。")
        else:
            bullets.append(f"**營收動能放緩：** {yr_data['period_tag']}營收年減 **{yoy:.1f}%**，須持續追蹤後續接單回溫狀況。")

    q_opm, yr_opm = yr_data.get("num_q_opm"), yr_data.get("num_opm")
    q_gm = yr_data.get("num_q_gm")
    q_eps = yr_data.get("num_q_eps")
    if q_opm is not None and yr_opm is not None:
        if q_opm > yr_opm + 0.5:
            bullets.append(f"**本業獲利轉強：** {yr_data['latest_q_tag']}營益率（**{q_opm:.1f}%**）優於 {yr_data['period_tag']}水準（{yr_opm:.1f}%），產品組合或規模經濟持續改善。")
        elif q_opm < yr_opm - 1.0:
            bullets.append(f"**利潤率短期承壓：** {yr_data['latest_q_tag']}營益率（**{q_opm:.1f}%**）較 {yr_data['period_tag']}（{yr_opm:.1f}%）略為收斂，留意費用或匯率影響。")
        else:
            bullets.append(f"**獲利結構穩定：** {yr_data['latest_q_tag']}毛利率 **{q_gm:.1f}%**、營益率 **{q_opm:.1f}%**，本業獲利能力維持穩健水準。")
    elif q_eps is not None:
        bullets.append(f"**最新單季獲利：** {yr_data['latest_q_tag']}單季每股盈餘（EPS）為 **{q_eps:.2f} 元**。")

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
        bullets.append(f"**淨值比估值參考：** 目前股價淨值比為 **{pb_now:.2f} 倍**，可搭配最新單季獲利進度評估下檔支撐。")

    if not bullets:
        return "目前財報與估值資料仍在彙整中，可切換不同查詢年度觀察歷年獲利變化。"
    return "\n".join([f"• {b}" for b in bullets])

def build_chip_summary(pivot_inst, margin_df):
    bullets = []
    if not pivot_inst.empty:
        total_daily = pivot_inst.sum(axis=1)
        net_5d = total_daily.tail(5).sum()
        net_20d = total_daily.tail(20).sum()
        sum_by_inst = pivot_inst.tail(20).sum()
        top_buyer = sum_by_inst.idxmax()
        top_buyer_val = sum_by_inst.max()
        top_seller = sum_by_inst.idxmin()
        top_seller_val = sum_by_inst.min()

        if net_5d > 0 and net_20d > 0:
            status = "🔴 短線與波段同步偏多（法人持續吸籌）"
        elif net_5d > 0 and net_20d <= 0:
            status = "🟡 波段調節後短線轉買（籌碼初步止穩）"
        elif net_5d <= 0 and net_20d > 0:
            status = "🟡 波段偏多但短線遇獲利調節（高檔震盪）"
        else:
            status = "🟢 短線與波段同步偏弱（法人連續站在賣方）"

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

# 6. 載入個股股價與盤中即時數據
with st.spinner(f"正在載入 {stock_id} {stock_name} 最新即時盤勢..."):
    try:
        hist_df, info_dict = get_stock_data(ticker_symbol, "10y")
        if hist_df.empty and market_suffix == ".TW":
            ticker_symbol = f"{stock_id}.TWO"
            hist_df, info_dict = get_stock_data(ticker_symbol, "10y")
        intra_df, daily_5d = get_realtime_quote(ticker_symbol)
    except Exception as e:
        st.error(f"資料載入失敗，請確認代號是否正確：{e}")
        st.stop()

if hist_df.empty:
    st.warning("查無交易資料，請確認股票代號或市場別。")
    st.stop()

# 7. 計算個股每日即時開盤狀況
prev_close = float(hist_df["Close"].iloc[-2]) if len(hist_df) >= 2 else float(hist_df["Open"].iloc[-1])
today_open = float(hist_df["Open"].iloc[-1]) if pd.notna(hist_df["Open"].iloc[-1]) else float(hist_df["Close"].iloc[-1])
today_high = float(hist_df["High"].iloc[-1]) if pd.notna(hist_df["High"].iloc[-1]) else float(hist_df["Close"].iloc[-1])
today_low = float(hist_df["Low"].iloc[-1]) if pd.notna(hist_df["Low"].iloc[-1]) else float(hist_df["Close"].iloc[-1])
latest_close = float(hist_df["Close"].iloc[-1])
today_vol_lots = int(hist_df["Volume"].iloc[-1] / 1000) if pd.notna(hist_df["Volume"].iloc[-1]) else 0
quote_time_str = hist_df.index[-1].strftime("%m/%d 收盤")

if not intra_df.empty:
    intra_dates = intra_df.index.date
    latest_day = intra_dates[-1]
    today_intra = intra_df[intra_dates == latest_day].dropna(subset=["Close"])
    if not today_intra.empty:
        today_open = float(today_intra["Open"].iloc[0])
        today_high = max(today_high, float(today_intra["High"].max()))
        today_low = min(today_low, float(today_intra["Low"].min()))
        latest_close = float(today_intra["Close"].iloc[-1])
        quote_time_str = today_intra.index[-1].strftime("%m/%d %H:%M 即時")
        if not daily_5d.empty and len(daily_5d) >= 2:
            prev_close = float(daily_5d["Close"].iloc[-2])

change = latest_close - prev_close
change_pct = (change / prev_close) * 100 if prev_close > 0 else 0.0

if change > 0:
    tw_color, arrow_icon = "#d32f2f", "▲"
elif change < 0:
    tw_color, arrow_icon = "#2e7d32", "▼"
else:
    tw_color, arrow_icon = "#424242", "▬"

kbar_svg = render_tw_kbar_svg(today_open, today_high, today_low, latest_close)

# 8. 電視看盤風格「個股每日即時開盤狀況」主卡片
tv_card_html = (
    f'<div class="tv-card">'
    f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">'
    f'<span style="font-size:15px;font-weight:700;color:#1e293b;">📺 {stock_id} {stock_name} 即時盤況</span>'
    f'<span style="font-size:11px;color:#64748b;background:#e2e8f0;padding:2px 7px;border-radius:10px;">🕒 {quote_time_str}</span>'
    f'</div>'
    f'<div style="display:flex;align-items:center;justify-content:space-between;">'
    f'<div style="display:flex;align-items:center;">'
    f'{kbar_svg}'
    f'<div>'
    f'<div style="font-size:28px;font-weight:800;color:{tw_color};line-height:1.1;">{latest_close:.2f} <span style="font-size:13px;font-weight:600;">元</span></div>'
    f'<div style="font-size:14px;font-weight:700;color:{tw_color};margin-top:2px;">{arrow_icon} {change:+.2f} ({change_pct:+.2f}%)</div>'
    f'</div></div>'
    f'<div style="text-align:right;font-size:12px;color:#334155;line-height:1.55;">'
    f'<div>開盤：<b>{today_open:.2f}</b></div>'
    f'<div>最高：<b style="color:#d32f2f;">{today_high:.2f}</b></div>'
    f'<div>最低：<b style="color:#2e7d32;">{today_low:.2f}</b></div>'
    f'<div>成交：<b>{today_vol_lots:,} 張</b></div>'
    f'</div></div></div>'
)
st.markdown(tv_card_html, unsafe_allow_html=True)

# 個人持股損益條
if my_cost > 0:
    profit_pct = ((latest_close - my_cost) / my_cost) * 100
    diff_per_share = latest_close - my_cost
    p_color = "#d32f2f" if diff_per_share >= 0 else "#2e7d32"
    if diff_per_share >= 0:
        status_txt = f"🎉 已獲利解套（每股賺 +{diff_per_share:.2f} 元）"
    else:
        needed_gain = ((my_cost - latest_close) / latest_close) * 100
        status_txt = f"距解套需漲 +{needed_gain:.1f}%（差 {abs(diff_per_share):.2f} 元）"

    cost_bar_html = (
        f'<div style="display:flex;justify-content:space-between;align-items:center;background:#ffffff;border:1px solid #e2e8f0;border-radius:10px;padding:8px 12px;margin-bottom:8px;font-size:13px;">'
        f'<span>帳面損益：<b style="color:{p_color};font-size:15px;">{profit_pct:+.2f}%</b></span>'
        f'<span style="color:#475569;">{status_txt}</span>'
        f'</div>'
    )
    st.markdown(cost_bar_html, unsafe_allow_html=True)

# 9. 六大主分頁
tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "📈 技術線圖", "📊 基本面", "🏦 籌碼面", "🤖 AI產業", "🌍 國際大事", "🕵️ 七檔情報員"
])

# ================= TAB 1: 技術面 =================
with tab1:
    df_tech = hist_df.tail(200).copy()
    df_tech["MA5"] = df_tech["Close"].rolling(window=5).mean()
    df_tech["MA20"] = df_tech["Close"].rolling(window=20).mean()
    df_tech["MA60"] = df_tech["Close"].rolling(window=60).mean()

    tech_summary = build_technical_summary(df_tech, latest_close, my_cost)
    st.info(f"**🧭 {stock_name} 技術面狀態與趨勢分析**\n\n{tech_summary}")

    days_show = st.radio("顯示天數：", [60, 90, 120], index=1, horizontal=True)
    df_plot = df_tech.tail(days_show)

    curr_ma20 = df_plot["MA20"].iloc[-1]
    curr_ma60 = df_plot["MA60"].iloc[-1]
    bias_20 = ((latest_close - curr_ma20) / curr_ma20) * 100

    t_col1, t_col2 = st.columns(2)
    t_col1.metric("月線（20日均線）", f"{curr_ma20:.2f} 元", "站上月線 (轉強)" if latest_close > curr_ma20 else "月線之下 (偏弱)")
    t_col2.metric("20日乖離率", f"{bias_20:+.2f}%", f"季線 {curr_ma60:.1f} 元")

    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.04, row_heights=[0.75, 0.25])
    fig.add_trace(go.Candlestick(
        x=df_plot.index, open=df_plot["Open"], high=df_plot["High"],
        low=df_plot["Low"], close=df_plot["Close"], name="K線",
        increasing_line_color="#ef5350", decreasing_line_color="#26a69a"
    ), row=1, col=1)

    fig.add_trace(go.Scatter(x=df_plot.index, y=df_plot["MA5"], line=dict(color="orange", width=1.2), name="5日均線(週)"), row=1, col=1)
    fig.add_trace(go.Scatter(x=df_plot.index, y=df_plot["MA20"], line=dict(color="#2962ff", width=1.6), name="20日均線(月)"), row=1, col=1)
    fig.add_trace(go.Scatter(x=df_plot.index, y=df_plot["MA60"], line=dict(color="#9c27b0", width=1.6), name="60日均線(季)"), row=1, col=1)

    if my_cost > 0:
        fig.add_hline(
            y=my_cost, line_dash="dash", line_color="#ff9800", line_width=1.5,
            annotation_text=f"您的成本 {my_cost}", annotation_position="top left", row=1, col=1
        )

    fig.add_trace(go.Bar(x=df_plot.index, y=df_plot["Volume"] / 1000, name="成交量(張)", marker_color="#90a4ae"), row=2, col=1)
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
    df_fin, df_bs = pd.DataFrame(), pd.DataFrame()
    try:
        df_fin, df_bs = get_fundamental_history(stock_id)
    except Exception:
        pass

    hist_years_df = hist_df.copy()
    hist_years_df.index = pd.to_datetime(hist_years_df.index).tz_localize(None)
    available_years = sorted(hist_years_df.index.year.unique().tolist(), reverse=True)

    default_idx = 1 if (len(available_years) > 1 and available_years[0] == datetime.now().year) else 0
    selected_year = st.selectbox("📅 選擇查詢年度（同步切換財報與本益比區間）：", available_years, index=default_idx)

    yr_data = get_yearly_fundamentals(df_fin, df_bs, info_dict, latest_close, preset_cap, selected_year)

    year_prices = hist_years_df[hist_years_df.index.year == selected_year]
    max_price_str, min_price_str = "無資料", "無資料"
    pe_max_str, pe_min_str, pe_avg_str = "無資料", "無資料", "無資料"
    pe_min_num, pe_max_num = None, None
    pe_note = f"※ {selected_year} 年本益比區間依各季滾動四季（TTM）真實每股盈餘計算。"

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
                        pe_max_str = pe_min_str = pe_avg_str = "虧損無本益比"
                        pe_note = f"※ {selected_year} 年滾動四季每股盈餘為負值，故不計算本益比。"
        except Exception:
            pass

        if pe_max_str == "無資料":
            curr_eps = info_dict.get("trailingEps")
            if curr_eps and curr_eps > 0:
                pe_max_num = float(max_p / curr_eps)
                pe_min_num = float(min_p / curr_eps)
                pe_max_str = f"{pe_max_num:.1f}倍"
                pe_min_str = f"{pe_min_num:.1f}倍"
                pe_avg_str = f"{(year_prices['Close'].mean() / curr_eps):.1f}倍"
                pe_note = "※ 新掛牌股缺乏完整四季歷史季報，暫以最新近四季每股盈餘估算。"

    pe_now = info_dict.get("trailingPE")
    fwd_pe_now = info_dict.get("forwardPE")
    pb_now = info_dict.get("priceToBook")
    div_now = info_dict.get("dividendYield")

    fund_summary = build_fundamental_summary(stock_name, yr_data, selected_year, pe_now, pe_min_num, pe_max_num, pb_now)
    st.info(f"**🧭 {stock_name} 基本面狀態與趨勢分析**\n\n{fund_summary}")

    st.markdown(f"**📊 {yr_data['period_tag']} 財報與基本面總表**")
    fin_rows = [
        {"項目": "營業收入", yr_data["period_tag"]: yr_data["rev_b"], yr_data["latest_q_tag"]: "—"},
        {"項目": "營收年增", yr_data["period_tag"]: yr_data["rev_yoy"], yr_data["latest_q_tag"]: "—"},
        {"項目": "毛利率", yr_data["period_tag"]: yr_data["gm"], yr_data["latest_q_tag"]: yr_data["q_gm"]},
        {"項目": "營益率", yr_data["period_tag"]: yr_data["opm"], yr_data["latest_q_tag"]: yr_data["q_opm"]},
        {"項目": "淨利率", yr_data["period_tag"]: yr_data["npm"], yr_data["latest_q_tag"]: yr_data["q_npm"]},
        {"項目": "每股盈餘(EPS)", yr_data["period_tag"]: yr_data["eps"], yr_data["latest_q_tag"]: yr_data["q_eps"]},
        {"項目": "股本", yr_data["period_tag"]: yr_data["cap_b"], yr_data["latest_q_tag"]: "—"},
        {"項目": "每股淨值", yr_data["period_tag"]: yr_data["bvps"], yr_data["latest_q_tag"]: "—"},
    ]
    st.table(pd.DataFrame(fin_rows).set_index("項目"))

    st.markdown(f"**📈 {selected_year} 年股價區間與本益比估值表**")
    val_rows = [
        {
            f"{selected_year}歷史區間": f"最高價：{max_price_str}",
            "目前即時估值": f"本益比：{pe_now:.1f}倍" if (pe_now and 0 < pe_now < 200) else "本益比：無資料"
        },
        {
            f"{selected_year}歷史區間": f"最低價：{min_price_str}",
            "目前即時估值": f"預估本益比：{fwd_pe_now:.1f}倍" if (fwd_pe_now and 0 < fwd_pe_now < 200) else "預估本益比：無資料"
        },
        {
            f"{selected_year}歷史區間": f"最高本益比：{pe_max_str}",
            "目前即時估值": f"淨值比：{pb_now:.2f}倍" if pb_now else "淨值比：無資料"
        },
        {
            f"{selected_year}歷史區間": f"平均本益比：{pe_avg_str}／低{pe_min_str}",
            "目前即時估值": f"殖利率：{div_now:.2f}%" if div_now else "殖利率：無資料"
        }
    ]
    st.table(pd.DataFrame(val_rows))
    st.caption(pe_note)

# ================= TAB 3: 籌碼面 =================
with tab3:
    try:
        df_inst, df_margin = get_chip_data(stock_id, days=45)
        pivot_inst = pd.DataFrame()
        margin_df = pd.DataFrame()

        INST_NAME_MAP = {
            "Foreign_Investor": "外資",
            "Investment_Trust": "投信",
            "Dealer_self": "自營商(自行)",
            "Dealer_Hedging": "自營商(避險)",
            "Foreign_Dealer_Self": "外資自營商",
        }

        if not df_inst.empty:
            df_inst["net_shares"] = (df_inst["buy"] - df_inst["sell"]) / 1000
            df_inst["法人名稱"] = df_inst["name"].map(INST_NAME_MAP).fillna(df_inst["name"])
            pivot_inst = df_inst.pivot_table(
                index="date", columns="法人名稱", values="net_shares", aggfunc="sum"
            ).fillna(0)
            pivot_inst.index.name = "日期"

        if not df_margin.empty and "MarginPurchaseTodayBalance" in df_margin.columns:
            margin_df = df_margin[["date", "MarginPurchaseTodayBalance"]].copy()
            margin_df.columns = ["日期", "融資餘額(張)"]
            margin_df.set_index("日期", inplace=True)

        chip_summary = build_chip_summary(pivot_inst, margin_df)
        st.info(f"**🧭 {stock_name} 籌碼面狀態與趨勢分析**\n\n{chip_summary}")

        st.markdown("**🏦 近 30 日三大法人買賣超（張）**")
        if not pivot_inst.empty:
            st.bar_chart(pivot_inst.tail(22), height=260)
            with st.expander("📋 查看近 10 日法人買賣超明細表"):
                detail_inst_df = pivot_inst.tail(10).sort_index(ascending=False).reset_index()
                st.dataframe(detail_inst_df, use_container_width=True, hide_index=True)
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

# ================= TAB 4: AI 個股與產業分析（70% 近期 + 30% 重大背景） =================
with tab4:
    api_key = st.secrets.get("GEMINI_API_KEY", "")
    if not api_key:
        api_key = st.text_input("🔑 請輸入 Gemini API 金鑰（設定於金鑰管理可免每次輸入）：", type="password", key="api_key_tab4")

    recent_list, major_list = get_weighted_stock_news(stock_name, stock_id, industry_kw)
    all_news = recent_list + major_list

    if all_news and api_key:
        raw_news_list = [f"- [{item.get('news_tag', '近期')} {item.get('tw_date', '')}] {item.title}" for item in all_news]
        raw_news_text = "\n".join(raw_news_list)

        with st.spinner(f"🤖 AI 正在整合近 14 日動態（70%）與年度重大背景（30%）..."):
            try:
                ai_result = analyze_news_with_ai(
                    api_key, stock_id, stock_name, my_cost, latest_close, raw_news_text
                )
                sentiment = ai_result.get("overall_sentiment", "中性震盪")
                st.info(f"**🎯 綜合消息面判讀（近 14 日為主＋重大事件追蹤）：{sentiment}**\n\n{ai_result.get('executive_summary', '')}")

                st.markdown("**📊 雙軌權重消息整理表（含時間與發生地點）**")
                table_data = ai_result.get("table_rows", [])
                if table_data:
                    df_summary = pd.DataFrame(table_data)
                    st.table(df_summary)
            except Exception as e:
                st.warning(f"AI 分析暫時發生錯誤，以下為您顯示原始新聞清單（錯誤原因：{e}）")
    elif not all_news:
        st.info(f"📭 {stock_name}（{stock_id}）近期無重大新聞報導。")
    elif not api_key:
        st.warning("💡 尚未偵測到 `GEMINI_API_KEY`。請設定於網頁金鑰管理以啟用 AI 分析功能。")

    with st.expander("📰 點擊展開原始新聞來源連結（已標註日期與分類）"):
        for item in all_news:
            st.markdown(f"• **[{item.get('news_tag', '')}] [{item.title}]({item.link})** <small style='color:gray'>({item.get('tw_date', '')})</small>", unsafe_allow_html=True)

# ================= TAB 5: 今日及近期影響投資的國際大事精選 =================
with tab5:
    st.markdown("**🌍 近 7 日影響投資的國際大事精選**")
    api_key_global = st.secrets.get("GEMINI_API_KEY", "")
    if not api_key_global:
        api_key_global = st.text_input("🔑 請輸入 Gemini API 金鑰：", type="password", key="api_key_tab5")

    macro_news = get_google_news("美股 聯準會 全球經濟 股市", max_items=6, days_limit=7, tag_label="國際總經")
    tech_geo_news = get_google_news("AI 晶片 關稅 國際財經 重大", max_items=6, days_limit=7, tag_label="科技產業")
    global_all = macro_news + tech_geo_news

    if global_all and api_key_global:
        g_raw_text = "\n".join([f"- [{item.get('tw_date', '近期')}] {item.title}" for item in global_all])
        with st.spinner("🌐 正在精選近 7 日全球重要財經大事..."):
            try:
                g_res = analyze_global_events_with_ai(api_key_global, g_raw_text)
                st.info(f"**🧭 全球市場風向：** {g_res.get('market_mood', '')}")

                for ev in g_res.get("events", []):
                    tag = ev.get("impact_tag", "🟡 中性觀察")
                    t_loc = ev.get("time_location", "")
                    border_c = "#d32f2f" if "🔴" in tag else ("#2e7d32" if "🟢" in tag else "#f59e0b")
                    ev_html = (
                        f'<div style="border-left:4px solid {border_c};background:#ffffff;border-top:1px solid #e2e8f0;border-right:1px solid #e2e8f0;border-bottom:1px solid #e2e8f0;border-radius:8px;padding:10px 12px;margin-bottom:8px;">'
                        f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:2px;">'
                        f'<span style="font-weight:700;font-size:14px;color:#1e293b;">{ev.get("title", "")}</span>'
                        f'<span style="font-size:11px;font-weight:700;">{tag}</span>'
                        f'</div>'
                        f'<div style="font-size:11px;color:#64748b;margin-bottom:4px;">📍 {t_loc}</div>'
                        f'<div style="font-size:13px;color:#475569;line-height:1.45;">{ev.get("summary", "")}</div>'
                        f'</div>'
                    )
                    st.markdown(ev_html, unsafe_allow_html=True)
            except Exception as e:
                st.warning(f"國際大事整理暫時發生錯誤（{e}），以下為原始國際新聞：")
                for item in global_all[:6]:
                    st.markdown(f"• **[{item.title}]({item.link})**")
    elif not api_key_global:
        st.warning("💡 尚未偵測到 `GEMINI_API_KEY`，請設定金鑰後即可自動產出精簡國際大事重點。")

    with st.expander("📰 點擊展開近 7 日原始國際財經新聞連結"):
        for item in global_all:
            st.markdown(f"• **[{item.title}]({item.link})** <small style='color:gray'>({item.get('tw_date', '')})</small>", unsafe_allow_html=True)

# ================= TAB 6: 七檔持股每日情報員 =================
with tab6:
    st.markdown("**🕵️ 核心持股每日盤前情報員（近 14 日追蹤）**")
    st.caption("自動掃描清單內所有持股近兩週的最新重訊、營收與供應鏈動態")

    api_key_intel = st.secrets.get("GEMINI_API_KEY", "")
    if not api_key_intel:
        api_key_intel = st.text_input("🔑 請輸入 Gemini API 金鑰：", type="password", key="api_key_tab6")

    if st.button("🤖 一鍵生成今日持股盤前情報簡報", type="primary", use_container_width=True):
        if not api_key_intel:
            st.warning("💡 請先設定 `GEMINI_API_KEY`（於網頁金鑰管理或上方輸入框）。")
        else:
            with st.spinner("🕵️ 情報員正在逐檔掃描近 14 天最新重訊與營收公告..."):
                try:
                    raw_sections = []
                    news_map = {}
                    for w_item in watchlist:
                        w_id = w_item["id"]
                        w_name = w_item["name"]
                        entries = get_google_news(f"{w_name} {w_id} 營收 OR 法說 OR 重訊 OR 財經", max_items=3, days_limit=14, tag_label="近期重訊")
                        news_map[f"{w_id} {w_name}"] = entries
                        if entries:
                            lines = "\n".join([f"  - [{e.get('tw_date', '近期')}] {e.title}" for e in entries])
                        else:
                            lines = "  - 近 14 天無重大新聞"
                        raw_sections.append(f"【{w_id} {w_name}】\n{lines}")

                    intel_res = generate_portfolio_intel_briefing(api_key_intel, "\n\n".join(raw_sections))
                    st.session_state["portfolio_intel_res"] = intel_res
                    st.session_state["portfolio_intel_news"] = news_map
                except Exception as e:
                    st.error(f"情報員彙整時發生錯誤：{e}")

    if "portfolio_intel_res" in st.session_state:
        res_data = st.session_state["portfolio_intel_res"]
        st.info(f"**🧭 今日持股總體風向：** {res_data.get('brief_overview', '')}")

        for s_item in res_data.get("stocks", []):
            sig = s_item.get("signal", "🟡 持平觀察")
            t_loc = s_item.get("time_location", "")
            b_color = "#d32f2f" if "🔴" in sig else ("#2e7d32" if "🟢" in sig else "#f59e0b")
            card_html = (
                f'<div style="border-left:4px solid {b_color};background:#ffffff;border-top:1px solid #e2e8f0;border-right:1px solid #e2e8f0;border-bottom:1px solid #e2e8f0;border-radius:8px;padding:10px 12px;margin-bottom:8px;">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:2px;">'
                f'<span style="font-weight:700;font-size:14px;color:#1e293b;">📌 {s_item.get("code_name", "")}</span>'
                f'<span style="font-size:11px;font-weight:700;">{sig}</span>'
                f'</div>'
                f'<div style="font-size:11px;color:#64748b;margin-bottom:4px;">📍 {t_loc}</div>'
                f'<div style="font-size:13px;color:#475569;line-height:1.45;">{s_item.get("headline", "")}</div>'
                f'</div>'
            )
            st.markdown(card_html, unsafe_allow_html=True)

        if "portfolio_intel_news" in st.session_state:
            with st.expander("📰 點擊展開各檔近 14 天原始新聞連結"):
                for k_title, n_entries in st.session_state["portfolio_intel_news"].items():
                    st.markdown(f"**{k_title}**")
                    if n_entries:
                        for e in n_entries:
                            st.markdown(f"• [{e.title}]({e.link}) <small style='color:gray'>({e.get('tw_date', '')})</small>", unsafe_allow_html=True)
                    else:
                        st.caption("近 14 天無重大新聞")
                        