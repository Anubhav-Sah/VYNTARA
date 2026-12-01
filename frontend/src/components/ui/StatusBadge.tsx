interface StatusBadgeProps {
  label: string;
  variant: "ok" | "degraded" | "offline";
}

const VARIANT_CLASSES: Record<StatusBadgeProps["variant"], string> = {
  ok: "bg-emerald-50 text-emerald-700 border-emerald-200",
  degraded: "bg-amber-50 text-amber-700 border-amber-200",
  offline: "bg-rose-50 text-rose-700 border-rose-200",
};

export function StatusBadge({ label, variant }: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${VARIANT_CLASSES[variant]}`}
    >
      {label}
    </span>
  );
}

