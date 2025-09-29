# agent/tools.py
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Any, Optional
import pandas as pd
import matplotlib.pyplot as plt
import os

DATA_DIR = Path(__file__).resolve().parents[1] / "fixtures"

@dataclass
class DataBundle:
    actuals: pd.DataFrame
    budget: pd.DataFrame
    fx: pd.DataFrame
    cash: pd.DataFrame

def _load_from_xlsx(xlsx_url_or_path: str) -> DataBundle:
    xls = pd.ExcelFile(xlsx_url_or_path)
    def pick(name):
        for s in xls.sheet_names:
            if name.lower() == s.lower() or name.lower() in s.lower():
                return pd.read_excel(xls, sheet_name=s)
        return pd.read_excel(xls, sheet_name=0)
    return DataBundle(
        actuals=pick("actuals"),
        budget=pick("budget"),
        fx=pick("fx"),
        cash=pick("cash"),
    )

def load_data(data_dir: Optional[Path] = None, remote_xlsx_url: Optional[str] = None) -> DataBundle:
    url = (remote_xlsx_url or os.getenv("REMOTE_XLSX_URL", "")).strip()
    if url:
        return _load_from_xlsx(url)
    d = data_dir or DATA_DIR
    return DataBundle(
        actuals=pd.read_csv(d / "actuals.csv"),
        budget=pd.read_csv(d / "budget.csv"),
        fx=pd.read_csv(d / "fx.csv"),
        cash=pd.read_csv(d / "cash.csv"),
    )

def _to_usd(df: pd.DataFrame, fx: pd.DataFrame, amount_col="amount", currency_col="currency") -> pd.Series:
    ser = df[amount_col].astype(float).copy()
    if currency_col in df.columns:
        eur = df[currency_col].eq("EUR")
        if eur.any():
            merged = df.loc[eur, ["month", amount_col]].merge(
                fx[(fx["from"] == "EUR") & (fx["to"] == "USD")][["month", "rate"]],
                on="month",
                how="left",
            )
            ser.loc[eur] = merged[amount_col].astype(float) * merged["rate"].fillna(1.0).astype(float)
    return ser

def revenue_vs_budget(month: str, data: Optional[DataBundle] = None) -> Dict[str, Any]:
    data = data or load_data()
    act = data.actuals.query("month == @month")
    bud = data.budget.query("month == @month")
    act_rev = act[act["account"] == "Revenue"].copy()
    bud_rev = bud[bud["account"] == "Revenue"].copy()
    act_usd = _to_usd(act_rev, data.fx).sum()
    bud_usd = _to_usd(bud_rev, data.fx).sum()
    variance = act_usd - bud_usd
    fig = plt.figure(figsize=(5, 3))
    plt.bar(["Actual", "Budget"], [act_usd, bud_usd])
    plt.title(f"Revenue (USD) — {month}")
    plt.ylabel("USD"); plt.tight_layout()
    return {
        "summary": f"Revenue in {month}: Actual ${act_usd:,.0f} vs Budget ${bud_usd:,.0f} → Variance ${variance:,.0f}.",
        "figure": fig,
        "values": {"actual_usd": float(act_usd), "budget_usd": float(bud_usd), "variance": float(variance)},
    }

def gross_margin_trend(n_months: int = 3, data: Optional[DataBundle] = None) -> Dict[str, Any]:
    data = data or load_data()
    act = data.actuals.copy()
    rev = act[act["account"] == "Revenue"].copy()
    cogs = act[act["account"] == "COGS"].copy()
    rev_sum = rev.groupby("month", as_index=False).apply(lambda g: _to_usd(g, data.fx).sum()).rename(columns={None: "rev_usd"})
    cogs_sum = cogs.groupby("month", as_index=False).apply(lambda g: _to_usd(g, data.fx).sum()).rename(columns={None: "cogs_usd"})
    out = rev_sum.merge(cogs_sum, on="month", how="outer").fillna(0.0).sort_values("month")
    out["gm_pct"] = ((out["rev_usd"] - out["cogs_usd"]) / out["rev_usd"]).fillna(0)
    m = out.tail(n_months)
    fig = plt.figure(figsize=(5, 3))
    plt.plot(m["month"], m["gm_pct"] * 100, marker="o")
    plt.title(f"Gross Margin % — last {n_months} months"); plt.ylabel("GM %")
    plt.xlabel("Month"); plt.xticks(rotation=45); plt.tight_layout()
    return {"summary": f"Gross Margin % trend (last {n_months} months).", "figure": fig, "values": m.to_dict(orient="list")}

