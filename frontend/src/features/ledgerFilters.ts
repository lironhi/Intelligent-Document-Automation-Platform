import { createContext, useContext } from "react";
import type { AnalyticsQuery } from "../services/api";

/**
 * Filters over the Excel ledger, kept by the Layout so that the dashboard keeps them across pages and
 * the Excel export dialog opens with the same selection.
 */
export interface LedgerFiltersState {
  filters: AnalyticsQuery;
  setFilters: (next: AnalyticsQuery) => void;
  openExport: () => void;
}

export const LedgerFiltersContext = createContext<LedgerFiltersState | null>(null);

export function useLedgerFilters(): LedgerFiltersState {
  const state = useContext(LedgerFiltersContext);
  if (!state) throw new Error("useLedgerFilters must be used inside <Layout>");
  return state;
}
