import os
from PIL import Image
import pandas as pd
import streamlit as st
from datetime import datetime
import altair as alt
from streamlit_autorefresh import st_autorefresh

LOGO_PATH = os.path.join(os.path.dirname(__file__), "logo.png")
if not os.path.exists(LOGO_PATH):
    LOGO_PATH = os.path.join(os.path.dirname(__file__), "logo.webp")
logo_img = Image.open(LOGO_PATH) if os.path.exists(LOGO_PATH) else None

# PAGE CONFIGURATION
st.set_page_config(
    page_title="AUSTON - SALES PERFORMANCE DASHBOARD",
    page_icon=logo_img if logo_img else "📈",
    layout="wide"
)

# CUSTOM CSS FOR ALL-CAPS TYPOGRAPHY & COMPACT HEADER
st.markdown("""
    <style>
    /* Reduce top whitespace of the page */
    .block-container {
        padding-top: 1.2rem !important;
        padding-bottom: 2rem !important;
    }
    html, body, [class*="css"] {
        font-weight: 600 !important;
        color: #111827 !important;
        text-transform: uppercase !important;
    }
    .header-title {
        font-size: 1.35rem !important;
        font-weight: 800 !important;
        color: #0F172A !important;
        margin: 0 !important;
        padding: 0 !important;
        line-height: 1.2 !important;
        text-transform: uppercase !important;
    }
    .header-caption {
        font-size: 0.75rem !important;
        color: #64748B !important;
        font-weight: 600 !important;
        margin-top: 2px !important;
        text-transform: uppercase !important;
        letter-spacing: 0.03em !important;
    }
    [data-testid="stMetricLabel"] {
        font-weight: 700 !important;
        color: #374151 !important;
        font-size: 0.95rem !important;
        text-transform: uppercase !important;
    }
    [data-testid="stMetricValue"] {
        font-weight: 800 !important;
        color: #000000 !important;
        font-size: 1.8rem !important;
    }
    .stMarkdown h3, .stMarkdown h2, .stMarkdown h1 {
        font-weight: 800 !important;
        color: #0F172A !important;
        text-transform: uppercase !important;
    }
    hr {
        margin-top: 0.6rem !important;
        margin-bottom: 0.8rem !important;
    }
    </style>
""", unsafe_allow_html=True)

# ─────────────────────────────────────────────────────────────
# GOOGLE SHEET CONFIGURATION
# Priority: Streamlit Secrets → hardcoded fallback
# ─────────────────────────────────────────────────────────────
try:
    SPREADSHEET_ID = st.secrets["SPREADSHEET_ID"]
except (KeyError, FileNotFoundError):
    SPREADSHEET_ID = "1klFBBQAWcEBvUyosd7IQmcEWAA-cNOhS4iisWb4-b88"

# ─────────────────────────────────────────────────────────────
# SIDEBAR CONTROLS
# ─────────────────────────────────────────────────────────────
if logo_img:
    st.sidebar.image(logo_img, width=150)

st.sidebar.title("⚙️ DASHBOARD CONTROLS")

auto_refresh = st.sidebar.checkbox("REAL-TIME LIVE SYNC", value=True)

if auto_refresh:
    refresh_interval = st.sidebar.select_slider(
        "AUTO-REFRESH INTERVAL",
        options=[30, 60, 120, 300, 600],
        value=60,
        format_func=lambda x: f"{x}s" if x < 60 else f"{x // 60}m"
    )
    st_autorefresh(interval=refresh_interval * 1000, limit=None, key="sales_sync")
    st.sidebar.caption(f"⏱️ AUTO-REFRESHING EVERY {refresh_interval}S")
    cache_ttl = refresh_interval
else:
    cache_ttl = 300
    st.sidebar.caption("🔴 LIVE SYNC DISABLED")

@st.cache_data(ttl=cache_ttl)
def load_data(sheet_name: str) -> pd.DataFrame:
    """FETCH SHEET TAB VIA PUBLIC EXPORT LINK WITH ERROR HANDLING."""
    url = (
        f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}"
        f"/gviz/tq?tqx=out:csv&sheet={sheet_name}"
    )
    try:
        df = pd.read_csv(url)

        # Upper header names
        df.columns = [str(col).strip().upper() for col in df.columns]

        # Remove empty columns like Unnamed
        df = df.loc[:, ~df.columns.str.contains('^UNNAMED')]

        # Clean string values
        for col in df.columns:
            if df[col].dtype == object or pd.api.types.is_string_dtype(df[col]):
                df[col] = df[col].astype(str).str.strip()
                df[col] = df[col].replace({'nan': None, 'None': None, '': None})

        # Parse date columns (exclude text remarks columns)
        for col in df.columns:
            if ("DATE" in col or "FOLLOW-UP" in col) and "REMARKS" not in col:
                df[col] = pd.to_datetime(df[col], format='mixed', errors='coerce')

        return df
    except Exception as e:
        st.sidebar.error(f"Error loading tab '{sheet_name}': {e}")
        return pd.DataFrame()

