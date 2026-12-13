import { useCallback, useEffect, useState } from "react";
import {
  LayoutDashboard,
  PanelsTopLeft,
  Workflow as WorkflowIcon,
  Settings as SettingsIcon,
  Menu,
  ChevronLeft,
  ChevronDown,
  ChevronRight,
  ListChecks,
  Network,
  ClipboardList,
} from "lucide-react";
import { cn } from "./lib/utils";
import { Dashboard } from "./components/dashboard/Dashboard";
import { Workbench } from "./components/workbench/Workbench";
import { WorkflowManager } from "./components/workflow/WorkflowManager";
import { WorkflowEditor } from "./components/workflow/WorkflowEditor";
import { Settings } from "./components/Settings";

type PageId = "dashboard" | "workbench" | "workflow-manage" | "workflow-edit" | "settings";

const PAGE_TITLE: Record<PageId, string> = {
  dashboard: "数据看台",
  workbench: "工作台",
  "workflow-manage": "工作流管理",
  "workflow-edit": "工作流编排",
  settings: "设置",
};

function pageFromHash(): PageId {
  const hash = window.location.hash.replace(/^#/, "").split("?")[0];
  return hash in PAGE_TITLE ? (hash as PageId) : "dashboard";
}

export default function App() {
  const [page, setPage] = useState<PageId>(pageFromHash);
  const [expanded, setExpanded] = useState(true);
  const [groupOpen, setGroupOpen] = useState(true);
  const [editingId, setEditingId] = useState<string | null>(null);

  const goto = useCallback((id: PageId) => {
    setPage(id);
    if (window.location.hash !== `#${id}`) window.location.hash = id;
  }, []);

  useEffect(() => {
    const onHash = () => setPage(pageFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const openEditor = (id: string) => {
    setEditingId(id);
    goto("workflow-edit");
    setGroupOpen(true);
  };

  const navButton = (
    id: PageId,
    label: string,
    Icon: typeof LayoutDashboard,
    sub = false,
  ) => (
    <button
      key={id}
      onClick={() => goto(id)}
      title={label}
      className={cn(
        "flex w-full items-center gap-2 rounded-md px-2 py-2 text-left text-[13px] transition-colors",
        sub && "pl-7 text-xs",
        page === id
          ? "bg-gray-200 font-semibold text-gray-900"
          : "text-gray-600 hover:bg-gray-100",
      )}
    >
      <Icon size={16} className={cn(sub && "opacity-60", "shrink-0")} />
      {expanded && <span className="truncate">{label}</span>}
    </button>
  );

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-white text-gray-800">
      <aside
        className={cn(
          "flex shrink-0 flex-col border-r border-gray-200 bg-gray-50 transition-all duration-200",
          expanded ? "w-48" : "w-14",
        )}
      >
        <div className="flex items-center justify-between border-b border-gray-200 px-3 py-3">
          {expanded && <span className="text-sm font-semibold">Xore_V2</span>}
          <button
            className="rounded p-1 text-gray-500 hover:bg-gray-200"
            onClick={() => setExpanded((v) => !v)}
            title={expanded ? "收起抽屉" : "展开抽屉"}
          >
            {expanded ? <ChevronLeft size={16} /> : <Menu size={16} />}
          </button>
        </div>

        <nav className="flex flex-1 flex-col gap-1 overflow-y-auto p-2">
          {navButton("dashboard", "数据看台", LayoutDashboard)}
          {navButton("workbench", "工作台", PanelsTopLeft)}

          <button
            onClick={() => (expanded ? setGroupOpen((v) => !v) : goto("workflow-manage"))}
            title="工作流"
            className={cn(
              "flex w-full items-center gap-2 rounded-md px-2 py-2 text-left text-[13px]",
              (page === "workflow-manage" || page === "workflow-edit") && !groupOpen
                ? "bg-gray-200 font-semibold text-gray-900"
                : "text-gray-600 hover:bg-gray-100",
            )}
          >
            <WorkflowIcon size={16} className="shrink-0" />
            {expanded && <span className="flex-1">工作流</span>}
            {expanded &&
              (groupOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />)}
          </button>
          {expanded && groupOpen && (
            <div className="flex flex-col gap-1">
              {navButton("workflow-manage", "工作流管理", ClipboardList, true)}
              {navButton("workflow-edit", "工作流编排", Network, true)}
            </div>
          )}
        </nav>

        <div className="border-t border-gray-200 p-2">
          <button
            onClick={() => goto("settings")}
            title="设置"
            className={cn(
              "flex w-full items-center gap-2 rounded-md px-2 py-2 text-left text-[13px]",
              page === "settings"
                ? "bg-gray-200 font-semibold text-gray-900"
                : "text-gray-600 hover:bg-gray-100",
            )}
          >
            <SettingsIcon size={16} className="shrink-0" />
            {expanded && <span>设置</span>}
          </button>
        </div>
      </aside>

      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center justify-between border-b border-gray-200 px-5 text-sm font-medium">
          <div className="flex items-center gap-2">
            <ListChecks size={16} className="text-gray-400" />
            {PAGE_TITLE[page]}
            {page === "workflow-edit" && (
              <span className="text-xs font-normal text-gray-400">新建工作流 / 编排 / 建节点 均在此页</span>
            )}
          </div>
          <div className="flex items-center gap-3 text-xs font-normal text-gray-400">
            <span>后端 127.0.0.1:8000</span>
            <a
              href="/admin"
              target="_blank"
              rel="noreferrer"
              title="在独立浏览器页面打开中间层 Web 管理界面"
              className="rounded border border-gray-200 px-2 py-1 text-gray-500 hover:bg-gray-50 hover:text-gray-800"
            >
              中间层管理 ↗
            </a>
          </div>
        </header>
        <div className="min-h-0 flex-1 overflow-hidden">
          {page === "dashboard" && <Dashboard />}
          {page === "workbench" && <Workbench />}
          {page === "workflow-manage" && <WorkflowManager onEdit={openEditor} />}
          {page === "workflow-edit" && (
            <WorkflowEditor key={editingId ?? "new"} initialWorkflowId={editingId} />
          )}
          {page === "settings" && <Settings />}
        </div>
      </main>
    </div>
  );
}
