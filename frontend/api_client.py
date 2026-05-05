import json
import random
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
MANAGER_FILE = BASE_DIR / "managers.json"
LEGACY_MANAGER_FILE = Path("managers.json")
CUSTOM_CLIENT_FILE = BASE_DIR / "custom_clients.json"
BACKEND_DATA_DIR = BASE_DIR.parent / "backend" / "data"
PORTFOLIO_FILE = BACKEND_DATA_DIR / "client_portfolios.csv"
RISK_PROFILE_FILE = BACKEND_DATA_DIR / "client_risk_profile.csv"


def _safe_load_json(path: Path):
    try:
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        return {}


def _ensure_manager_store():
    if not MANAGER_FILE.exists():
        MANAGER_FILE.write_text("{}", encoding="utf-8")


def _ensure_custom_client_store():
    if not CUSTOM_CLIENT_FILE.exists():
        CUSTOM_CLIENT_FILE.write_text("{}", encoding="utf-8")


def load_managers():
    _ensure_manager_store()

    primary = _safe_load_json(MANAGER_FILE)
    if primary:
        return primary

    if LEGACY_MANAGER_FILE.exists() and LEGACY_MANAGER_FILE.resolve() != MANAGER_FILE.resolve():
        legacy = _safe_load_json(LEGACY_MANAGER_FILE)
        if legacy:
            save_managers(legacy)
            return legacy

    MANAGER_FILE.write_text("{}", encoding="utf-8")
    return {}


def save_managers(data):
    _ensure_manager_store()
    MANAGER_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def load_custom_clients():
    _ensure_custom_client_store()
    return _safe_load_json(CUSTOM_CLIENT_FILE)


def save_custom_clients(data):
    _ensure_custom_client_store()
    CUSTOM_CLIENT_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def signup_manager_api(username, password):
    managers = load_managers()
    username = username.strip()

    if username == "":
        return {"status": "error", "message": "Manager ID cannot be empty"}

    if username in managers:
        return {"status": "error", "message": "Manager ID already exists"}

    managers[username] = password
    save_managers(managers)
    return {"status": "success"}


def login_manager_api(username, password):
    managers = load_managers()
    if username in managers and managers[username] == password:
        return {"status": "success", "manager_id": username}
    return {"status": "error", "message": "Invalid credentials"}


def _stock_catalog():
    return [
        {"symbol": "AAPL", "name": "Apple", "risk_level": "Moderate", "sector": "Technology"},
        {"symbol": "MSFT", "name": "Microsoft", "risk_level": "Low", "sector": "Technology"},
        {"symbol": "TSLA", "name": "Tesla", "risk_level": "High", "sector": "Automotive"},
        {"symbol": "NVDA", "name": "NVIDIA", "risk_level": "High", "sector": "Technology"},
        {"symbol": "JPM", "name": "JPMorgan", "risk_level": "Low", "sector": "Financials"},
        {"symbol": "SPY", "name": "S&P 500 ETF", "risk_level": "Low", "sector": "ETF"},
        {"symbol": "QQQ", "name": "Nasdaq 100 ETF", "risk_level": "Moderate", "sector": "ETF"},
    ]


def fetch_stock_universe(risk_level="All"):
    stocks = _stock_catalog()
    return stocks if risk_level == "All" else [s for s in stocks if s["risk_level"] == risk_level]


def _risk_bucket(risk_profile: str) -> str:
    mapping = {
        "Conservative": "Low",
        "Balanced": "Moderate",
        "Aggressive": "High",
        "Low": "Low",
        "Moderate": "Moderate",
        "High": "High",
    }
    return mapping.get(str(risk_profile), "Moderate")


