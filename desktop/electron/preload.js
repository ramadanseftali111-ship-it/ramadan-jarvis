// Local windows only (settings.html, about.html): the JARVIS server window gets no preload at all.
"use strict";
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("jarvisSettings", {
  get: () => ipcRenderer.invoke("settings:get"),
  save: (server) => ipcRenderer.invoke("settings:save", server),
});

contextBridge.exposeInMainWorld("jarvisAbout", {
  get: () => ipcRenderer.invoke("about:get"),
  verify: () => ipcRenderer.invoke("about:verify"),
  copy: (text) => ipcRenderer.invoke("about:copy", text),
});