# LOAD SALES SHEETS
df_enquiries = load_data("ENQUIRIES")

# IF SHEETS RETURN EMPTY, WARN USER
if df_enquiries.empty:
    st.error("⚠️ COULD NOT LOAD SALES DATA FROM GOOGLE SHEET.")
    st.info("Please verify that your Google Sheet link sharing is set to 'Anyone with the link can view'.")
    st.stop()


def add_product_id_column(df: pd.DataFrame) -> pd.DataFrame:
    """Assign sequential PRODUCT IDs per product (e.g., IMM -> IMM1, ROBOT -> R1)."""
    if df.empty or 'PRODUCT' not in df.columns or 'PRODUCT ID' in df.columns:
        return df

    df_out = df.copy()
    counters = {}
    product_ids = []

    for val in df_out['PRODUCT']:
        if pd.isna(val) or str(val).strip().upper() in ['', 'NONE', 'NAN']:
            product_ids.append(None)
            continue
        clean_prod = str(val).strip().upper()
        prefix = "R" if "ROBOT" in clean_prod else clean_prod
        counters[prefix] = counters.get(prefix, 0) + 1
        product_ids.append(f"{prefix}{counters[prefix]}")

    prod_idx = df_out.columns.get_loc('PRODUCT') + 1
    df_out.insert(prod_idx, 'PRODUCT ID', product_ids)
    return df_out


df_enquiries = add_product_id_column(df_enquiries)

# DYNAMICALLY EXTRACT SALES ENGINEERS & PRODUCTS
all_engineers = set()
all_products = set()

for df_temp in [df_enquiries]:
    if not df_temp.empty:
        if 'ENGINEER' in df_temp.columns:
            for e in df_temp['ENGINEER'].dropna():
                clean_e = str(e).strip().upper()
                if clean_e and clean_e not in ['NONE', 'NAN']:
                    all_engineers.add(clean_e)
        if 'PRODUCT' in df_temp.columns:
            for p in df_temp['PRODUCT'].dropna():
                clean_p = str(p).strip().upper()
                if clean_p and clean_p not in ['NONE', 'NAN']:
                    all_products.add(clean_p)

engineers_sorted = sorted(list(all_engineers))
products_sorted = sorted(list(all_products))

# SIDEBAR FILTERS
st.sidebar.markdown("---")
st.sidebar.subheader("🎯 FILTERS")

selected_engineer = st.sidebar.selectbox("FILTER BY ENGINEER", ["ALL"] + engineers_sorted)
selected_product = st.sidebar.selectbox("FILTER BY PRODUCT", ["ALL"] + products_sorted)

st.sidebar.markdown("---")
st.sidebar.markdown(
    """
    <div style="text-align: center; font-size: 0.75rem; color: #64748B; font-weight: 700; letter-spacing: 0.05em; padding: 0.5rem 0;">
        ⚡ POWERED BY <span style="color: #4F46E5;">KOGNIVAI</span>
    </div>
    """,
    unsafe_allow_html=True
)

def apply_filters(df):
    if df.empty:
        return df
    filtered_df = df.copy()
    if selected_engineer != "ALL" and 'ENGINEER' in filtered_df.columns:
        filtered_df = filtered_df[filtered_df['ENGINEER'].astype(str).str.strip().str.upper() == selected_engineer]
    if selected_product != "ALL" and 'PRODUCT' in filtered_df.columns:
        filtered_df = filtered_df[filtered_df['PRODUCT'].astype(str).str.strip().str.upper() == selected_product]
    return filtered_df

df_enquiries_f = apply_filters(df_enquiries)

# COMPACT APP HEADER
if logo_img:
    col_logo, col_title, col_btn = st.columns([0.6, 6.5, 1.5])
    with col_logo:
        st.image(logo_img, width=52)
    with col_title:
        st.markdown('<div class="header-title">AUSTON — SALES PERFORMANCE DASHBOARD</div><div class="header-caption">REAL-TIME SALES PIPELINE & ORDER FULFILLMENT SYSTEM &nbsp;|&nbsp; POWERED BY <span style="color: #4F46E5; font-weight: 800;">KOGNIVAI</span></div>', unsafe_allow_html=True)
    with col_btn:
        if st.button("🔄 FORCE SYNC"):
            st.cache_data.clear()
            st.rerun()
