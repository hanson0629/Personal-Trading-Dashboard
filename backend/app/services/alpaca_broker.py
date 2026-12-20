from __future__ import annotations

from typing import Any
import httpx

from app.config import get_settings
from app.services.market_data import normalize_symbol


class AlpacaBrokerService:
    """
    Optional Alpaca Paper/Live Trading API adapter for US equities and Crypto.
    HKEX stocks are executed via the built-in paper trading ledger.
    """

    def _headers(self) -> dict[str, str]:
        settings = get_settings()
        return {
            "APCA-API-KEY-ID": settings.alpaca_api_key,
            "APCA-API-SECRET-KEY": settings.alpaca_secret_key,
            "Content-Type": "application/json",
        }

    def is_configured(self) -> bool:
        return get_settings().alpaca_configured

    def test_connection(self) -> dict[str, Any]:
        if not self.is_configured():
            return {"connected": False, "message": "ALPACA_API_KEY and ALPACA_SECRET_KEY are not set in .env"}
        settings = get_settings()
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(f"{settings.alpaca_trading_base_url}/v2/account", headers=self._headers())
                if resp.status_code == 200:
                    acct = resp.json()
                    return {
                        "connected": True,
                        "mode": "paper" if settings.alpaca_paper else "live",
                        "account_number": acct.get("account_number"),
                        "equity": float(acct.get("equity") or 0),
                        "cash": float(acct.get("cash") or 0),
                        "buying_power": float(acct.get("buying_power") or 0),
                        "status": acct.get("status"),
                    }
                return {"connected": False, "message": f"Alpaca HTTP {resp.status_code}: {resp.text[:160]}"}
        except Exception as exc:
            return {"connected": False, "message": f"Connection error: {exc}"}

    def get_account(self) -> dict[str, Any] | None:
        if not self.is_configured():
            return None
        settings = get_settings()
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(f"{settings.alpaca_trading_base_url}/v2/account", headers=self._headers())
                return resp.json() if resp.status_code == 200 else None
        except Exception:
            return None

    def get_positions(self) -> list[dict[str, Any]]:
        if not self.is_configured():
            return []
        settings = get_settings()
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(f"{settings.alpaca_trading_base_url}/v2/positions", headers=self._headers())
                if resp.status_code != 200:
                    return []
                out = []
                for p in resp.json():
                    raw_sym = p.get("symbol", "")
                    asset_cls = p.get("asset_class", "us_equity")
                    sym = normalize_symbol(f"{raw_sym[:-3]}-USD" if asset_cls == "crypto" and raw_sym.endswith("USD") else raw_sym)
                    out.append(
                        {
                            "symbol": sym,
                            "quantity": float(p.get("qty") or 0),
                            "avg_cost": float(p.get("avg_entry_price") or 0),
                            "current_price": float(p.get("current_price") or 0),
                            "market_value": float(p.get("market_value") or 0),
                            "unrealized_pl": float(p.get("unrealized_pl") or 0),
                            "asset_class": "crypto" if asset_cls == "crypto" else "us_equity",
                        }
                    )
                return out
        except Exception:
            return []

    def submit_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        order_type: str = "MARKET",
        limit_price: float | None = None,
        stop_price: float | None = None,
        take_profit_price: float | None = None,
        stop_loss_price: float | None = None,
    ) -> dict[str, Any]:
        if not self.is_configured():
            raise ValueError("Alpaca API credentials are not configured.")

        norm = normalize_symbol(symbol)
        if norm.endswith(".HK"):
            raise ValueError("Alpaca does not execute Hong Kong (.HK) equities. Use Paper mode for HKEX orders.")

        ot_upper = order_type.upper()
        alpaca_sym = norm.replace("-USD", "/USD") if norm.endswith("-USD") else norm
        tif = "gtc" if norm.endswith("-USD") else "day"
        payload: dict[str, Any] = {
            "symbol": alpaca_sym,
            "qty": str(quantity),
            "side": side.lower(),
            "type": ot_upper.lower(),
            "time_in_force": tif,
        }
        if ot_upper in ("LIMIT", "STOP_LIMIT") and limit_price is not None:
            payload["limit_price"] = str(round(limit_price, 4))
        if ot_upper in ("STOP", "STOP_LIMIT") and stop_price is not None:
            payload["stop_price"] = str(round(stop_price, 4))

        if take_profit_price is not None and stop_loss_price is not None:
            payload["order_class"] = "bracket"
            payload["take_profit"] = {"limit_price": str(round(take_profit_price, 2))}
            payload["stop_loss"] = {"stop_price": str(round(stop_loss_price, 2))}

        settings = get_settings()
        with httpx.Client(timeout=6.0) as client:
            resp = client.post(f"{settings.alpaca_trading_base_url}/v2/orders", headers=self._headers(), json=payload)
            if resp.status_code not in (200, 201):
                raise ValueError(f"Alpaca rejected order ({resp.status_code}): {resp.text[:220]}")
            return resp.json()

    def get_order(self, external_order_id: str) -> dict[str, Any] | None:
        if not self.is_configured() or not external_order_id:
            return None
        settings = get_settings()
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(
                    f"{settings.alpaca_trading_base_url}/v2/orders/{external_order_id}",
                    params={"nested": "true"},
                    headers=self._headers(),
                )
                return resp.json() if resp.status_code == 200 else None
        except Exception:
            return None

    def cancel_order(self, external_order_id: str) -> bool:
        if not self.is_configured():
            return False
        settings = get_settings()
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.delete(
                    f"{settings.alpaca_trading_base_url}/v2/orders/{external_order_id}",
                    headers=self._headers(),
                )
                return resp.status_code in (200, 204)
        except Exception:
            return False

    def fetch_news(self, symbols: list[str] | None = None, limit: int = 12) -> list[dict[str, Any]]:
        if not self.is_configured():
            return []
        settings = get_settings()
        params: dict[str, Any] = {"limit": limit}
        if symbols:
            us_only = [s for s in symbols if not s.endswith(".HK") and not s.endswith("-USD")]
            if us_only:
                params["symbols"] = ",".join(us_only[:10])
        try:
            with httpx.Client(timeout=4.0) as client:
                resp = client.get(
                    f"{settings.alpaca_data_base_url}/v1beta1/news",
                    params=params,
                    headers=self._headers(),
                )
                if resp.status_code == 200:
                    return resp.json().get("news", [])
        except Exception:
            pass
        return []


alpaca_broker = AlpacaBrokerService()
