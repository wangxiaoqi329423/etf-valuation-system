import os

# 禁用所有代理
proxy_keys = [
    "http_proxy",
    "https_proxy",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "all_proxy",
    "ALL_PROXY"
]

for key in proxy_keys:
    os.environ.pop(key, None)

os.environ["NO_PROXY"] = "*"

import streamlit as st
import pandas as pd
import akshare as ak
import plotly.express as px

st.set_page_config(page_title="ETF PB估值分析系统", layout="wide")
st.title("ETF PB估值分析系统")

# 常见指数名列表（长度降序，避免短名误匹配）
KNOWN_INDEX_NAMES = [
    "沪深300", "中证500", "科创50", "创业板50", "创业板指",
    "上证50", "中证1000", "中证100", "上证180", "深证100",
    "上证红利", "深证红利", "中证800", "上证380",
]

# 兜底映射（自动提取失败时使用）
ETF_FALLBACK = {
    "510300": "沪深300",
    "510500": "中证500",
    "588000": "科创50",
    "159949": "创业板50",
}

etf_code = st.text_input("请输入ETF代码", value="510300")


def _is_network_error(e):
    name = type(e).__name__
    return any(kw in name for kw in ["Connection", "Timeout", "RemoteDisconnected", "Proxy", "HTTP", "SSLError"])


def _extract_index_name(etf_name):
    """从ETF名称中自动提取指数名称"""
    for name in KNOWN_INDEX_NAMES:
        if name in etf_name:
            return name
    return None


if etf_code:
    # ----- 获取ETF名称 -----
    with st.spinner("正在获取ETF信息…"):
        try:
            df_spot = ak.fund_etf_spot_em()
        except Exception as e:
            if _is_network_error(e):
                st.error("数据源暂时不可用，请稍后重试。")
            else:
                st.error(f"获取ETF信息失败：{type(e).__name__} — {e}")
            st.info("网络波动或 AkShare 接口繁忙时可能出现此问题，过几分钟再试。")
            st.stop()

    etf_data = df_spot[df_spot["代码"] == etf_code]

    if etf_data.empty:
        st.warning(f"未找到ETF代码：{etf_code}")
        st.stop()

    etf_name = etf_data.iloc[0]["名称"]

    # ----- 自动识别指数名 -----
    index_name = _extract_index_name(etf_name)

    if index_name is None:
        index_name = ETF_FALLBACK.get(etf_code)

    if index_name is None:
        st.warning(f"无法自动识别 {etf_name} 的跟踪指数，请手动输入ETF代码。")
        st.info(f"当前仅自动支持包含以下指数名的ETF：{'、'.join(KNOWN_INDEX_NAMES)}")
        st.stop()

    # ----- ETF → 指数信息卡 -----
    source = "自动识别" if _extract_index_name(etf_name) else "手动映射"
    st.subheader(f"{etf_name}（{etf_code}）")
    st.caption(f"跟踪指数 → {index_name}（{source}）")

    # ----- PB 估值分析 -----
    st.divider()
    st.subheader("PB 估值分析")

    # 获取PB历史数据
    with st.spinner("正在获取PB估值数据…"):
        try:
            pb_df = ak.stock_index_pb_lg(symbol=index_name)
        except Exception as e:
            if _is_network_error(e):
                st.error("PB数据源暂时不可用，请稍后重试。")
            else:
                st.error(f"获取PB数据失败：{type(e).__name__} — {e}")
            st.info("网络波动或 AkShare 接口繁忙时可能出现此问题，过几分钟再试。")
            st.stop()

    # 获取PE数据（可选）
    try:
        pe_df = ak.stock_index_pe_lg(symbol=index_name)
        current_pe = pe_df["滚动市盈率"].iloc[-1] if not pe_df.empty else None
    except Exception:
        current_pe = None

    # 计算估值指标
    pb_series = pb_df["市净率"].dropna()
    current_pb = pb_series.iloc[-1]
    pb_pct = (pb_series < current_pb).sum() / len(pb_series) * 100

    # ----- 核心指标卡片 -----
    n_cols = 3 if current_pe is not None else 2
    cols = st.columns(n_cols)
    cols[0].metric("当前PB", f"{current_pb:.4f}")
    cols[1].metric("历史百分位", f"{pb_pct:.1f}%")
    if current_pe is not None:
        cols[2].metric("PE（TTM）", f"{current_pe:.2f}")

    # ----- 估值状态 -----
    if pb_pct <= 25:
        st.success(f"估值状态：低估 — 当前PB低于历史 {100 - pb_pct:.0f}% 的时间")
    elif pb_pct >= 75:
        st.error(f"估值状态：高估 — 当前PB高于历史 {pb_pct:.0f}% 的时间")
    else:
        st.warning(f"估值状态：正常 — 百分位 {pb_pct:.1f}%")

    # ----- PB历史走势图 -----
    pb_df["日期"] = pd.to_datetime(pb_df["日期"])

    fig = px.line(pb_df, x="日期", y="市净率",
                  title=f"{index_name} PB 历史走势",
                  labels={"日期": "日期", "市净率": "PB"})
    fig.add_hline(y=current_pb, line_dash="dash", line_color="red",
                  annotation_text=f"当前 PB: {current_pb:.4f}")
    fig.update_layout(xaxis_title="日期", yaxis_title="PB（市净率）")
    st.plotly_chart(fig, use_container_width=True)

    # ----- 原始数据 -----
    with st.expander("查看原始PB数据"):
        st.dataframe(pb_df, use_container_width=True, height=300)
