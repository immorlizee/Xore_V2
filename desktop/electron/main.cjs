const { app, BrowserWindow, shell } = require("electron");

const DEV_URL = process.env.VITE_DEV_SERVER_URL;
const APP_URL = process.env.XORE_APP_URL || "http://127.0.0.1:8000";
const TARGET = DEV_URL || APP_URL;

function offlinePage(url) {
  return (
    "data:text/html;charset=utf-8," +
    encodeURIComponent(
      `<meta charset="utf-8"><body style="font:14px/1.8 system-ui;padding:48px;color:#374151">
       <h2>Xore_V2 正在等待后端服务</h2>
       <p>目标地址：<code>${url}</code></p>
       <p>请先运行 scripts/start.bat 启动后端（FastAPI :8000），窗口会自动重连。</p>
       </body>`,
    )
  );
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1280,
    height: 800,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      preload: require("path").join(__dirname, "preload.cjs"),
    },
  });

  // The middleware admin page is an INDEPENDENT browser page, not an iframe
  // inside Electron: external links open in the system browser.
  win.webContents.setWindowOpenHandler(({ url }) => {
    void shell.openExternal(url);
    return { action: "deny" };
  });

  let retryTimer = null;
  win.webContents.on("did-fail-load", (_event, errorCode) => {
    if (errorCode === -3 || win.isDestroyed()) return; // ERR_ABORTED
    if (retryTimer) return;
    win.loadURL(offlinePage(TARGET));
    retryTimer = setTimeout(() => {
      retryTimer = null;
      if (!win.isDestroyed()) win.loadURL(TARGET);
    }, 2000);
  });
  // Same-origin with the backend: api.ts uses relative paths and wsUrl()
  // derives the WS host from window.location, so everything resolves to :8000.
  win.loadURL(TARGET);
}

app.whenReady().then(() => {
  createWindow();
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
