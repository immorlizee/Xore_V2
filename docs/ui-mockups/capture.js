const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

(async () => {
  const dir = __dirname;
  const browser = await chromium.launch({
    executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    headless: true,
  });
  const page = await browser.newPage({ deviceScaleFactor: 2 });
  await page.goto('file:///' + path.join(dir, 'mockups.html').replace(/\\/g, '/'));
  await page.waitForLoadState('networkidle');

  const names = {
    m1: '01_导航与数据看台',
    m2: '02_工作台运行时画布',
    m3: '03_工作流编排页',
    m4: '04_设置页',
    m5: '05_中间层管理总览',
    m6: '06_API字典与网关沙箱',
  };

  for (const [id, name] of Object.entries(names)) {
    const el = await page.$('#' + id);
    if (!el) { console.log('未找到 ' + id); continue; }
    await el.screenshot({ path: path.join(dir, name + '.png') });
    console.log('已生成 ' + name + '.png');
  }

  await browser.close();
})().catch(err => { console.error(err); process.exit(1); });
