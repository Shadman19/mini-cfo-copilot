import streamlit as st
from pydantic import BaseModel, ValidationError
from typing import Dict, Any

# our deterministic tools
from agent import tools
from agent.planner import classify

st.set_page_config(page_title="Mini CFO Copilot", page_icon="💼")

with st.sidebar:
    st.header("Data source")
    url = st.text_input(
        "Public XLSX URL (Google Sheets → Publish to web → .xlsx)",
        placeholder="https://docs.google.com/.../pub?output=xlsx",
    )
    use_url = st.checkbox("Use remote XLSX URL", value=False)
    st.caption("If unchecked, bundled sample CSVs in fixtures/ are used.")

class Plan(BaseModel):
    intent: str
    params: Dict[str, Any] = {}

@st.cache_data(show_spinner=False)
def load_data(use_remote: bool, remote_url: str):
    if use_remote and remote_url:
        return tools.load_data(remote_xlsx_url=remote_url)
    return tools.load_data()

data = load_data(use_url, url)

st.title("💼 Mini CFO Copilot — finance Q&A (Revenue, GM%, Opex)")
st.write("Ask about revenue vs budget, GM%, Opex, EBITDA, or cash runway.")

def run_tool(plan: Plan):
    if plan.intent == "revenue_vs_budget":
        return tools.revenue_vs_budget(**plan.params, data=data)
    if plan.intent == "gross_margin_trend":
        return tools.gross_margin_trend(**plan.params, data=data)
    if plan.intent == "opex_breakdown":
        return tools.opex_breakdown(**plan.params, data=data)
    if plan.intent == "ebitda":
        return tools.ebitda(**plan.params, data=data)
    if plan.intent == "cash_runway":
        return tools.cash_runway(data=data)
    if plan.intent == "help":
        return {
            "summary": "I can help with revenue vs budget, GM%, Opex, EBITDA, and cash runway.",
            "figure": None,
            "values": {},
        }
    return {"summary": "Unknown intent.", "figure": None, "values": {}}

prompt = st.chat_input("Try: 'What was June 2025 revenue vs budget in USD?'")
if prompt:
    st.chat_message("user").write(prompt)
    plan_dict = classify(prompt)
    try:
        plan = Plan(**plan_dict)
        result = run_tool(plan)
        with st.chat_message("assistant"):
            st.write(result["summary"])
            if result.get("figure") is not None:
                st.pyplot(result["figure"])
    except ValidationError:
        st.error("Please specify a month like '2025-06'.")
