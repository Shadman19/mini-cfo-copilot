# 🧮 Mini CFO Copilot

An AI-powered FP&A assistant that answers finance questions directly from CSV files (actuals, budget, FX, cash).  
Built as part of the final round assignment for Software Engineering (AI) Internship.

---

## 🚀 Features
- Ask finance questions in natural language:
  - “What was June 2025 revenue vs budget in USD?”
  - “Show Gross Margin % trend for the last 3 months.”
  - “Break down Opex by category for June.”
  - “What is our cash runway right now?”
- Agent workflow:
  1. Interpret CFO question
  2. Run the correct data functions
  3. Return concise text + charts
- Charts with **matplotlib/plotly**, inline in Streamlit.
- Optional: Export PDF (Revenue vs Budget, Opex breakdown, Cash trend).

---

## 📂 Project Structure

app.py             # Streamlit entry point
agent/             # Planner + tools
fixtures/          # Sample CSVs (actuals, budget, fx, cash)
tests/             # Unit tests (pytest)
requirements.txt   # Python dependencies

