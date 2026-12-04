import { CheckCircle2, FileText, HelpCircle, XCircle } from "lucide-react";

interface Props {
  verdict: string;
  size?: "sm" | "md";
}

export function VerdictBadge({ verdict, size = "sm" }: Props) {
  const v = (verdict || "NEWS_ONLY").toUpperCase();
  const base =
    size === "md"
      ? "inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold tracking-wide border"
      : "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold tracking-wide border";

  if (v === "VERIFIED") {
    return (
      <span className={`${base} bg-emerald-500/15 text-emerald-300 border-emerald-500/40`}>
        <CheckCircle2 className="w-3.5 h-3.5" />
        ВЕРИФИЦИРОВАНО КОДОМ
      </span>
    );
  }
  if (v === "REFUTED") {
    return (
      <span className={`${base} bg-rose-500/15 text-rose-300 border-rose-500/40`}>
        <XCircle className="w-3.5 h-3.5" />
        ОПРОВЕРГНУТО КОДОМ
      </span>
    );
  }
  if (v === "NEWS_ONLY") {
    return (
      <span className={`${base} bg-sky-500/15 text-sky-300 border-sky-500/40`}>
        <FileText className="w-3.5 h-3.5" />
        НОВОСТЬ
      </span>
    );
  }
  return (
    <span className={`${base} bg-amber-500/15 text-amber-300 border-amber-500/40`}>
      <HelpCircle className="w-3.5 h-3.5" />
      {v}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const s = (status || "").toUpperCase();
  const styles: Record<string, string> = {
    PUBLISHED: "bg-emerald-500/10 text-emerald-300 border-emerald-500/30",
    PENDING_REVIEW: "bg-amber-500/10 text-amber-300 border-amber-500/30",
    REJECTED: "bg-rose-500/10 text-rose-300 border-rose-500/30",
    DRAFT: "bg-slate-700/40 text-slate-300 border-slate-600/40"
  };
  return (
    <span className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-medium border ${styles[s] || styles.DRAFT}`}>
      {s}
    </span>
  );
}