else:
    col_title, col_btn = st.columns([7, 1.5])
    with col_title:
        st.markdown('<div class="header-title">AUSTON — SALES PERFORMANCE DASHBOARD</div><div class="header-caption">REAL-TIME SALES PIPELINE & ORDER FULFILLMENT SYSTEM &nbsp;|&nbsp; POWERED BY <span style="color: #4F46E5; font-weight: 800;">KOGNIVAI</span></div>', unsafe_allow_html=True)
    with col_btn:
        if st.button("🔄 FORCE SYNC"):
            st.cache_data.clear()
            st.rerun()

st.markdown("---")

def get_status_series(df: pd.DataFrame) -> pd.Series:
    """Return normalized uppercase status values from STATUS (or ENQUIRY STATUS fallback)."""
    if df.empty:
        return pd.Series(dtype="object")
    col = "STATUS" if "STATUS" in df.columns else ("ENQUIRY STATUS" if "ENQUIRY STATUS" in df.columns else None)
    if not col:
        return pd.Series([""] * len(df), index=df.index)
    return df[col].fillna("").astype(str).str.strip().str.upper()


def get_outcome_counts(df: pd.DataFrame, outcome_col: str) -> pd.Series:
    """Compute per-row WON/LOST counts from sheet WON/LOST column with STATUS fallback."""
    if df.empty:
        return pd.Series(dtype="int64")

    status_series = get_status_series(df)
    target = outcome_col.strip().upper()
    if target not in df.columns:
        return (status_series == target).astype(int)

    values = []
    for idx, val in df[target].items():
        if pd.isna(val) or str(val).strip().upper() in ["", "NONE", "NAN"]:
            values.append(1 if status_series.loc[idx] == target else 0)
            continue
        text = str(val).strip().upper()
        try:
            values.append(max(0, int(float(text))))
        except ValueError:
            values.append(0 if text in ["NO", "N", "FALSE", "-"] else 1)
    return pd.Series(values, index=df.index, dtype="int64")


# SALES KPIS
kpi1, kpi2, kpi3, kpi4, kpi5 = st.columns(5)

has_status_col = any(c in df_enquiries_f.columns for c in ["STATUS", "ENQUIRY STATUS"])
statuses_all = get_status_series(df_enquiries_f)
won_all = get_outcome_counts(df_enquiries_f, "WON")
lost_all = get_outcome_counts(df_enquiries_f, "LOST")

tot_enq = len(df_enquiries_f) if not df_enquiries_f.empty else 0
if not df_enquiries_f.empty and (has_status_col or "WON" in df_enquiries_f.columns or "LOST" in df_enquiries_f.columns):
    is_closed = statuses_all.isin(["WON", "LOST"]) | (won_all > 0) | (lost_all > 0)
    has_any_info = (~statuses_all.isin(["", "NONE", "NAN"])) | (won_all > 0) | (lost_all > 0)
    open_enq = int((has_any_info & (~is_closed)).sum())
else:
    open_enq = 0
if not df_enquiries_f.empty and "QUOTATION STATUS" in df_enquiries_f.columns:
    quotes_sent = len(df_enquiries_f[df_enquiries_f["QUOTATION STATUS"].astype(str).str.strip().str.upper().isin(["SUBMITTED", "ACCEPTED", "REVISED"])])
else:
    quotes_sent = int(statuses_all.isin(["QUOTATION", "QUOTATION / EXPECTED ORDER", "QUOTATION/EXPECTED ORDER", "QUOTED"]).sum()) if not df_enquiries_f.empty and has_status_col else 0

if not df_enquiries_f.empty and "EXPECTED ORDER" in df_enquiries_f.columns:
    exp_orders = len(df_enquiries_f[df_enquiries_f["EXPECTED ORDER"].astype(str).str.strip().str.upper() == "YES"])
else:
    exp_orders = int(statuses_all.isin(["EXPECTED ORDER", "QUOTATION / EXPECTED ORDER", "QUOTATION/EXPECTED ORDER"]).sum()) if not df_enquiries_f.empty and has_status_col else 0

today = pd.to_datetime(datetime.now().date())
overdue_fu = len(df_enquiries_f[df_enquiries_f['NEXT FOLLOW-UP'] < today]) if not df_enquiries_f.empty and 'NEXT FOLLOW-UP' in df_enquiries_f.columns else 0

