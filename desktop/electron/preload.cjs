const { contextBridge } = require("electron");

// Minimal safe bridge; expand in later phases as needed.
contextBridge.exposeInMainWorld("xore", {
  platform: process.platform,
});
