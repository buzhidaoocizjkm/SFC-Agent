"""Small native-Streamlit visual system; no external fonts, scripts or tracking."""

from html import escape
import streamlit as st

CSS = """
<style>
.sfc-journey {display:flex;gap:9px;justify-content:space-between;margin:0 0 24px;}
.sfc-journey-item {display:flex;align-items:center;gap:9px;color:#7c8a9b;font-size:.86rem;flex:1;padding:13px 10px;border-bottom:2px solid #e1e7ed;white-space:nowrap;}
.sfc-journey-item span {display:grid;place-items:center;width:25px;height:25px;border-radius:50%;background:#e8edf2;font-size:.76rem;font-weight:650;}
.sfc-journey-item.active {color:#087f83;border-color:#087f83;font-weight:650;}
.sfc-journey-item.active span {background:#087f83;color:#fff;}
.sfc-journey-item.done {color:#3e7271;border-color:#add5cf;}
@media(max-width:700px){.sfc-journey{gap:4px;overflow-x:auto}.sfc-journey-item{font-size:.74rem;padding:9px 4px;gap:4px}.sfc-journey-item span{width:20px;height:20px}}
:root {--sfc-ink:#172b40;--sfc-muted:#63788b;--sfc-teal:#087f83;--sfc-line:#e0e8ee;}
.stApp {background:#f5f8fa;color:var(--sfc-ink);}
[data-testid="stMainBlockContainer"] {max-width:1220px;padding-top:4rem;padding-bottom:5rem;}
[data-testid="stHeader"] {background:transparent;}

[data-testid="stSidebar"] {background:#fff;border-right:1px solid var(--sfc-line);}
[data-testid="stSidebar"] h3 {font-size:1.15rem;}
h1,h2,h3 {color:var(--sfc-ink);letter-spacing:-.025em;}
.sfc-brand {display:flex;align-items:center;gap:14px;margin:0 0 22px;}
.sfc-mark {display:grid;place-items:center;min-width:48px;height:48px;border-radius:15px;background:#087f83;color:#fff;font-size:17px;font-weight:750;box-shadow:0 5px 14px #087f8318;}
.sfc-brand h1 {font-size:1.9rem;line-height:1.2;margin:0;padding:0;font-weight:750;}
.sfc-brand p {color:var(--sfc-muted);font-size:.88rem;margin:6px 0 0;}
.sfc-section {display:flex;align-items:center;gap:10px;margin:1px 0 10px;font-size:1.08rem;font-weight:700;}
.sfc-step {font-size:.7rem;letter-spacing:.05em;color:var(--sfc-teal);background:#e5f3f2;border-radius:7px;padding:5px 7px;}
.sfc-context {display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:8px;color:var(--sfc-muted);font-size:.85rem;}
.sfc-chip {display:inline-flex;align-items:center;gap:6px;border:1px solid var(--sfc-line);background:#fff;padding:5px 10px;border-radius:30px;}
.sfc-dot {width:6px;height:6px;border-radius:50%;background:#12a19d;display:inline-block;}
.sfc-note {font-size:.8rem;line-height:1.6;color:var(--sfc-muted);}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius:16px!important;}
.st-key-data_card,.st-key-conversation_card,.st-key-analysis_output {background:#fff;border-radius:18px;border:1px solid var(--sfc-line);padding:22px 24px;box-shadow:0 3px 20px #17324b04;}
[data-testid="stExpander"] {border-color:var(--sfc-line);border-radius:12px;box-shadow:none;}
[data-testid="stFileUploaderDropzone"] {background:#f8fafc;border:1px dashed #c8d8e2;border-radius:12px;min-height:112px;}
[data-testid="stFileUploaderDropzone"] small {color:var(--sfc-muted);}
.st-key-conversation_card {border-color:#c9dce6;box-shadow:0 6px 24px #17324b06;}
.sfc-chat-title {display:flex;align-items:center;gap:12px;padding-bottom:14px;}
.sfc-chat-title h3 {font-size:1.15rem;margin:0;letter-spacing:0;font-weight:700;}
.sfc-chat-title p {color:var(--sfc-muted);font-size:.8rem;margin:4px 0 0;}
.sfc-chat-icon {display:grid;place-items:center;width:40px;height:40px;flex-shrink:0;border-radius:12px;background:#e3f2f1;color:#087f83;font-size:27px;}
.sfc-chat-status {display:flex;align-items:center;gap:7px;color:#466371;font-size:.8rem;padding:9px 12px;border-radius:9px;background:#f2f7f9;margin-bottom:10px;}
div[class*="st-key-dialogue_history_"] {background:#f4f7fb;border:1px solid #e0e7ef;border-radius:12px;padding:14px 18px;scrollbar-gutter:stable;overscroll-behavior:contain;}
.st-key-conversation_card [data-testid="stChatMessage"] {background:#edf7f4;border:1px solid #cce5dc;border-radius:14px 14px 14px 4px;padding:15px 17px;margin:7px auto 12px 0;width:94%;}
.st-key-conversation_card [data-testid="stChatMessage"]:has(.sfc-role-user) {background:#e5edff;border-color:#cbdafb;border-radius:14px 14px 4px 14px;margin:7px 0 12px auto;width:85%;flex-direction:row-reverse;}
.sfc-message-heading {display:flex;align-items:center;gap:9px;font-size:.76rem;font-weight:650;margin:0 0 6px;color:#276458;}
.sfc-message-heading.sfc-role-user {color:#325b9f;}
.sfc-source-badge {font-size:.66rem;font-weight:500;line-height:1.4;border:1px solid #bfd9d0;border-radius:5px;padding:1px 5px;background:#ffffff9c;color:#5b756e;}
.st-key-conversation_card [data-testid="stChatMessageContent"] {min-width:0;overflow-wrap:anywhere;}
.st-key-conversation_card [data-testid="stChatMessage"] p {line-height:1.75;}
.st-key-conversation_card [data-testid="stChatMessage"] p:last-child {margin-bottom:0;}
.st-key-conversation_card [data-testid="stChatMessage"] pre {max-width:100%;overflow-x:auto;}
.st-key-conversation_card [data-testid="stChatMessage"] table {font-size:.85rem;}
.st-key-conversation_card [data-testid="stChatInput"] {box-shadow:none;margin-top:7px;border-color:#bccedc;background:#fff;}
.sfc-chat-empty {display:flex;flex-direction:column;align-items:center;justify-content:center;min-height:330px;color:#496777;text-align:center;padding:24px;}
.sfc-chat-empty strong {font-size:1rem;}.sfc-chat-empty p {font-size:.83rem;max-width:330px;line-height:1.8;color:#78909f;margin-top:10px;}
.st-key-conversation_card [data-stale="true"] {opacity:1;}
[data-testid="stChatInput"] {border-radius:16px;border:1px solid #cadbdc;box-shadow:0 3px 20px #172b4008;}
[data-testid="stBottom"] {background:transparent;}
[data-testid="stBottomBlockContainer"] {max-width:1220px;background:linear-gradient(0deg,#f5f8fa 85%,#f5f8fa00);padding-top:16px;padding-bottom:20px;}
[data-testid="stMetricValue"] {font-size:1.6rem;color:var(--sfc-ink);}
.stButton button,.stDownloadButton button {border-radius:9px;min-height:2.55rem;font-weight:550;}
.stButton button[kind="primary"] {background:#087f83;border-color:#087f83;}
[data-testid="stRadio"] [role="radiogroup"] {gap:6px;background:#eaf0f4;border-radius:11px;padding:4px;width:fit-content;}
[data-testid="stRadio"] [role="radiogroup"] label {padding:7px 17px!important;border-radius:8px;margin:0!important;}
[data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {background:white;box-shadow:0 1px 5px #20304012;}
@media(max-width:700px){[data-testid="stMainBlockContainer"]{padding:3.7rem 1rem 5rem;}.sfc-brand h1{font-size:1.5rem;}.st-key-data_card,.st-key-conversation_card,.st-key-analysis_output{padding:15px 12px;}[data-testid="stRadio"] [role="radiogroup"] label{padding:6px 10px!important;}div[class*="st-key-dialogue_history_"]{max-height:60dvh;padding:10px 8px;}.st-key-conversation_card [data-testid="stChatMessage"]{width:100%;padding:12px 10px;}.st-key-conversation_card [data-testid="stChatMessage"]:has(.sfc-role-user){width:94%;}.sfc-chat-title p{font-size:.74rem;}}
@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important;}}

:root {--sfc-font:"Segoe UI","Microsoft YaHei UI","Microsoft YaHei","PingFang SC","Noto Sans SC",Arial,sans-serif;}
html {font-size:16px;}
body,.stApp,h1,h2,h3,h4,h5,h6,input,textarea,button,select,[role="combobox"] {font-family:var(--sfc-font)!important;}
[data-testid="stMarkdownContainer"],[data-testid="stWidgetLabel"] {font-family:var(--sfc-font)!important;}
.stApp {font-size:16px;-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility;}
[data-testid="stMarkdownContainer"] p,[data-testid="stMarkdownContainer"] li {font-size:1rem;line-height:1.7;}
[data-testid="stWidgetLabel"] p {font-size:.94rem;font-weight:500;}
input,textarea,[role="combobox"] {font-size:.96rem!important;}
h1 {font-size:1.8rem!important;}h2 {font-size:1.4rem!important;}h3 {font-size:1.15rem!important;}
.sfc-message-heading {font-size:.85rem;}.sfc-source-badge{font-size:.75rem;color:#376d60;}
.sfc-chat-status{font-size:.9rem;color:#285368;}
.st-key-view_workbench,.st-key-view_settings {min-height:65vh;}
.st-key-view_workbench [data-stale="true"],.st-key-view_settings [data-stale="true"]{opacity:1;}
@media(max-width:700px){html{font-size:15px;}input,textarea{font-size:16px!important;}}
</style>
"""


