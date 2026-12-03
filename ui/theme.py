"""Premium Light SaaS styling and SVG icon helpers for TaskPilot AI."""

from __future__ import annotations

import streamlit as st

SAAS_CSS = """
<style>
    /* Global Canvas & Typography */
    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        color: #0F172A;
    }
    .stApp {
        background-color: #F8FAFC;
    }
    .block-container {
        max-width: 1240px;
        padding-top: 1.5rem;
        padding-bottom: 3rem;
    }

    /* Hide noisy Streamlit chrome while preserving sidebar collapse control */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header[data-testid="stHeader"] {
        background: rgba(248, 250, 252, 0.85);
        backdrop-filter: blur(8px);
    }

    /* Sidebar Styling */
    section[data-testid="stSidebar"] {
        background-color: #FFFFFF;
        border-right: 1px solid #E2E8F0;
    }
    section[data-testid="stSidebar"] .block-container {
        padding-top: 1.25rem;
    }

    /* Navigation Radio styled as Linear/Notion Sidebar Menu */
    section[data-testid="stSidebar"] div[role="radiogroup"] {
        gap: 0.25rem;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label {
        border-radius: 10px;
        padding: 0.52rem 0.75rem;
        margin: 0;
        border: 1px solid transparent;
        transition: background-color 0.15s ease, border-color 0.15s ease;
        cursor: pointer;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label:hover {
        background-color: #F1F5F9;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label[data-checked="true"],
    section[data-testid="stSidebar"] div[role="radiogroup"] > label:has(input:checked) {
        background: linear-gradient(90deg, #EEF2FF 0%, #F5F3FF 100%);
        border-color: #C7D2FE;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label > div:first-child {
        display: none;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label p {
        font-size: 0.92rem;
        font-weight: 500;
        color: #1E293B;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label:has(input:checked) p {
        color: #4338CA;
        font-weight: 600;
    }

    /* Brand Header */
    .tp-brand {
        display: flex;
        align-items: center;
        gap: 0.7rem;
        padding: 0.25rem 0.2rem 0.85rem 0.2rem;
        border-bottom: 1px solid #F1F5F9;
        margin-bottom: 0.9rem;
    }
    .tp-brand-title {
        font-size: 1.08rem;
        font-weight: 700;
        color: #0F172A;
        letter-spacing: -0.02em;
        line-height: 1.2;
    }
    .tp-brand-sub {
        font-size: 0.75rem;
        color: #64748B;
        font-weight: 500;
    }

    /* Page Hero / Header Banner */
    .tp-page-header {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 1.25rem 1.5rem;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
        margin-bottom: 1.25rem;
    }
    .tp-greeting-pill {
        display: inline-flex;
        align-items: center;
        gap: 0.35rem;
        background: #EEF2FF;
        color: #4338CA;
        font-size: 0.76rem;
        font-weight: 600;
        padding: 0.22rem 0.65rem;
        border-radius: 999px;
        margin-bottom: 0.5rem;
    }
    .tp-page-title {
        font-size: 1.48rem;
        font-weight: 700;
        color: #0F172A;
        letter-spacing: -0.02em;
        margin: 0 0 0.25rem 0;
    }
    .tp-page-subtitle {
        font-size: 0.92rem;
        color: #475569;
        margin: 0;
    }

    /* KPI Metric Cards */
    .tp-kpi-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 1rem 1.15rem;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
        transition: transform 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease;
        height: 100%;
    }
    .tp-kpi-card:hover {
        transform: translateY(-2px);
        border-color: #C7D2FE;
        box-shadow: 0 6px 18px rgba(79, 70, 229, 0.08);
    }
    .tp-kpi-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        margin-bottom: 0.55rem;
    }
    .tp-kpi-label {
        font-size: 0.8rem;
        font-weight: 600;
        color: #64748B;
        text-transform: uppercase;
        letter-spacing: 0.04em;
    }
    .tp-kpi-icon {
        width: 32px;
        height: 32px;
        border-radius: 9px;
        display: inline-flex;
        align-items: center;
        justify-content: center;
    }
    .tp-kpi-value {
        font-size: 1.72rem;
        font-weight: 700;
        color: #0F172A;
        letter-spacing: -0.025em;
        line-height: 1.15;
    }
    .tp-kpi-foot {
        font-size: 0.78rem;
        color: #64748B;
        margin-top: 0.35rem;
    }

    /* Surface Panel */
    .tp-panel {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 1.15rem 1.3rem;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.03);
        margin-bottom: 1rem;
    }
    .tp-panel-title {
        font-size: 1rem;
        font-weight: 600;
        color: #0F172A;
        margin: 0 0 0.2rem 0;
    }
    .tp-panel-sub {
        font-size: 0.82rem;
        color: #64748B;
        margin: 0 0 0.85rem 0;
    }

    /* Pills & Badges */
    .tp-pill {
        display: inline-flex;
        align-items: center;
        gap: 0.28rem;
        padding: 0.18rem 0.6rem;
        border-radius: 999px;
        font-size: 0.73rem;
        font-weight: 600;
        letter-spacing: 0.02em;
        white-space: nowrap;
    }
    .tp-prio-critical { background: #FEE2E2; color: #B91C1C; border: 1px solid #FECACA; }
    .tp-prio-high     { background: #FFEDD5; color: #C2410C; border: 1px solid #FED7AA; }
    .tp-prio-medium   { background: #EEF2FF; color: #4338CA; border: 1px solid #C7D2FE; }
    .tp-prio-low      { background: #F1F5F9; color: #475569; border: 1px solid #E2E8F0; }

    .tp-status-pending     { background: #FEF3C7; color: #B45309; border: 1px solid #FDE68A; }
    .tp-status-in_progress { background: #E0E7FF; color: #4338CA; border: 1px solid #C7D2FE; }
    .tp-status-completed   { background: #DCFCE7; color: #15803D; border: 1px solid #BBF7D0; }
    .tp-overdue-pill       { background: #FEF2F2; color: #B91C1C; border: 1px solid #FECACA; }
    .tp-due-pill           { background: #F8FAFC; color: #475569; border: 1px solid #E2E8F0; }

    /* Mode Status Indicator */
    .tp-mode-badge {
        border-radius: 11px;
        padding: 0.6rem 0.75rem;
        font-size: 0.82rem;
        line-height: 1.35;
        border: 1px solid;
    }
    .tp-mode-live {
        background: #F0FDF4;
        border-color: #BBF7D0;
        color: #166534;
    }
    .tp-mode-demo {
        background: #EEF2FF;
        border-color: #C7D2FE;
        color: #3730A3;
    }

    /* Four-Phase Timeline */
    .tp-phase-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-top: 3px solid #6366F1;
        border-radius: 12px;
        padding: 0.85rem 0.95rem;
        height: 100%;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
    }
    .tp-phase-step {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 22px;
        height: 22px;
        border-radius: 999px;
        background: linear-gradient(135deg, #4F46E5, #7C3AED);
        color: #FFFFFF;
        font-size: 0.72rem;
        font-weight: 700;
        margin-right: 0.4rem;
    }
    .tp-phase-name {
        font-size: 0.85rem;
        font-weight: 600;
        color: #0F172A;
    }
    .tp-phase-meta {
        font-size: 0.76rem;
        color: #64748B;
        margin-top: 0.35rem;
    }

    /* Task Cards & Chat Bubbles */
    .tp-chat-bubble-user {
        background: linear-gradient(135deg, #4F46E5 0%, #6D28D9 100%);
        color: #FFFFFF;
        border-radius: 14px 14px 4px 14px;
        padding: 0.85rem 1.1rem;
        font-size: 0.92rem;
        margin-bottom: 0.75rem;
        box-shadow: 0 2px 8px rgba(79, 70, 229, 0.18);
    }
    .tp-chat-bubble-ai {
        background: #FFFFFF;
        color: #0F172A;
        border: 1px solid #E2E8F0;
        border-radius: 14px 14px 14px 4px;
        padding: 0.95rem 1.15rem;
        font-size: 0.92rem;
        margin-bottom: 0.75rem;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
    }

    /* Activity Timeline */
    .tp-timeline-row {
        display: flex;
        gap: 0.85rem;
        padding: 0.85rem 1rem;
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        margin-bottom: 0.55rem;
        transition: border-color 0.15s ease;
    }
    .tp-timeline-row:hover {
        border-color: #C7D2FE;
    }
    .tp-timeline-dot {
        width: 34px;
        height: 34px;
        border-radius: 10px;
        display: flex;
        align-items: center;
        justify-content: center;
        flex-shrink: 0;
        margin-top: 2px;
    }
    .tp-timeline-title {
        font-size: 0.88rem;
        font-weight: 600;
        color: #0F172A;
    }
    .tp-timeline-details {
        font-size: 0.85rem;
        color: #475569;
        margin-top: 0.15rem;
    }
    .tp-timeline-time {
        font-size: 0.75rem;
        color: #64748B;
        margin-top: 0.25rem;
    }

    /* Empty States */
    .tp-empty-state {
        background: #FFFFFF;
        border: 1px dashed #CBD5E1;
        border-radius: 14px;
        padding: 2.2rem 1.5rem;
        text-align: center;
        margin: 0.75rem 0;
    }
    .tp-empty-title {
        font-size: 1.02rem;
        font-weight: 600;
        color: #0F172A;
        margin: 0.65rem 0 0.25rem 0;
    }
    .tp-empty-sub {
        font-size: 0.88rem;
        color: #64748B;
        max-width: 460px;
        margin: 0 auto;
    }

    /* Buttons & Inputs Polish */
    .stButton > button {
        border-radius: 9px;
        font-weight: 500;
        transition: all 0.15s ease;
    }
    .stButton > button[kind="primary"] {
        background: linear-gradient(135deg, #4F46E5 0%, #6D28D9 100%);
        border: none;
        color: #FFFFFF;
    }
    .stButton > button[kind="primary"]:hover {
        box-shadow: 0 4px 12px rgba(79, 70, 229, 0.28);
    }
    div[data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: 12px !important;
        border-color: #E2E8F0 !important;
        background-color: #FFFFFF;
    }
</style>
"""


def inject_theme() -> None:
    """Inject the TaskPilot AI SaaS light-theme stylesheet."""
    st.markdown(SAAS_CSS, unsafe_allow_html=True)


_SVG_PATHS: dict[str, str] = {
    "layers": '<path d="M12 2L2 7l10 5 10-5-10-5z"/><path d="M2 17l10 5 10-5"/><path d="M2 12l10 5 10-5"/>',
    "check": '<path d="M20 6L9 17l-5-5"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "alert": '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    "sparkles": '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z"/><path d="M5 3v4"/><path d="M3 5h4"/><path d="M19 17v4"/><path d="M17 19h4"/>',
    "plus": '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    "edit": '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
    "trash": '<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/>',
    "activity": '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
    "target": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
    "calendar": '<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>',
}


def svg_icon(name: str, color: str = "#4F46E5", size: int = 18) -> str:
    """Return an inline crisp Lucide-style SVG icon string."""
    body = _SVG_PATHS.get(name, _SVG_PATHS["sparkles"])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )
