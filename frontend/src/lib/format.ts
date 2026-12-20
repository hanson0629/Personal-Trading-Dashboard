import { BaseCurrency, RatingType } from "./types";

export function formatCurrency(
  amountUsd: number,
  displayCurrency: BaseCurrency = "USD",
  fxUsdHkd: number = 7.785,
  compact: boolean = false
): string {
  const value = displayCurrency === "HKD" ? amountUsd * fxUsdHkd : amountUsd;
  const prefix = displayCurrency === "HKD" ? "HK$" : "$";
  const sign = value < 0 ? "-" : "";
  const abs = Math.abs(value);

  if (compact) {
    if (abs >= 1e9) return `${sign}${prefix}${(abs / 1e9).toFixed(2)}B`;
    if (abs >= 1e6) return `${sign}${prefix}${(abs / 1e6).toFixed(2)}M`;
    if (abs >= 1e3) return `${sign}${prefix}${(abs / 1e3).toFixed(1)}K`;
  }

  return `${sign}${prefix}${abs.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function formatSignedCurrency(
  amountUsd: number,
  displayCurrency: BaseCurrency = "USD",
  fxUsdHkd: number = 7.785
): string {
  const sign = amountUsd > 0 ? "+" : amountUsd < 0 ? "-" : "";
  const formatted = formatCurrency(Math.abs(amountUsd), displayCurrency, fxUsdHkd);
  return `${sign}${formatted}`;
}

export function formatNativePrice(price: number, currency: string = "USD"): string {
  const prefix = currency.toUpperCase() === "HKD" ? "HK$" : "$";
  const decimals = price > 0 && price < 5 ? 4 : 2;
  return `${prefix}${price.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`;
}

export function formatSignedPct(val: number, decimals: number = 2): string {
  const sign = val > 0 ? "+" : "";
  return `${sign}${val.toFixed(decimals)}%`;
}

export function formatQty(qty: number): string {
  if (Math.abs(qty - Math.round(qty)) < 1e-6) {
    return Math.round(qty).toLocaleString("en-US");
  }
  return qty.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 4 });
}

export function formatRelativeTime(iso: string): string {
  try {
    const dt = new Date(iso);
    const diffMs = Date.now() - dt.getTime();
    const mins = Math.max(1, Math.floor(diffMs / 60000));
    if (mins < 60) return `${mins}m ago`;
    const hrs = Math.floor(mins / 60);
    if (hrs < 24) return `${hrs}h ago`;
    const days = Math.floor(hrs / 24);
    return `${days}d ago`;
  } catch {
    return "recent";
  }
}

export function ratingTone(action: RatingType): "bull" | "buy" | "hold" | "trim" | "sell" {
  switch (action) {
    case "STRONG BUY":
      return "bull";
    case "BUY MORE":
      return "buy";
    case "HOLD":
      return "hold";
    case "TRIM":
      return "trim";
    case "SELL":
      return "sell";
  }
}

export function isLiveDataSource(source?: string | null): boolean {
  const s = (source || "").toLowerCase();
  return s === "alpaca" || s === "finnhub" || s === "yfinance" || s === "coinbase";
}

export function dataSourceLabel(source?: string | null): string {
  return isLiveDataSource(source) ? "LIVE" : "SIM";
}
