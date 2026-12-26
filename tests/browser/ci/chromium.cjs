/* Só no CI (runner Linux): os testes de tela pedem o Google Chrome instalado (channel 'chrome'); aqui eles usam o Chromium
 * do Playwright, baixado com `npx playwright install --with-deps chromium webkit` e guardado em cache entre as execuções.
 * Carregado antes de cada teste por NODE_OPTIONS="--require <repo>/tests/browser/ci/chromium.cjs" (.github/workflows/homologacao.yml).
 * No computador (uso local, NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules"), nada muda: os testes seguem com o Chrome.
 * Fica fora de tests/browser/*.cjs para não ser confundido com um teste.
 */
const playwright=require('playwright');
const launch=playwright.chromium.launch.bind(playwright.chromium);
playwright.chromium.launch=(options={})=>{const {channel,...rest}=options;return launch(rest);};
