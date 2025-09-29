# agent/tools.py
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Any, Optional, List
import pandas as pd
import matplotlib.pyplot as plt
import os
import re

# Where fixtures live inside the repo
DATA_DIR = Path(__file__).resolve().parents[1] / "fixtures"

@dataclass
class DataBundle:
    actuals: pd.DataFrame
    budget: pd.DataFrame
    fx: pd.DataFrame
    cash: pd.DataFrame

# ----------------------- column utilities -----------------------
ID_CANDIDATES = ["entity", "month", "currency"]
AMOUNT_CANDIDATES = ["value", "amount", "amount_usd", "usd", "total", "usd_amount", "amt"]
# add 'account_category' seen in your file
ACCOUNT_CANDIDATES = ["account", "account_category", "gl_account", "category", "acct", "line_item", "account_name"]

def _clean_cols(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
    return df

def _ensure_col(df: pd.DataFrame, target: str, candidates: List[str]) -> pd.DataFrame:
    if target not in df.columns:
        for c in candidates:
            if c in df.columns:
                df = df.rename(columns={c: target})
                break
    return df

def _norm_month(df: pd.DataFrame) -> pd.DataFrame:
    if "month" in df.columns:
        try:
            df["month"] = pd.to_datetime(df["month"]).dt.strftime("%Y-%m")
        except Exception:
            pass
    return df

def _wide_to_long_if_needed(df: pd.DataFrame) -> pd.DataFrame:
    """
    If there is no 'account' column but there are metric columns (Revenue/COGS/Opex…),
    melt into long form: id_vars=[entity, month, currency], var_name='account', value_name='amount'
    """
    has_account = "account" in df.columns
    has_amount  = any(c in df.columns for c in AMOUNT_CANDIDATES)
    if has_account:
        return df
    # id vars present
    id_vars = [c for c in ID_CANDIDATES if c in df.columns]
    # if a single measure column exists (value/amount), we already are long form
    if has_amount:
        return df
    # otherwise treat all non-id columns as measures and melt
    measure_cols = [c for c in df.columns if c not in id_vars]
    if not measure_cols:  # nothing to melt
        return df
    long_df = df.melt(id_vars=id_vars, value_vars=measure_cols,
                      var_name="account", value_name="amount")
    return long_df

def _normalize_financial(df: pd.DataFrame) -> pd.DataFrame:
    df = _clean_cols(df)
    df = _ensure_col(df, "account", ACCOUNT_CANDIDATES)
    df = _wide_to_long_if_needed(df)
    df = _ensure_col(df, "amount", AMOUNT_CANDIDATES)
    df = _ensure_col(df, "currency", ["ccy"])
    df = _norm_month(df)
    return df

def _normalize_fx(df: pd.DataFrame) -> pd.DataFrame:
    """
    Support two FX layouts:
    1) (preferred in your file) columns: month, currency, rate_to_usd  -> meaning 1 <currency> = rate_to_usd USD
    2) (fallback) columns: from, to, rate                            -> meaning 1 FROM = rate TO
    """
    df = _clean_cols(df)
    df = _norm_month(df)

    # Case 1: simple rate_to_usd
    if {"month", "currency", "rate_to_usd"}.issubset(set(df.columns)):
        df["currency"] = df["currency"].astype(str).str.upper()
        df["rate_to_usd"] = pd.to_numeric(df["rate_to_usd"], errors="coerce")
        return df[["month", "currency", "rate_to_usd"]].dropna(subset=["rate_to_usd"])

    # Case 2: from/to/rate
    df = _ensure_col(df, "from", ["src", "source"])
    df = _ensure_col(df, "to", ["dst", "target"])
    df = _ensure_col(df, "rate", ["fx_rate", "value", "amount"])

    if {"from", "to", "rate"}.issubset(set(df.columns)):
        df["from"] = df["from"].astype(str).str.upper()
        df["to"] = df["to"].astype(str).str.upper()
        df["rate"] = pd.to_numeric(df["rate"], errors="coerce")
    return df

def _normalize_cash(df: pd.DataFrame) -> pd.DataFrame:
    df = _clean_cols(df)
    df = _ensure_col(df, "balance", ["cash", "cash_usd", "ending_balance", "ending_cash", "value", "amount"])
    df = _norm_month(df)
    return df

# ----------------------- readers -----------------------
def _pick_sheet(xls: pd.ExcelFile, wanted: str) -> pd.DataFrame:
    # match 'actuals', 'actuals.csv', etc. (case-insensitive, substring ok)
    w = wanted.lower()
    for s in xls.sheet_names:
        sl = s.lower()
        if sl == w or w in sl or re.sub(r"\W+", "", sl) == re.sub(r"\W+", "", w):
            return pd.read_excel(xls, sheet_name=s)
    # fallback: first sheet
    return pd.read_excel(xls, sheet_name=0)

def _load_from_xlsx(url_or_path: str) -> DataBundle:
    xls = pd.ExcelFile(url_or_path)
    return DataBundle(
        actuals=_normalize_financial(_pick_sheet(xls, "actuals")),
        budget=_normalize_financial(_pick_sheet(xls, "budget")),
        fx=_normalize_fx(_pick_sheet(xls, "fx")),
        cash=_normalize_cash(_pick_sheet(xls, "cash")),
    )

# track where data came from (for debugging in UI)
_LAST_SOURCE: Dict[str, str] = {"type": "unknown", "path": ""}

def data_source_meta() -> Dict[str, str]:
    """Call after load_data() to see what was used."""
    return dict(_LAST_SOURCE)

def load_data(data_dir: Optional[Path] = None, remote_xlsx_url: Optional[str] = None) -> DataBundle:
    """
    Priority:
      1) remote_xlsx_url or REMOTE_XLSX_URL (if provided)
      2) fixtures/data.xlsx  (bundled with the Space)
      3) CSV fallbacks in fixtures/
    """
    url = (remote_xlsx_url or os.getenv("REMOTE_XLSX_URL", "")).strip()
    if url:
        _LAST_SOURCE.update({"type": "remote_xlsx", "path": url})
        return _load_from_xlsx(url)

    d = data_dir or DATA_DIR
    xlsx_path = d / "data.xlsx"
    if xlsx_path.exists():
        _LAST_SOURCE.update({"type": "local_xlsx", "path": str(xlsx_path)})
        return _load_from_xlsx(str(xlsx_path))

    _LAST_SOURCE.update({"type": "csv_fallback", "path": str(d)})
    return DataBundle(
        actuals=_normalize_financial(pd.read_csv(d / "actuals.csv")),
        budget=_normalize_financial(pd.read_csv(d / "budget.csv")),
        fx=_normalize_fx(pd.read_csv(d / "fx.csv")),
        cash=_normalize_cash(pd.read_csv(d / "cash.csv")),
    )

# ----------------------- helpers -----------------------
def _fx_to_usd_rate(df_row: pd.Series, fx: pd.DataFrame, amount_col="amount", currency_col="currency") -> float:
    """
    Returns the USD conversion rate for df_row[currency_col] at df_row['month'].
    Supports both FX layouts described in _normalize_fx().
    """
    cur = str(df_row.get(currency_col, "USD")).upper()
    m = str(df_row.get("month", ""))

    if cur == "USD":
        return 1.0

    # Case 1: simple rate_to_usd table
    if {"month", "currency", "rate_to_usd"}.issubset(set(fx.columns)):
        match = fx[(fx["month"] == m) & (fx["currency"].astype(str).str.upper() == cur)]
        if not match.empty:
            return float(match["rate_to_usd"].iloc[0])

    # Case 2: from/to/rate (find cur->USD)
    if {"from", "to", "rate"}.issubset(set(fx.columns)):
        match = fx[(fx["month"] == m) & (fx["from"].astype(str).str.upper() == cur) & (fx["to"].astype(str).str.upper() == "USD")]
        if not match.empty:
            return float(match["rate"].iloc[0])

    # Fallback: unknown currency -> assume 1 (so data still flows)
    return 1.0

def _to_usd(df: pd.DataFrame, fx: pd.DataFrame, amount_col="amount", currency_col="currency") -> pd.Series:
    """Convert df[amount_col] to USD using FX rates by month."""
    if df.empty:
        return pd.Series(dtype=float)

    out = pd.to_numeric(df.get(amount_col, 0.0), errors="coerce").fillna(0.0).astype(float).copy()
    if currency_col in df.columns and "month" in df.columns:
        rates = df.apply(lambda row: _fx_to_usd_rate(row, fx, amount_col, currency_col), axis=1)
        out = out * rates.astype(float)
    return out

# ----------------------- KPIs -----------------------
def revenue_vs_budget(month: str, data: Optional[DataBundle] = None) -> Dict[str, Any]:
    data = data or load_data()
    act = data.actuals.query("month == @month").copy()
    bud = data.budget.query("month == @month").copy()
    if "account" not in act.columns or "account" not in bud.columns:
        return {"summary": f"Couldn't find 'account' column for {month}.", "figure": None, "values": {}}

    act_rev = act[act["account"].str.lower() == "revenue"].copy()
    bud_rev = bud[bud["account"].str.lower() == "revenue"].copy()
    act_usd = _to_usd(act_rev, data.fx).sum()
    bud_usd = _to_usd(bud_rev, data.fx).sum()
    variance = act_usd - bud_usd

    fig = plt.figure(figsize=(5, 3))
    plt.bar(["Actual", "Budget"], [act_usd, bud_usd])
    plt.title(f"Revenue (USD) — {month}"); plt.ylabel("USD"); plt.tight_layout()
    return {"summary": f"Revenue in {month}: Actual ${act_usd:,.0f} vs Budget ${bud_usd:,.0f} → Variance ${variance:,.0f}.",
            "figure": fig, "values": {"actual_usd": float(act_usd), "budget_usd": float(bud_usd), "variance": float(variance)}}

def gross_margin_trend(n_months: int = 3, data: Optional[DataBundle] = None) -> Dict[str, Any]:
    data = data or load_data()
    df = data.actuals.copy()
    if "account" not in df.columns:
        return {"summary": "Couldn't find 'account' column.", "figure": None, "values": {}}
    rev = df[df["account"].str.lower() == "revenue"].copy()
    cogs = df[df["account"].str.lower() == "cogs"].copy()
    rev_sum = rev.groupby("month", as_index=False).apply(lambda g: _to_usd(g, data.fx).sum()).rename(columns={None: "rev_usd"})
    cogs_sum = cogs.groupby("month", as_index=False).apply(lambda g: _to_usd(g, data.fx).sum()).rename(columns={None: "cogs_usd"})
    out = rev_sum.merge(cogs_sum, on="month", how="outer").fillna(0.0).sort_values("month")
    out["gm_pct"] = ((out["rev_usd"] - out["cogs_usd"]) / out["rev_usd"]).replace([pd.NA, pd.NaT], 0).fillna(0)
    m = out.tail(n_months)

    fig = plt.figure(figsize=(5, 3))
    plt.plot(m["month"], m["gm_pct"] * 100, marker="o")
    plt.title(f"Gross Margin % — last {n_months} months"); plt.ylabel("GM %"); plt.xlabel("Month")
    plt.xticks(rotation=45); plt.tight_layout()
    return {"summary": f"Gross Margin % trend (last {n_months} months).", "figure": fig, "values": m.to_dict(orient="list")}

def opex_breakdown(month: str, data: Optional[DataBundle] = None) -> Dict[str, Any]:
    data = data or load_data()
    df = data.actuals.query("month == @month").copy()
    if "account" not in df.columns:
        return {"summary": "Couldn't find 'account' column.", "figure": None, "values": {}}
    opex = df[df["account"].str.lower().str.startswith("opex")].copy()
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
    for c in ["revenue", "cogs", "opex:sales", "opex:r&d", "opex:g&a"]:
        if c not in gp.columns: gp[c] = 0.0
    gp["Opex"] = gp.get("opex:sales", 0.0) + gp.get("opex:r&d", 0.0) + gp.get("opex:g&a", 0.0)
    gp["EBITDA"] = gp.get("revenue", 0.0) - gp.get("cogs", 0.0) - gp["Opex"]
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
    for c in ["revenue", "cogs", "opex:sales", "opex:r&d", "opex:g&a"]:
        if c not in gp.columns: gp[c] = 0.0
    gp["Opex"] = gp.get("opex:sales", 0.0) + gp.get("opex:r&d", 0.0) + gp.get("opex:g&a", 0.0)
    gp["net_burn"] = gp.get("cogs", 0.0) + gp["Opex"] - gp.get("revenue", 0.0)
    gp = gp.sort_values("month")
    last3 = gp.tail(3)
    avg_burn = float(last3["net_burn"].mean())
    last_cash = float(_normalize_cash(data.cash)["balance"].iloc[-1])
    runway = float("inf") if avg_burn <= 0 else last_cash / avg_burn

    fig = plt.figure(figsize=(5, 3))
    cash = _normalize_cash(data.cash)
    plt.plot(cash["month"], cash["balance"], marker="o")
    plt.title("Cash balance (USD)"); plt.ylabel("USD"); plt.xlabel("Month"); plt.xticks(rotation=45); plt.tight_layout()
    return {"summary": f"Cash runway: {runway:.1f} months (cash ${last_cash:,.0f}, avg burn ${avg_burn:,.0f}).",
            "figure": fig, "values": {"cash_usd": last_cash, "avg_monthly_burn": avg_burn, "runway_months": runway}}

def ping() -> str:
    return "ok"

