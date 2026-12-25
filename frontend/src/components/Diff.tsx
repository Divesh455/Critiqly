export function Diff({ text }: { text: string }) {
  const lines = text.replace(/\n$/, "").split("\n");
  return (
    <div className="w-full max-w-full overflow-hidden rounded-xl border border-sky-400/15 bg-[#030a12]">
      <div className="flex items-center justify-between border-b border-sky-400/15 bg-[#061320]/80 px-3 py-1.5 text-xs text-slate-400">
        <span>Diff</span>
        <span>
          <span className="text-emerald-400">
            +{lines.filter((l) => l.startsWith("+") && !l.startsWith("+++ ")).length}
          </span>{" "}
          <span className="text-rose-400">
            -{lines.filter((l) => l.startsWith("-") && !l.startsWith("--- ")).length}
          </span>
        </span>
      </div>
      <pre className="overflow-x-auto p-3 text-xs leading-5" aria-label="Proposed diff">
        {lines.map((line, i) => {
          const isHeader = line.startsWith("+++ ") || line.startsWith("--- ");
          const isHunk = line.startsWith("@@");
          const isAdd = !isHeader && line.startsWith("+");
          const isDel = !isHeader && line.startsWith("-");
          const cls = isHeader
            ? "font-semibold text-slate-200"
            : isHunk
              ? "bg-sky-950/40 text-sky-300"
              : isAdd
                ? "bg-emerald-950/35 text-emerald-300"
                : isDel
                  ? "bg-rose-950/35 text-rose-300"
                  : "text-slate-400";
          return (
            <div key={i} className={`rounded-sm px-2 ${cls}`}>
              {line || " "}
            </div>
          );
        })}
      </pre>
    </div>
  );
}
