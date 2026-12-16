import { useMemo, useState, type ReactNode } from "react";
import { ArrowDown, ArrowUp, Search } from "lucide-react";

export interface DataTableColumn<T> {
  key: string;
  header: string;
  align?: "left" | "right" | "center";
  sortValue?: (row: T) => string | number | boolean;
  render: (row: T) => ReactNode;
  className?: string;
}

export type Column<T> = DataTableColumn<T>;

interface DataTableProps<T> {
  rows: T[];
  columns: DataTableColumn<T>[];
  rowKey: (row: T) => string | number;
  selectedKey?: string | number | null;
  onRowClick?: (row: T) => void;
  searchPlaceholder?: string;
  searchFilter?: (row: T, query: string) => boolean;
  emptyMessage?: string;
  maxHeightClassName?: string;
  maxHeightClass?: string;
  defaultSortKey?: string;
  defaultSortDirection?: "asc" | "desc";
}

export function DataTable<T>({
  rows,
  columns,
  rowKey,
  selectedKey,
  onRowClick,
  searchPlaceholder,
  searchFilter,
  emptyMessage = "No records available.",
  maxHeightClassName,
  maxHeightClass,
  defaultSortKey,
  defaultSortDirection = "asc",
}: DataTableProps<T>) {
  const effectiveMaxHeight = maxHeightClassName ?? maxHeightClass ?? "max-h-[420px]";
  const [query, setQuery] = useState("");
  const [sortKey, setSortKey] = useState<string | null>(defaultSortKey ?? null);
  const [sortDir, setSortDir] = useState<"asc" | "desc">(defaultSortDirection);

  const filteredAndSorted = useMemo(() => {
    const trimmed = query.trim().toLowerCase();
    const filtered =
      trimmed && searchFilter ? rows.filter((row) => searchFilter(row, trimmed)) : rows;

    if (!sortKey) return filtered;
    const col = columns.find((c) => c.key === sortKey);
    if (!col?.sortValue) return filtered;

    const getVal = col.sortValue;
    return filtered.slice().sort((a, b) => {
      const va = getVal(a);
      const vb = getVal(b);
      let cmp: number;
      if (typeof va === "number" && typeof vb === "number") {
        cmp = va - vb;
      } else if (typeof va === "boolean" && typeof vb === "boolean") {
        cmp = Number(va) - Number(vb);
      } else {
        cmp = String(va).localeCompare(String(vb));
      }
      return sortDir === "asc" ? cmp : -cmp;
    });
  }, [rows, query, searchFilter, sortKey, sortDir, columns]);

  const toggleSort = (key: string) => {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir("asc");
    }
  };

  return (
    <div className="space-y-2.5">
      {searchFilter && (
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={searchPlaceholder ?? "Filter rows…"}
            className="w-full rounded border border-onyx-border bg-onyx-bg py-1.5 pl-8 pr-3 font-mono text-xs text-slate-200 placeholder:text-slate-500 focus:border-cyan-500 focus:outline-none"
          />
        </div>
      )}

      <div className={`overflow-auto rounded border border-slate-800/90 ${effectiveMaxHeight}`}>
        <table className="w-full border-collapse text-left text-xs">
          <thead className="sticky top-0 z-10 bg-onyx-surface text-[10px] uppercase tracking-wider text-slate-400">
            <tr>
              {columns.map((col) => {
                const sortable = Boolean(col.sortValue);
                const isSorted = sortKey === col.key;
                const alignClass =
                  col.align === "right"
                    ? "text-right"
                    : col.align === "center"
                      ? "text-center"
                      : "text-left";
                return (
                  <th
                    key={col.key}
                    scope="col"
                    className={`border-b border-onyx-border px-3 py-2 font-mono font-semibold ${alignClass} ${col.className ?? ""}`}
                  >
                    {sortable ? (
                      <button
                        type="button"
                        onClick={() => toggleSort(col.key)}
                        className="inline-flex items-center gap-1 hover:text-cyan-300"
                      >
                        <span>{col.header}</span>
                        {isSorted &&
                          (sortDir === "asc" ? (
                            <ArrowUp className="h-3 w-3 text-cyan-300" />
                          ) : (
                            <ArrowDown className="h-3 w-3 text-cyan-300" />
                          ))}
                      </button>
                    ) : (
                      col.header
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/80 bg-onyx-bg/40">
            {filteredAndSorted.length === 0 ? (
              <tr>
                <td
                  colSpan={columns.length}
                  className="px-4 py-6 text-center font-mono text-xs text-slate-500"
                >
                  {emptyMessage}
                </td>
              </tr>
            ) : (
              filteredAndSorted.map((row) => {
                const key = rowKey(row);
                const selected = selectedKey !== undefined && selectedKey === key;
                return (
                  <tr
                    key={key}
                    onClick={onRowClick ? () => onRowClick(row) : undefined}
                    className={`transition ${
                      onRowClick ? "cursor-pointer hover:bg-onyx-surface/70" : ""
                    } ${selected ? "bg-cyan-950/40 ring-1 ring-inset ring-cyan-700/50" : ""}`}
                  >
                    {columns.map((col) => {
                      const alignClass =
                        col.align === "right"
                          ? "text-right"
                          : col.align === "center"
                            ? "text-center"
                            : "text-left";
                      return (
                        <td key={col.key} className={`px-3 py-2 ${alignClass} ${col.className ?? ""}`}>
                          {col.render(row)}
                        </td>
                      );
                    })}
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