def opex_breakdown(month: str, data: Optional[DataBundle] = None) -> Dict[str, Any]:
    data = data or load_data()
    opex = data.actuals.query("month == @month").copy()
    opex = opex[opex["account"].str.startswith("Opex:")]
    if opex.empty:
        fig = plt.figure(figsize=(5, 3)); plt.title(f"Opex breakdown — {month}")
        return {"summary": f"No Opex data for {month}.", "figure": fig, "values": {}}
    opex["usd"] = _to_usd(opex, data.fx)
    pie = opex.groupby("account")["usd"].sum().sort_values(ascending=False)
    fig = plt.figure(figsize=(5, 3))
    plt.pie(pie.values, labels=pie.index, autopct="%1.0f%%"); plt.title(f"Opex breakdown (USD) — {month}"); plt.tight_layout()
    return {"summary": f"Opex in {month}: total ${pie.sum():,.0f}. Top: " + ", ".join(f"{k} ${v:,.0f}" for k, v in pie.head(3).items()),
            "figure": fig, "values": pie.to_dict()}

def ebitda(month: Optional[str] = None, trend: bool = False, data: Optional[DataBundle] = None) -> Dict[str, Any]:
    data = data or load_data()
    df = data.actuals.copy()
    df["usd"] = _to_usd(df, data.fx)
    gp = df.groupby(["month", "account"])["usd"].sum().unstack(fill_value=0.0)
    for c in ["Revenue", "COGS", "Opex:Sales", "Opex:R&D", "Opex:G&A"]:
        if c not in gp.columns: gp[c] = 0.0
    gp["Opex"] = gp["Opex:Sales"] + gp["Opex:R&D"] + gp["Opex:G&A"]
    gp["EBITDA"] = gp["Revenue"] - gp["COGS"] - gp["Opex"]
    eb = gp.reset_index()[["month", "EBITDA"]].sort_values("month")
    if trend:
        fig = plt.figure(figsize=(5, 3))
        plt.plot(eb["month"], eb["EBITDA"], marker="o")
        plt.title("EBITDA (USD) — trend"); plt.ylabel("USD"); plt.xlabel("Month"); plt.xticks(rotation=45); plt.tight_layout()
        return {"summary": f"EBITDA trend for {len(eb)} months.", "figure": fig, "values": eb.to_dict(orient="list")}
    m = month or eb["month"].iloc[-1]
    val = float(eb[eb["month"] == m]["EBITDA"].sum())
    fig = plt.figure(figsize=(5, 3)); plt.bar([m], [val]); plt.title(f"EBITDA (USD) — {m}"); plt.ylabel("USD"); plt.tight_layout()
    return {"summary": f"EBITDA in {m}: ${val:,.0f}.", "figure": fig, "values": {"month": m, "ebitda_usd": val}}

def cash_runway(data: Optional[DataBundle] = None) -> Dict[str, Any]:
    data = data or load_data()
    df = data.actuals.copy()
    df["usd"] = _to_usd(df, data.fx)
    gp = df.groupby(["month", "account"])["usd"].sum().unstack(fill_value=0.0)
    for c in ["Revenue", "COGS", "Opex:Sales", "Opex:R&D", "Opex:G&A"]:
        if c not in gp.columns: gp[c] = 0.0
    gp["Opex"] = gp["Opex:Sales"] + gp["Opex:R&D"] + gp["Opex:G&A"]
    gp["net_burn"] = gp["COGS"] + gp["Opex"] - gp["Revenue"]
    gp = gp.sort_values("month")
    last3 = gp.tail(3)
    avg_burn = float(last3["net_burn"].mean())
    last_cash = float(data.cash.sort_values("month").iloc[-1]["balance"])
    runway = float("inf") if avg_burn <= 0 else last_cash / avg_burn
    fig = plt.figure(figsize=(5, 3))
    plt.plot(data.cash["month"], data.cash["balance"], marker="o")
    plt.title("Cash balance (USD)"); plt.ylabel("USD"); plt.xlabel("Month"); plt.xticks(rotation=45); plt.tight_layout()
    return {"summary": f"Cash runway: {runway:.1f} months (cash ${last_cash:,.0f}, avg burn ${avg_burn:,.0f}).",
            "figure": fig, "values": {"cash_usd": last_cash, "avg_monthly_burn": avg_burn, "runway_months": runway}}