def _load_base_clients_from_backend():
    portfolios = pd.read_csv(PORTFOLIO_FILE)
    risk_df = pd.read_csv(RISK_PROFILE_FILE)

    portfolios.columns = [c.strip() for c in portfolios.columns]
    risk_df.columns = [c.strip() for c in risk_df.columns]

    clients = []
    for client_id, g in portfolios.groupby("Client_ID"):
        holdings = []
        invested = 0.0
        current = 0.0
        asset_values = {"Stocks": 0.0, "Bonds": 0.0, "ETFs": 0.0, "Cash": 0.0}

        for _, row in g.iterrows():
            ticker = str(row["Ticker"])
            qty = float(row["Quantity"])
            purchase_price = 80 + (abs(hash(f"buy:{ticker}")) % 140)
            current_price = purchase_price * (1 + ((abs(hash(f"cur:{ticker}")) % 200) - 100) / 1000)
            inv = qty * purchase_price
            cur = qty * current_price
            invested += inv
            current += cur

            asset_type = str(row["Asset_Type"])
            if asset_type == "Stock":
                asset_values["Stocks"] += cur
            elif asset_type == "Bond":
                asset_values["Bonds"] += cur
            elif asset_type == "ETF":
                asset_values["ETFs"] += cur
            else:
                asset_values["Cash"] += cur

            holdings.append(
                {
                    "symbol": ticker,
                    "sector": str(row.get("Sector", "Unknown")),
                    "allocation": 0,
                    "value": round(cur, 2),
                }
            )

        total_current = max(current, 1.0)
        for h in holdings:
            h["allocation"] = round((h["value"] / total_current) * 100, 2)

        risk_row = risk_df[risk_df["Client_ID"] == client_id]
        raw_risk = risk_row["Risk_Profile"].iloc[0] if not risk_row.empty else "Moderate"
        risk_level = _risk_bucket(raw_risk)

        risk_asset = max(asset_values, key=asset_values.get)
        portfolio = {
            key: round((val / total_current) * 100, 2) for key, val in asset_values.items()
        }

        clients.append(
            {
                "client_id": str(client_id),
                "risk_level": risk_level,
                "risk_asset": risk_asset,
                "invested_value": round(invested, 2),
                "current_value": round(current, 2),
                "portfolio": portfolio,
                "holdings": holdings,
            }
        )

    return sorted(clients, key=lambda x: x["client_id"])


def _custom_clients_for_manager(manager_id):
    data = load_custom_clients()
    return data.get(manager_id, [])


def add_client_api(manager_id, client_id, risk_level, invested_value, risk_asset):
    client_id = client_id.strip()
    if not client_id:
        return {"status": "error", "message": "Client ID is required"}

    if risk_level not in ["Low", "Moderate", "High"]:
        return {"status": "error", "message": "Invalid risk level"}

    existing_ids = {c["client_id"] for c in fetch_clients_cached(manager_id)}
    if client_id in existing_ids:
        return {"status": "error", "message": "Client ID already exists"}

    invested_value = float(invested_value)
    portfolio = {
        "Stocks": 60 if risk_level == "High" else 45 if risk_level == "Moderate" else 30,
        "Bonds": 20 if risk_level == "High" else 30 if risk_level == "Moderate" else 40,
        "ETFs": 15,
        "Cash": 5 if risk_level == "High" else 10 if risk_level == "Moderate" else 15,
    }

    custom_client = {
        "client_id": client_id,
        "risk_level": risk_level,
        "risk_asset": risk_asset,
        "invested_value": round(invested_value, 2),
        "current_value": round(invested_value * 1.01, 2),
        "portfolio": portfolio,
        "holdings": [
            {
                "symbol": "NIFTYBEES.NS",
                "sector": "Index",
                "allocation": 100.0,
                "value": round(invested_value * 1.01, 2),
            }
        ],
    }

    data = load_custom_clients()
    data.setdefault(manager_id, [])
    data[manager_id].append(custom_client)
    save_custom_clients(data)
    fetch_clients_cached.cache_clear()
    return {"status": "success", "message": f"Client {client_id} added"}


@lru_cache(maxsize=128)
def fetch_clients_cached(manager_id):
    base = _load_base_clients_from_backend()
    custom = _custom_clients_for_manager(manager_id)
    return sorted(base + custom, key=lambda x: x["client_id"])


def fetch_clients(manager_id):
    return fetch_clients_cached(manager_id)


def fetch_client_trend(client_id, periods=180):
    rng = np.random.default_rng(abs(hash(f"client:{client_id}")) % (2**32))
    dates = pd.date_range(end=pd.Timestamp.today(), periods=periods)
    returns = rng.normal(0.001, 0.02, periods)
    values = 100000 * (1 + returns).cumprod()
    return pd.DataFrame({"Date": dates, "Value": values})


def fetch_stock_trend(symbol, periods=180):
    rng = np.random.default_rng(abs(hash(symbol)) % (2**32))
    dates = pd.date_range(end=pd.Timestamp.today(), periods=periods)
    base = 100 + rng.integers(0, 70)
    drift = rng.normal(0.0007, 0.0005)
    volatility = rng.uniform(0.01, 0.03)
    returns = rng.normal(drift, volatility, periods)
    prices = base * (1 + returns).cumprod()
    return pd.DataFrame({"Date": dates, "Price": prices, "Symbol": symbol})


