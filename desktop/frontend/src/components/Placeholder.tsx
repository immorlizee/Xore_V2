/** Shared placeholder for pages whose full UI lands in P4. */
export function Placeholder({ title, note }: { title: string; note: string }) {
  return (
    <div className="flex h-full min-h-[240px] flex-col items-center justify-center rounded-lg border border-dashed border-gray-300 bg-gray-50 p-8 text-center">
      <div className="text-base font-medium text-gray-700">{title}</div>
      <div className="mt-2 max-w-md text-sm text-gray-500">{note}</div>
      <div className="mt-4 rounded bg-gray-200 px-3 py-1 text-xs text-gray-600">P4 阶段实现</div>
    </div>
  );
}
