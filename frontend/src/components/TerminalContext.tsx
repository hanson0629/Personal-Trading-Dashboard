"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { BaseCurrency, IntegrationStatus, Quote } from "@/lib/types";

interface TradeDrawerRequest {
  symbol: string;
  side: "BUY" | "SELL";
  suggestedQty?: number;
}

interface TerminalContextValue {
  quotes: Record<string, Quote>;
  tapeItems: Quote[];
  fxUsdHkd: number;
  dataMode: string;
  streamConnected: boolean;
  baseCurrency: BaseCurrency;
  setBaseCurrency: (ccy: BaseCurrency) => void;
  theme: "dark" | "light";
  toggleTheme: () => void;
  integrationStatus: IntegrationStatus | null;
  refreshStatus: () => Promise<void>;
  tradeDrawer: TradeDrawerRequest | null;
  openTradeDrawer: (symbol: string, side?: "BUY" | "SELL", suggestedQty?: number) => void;
  closeTradeDrawer: () => void;
  portfolioVersion: number;
  bumpPortfolioVersion: () => void;
}

const TerminalContext = createContext<TerminalContextValue | null>(null);

export function TerminalProvider({ children }: { children: React.ReactNode }) {
  const [quotes, setQuotes] = useState<Record<string, Quote>>({});
  const [tapeItems, setTapeItems] = useState<Quote[]>([]);
  const [fxUsdHkd, setFxUsdHkd] = useState<number>(7.785);
  const [dataMode, setDataMode] = useState<string>("simulated");
  const [streamConnected, setStreamConnected] = useState<boolean>(false);
  const [baseCurrency, setBaseCurrencyState] = useState<BaseCurrency>("USD");
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [integrationStatus, setIntegrationStatus] = useState<IntegrationStatus | null>(null);
  const [tradeDrawer, setTradeDrawer] = useState<TradeDrawerRequest | null>(null);
  const [portfolioVersion, setPortfolioVersion] = useState<number>(0);

  const refreshStatus = useCallback(async () => {
    try {
      const status = await api.getSettingsStatus();
      setIntegrationStatus(status);
      setBaseCurrencyState(status.base_currency);
      setFxUsdHkd(status.fx_usd_hkd);
      setDataMode(status.market_data_mode);
    } catch {
      // backend warming up
    }
  }, []);

  const setBaseCurrency = useCallback((ccy: BaseCurrency) => {
    setBaseCurrencyState(ccy);
    api.updateSettings({ base_currency: ccy }).catch(() => {});
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = prev === "dark" ? "light" : "dark";
      if (typeof document !== "undefined") {
        document.documentElement.setAttribute("data-theme", next);
      }
      return next;
    });
  }, []);

  const openTradeDrawer = useCallback((symbol: string, side: "BUY" | "SELL" = "BUY", suggestedQty?: number) => {
    setTradeDrawer({ symbol, side, suggestedQty });
  }, []);

  const closeTradeDrawer = useCallback(() => {
    setTradeDrawer(null);
  }, []);

  const bumpPortfolioVersion = useCallback(() => {
    setPortfolioVersion((v) => v + 1);
  }, []);

  useEffect(() => {
    // Initial load: tape + settings
    let cancelled = false;
    api
      .getSettingsStatus()
      .then((status) => {
        if (cancelled) return;
        setIntegrationStatus(status);
        setBaseCurrencyState(status.base_currency);
        setFxUsdHkd(status.fx_usd_hkd);
        setDataMode(status.market_data_mode);
      })
      .catch(() => {});
    api
      .getTape()
      .then((res) => {
        if (cancelled) return;
        setTapeItems(res.items);
        setFxUsdHkd(res.fx_usd_hkd);
        setDataMode(res.data_mode);
        const map: Record<string, Quote> = {};
        for (const q of res.items) map[q.symbol] = q;
        setQuotes((prev) => ({ ...prev, ...map }));
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    // Live SSE quote stream through Next.js /api/stream proxy
    let es: EventSource | null = null;
    let closed = false;

    const connect = () => {
      if (closed) return;
      es = new EventSource("/api/stream");
      es.onopen = () => setStreamConnected(true);
      es.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === "tick" && msg.quotes) {
            setQuotes((prev) => ({ ...prev, ...msg.quotes }));
            if (msg.fx_usd_hkd) setFxUsdHkd(msg.fx_usd_hkd);
            if (msg.data_mode) setDataMode(msg.data_mode);
            setTapeItems((prev) =>
              prev.length > 0
                ? prev.map((item) => msg.quotes[item.symbol] || item)
                : Object.values(msg.quotes).slice(0, 8) as Quote[]
            );
          }
        } catch {
          // ignore malformed tick
        }
      };
      es.onerror = () => {
        setStreamConnected(false);
        es?.close();
        if (!closed) {
          setTimeout(connect, 4000);
        }
      };
    };

    connect();
    return () => {
      closed = true;
      es?.close();
    };
  }, []);

  return (
    <TerminalContext.Provider
      value={{
        quotes,
        tapeItems,
        fxUsdHkd,
        dataMode,
        streamConnected,
        baseCurrency,
        setBaseCurrency,
        theme,
        toggleTheme,
        integrationStatus,
        refreshStatus,
        tradeDrawer,
        openTradeDrawer,
        closeTradeDrawer,
        portfolioVersion,
        bumpPortfolioVersion,
      }}
    >
      {children}
    </TerminalContext.Provider>
  );
}

export function useTerminal() {
  const ctx = useContext(TerminalContext);
  if (!ctx) throw new Error("useTerminal must be used within TerminalProvider");
  return ctx;
}
