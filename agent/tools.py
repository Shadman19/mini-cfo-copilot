# agent/tools.py
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Any, Optional, List
import pandas as pd
import matplotlib.pyplot as plt
import os
import re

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
# add 'account_category' so Google Sheets with that name are accepted
ACCOUNT_CANDIDATES = [
    "account", "gl_account", "category", "acct", "line_item", "account_name",
    "account_category"
]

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
    id_vars = [c for c in ID_CANDIDATES if c in df.columns]
    if has_amount:
        return df
    measure_cols = [c for c in df.columns if c not in id_vars]
    if not measure_cols:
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
    Accepts either:
      A) columns like ['month', 'currency', 'rate_to_usd']  -> make 'from','to','rate'
      B) already-normalized ['from','to','rate'] (plus optional 'month')
    """
    df = _clean_cols(df)

    # Case A: your Google Sheet: month, currency, rate_to_usd
    if "currency" in df.columns and "rate_to_usd" in df.columns:
        out = pd.DataFrame()
        if "month" in df.columns:
            out["month"] = pd.to_datetime(df["month"], errors="coerce").dt.strftime("%Y-%m")
        out["from"] = df["currency"].astype(str).str.upper()
        out["to"] = "USD"
        out["rate"] = pd.to_numeric(df["rate_to_usd"], errors="coerce")
        return _norm_month(out)

    # Case B: generic – map to from/to/rate if present under other names
    df = _ensure_col(df, "from", ["src", "source", "currency", "from_currency"])
    df = _ensure_col(df, "to", ["dst", "target", "to_currency"])
    df = _ensure_col(df, "rate", ["fx_rate", "value", "amount", "rate_to_usd"])
    if "from" in df.columns:
        df["from"] = df["from"].astype(str).str.upper()
    if "to" in df.columns:
        df["to"] = df["to"].astype(str).str.upper()
    df = _norm_month(df)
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

def load_data(data_dir: Optional[Path] = None, remote_xlsx_url: Optional[str] = None) -> DataBundle:
    url = (remote_xlsx_url or os.getenv("REMOTE_XLSX_URL", "")).strip()
    if url:
        return _load_from_xlsx(url)
    d = data_dir or DATA_DIR
    return DataBundle(
        actuals=_normalize_financial(pd.read_csv(d / "actuals.csv")),
        budget=_normalize_financial(pd.read_csv(d / "budget.csv")),
        fx=_normalize_fx(pd.read_csv(d / "fx.csv")),
        cash=_normalize_cash(pd.read_csv(d / "cash.csv")),
    )


# ----------------------- helpers -----------------------
def _to_usd(df: pd.DataFrame, fx: pd.DataFrame, amount_col: str = "amount", currency_col: str = "currency") -> pd.Series:
    """
    Convert amounts to USD using monthly FX.
    - If currency == USD -> pass-through
    - If currency == EUR -> multiply by EUR→USD rate for the same month
    (extend with other currencies as needed)
    """
    n = len(df)
    if n == 0:
        return pd.Series(dtype=float)

    amounts = pd.to_numeric(df.get(amount_col, pd.Series([0.0] * n)), errors="coerce").fillna(0.0).copy()

    if currency_col in df.columns:
        cur = df[currency_col].astype(str).str.upper()
        is_eur = cur.eq("EUR")
        is_usd = cur.eq("USD")

        # default pass-through for USD
        out = amounts.copy()

        # EUR → USD conversion by matching month and rate
        if is_eur.any() and {"month", "from", "to", "rate"}.issubset(fx.columns):
            eur_fx = fx[(fx["from"] == "EUR") & (fx["to"] == "USD")][["month", "rate"]].dropna()
            left = df.loc[is_eur, ["month"]].merge(eur_fx, on="month", how="left")
            out.loc[is_eur] = amounts.loc[is_eur].values * left["rate"].fillna(1.0).values

        # For any other currency not explicitly handled, leave as-is.
        # (You can add more currency branches here if needed.)

        return out

    # If no currency column, assume USD
    return amounts


# ----------------------- KPIs -----------------------
def _account_col(df: pd.DataFrame) -> str:
    """Return the name of the account column (after normalization it should be 'account')."""
    return "account" if "account" in df.columns else next((c for c in df.columns if c in ACCOUNT_CANDIDATES), "account")

def revenue_vs_budget(month: str, data: Optional[DataBundle] = None) -> Dict[str, Any]:
    data = data or load_data()
    act = data.actuals.query("month == @month").copy()
    bud = data.budget.query("month == @month").copy()

    if act.empty and bud.empty:
        return {"summary": f"No data for {month}.", "figure": None, "values": {}}

    a_col = _account_col(act if not act.empty else data.actuals)
    b_col = _account_col(bud if not bud.empty else data.budget)

    if a_col not in act.columns or b_col not in bud.columns:
        return {"summary": f"Couldn't find 'account' column for {month}.", "figure": None, "values": {}}

    act_rev = act[act[a_col].str.lower() == "revenue"].copy()
    bud_rev = bud[bud[b_col].str.lower() == "revenue"].copy()

    act_usd = _to_usd(act_rev, data.fx).sum()
    bud_usd = _to_usd(bud_rev, data.fx).sum()
    variance = act_usd - bud_usd

    fig = plt.figure(figsize=(5, 3))
    plt.bar(["Actual", "Budget"], [act_usd, bud_usd])
    plt.title(f"Revenue (USD) — {month}")
    plt.ylabel("USD")
    plt.tight_layout()

    return {
        "summary": f"Revenue in {month}: Actual ${act_usd:,.0f} vs Budget ${bud_usd:,.0f} → Variance ${variance:,.0f}.",
        "figure": fig,
        "values": {"actual_usd": float(act_usd), "budget_usd": float(bud_usd), "variance": float(variance)},
    }

def gross_margin_trend(n_months: int = 3, data: Optional[DataBundle] = None) -> Dict[str, Any]:
    data = data or load_data()
    df = data.actuals.copy()
    a_col = _account_col(df)
    if a_col not in df.columns:
        return {"summary": "Couldn't find 'account' column.", "figure": None, "values": {}}

    rev = df[df[a_col].str.lower() == "revenue"].copy()
    cogs = df[df[a_col].str.lower() == "cogs"].copy()

    rev_sum = rev.groupby("month", as_index=False).apply(lambda g: _to_usd(g, data.fx).sum()).rename(columns={None: "rev_usd"})
    cogs_sum = cogs.groupby("month", as_index=False).apply(lambda g: _to_usd(g, data.fx).sum()).rename(columns={None: "cogs_usd"})

    out = rev_sum.merge(cogs_sum, on="month", how="outer").fillna(0.0).sort_values("month")
    out["gm_pct"] = ((out["rev_usd"] - out["cogs_usd"]) / out["rev_usd"]).replace([pd.NA, pd.NaT], 0).fillna(0)
    m = out.tail(max(1, n_months))

    fig = plt.figure(figsize=(5, 3))
    plt.plot(m["month"], m["gm_pct"] * 100, marker="o")
    plt.title(f"Gross Margin % — last {n_months} months")
    plt.ylabel("GM %")
    plt.xlabel("Month")
    plt.xticks(rotation=45)
    plt.tight_layout()

    return {"summary": f"Gross Margin % trend (last {n_months} months).", "figure": fig, "values": m.to_dict(orient="list")}

def opex_breakdown(month: str, data: Optional[DataBundle] = None) -> Dict[str, Any]:
    data = data or load_data()
    df = data.actuals.query("month == @month").copy()
    a_col = _account_col(df)
    if a_col not in df.columns:
        return {"summary": "Couldn't find 'account' column.", "figure": None, "values": {}}

    opex = df[df[a_col].str.lower().str.startswith("opex")].copy()
    if opex.empty:
        fig = plt.figure(figsize=(5, 3))
        plt.title(f"Opex breakdown — {month}")
        return {"summary": f"No Opex data for {month}.", "figure": fig, "values": {}}

    opex["usd"] = _to_usd(opex, data.fx)
    pie = opex.groupby(a_col)["usd"].sum().sort_values(ascending=False)

    fig = plt.figure(figsize=(5, 3))
    plt.pie(pie.values, labels=pie.index, autopct="%1.0f%%")
    plt.title(f"Opex breakdown (USD) — {month}")
    plt.tight_layout()

    return {
        "summary": f"Opex in {month}: total ${pie.sum():,.0f}. Top: " +
                   ", ".join(f"{k} ${v:,.0f}" for k, v in pie.head(3).items()),
        "figure": fig,
        "values": pie.to_dict(),
    }

def ebitda(month: Optional[str] = None, trend: bool = False, data: Optional[DataBundle] = None) -> Dict[str, Any]:
    data = data or load_data()
    df = data.actuals.copy()
    a_col = _account_col(df)
    if a_col not in df.columns:
        return {"summary": "Couldn't find 'account' column.", "figure": None, "values": {}}

    df["usd"] = _to_usd(df, data.fx)
    gp = df.groupby(["month", a_col])["usd"].sum().unstack(fill_value=0.0)

    # Sum all columns that start with 'opex' (marketing/admin/r&d/etc)
    opex_cols = [c for c in gp.columns if str(c).lower().startswith("opex")]
    gp["Opex"] = gp[opex_cols].sum(axis=1) if opex_cols else 0.0

    gp["EBITDA"] = gp.get("revenue", 0.0) - gp.get("cogs", 0.0) - gp["Opex"]
    eb = gp.reset_index()[["month", "EBITDA"]].sort_values("month")

    if trend:
        fig = plt.figure(figsize=(5, 3))
        plt.plot(eb["month"], eb["EBITDA"], marker="o")
        plt.title("EBITDA (USD) — trend")
        plt.ylabel("USD")
        plt.xlabel("Month")
        plt.xticks(rotation=45)
        plt.tight_layout()
        return {"summary": f"EBITDA trend for {len(eb)} months.", "figure": fig, "values": eb.to_dict(orient="list")}

    m = month or eb["month"].iloc[-1]
    val = float(eb[eb["month"] == m]["EBITDA"].sum())
    fig = plt.figure(figsize=(5, 3))
    plt.bar([m], [val])
    plt.title(f"EBITDA (USD) — {m}")
    plt.ylabel("USD")
    plt.tight_layout()
    return {"summary": f"EBITDA in {m}: ${val:,.0f}.", "figure": fig, "values": {"month": m, "ebitda_usd": val}}

def cash_runway(data: Optional[DataBundle] = None) -> Dict[str, Any]:
    data = data or load_data()

    # USD amounts by account/month
    df = data.actuals.copy()
    a_col = _account_col(df)
    df["usd"] = _to_usd(df, data.fx)
    gp = df.groupby(["month", a_col])["usd"].sum().unstack(fill_value=0.0)

    # Opex = sum of any column that startswith 'opex'
    opex_cols = [c for c in gp.columns if str(c).lower().startswith("opex")]
    gp["Opex"] = gp[opex_cols].sum(axis=1) if opex_cols else 0.0

    gp["net_burn"] = gp.get("cogs", 0.0) + gp["Opex"] - gp.get("revenue", 0.0)
    gp = gp.sort_values("month")

    last3 = gp.tail(3)
    avg_burn = float(last3["net_burn"].mean())
    cash = data.cash.copy()
    cash = _normalize_cash(cash)  # idempotent
    last_cash = float(cash["balance"].iloc[-1])

    runway = float("inf") if avg_burn <= 0 else last_cash / avg_burn

    fig = plt.figure(figsize=(5, 3))
    plt.plot(cash["month"], cash["balance"], marker="o")
    plt.title("Cash balance (USD)")
    plt.ylabel("USD")
    plt.xlabel("Month")
    plt.xticks(rotation=45)
    plt.tight_layout()

    return {
        "summary": f"Cash runway: {runway:.1f} months (cash ${last_cash:,.0f}, avg burn ${avg_burn:,.0f}).",
        "figure": fig,
        "values": {"cash_usd": last_cash, "avg_monthly_burn": avg_burn, "runway_months": runway},
    }