def fetch_customer_comparison_trend(client_ids, periods=180):
    if not client_ids:
        return pd.DataFrame(columns=["Date", "Value", "Client"])

    dates = pd.date_range(end=pd.Timestamp.today(), periods=periods)
    rows = []
    for client_id in client_ids:
        rng = np.random.default_rng(abs(hash(client_id)) % (2**32))
        returns = rng.normal(0.001, 0.018, periods)
        values = 100000 * (1 + returns).cumprod()
        rows.extend({"Date": d, "Value": v, "Client": client_id} for d, v in zip(dates, values))
    return pd.DataFrame(rows)


def fetch_client_asset_timeseries(client, periods=180):
    dates = pd.date_range(end=pd.Timestamp.today(), periods=periods)
    rows = []
    for asset, alloc in client["portfolio"].items():
        rng = np.random.default_rng(abs(hash(f"{client['client_id']}:{asset}")) % (2**32))
        drift = 0.0004 + (alloc / 10000)
        vol = 0.008 + (alloc / 8000)
        returns = rng.normal(drift, vol, periods)
        base = client["invested_value"] * (alloc / 100)
        values = base * (1 + returns).cumprod()
        rows.extend({"Date": d, "Value": v, "Asset": asset} for d, v in zip(dates, values))
    return pd.DataFrame(rows)


def fetch_risk_level_asset_timeseries(clients, periods=120):
    if not clients:
        return pd.DataFrame(columns=["Date", "Value", "Asset", "Risk"])

    out = []
    grouped = {"Low": [], "Moderate": [], "High": []}
    for c in clients:
        grouped[c["risk_level"]].append(c)

    for risk, risk_clients in grouped.items():
        if not risk_clients:
            continue
        dates = pd.date_range(end=pd.Timestamp.today(), periods=periods)
        for asset in ["Stocks", "Bonds", "ETFs", "Cash"]:
            avg_alloc = np.mean([c["portfolio"].get(asset, 0) for c in risk_clients]) / 100
            total_value = sum(c["current_value"] for c in risk_clients)
            rng = np.random.default_rng(abs(hash(f"risk:{risk}:{asset}")) % (2**32))
            drift = 0.0003 + avg_alloc / 1500
            vol = 0.005 + avg_alloc / 800
            returns = rng.normal(drift, vol, periods)
            values = (total_value * avg_alloc) * (1 + returns).cumprod()
            out.extend(
                {"Date": d, "Value": v, "Asset": asset, "Risk": risk}
                for d, v in zip(dates, values)
            )

    return pd.DataFrame(out)


def build_risk_dashboard_metrics(clients):
    if not clients:
        return {"total_portfolio_value": 0, "overall_risk_score": 0, "sharpe_score": 0, "sector_penalty": 0, "allocation_penalty": 0}

    total_portfolio = sum(c["current_value"] for c in clients)
    risk_map = {"Low": 1, "Moderate": 2, "High": 3}
    weighted_risk = sum(risk_map[c["risk_level"]] * c["current_value"] for c in clients) / max(total_portfolio, 1)
    returns = np.array([(c["current_value"] - c["invested_value"]) / max(c["invested_value"], 1) for c in clients])

    sector_values = {}
    allocation_penalties = []
    for client in clients:
        for h in client.get("holdings", []):
            sector_values[h["sector"]] = sector_values.get(h["sector"], 0) + h["value"]
        allocation_penalties.append(sum(abs(client["portfolio"].get(k, 0) - 25) for k in ["Stocks", "Bonds", "ETFs", "Cash"]) / 4)

    sector_weights = np.array(list(sector_values.values())) / max(sum(sector_values.values()), 1)
    return {
        "total_portfolio_value": round(total_portfolio, 2),
        "overall_risk_score": round((weighted_risk / 3) * 100, 2),
        "sharpe_score": round(float(np.mean(returns) / (np.std(returns) + 1e-6)), 2),
        "sector_penalty": round(float(np.sum(sector_weights**2) * 100), 2),
        "allocation_penalty": round(float(np.mean(allocation_penalties)), 2),
    }


def group_clients_by_ticker(clients):
    ticker_map = {}
    for client in clients:
        for h in client.get("holdings", []):
            entry = ticker_map.setdefault(h["symbol"], {"total_value": 0, "clients": set()})
            entry["total_value"] += h["value"]
            entry["clients"].add(client["client_id"])

    return sorted([
        {"ticker": s, "total_value": round(v["total_value"], 2), "client_count": len(v["clients"]), "clients": sorted(v["clients"])}
        for s, v in ticker_map.items()
    ], key=lambda x: x["total_value"], reverse=True)