kpi1.metric("TOTAL ENQUIRIES", tot_enq)
kpi2.metric("OPEN ENQUIRIES", open_enq)
kpi3.metric("QUOTES SENT", quotes_sent)
kpi4.metric("EXP. ORDERS", exp_orders)
kpi5.metric("OVERDUE FOLLOW-UPS", overdue_fu)

st.markdown("---")

col_s1, col_s2 = st.columns([1.2, 1])

with col_s1:
    st.subheader("👨‍🔧 SALES ENGINEER ACTIVITY")
    sales_eng_data = []
    for eng in (engineers_sorted if engineers_sorted else ["NO ENGINEERS FOUND"]):
        df_eng = df_enquiries_f[df_enquiries_f['ENGINEER'].astype(str).str.strip().str.upper() == eng] if 'ENGINEER' in df_enquiries_f.columns else pd.DataFrame()
        if not df_eng.empty and 'PRODUCT' in df_eng.columns:
            prod_list = sorted({
                str(p).strip().upper()
                for p in df_eng['PRODUCT'].dropna()
                if str(p).strip().upper() not in ['', 'NONE', 'NAN']
            })
            prod_entries = []
            for p in prod_list:
                df_eng_prod = df_eng[df_eng['PRODUCT'].astype(str).str.strip().str.upper() == p]
                ep_won = int(get_outcome_counts(df_eng_prod, 'WON').sum())
                ep_lost = int(get_outcome_counts(df_eng_prod, 'LOST').sum())
                prod_entries.append(f"{p} (Won: {ep_won}, Lost: {ep_lost})")
            e_products = ", ".join(prod_entries) if prod_entries else "-"
        else:
            e_products = "-"
        eng_statuses = get_status_series(df_eng)
        if not df_eng.empty and 'EXPECTED ORDER' in df_eng.columns:
            e_exp = len(df_eng[df_eng['EXPECTED ORDER'].astype(str).str.strip().str.upper() == 'YES'])
        else:
            e_exp = int(eng_statuses.isin(['EXPECTED ORDER', 'QUOTATION / EXPECTED ORDER', 'QUOTATION/EXPECTED ORDER']).sum()) if not df_eng.empty else 0

        if not df_eng.empty and 'QUOTATION STATUS' in df_eng.columns:
            e_quotes = len(df_eng[df_eng['QUOTATION STATUS'].astype(str).str.strip().str.upper().isin(['SUBMITTED', 'ACCEPTED', 'REVISED'])])
        else:
            e_quotes = int(eng_statuses.isin(['QUOTATION', 'QUOTATION / EXPECTED ORDER', 'QUOTATION/EXPECTED ORDER', 'QUOTED']).sum()) if not df_eng.empty else 0

        sales_eng_data.append({
            "ENGINEER": eng,
            "PRODUCTS": e_products,
            "EXPECTED ORDER / QUOTATION STATUS": f"Exp: {e_exp} / Quotes: {e_quotes}"
        })
    st.dataframe(pd.DataFrame(sales_eng_data), width="stretch", hide_index=True)

    st.subheader("📦 PRODUCT SALES DISTRIBUTION")
    prod_sales_data = []
    for prod in products_sorted:
        df_prod = df_enquiries_f[df_enquiries_f['PRODUCT'].astype(str).str.strip().str.upper() == prod] if 'PRODUCT' in df_enquiries_f.columns else pd.DataFrame()
        if df_prod.empty:
            continue
        eng_list = sorted({
            str(e).strip().upper()
            for e in df_prod['ENGINEER'].dropna()
            if str(e).strip().upper() not in ['', 'NONE', 'NAN']
        }) if 'ENGINEER' in df_prod.columns else []
        if eng_list:
            for eng in eng_list:
                df_prod_eng = df_prod[df_prod['ENGINEER'].astype(str).str.strip().str.upper() == eng]
                p_won = int(get_outcome_counts(df_prod_eng, 'WON').sum())
                p_lost = int(get_outcome_counts(df_prod_eng, 'LOST').sum())
                prod_sales_data.append({
                    "PRODUCT": prod,
                    "ENGINEER": eng,
                    "WON": p_won,
                    "LOST": p_lost
                })
        else:
            p_won = int(get_outcome_counts(df_prod, 'WON').sum())
            p_lost = int(get_outcome_counts(df_prod, 'LOST').sum())
            prod_sales_data.append({
                "PRODUCT": prod,
                "ENGINEER": "-",
                "WON": p_won,
                "LOST": p_lost
            })
    if not prod_sales_data:
        prod_sales_data.append({"PRODUCT": "NO PRODUCTS FOUND", "ENGINEER": "-", "WON": 0, "LOST": 0})
    st.dataframe(pd.DataFrame(prod_sales_data), width="stretch", hide_index=True)

