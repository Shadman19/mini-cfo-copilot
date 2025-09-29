---
title: Mini CFO Copilot
emoji: 💼
colorFrom: blue
colorTo: green
sdk: docker
pinned: false
---

# 🧮 Mini CFO Copilot

An **AI-powered FP&A assistant** that answers finance questions from structured data  
(actuals, budget, FX, and cash).  

✅ Built as part of the **final-round Software Engineering (AI) Internship assignment**.

---

## 🚀 Features

- **Ask finance questions in natural language**
  - “What was June 2025 revenue vs budget in USD?”
  - “Show Gross Margin % trend for the last 3 months.”
  - “Break down Opex by category for June.”
  - “What is our cash runway right now?”

- **Deterministic agent workflow**
  1. Interpret the CFO question (intent classification)
  2. Run the correct data function
  3. Return concise text + visualization

- **Charts**: inline with Streamlit (matplotlib/plotly)  
- **Extra Credit**: Export PDF (Revenue vs Budget, Opex, Cash Trend)

---

## 📊 Metrics Implemented

- **Revenue (USD)**: Actual vs Budget  
- **Gross Margin %** = (Revenue – COGS) / Revenue  
- **Opex**: total, grouped by Opex categories (Sales, R&D, G&A)  
- **EBITDA** (proxy) = Revenue – COGS – Opex  
- **Cash Runway** = Cash ÷ avg monthly net burn (last 3 months)  

---

## 📂 Project Structure
```text
app.py             # Streamlit entry point
agent/             # Planner + tools (intent classifier + finance functions)
fixtures/          # Sample CSVs (actuals, budget, fx, cash)
tests/             # Unit tests (pytest)
requirements.txt   # Python dependencies
README.md          # This file
Dockerfile         # For Hugging Face Spaces
