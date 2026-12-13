import { useEffect, useState } from "react";
import { apiGet, errorMessage } from "../lib/api";

type Tab = "AI" | "网络组网" | "投屏传输" | "通知" | "日志";
type Field = {
  key: string;
  label: string;
  type: "text" | "toggle" | "select";
  placeholder?: string;
  options?: string[];
};

const TABS: Tab[] = ["AI", "网络组网", "投屏传输", "通知", "日志"];

const FIELDS: Record<Exclude<Tab, "日志">, Field[]> = {
  AI: [
    { key: "model", label: "默认模型", type: "text", placeholder: "gpt-4o" },
    { key: "endpoint", label: "API 端点", type: "text", placeholder: "https://api.example.com" },
    { key: "retry", label: "启用自动重试", type: "toggle" },
  ],
  网络组网: [
    { key: "host", label: "后端地址", type: "text", placeholder: "127.0.0.1:8000" },
    { key: "mode", label: "组网模式", type: "select", options: ["本地", "局域网", "自定义"] },
    { key: "tls", label: "启用 TLS", type: "toggle" },
  ],
  投屏传输: [
    { key: "transport", label: "默认传输协议", type: "select", options: ["mock", "scrcpy"] },
    { key: "fps", label: "最大帧率", type: "text", placeholder: "30" },
    { key: "autostart", label: "启动自动连接", type: "toggle" },
  ],
  通知: [
    { key: "onFail", label: "失败时通知", type: "toggle" },
    { key: "channel", label: "通知渠道", type: "select", options: ["仅应用内", "企业微信", "邮件"] },
  ],
};

const DEFAULTS: Record<string, unknown> = {
  model: "gpt-4o",
  endpoint: "https://api.example.com",
  retry: true,
  host: "127.0.0.1:8000",
  mode: "本地",
  tls: false,
  transport: "mock",
  fps: "30",
  autostart: false,
  onFail: true,
  channel: "仅应用内",
  level: "INFO",
  retainDays: "30",
};

const STORAGE_KEY = "xore.settings.v1";

function readSettings(): Record<string, unknown> {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}") };
  } catch {
    return { ...DEFAULTS };
  }
}

export function Settings() {
  const [tab, setTab] = useState<Tab>("AI");
  const [values, setValues] = useState<Record<string, unknown>>(readSettings);
  const [saved, setSaved] = useState(false);
  const [sysInfo, setSysInfo] = useState("");

  useEffect(() => {
    if (tab !== "日志") return;
    void Promise.all([
      apiGet<Record<string, unknown>>("/health"),
      apiGet<Record<string, unknown>>("/api/v1/info"),
    ])
      .then(([health, info]) => setSysInfo(JSON.stringify({ health, info }, null, 2)))
      .catch((err) => setSysInfo(errorMessage(err)));
  }, [tab]);

  const set = (key: string, value: unknown) => {
    setValues((v) => ({ ...v, [key]: value }));
    setSaved(false);
  };

  const save = () => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(values));
    setSaved(true);
  };

  return (
    <div className="h-full overflow-auto p-5">
      <h1 className="text-lg font-semibold">设置</h1>
      <p className="mt-1 text-xs text-gray-400">所有设置合并一页，分组标签收纳（本地保存）</p>

      <div className="mt-4 flex gap-2">
        {TABS.map((item) => (
          <button
            key={item}
            onClick={() => setTab(item)}
            className={`rounded-md border px-3 py-1.5 text-xs ${
              tab === item
                ? "border-gray-300 bg-gray-200 font-medium text-gray-900"
                : "border-gray-200 text-gray-600 hover:bg-gray-50"
            }`}
          >
            {item}
          </button>
        ))}
      </div>

      <div className="mt-4 rounded-lg border border-gray-200 p-5">
        <h2 className="mb-4 font-semibold">{tab === "日志" ? "日志与系统信息" : `${tab} 配置`}</h2>
        {tab !== "日志" && (
          <div className="space-y-4">
            {FIELDS[tab].map((field) => (
              <div key={field.key}>
                <label className="mb-1.5 block text-xs text-gray-500">{field.label}</label>
                {field.type === "toggle" ? (
                  <button
                    onClick={() => set(field.key, !values[field.key])}
                    className={`rounded px-2 py-1 text-xs ${
                      values[field.key] ? "bg-green-50 text-green-700" : "bg-gray-100 text-gray-500"
                    }`}
                  >
                    {values[field.key] ? "开" : "关"}
                  </button>
                ) : field.type === "select" ? (
                  <select
                    value={String(values[field.key] ?? "")}
                    onChange={(e) => set(field.key, e.target.value)}
                    className="w-full rounded-md border border-gray-200 px-3 py-2 text-sm outline-none focus:border-blue-400"
                  >
                    {field.options?.map((option) => (
                      <option key={option} value={option}>{option}</option>
                    ))}
                  </select>
                ) : (
                  <input
                    value={String(values[field.key] ?? "")}
                    placeholder={field.placeholder}
                    onChange={(e) => set(field.key, e.target.value)}
                    className="w-full rounded-md border border-gray-200 px-3 py-2 text-sm outline-none focus:border-blue-400"
                  />
                )}
              </div>
            ))}
          </div>
        )}
        {tab === "日志" && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="mb-1.5 block text-xs text-gray-500">日志级别</label>
                <select
                  value={String(values.level ?? "INFO")}
                  onChange={(e) => set("level", e.target.value)}
                  className="w-full rounded-md border border-gray-200 px-3 py-2 text-sm"
                >
                  {["DEBUG", "INFO", "WARN", "ERROR"].map((v) => <option key={v}>{v}</option>)}
                </select>
              </div>
              <div>
                <label className="mb-1.5 block text-xs text-gray-500">保留天数</label>
                <input
                  value={String(values.retainDays ?? "30")}
                  onChange={(e) => set("retainDays", e.target.value)}
                  className="w-full rounded-md border border-gray-200 px-3 py-2 text-sm"
                />
              </div>
            </div>
            <div>
              <div className="mb-1.5 text-xs text-gray-500">后端系统信息（只读）</div>
              <pre className="max-h-60 overflow-auto rounded bg-gray-50 p-3 text-xs text-gray-600">
                {sysInfo || "加载中…"}
              </pre>
            </div>
          </div>
        )}

        <div className="mt-6 flex items-center gap-3 border-t border-gray-100 pt-4">
          <button
            onClick={save}
            className="rounded-md bg-blue-500 px-4 py-1.5 text-xs text-white hover:bg-blue-600"
          >
            保存设置
          </button>
          {saved && <span className="text-xs text-green-600">已保存到本地</span>}
        </div>
      </div>
    </div>
  );
}