with col_s2:
    st.subheader("📊 SALES UPDATE")
    stages = ["NEW", "DISCUSSION", "QUOTATION / EXPECTED ORDER", "WON", "LOST"]
    p_counts = {stage: 0 for stage in stages}
    if not df_enquiries_f.empty:
        counts = statuses_all.value_counts() if has_status_col else pd.Series(dtype="int64")
        p_counts["NEW"] = int(counts.get("NEW", 0))
        p_counts["DISCUSSION"] = int(counts.get("DISCUSSION", 0))
        p_counts["QUOTATION / EXPECTED ORDER"] = int(
            counts.get("QUOTATION", 0)
            + counts.get("EXPECTED ORDER", 0)
            + counts.get("QUOTATION / EXPECTED ORDER", 0)
            + counts.get("QUOTATION/EXPECTED ORDER", 0)
        )
        p_counts["WON"] = int(won_all.sum())
        p_counts["LOST"] = int(lost_all.sum())

    df_p = pd.DataFrame(list(p_counts.items()), columns=["STAGE", "COUNT"])
    y_max = max(int(df_p["COUNT"].max()), 1) + 1
    x_enc = alt.X(
        "STAGE",
        sort=stages,
        axis=alt.Axis(
            title=None,
            labelAngle=0,
            labelOverlap=False,
            labelLimit=250,
            labelExpr="datum.value == 'QUOTATION / EXPECTED ORDER' ? ['QUOTATION /', 'EXPECTED ORDER'] : datum.value"
        )
    )
    y_enc = alt.Y(
        "COUNT",
        axis=alt.Axis(title="COUNT", tickMinStep=1),
        scale=alt.Scale(domain=[0, y_max])
    )
    bars = alt.Chart(df_p).mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5, color="#4F46E5").encode(
        x=x_enc,
        y=y_enc,
        tooltip=["STAGE", "COUNT"]
    )
    labels = alt.Chart(df_p).mark_text(dy=-8, fontWeight="bold", color="#0F172A").encode(
        x=alt.X("STAGE", sort=stages),
        y=alt.Y("COUNT", scale=alt.Scale(domain=[0, y_max])),
        text="COUNT"
    )
    chart = (bars + labels).properties(height=360)
    st.altair_chart(chart, width="stretch")

st.markdown("---")

st.subheader("📋 RECENT ENQUIRIES & FOLLOW-UP TRACKER")
if not df_enquiries_f.empty:
    df_display = df_enquiries_f.copy()

    # Remove unwanted columns from tracker view
    cols_to_drop = [c for c in ["CONTACT", "ENQUIRY DETAILS"] if c in df_display.columns]
    if cols_to_drop:
        df_display = df_display.drop(columns=cols_to_drop)

    # Use PO-STATUS directly from sheet when present; only derive if column is absent
    if "PO STATUS" in df_display.columns and "PO-STATUS" not in df_display.columns:
        df_display = df_display.rename(columns={"PO STATUS": "PO-STATUS"})

    if "PO-STATUS" not in df_display.columns:
        def derive_po_status(row):
            raw_status = row.get("STATUS") if "STATUS" in df_display.columns else row.get("ENQUIRY STATUS")
            enq_status = str(raw_status or "").strip().upper()
            if enq_status in ["", "NONE", "NAN"]:
                return None
            return "RECEIVED" if enq_status == "WON" else "PENDING"

        po_values = df_display.apply(derive_po_status, axis=1)
        insert_after = next((c for c in ["EXPECTED ORDER", "QUOTATION STATUS", "STATUS", "ENQUIRY STATUS"] if c in df_display.columns), None)
        insert_idx = df_display.columns.get_loc(insert_after) + 1 if insert_after else len(df_display.columns)
        df_display.insert(insert_idx, "PO-STATUS", po_values)

    date_column_config = {}
    for col in df_display.columns:
        if pd.api.types.is_datetime64_any_dtype(df_display[col]):
            df_display[col] = df_display[col].dt.date.where(df_display[col].notna(), None)
            date_column_config[col] = st.column_config.DateColumn(col, format="DD-MMM-YYYY")
        elif col in ["WON", "LOST"] and pd.api.types.is_float_dtype(df_display[col]):
            non_null = df_display[col].dropna()
            if non_null.empty or (non_null % 1 == 0).all():
                df_display[col] = df_display[col].astype("Int64")
    st.dataframe(df_display, width="stretch", hide_index=True, column_config=date_column_config)
else:
    st.info("NO ENQUIRY DATA AVAILABLE.")