def apply():
    st.markdown(CSS, unsafe_allow_html=True)


def header():
    st.markdown(
        '<div class="sfc-brand"><div class="sfc-mark">SFC</div><div><h1>SFC 科研 Agent</h1></div></div>',
        unsafe_allow_html=True,
    )


def section(number, title):
    st.markdown(
        '<div class="sfc-section"><span class="sfc-step">'
        + escape(number)
        + "</span>"
        + escape(title)
        + "</div>",
        unsafe_allow_html=True,
    )


def context_chips(values):
    st.markdown(
        '<div class="sfc-context">'
        + "".join(
            '<span class="sfc-chip"><span class="sfc-dot"></span>'
            + escape(str(v))
            + "</span>"
            for v in values
        )
        + "</div>",
        unsafe_allow_html=True,
    )


def journey(current):
    names = ["上传数据", "检查与计划", "确认计算", "查看结果", "统计分析"]
    st.markdown(
        '<div class="sfc-journey">'
        + "".join(
            '<div class="sfc-journey-item '
            + ("done" if i < current else "active" if i == current else "")
            + '"><span>'
            + ("✓" if i < current else str(i + 1))
            + "</span>"
            + name
            + "</div>"
            for i, name in enumerate(names)
        )
        + "</div>",
        unsafe_allow_html=True,
    )
