# agent/planner.py
import re, calendar
from datetime import datetime
from typing import Dict, Any

MONTH_ALIASES = {m.lower(): i for i,m in enumerate(calendar.month_name) if m}
MONTH_ALIASES.update({m.lower(): i for i,m in enumerate(calendar.month_abbr) if m})

def recent_month():
    today = datetime.utcnow()
    y = today.year; m = today.month - 1 or 12
    if today.month == 1: y -= 1
    return f"{y}-{m:02d}"

def normalize_month(text: str, fallback: str) -> str:
    m = re.search(r"(20\d{2})[-/](\d{1,2})", text)
    if m: return f"{m.group(1)}-{int(m.group(2)):02d}"
    m2 = re.search(r"(?i)\b([A-Za-z]{3,9})\s+(20\d{2})\b", text)
    if m2:
        mon = MONTH_ALIASES.get(m2.group(1).lower())
        if mon: return f"{m2.group(2)}-{int(mon):02d}"
    return fallback

def classify(msg: str) -> Dict[str, Any]:
    text = msg.strip().lower()
    fallback = recent_month()
    if any(k in text for k in ["revenue vs", "revenue versus", "rev vs", "budget", "compare revenue"]):
        return {"intent": "revenue_vs_budget", "params": {"month": normalize_month(msg, fallback)}}
    if "gross margin" in text or "gm%" in text or "gm %" in text:
        m = re.search(r"last\s+(\d+)\s+month", text)
        n = int(m.group(1)) if m else 3
        return {"intent": "gross_margin_trend", "params": {"n_months": n}}
    if "opex" in text and ("breakdown" in text or "by category" in text):
        return {"intent": "opex_breakdown", "params": {"month": normalize_month(msg, fallback)}}
    if "ebitda" in text:
        if "trend" in text or "over time" in text:
            return {"intent": "ebitda", "params": {"trend": True}}
        return {"intent": "ebitda", "params": {"month": normalize_month(msg, fallback), "trend": False}}
    if "runway" in text or "cash runway" in text:
        return {"intent": "cash_runway", "params": {}}
    return {"intent": "help", "params": {}}

# agent/planner.py
def classify(prompt: str):
    prompt_l = prompt.lower()
    if "revenue" in prompt and "budget" in prompt:
        return {"intent": "revenue_vs_budget", "params": {"month": "2025-06"}}
    if "gm" in prompt or "gross margin" in prompt:
        return {"intent": "gross_margin_trend", "params": {"n_months": 3}}
    if "opex" in prompt:
        return {"intent": "opex_breakdown", "params": {"month": "2025-06"}}
    if "ebitda" in prompt:
        return {"intent": "ebitda", "params": {"month": "2025-06"}}
    if "cash" in prompt:
        return {"intent": "cash_runway", "params": {}}
    return {"intent": "help", "params": {}}