def generate_ticker_drop_alerts(clients, drop_threshold=-0.05):
    alerts = []
    for item in group_clients_by_ticker(clients):
        df = fetch_stock_trend(item["ticker"], periods=14)
        pct = (df["Price"].iloc[-1] - df["Price"].iloc[0]) / max(df["Price"].iloc[0], 1)
        if pct <= drop_threshold:
            alerts.append({"ticker": item["ticker"], "drop_pct": round(pct * 100, 2), "affected_clients": item["clients"]})
    return alerts


def ai_risk_explainability(client):
    delta = client["current_value"] - client["invested_value"]
    top_holding = max(client.get("holdings", []), key=lambda h: h["value"], default={"symbol": "N/A", "sector": "N/A"})
    return (
        f"AI Explainability: {client['client_id']} is {client['risk_level']} risk because concentration is highest in "
        f"{top_holding['symbol']} ({top_holding['sector']}) and key allocation is in {client['risk_asset']}. "
        f"PnL vs invested capital is ₹{delta:,.0f}."
    )


def ai_stock_recommendation(risk_level):
    candidates = fetch_stock_universe(risk_level)
    if not candidates:
        return {"symbol": "N/A", "expected_return_pct": 0, "explanation": "No suitable stock found.", "best_time": "N/A"}

    best = None
    best_score = -1e9
    for stock in candidates:
        hist = fetch_stock_trend(stock["symbol"], periods=120)
        daily = hist["Price"].pct_change().dropna()
        score = float((daily.mean() * 252) / (daily.std() * np.sqrt(252) + 1e-6))
        if score > best_score:
            best_score = score
            best = stock

    forecast = forecast_stock_prices(best["symbol"], horizon=14)
    forecast_only = forecast[forecast["Type"] == "Forecast"].reset_index(drop=True)
    best_idx = int(forecast_only["Price"].argmin())
    best_date = forecast_only.loc[best_idx, "Date"].strftime("%Y-%m-%d")

    expected = float((forecast_only["Price"].iloc[-1] - forecast_only["Price"].iloc[0]) / max(forecast_only["Price"].iloc[0], 1) * 100)
    return {
        "symbol": best["symbol"],
        "expected_return_pct": round(expected, 2),
        "best_time": best_date,
        "explanation": f"AI suggests {best['symbol']} for {risk_level} bucket based on strongest risk-adjusted momentum and forecast trajectory.",
    }


def forecast_stock_prices(symbol, horizon=30):
    hist = fetch_stock_trend(symbol, periods=180)
    daily = hist["Price"].pct_change().dropna()
    drift = float(daily.tail(60).mean())
    last_price = float(hist["Price"].iloc[-1])
    dates = pd.date_range(start=hist["Date"].iloc[-1] + pd.Timedelta(days=1), periods=horizon)

    prices = []
    price = last_price
    for _ in range(horizon):
        price *= (1 + drift)
        prices.append(price)

    forecast = pd.DataFrame({"Date": dates, "Price": prices, "Type": "Forecast"})
    history = hist[["Date", "Price"]].tail(60).copy()
    history["Type"] = "History"
    return pd.concat([history, forecast], ignore_index=True)


def ai_explain_risk_asset_timeseries(df, risk_level):
    subset = df[df["Risk"] == risk_level]
    if subset.empty:
        return "No data available for this risk level."

    latest = subset.sort_values("Date").groupby("Asset")["Value"].last()
    best_asset = latest.idxmax()
    weak_asset = latest.idxmin()
    rec = ai_stock_recommendation(risk_level)
    return (
        f"AI insight ({risk_level}): {best_asset} is currently leading while {weak_asset} is lagging in the risk-bucket time series. "
        f"Suggested action: accumulate {rec['symbol']} around {rec['best_time']} based on forecasted setup."
    )


def recommendation_timestamp():
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")


__all__ = [
    "login_manager_api",
    "signup_manager_api",
    "load_managers",
    "save_managers",
    "fetch_clients",
    "fetch_clients_cached",
    "fetch_client_trend",
    "fetch_stock_universe",
    "fetch_stock_trend",
    "fetch_customer_comparison_trend",
    "fetch_client_asset_timeseries",
    "fetch_risk_level_asset_timeseries",
    "build_risk_dashboard_metrics",
    "group_clients_by_ticker",
    "generate_ticker_drop_alerts",
    "ai_risk_explainability",
    "ai_stock_recommendation",
    "forecast_stock_prices",
    "ai_explain_risk_asset_timeseries",
    "recommendation_timestamp",
    "add_client_api",
]
