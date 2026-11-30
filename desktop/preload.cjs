const { contextBridge, ipcRenderer } = require('electron');
const encoded = process.argv.find(arg => arg.startsWith('--clew-bootstrap='));
if (!encoded) throw new Error('Clew desktop bootstrap is missing.');
const bootstrap = JSON.parse(decodeURIComponent(encoded.slice('--clew-bootstrap='.length)));
contextBridge.exposeInMainWorld('clewDesktop', Object.freeze({
  ...bootstrap,
  getLocale: () => ipcRenderer.invoke('clew:get-locale'),
  setLocale: locale => ipcRenderer.invoke('clew:set-locale', locale),
  openExternal: url => ipcRenderer.invoke('clew:open-external', url),
  chooseTextbook: () => ipcRenderer.invoke('clew:choose-textbook'),
  openTextbook: (bookId, pdfPage) => ipcRenderer.invoke('clew:open-textbook', bookId, pdfPage),
  exportObsidian: exportPackage => ipcRenderer.invoke('clew:export-obsidian', exportPackage)
}));
