const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");

const outDir = __dirname;

function esc(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function wrapText(text, maxChars = 18) {
  const parts = [];
  for (const raw of String(text).split("\n")) {
    let line = "";
    for (const ch of raw) {
      const w = /[A-Za-z0-9/_.:+-]/.test(ch) ? 0.55 : 1;
      const len = [...line].reduce((a, c) => a + (/[A-Za-z0-9/_.:+-]/.test(c) ? 0.55 : 1), 0);
      if (len + w > maxChars && line) {
        parts.push(line);
        line = ch;
      } else {
        line += ch;
      }
    }
    if (line) parts.push(line);
  }
  return parts;
}

function textBlock(x, y, lines, opts = {}) {
  const size = opts.size || 38;
  const fill = opts.fill || "#18202b";
  const weight = opts.weight || 500;
  const anchor = opts.anchor || "start";
  const lineGap = opts.lineGap || Math.round(size * 1.28);
  const arr = Array.isArray(lines) ? lines : wrapText(lines, opts.maxChars || 18);
  return `<text x="${x}" y="${y}" fill="${fill}" font-size="${size}" font-weight="${weight}" text-anchor="${anchor}">
${arr.map((line, i) => `<tspan x="${x}" dy="${i === 0 ? 0 : lineGap}">${esc(line)}</tspan>`).join("\n")}
</text>`;
}

function roundedRect(x, y, w, h, fill, stroke = "#c9d2df", sw = 3, r = 22) {
  return `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}"/>`;
}

function box(x, y, w, h, title, body, color = "blue") {
  const palette = {
    blue: ["#eaf3ff", "#2f6fb3", "#14385f"],
    green: ["#eaf8f0", "#2f8c5a", "#164830"],
    orange: ["#fff2e4", "#c36a1d", "#5d3212"],
    red: ["#fff0f0", "#bc4749", "#642222"],
    purple: ["#f1edff", "#6d5bd0", "#302957"],
    gray: ["#f7f8fa", "#687384", "#222a35"],
  }[color];
  const bodyLines = wrapText(body, Math.max(10, Math.floor(w / 42)));
  const titleSize = w < 360 ? 26 : 34;
  return `
  <g>
    ${roundedRect(x, y, w, h, palette[0], palette[1], 4)}
    <rect x="${x}" y="${y}" width="${w}" height="70" rx="22" fill="${palette[1]}"/>
    <path d="M${x} ${y + 48}h${w}v22h-${w}z" fill="${palette[1]}"/>
    ${textBlock(x + w / 2, y + 45, title, { size: titleSize, fill: "#ffffff", weight: 800, anchor: "middle", maxChars: Math.floor(w / 30) })}
    ${textBlock(x + 34, y + 116, bodyLines, { size: 31, fill: palette[2], weight: 520, lineGap: 43 })}
  </g>`;
}

function nodeBox(x, y, w, h, title, sub, color = "gray") {
  const palette = {
    blue: ["#eaf3ff", "#2f6fb3", "#14385f"],
    green: ["#eaf8f0", "#2f8c5a", "#164830"],
    orange: ["#fff2e4", "#c36a1d", "#5d3212"],
    red: ["#fff0f0", "#bc4749", "#642222"],
    purple: ["#f1edff", "#6d5bd0", "#302957"],
    gray: ["#f7f8fa", "#687384", "#222a35"],
  }[color];
  return `<g>
    ${roundedRect(x, y, w, h, "#ffffff", palette[1], 5, 20)}
    ${textBlock(x + w / 2, y + 54, title, { size: 31, fill: palette[2], weight: 850, anchor: "middle", maxChars: Math.floor(w / 26) })}
    ${textBlock(x + w / 2, y + 103, wrapText(sub, Math.floor(w / 30)), { size: 24, fill: "#4e5b6b", weight: 560, anchor: "middle", lineGap: 34 })}
  </g>`;
}

function arrow(x1, y1, x2, y2, color = "#2d4059", width = 6, label = "", labelY = -18) {
  const midX = (x1 + x2) / 2;
  const midY = (y1 + y2) / 2;
  return `<g>
    <line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${color}" stroke-width="${width}" stroke-linecap="round" marker-end="url(#arrow-${color.replace("#", "")})"/>
    ${label ? `<rect x="${midX - label.length * 17}" y="${midY + labelY - 34}" width="${label.length * 34}" height="44" rx="12" fill="#ffffff" opacity="0.95"/><text x="${midX}" y="${midY + labelY}" fill="${color}" font-size="27" font-weight="750" text-anchor="middle">${esc(label)}</text>` : ""}
  </g>`;
}

function base(title, subtitle, body, width = 2400, height = 1600) {
  return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">
<defs>
  <filter id="shadow" x="-10%" y="-10%" width="120%" height="130%"><feDropShadow dx="0" dy="10" stdDeviation="10" flood-color="#233043" flood-opacity="0.16"/></filter>
  ${["2d4059", "2f6fb3", "2f8c5a", "c36a1d", "bc4749", "6d5bd0"].map(c => `<marker id="arrow-${c}" markerWidth="14" markerHeight="14" refX="11" refY="5" orient="auto"><path d="M0,0 L12,5 L0,10 Z" fill="#${c}"/></marker>`).join("\n")}
  <linearGradient id="paper" x1="0" x2="1" y1="0" y2="1"><stop stop-color="#fbfcff"/><stop offset="1" stop-color="#eef4fb"/></linearGradient>
  <style>
    text { font-family: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", Arial, sans-serif; }
    .card { filter: url(#shadow); }
  </style>
</defs>
<rect width="100%" height="100%" fill="url(#paper)"/>
<circle cx="2180" cy="120" r="160" fill="#dcecff" opacity="0.65"/>
<circle cx="180" cy="1460" r="210" fill="#e1f4e8" opacity="0.55"/>
${textBlock(120, 115, title, { size: 52, weight: 900, fill: "#142033", maxChars: 48 })}
${textBlock(124, 200, subtitle, { size: 29, weight: 520, fill: "#526173", maxChars: 60 })}
${body}
</svg>`;
}

function diagram1() {
  const left = `
  <g class="card">${box(110, 280, 1010, 900, "中断 I/O：CPU 被叫来搬数据", "解决的是“CPU 要不要一直等”。外设准备好后发中断，CPU 执行中断服务程序，用 IN/OUT 指令搬数据。若数据最终要进主存，还要 CPU 再执行普通访存指令。", "blue")}</g>
  ${nodeBox(185, 610, 210, 150, "外设", "键盘/打印机", "gray")}
  ${nodeBox(455, 610, 250, 150, "接口寄存器", "数据缓冲/状态", "green")}
  ${nodeBox(765, 610, 250, 150, "CPU 寄存器", "IN / OUT", "orange")}
  ${nodeBox(765, 850, 250, 150, "主存", "缓冲区", "purple")}
  ${arrow(395, 685, 455, 685, "#2f8c5a", 7)}
  ${arrow(705, 685, 765, 685, "#c36a1d", 7)}
  ${arrow(890, 760, 890, 850, "#6d5bd0", 7)}
  ${textBlock(190, 1065, ["路径：外设 → 接口寄存器 → CPU 寄存器 → 主存", "关键：CPU 不一直等，但 CPU 仍然搬数据"], { size: 31, fill: "#1d334d", weight: 800, lineGap: 45 })}
  `;
  const right = `
  <g class="card">${box(1280, 280, 1010, 900, "DMA：DMA 控制器搬数据块", "解决的是“CPU 搬不搬主要数据”。CPU 只初始化 DMA 控制器，说明主存地址、数据个数和方向；数据块传送由 DMA 控制器控制外设/接口与主存直接交换。", "green")}</g>
  ${nodeBox(1365, 640, 250, 150, "外设/接口", "设备数据端", "gray")}
  ${nodeBox(1715, 640, 280, 150, "DMA 控制器", "地址/计数/控制", "green")}
  ${nodeBox(2100, 640, 150, 150, "主存", "缓冲区", "purple")}
  ${arrow(1615, 715, 1715, 715, "#2f8c5a", 7)}
  ${arrow(1995, 715, 2100, 715, "#2f8c5a", 7)}
  ${nodeBox(1645, 900, 420, 140, "CPU", "初始化 + 收尾；不搬主要数据块", "orange")}
  ${arrow(1855, 900, 1855, 790, "#c36a1d", 6)}
  ${textBlock(1365, 1065, ["直接交换：外设/接口 ↔ 主存，不经 CPU 寄存器", "关键：DMA 请求总线控制权；中断请求 CPU 时间"], { size: 31, fill: "#164830", weight: 800, lineGap: 45 })}
  `;
  const bottom = `
  <g class="card">${roundedRect(170, 1300, 2060, 140, "#142033", "#142033", 0, 26)}
  ${textBlock(1200, 1365, ["一句话：程序查询 = CPU 等 + CPU 搬；中断 I/O = CPU 不一直等 + CPU 搬；", "DMA = CPU 不一直等 + CPU 不搬主要数据。"], { size: 34, fill: "#ffffff", weight: 850, anchor: "middle", maxChars: 55, lineGap: 46 })}</g>`;
  return base("13号知识图 ①：中断 I/O 与 DMA 的“直接数据交换”", "把“谁和谁直接交换”拆开：CPU 寄存器参与不参与，是核心区别。", left + right + bottom);
}

function diagram2() {
  const chain = [
    ["中断请求", "外设可随时发出", "blue"],
    ["指令完成", "不能切在半成品状态", "orange"],
    ["检查条件", "取下一条指令前查询", "green"],
    ["允许响应", "开中断且未屏蔽", "purple"],
    ["转入 ISR", "保存断点，执行服务程序", "red"],
  ];
  let body = "";
  chain.forEach((c, i) => {
    const x = 170 + i * 445;
    body += `<g class="card">${nodeBox(x, 420, 340, 170, c[0], c[1], c[2])}</g>`;
    if (i < chain.length - 1) body += arrow(x + 340, 505, x + 445, 505, "#2d4059", 7);
  });
  body += `
  <g class="card">${box(170, 760, 980, 420, "为什么不能立即处理？", "中断处理会改变当前程序执行流，必须保证当前指令已经完成、断点明确、现场可恢复。若在指令中途响应，返回后就要从某个微步骤继续，硬件和软件语义都会变复杂。", "red")}</g>
  <g class="card">${box(1250, 760, 980, 420, "和 DMA 的响应差别", "DMA 请求的是总线控制权，CPU 完成一次总线事务后即可让出总线；中断请求的是 CPU 时间，要 CPU 停下当前程序去执行服务程序，所以通常等一条指令结束。", "green")}</g>
  <g class="card">${roundedRect(230, 1320, 1940, 150, "#203044", "#203044", 0, 28)}
  ${textBlock(1200, 1388, ["考研压缩答案：外设可随时请求中断，但 CPU 通常只能在当前指令完成后，", "在开中断且请求未屏蔽时响应。"], { size: 36, fill: "#ffffff", weight: 850, anchor: "middle", maxChars: 52, lineGap: 48 })}</g>
  `;
  return base("13号知识图 ②：CPU 为什么不能对中断请求立即处理", "关键词：当前指令完成、断点明确、现场可恢复、开中断、未屏蔽。", body, 2400, 1650);
}

function diagram3() {
  const rows = [
    ["硬件：中断响应", "关中断；保存断点 PC / PSW；转入 ISR 入口。", "blue"],
    ["软件：进入 ISR", "保护现场：保存通用寄存器等运行环境。", "green"],
    ["软件：屏蔽字处理", "保护旧屏蔽字；设置新屏蔽字；再开中断。", "purple"],
    ["软件：具体服务", "设备服务、数据传送、清中断请求、更新缓冲区。", "orange"],
    ["软件：退出 ISR", "关中断；恢复旧屏蔽字；恢复现场；中断返回。", "red"],
  ];
  let body = "";
  rows.forEach((r, i) => {
    const y = 290 + i * 235;
    body += `<g class="card">${box(150, y, 900, 190, r[0], r[1], r[2])}</g>`;
    if (i < rows.length - 1) body += arrow(600, y + 190, 600, y + 235, "#2d4059", 6);
  });
  body += `
  <g class="card">${box(1230, 310, 500, 330, "关中断 / 开中断", "总开关。关中断表示 CPU 暂时不响应新的可屏蔽中断；开中断表示总门打开。", "red")}</g>
  <g class="card">${box(1760, 310, 500, 330, "中断屏蔽字", "分开关。总门打开后，屏蔽字决定哪些中断源可以打断当前服务程序。", "purple")}</g>
  <g class="card">${box(1230, 760, 500, 330, "保护 / 恢复现场", "保存和恢复寄存器等运行环境，保证原程序或被打断的 ISR 能继续执行。", "green")}</g>
  <g class="card">${box(1760, 760, 500, 330, "顺序别背反", "先设置好屏蔽字，再开中断；退出前先关中断，再恢复屏蔽字和现场。", "orange")}</g>
  <g class="card">${roundedRect(1180, 1240, 1120, 230, "#142033", "#142033", 0, 28)}
  ${textBlock(1740, 1320, ["一句话：关/开中断管“能不能进”；", "屏蔽字管“谁能进”；", "现场保护管“回来后还能不能接着跑”。"], { size: 36, fill: "#ffffff", weight: 850, anchor: "middle", maxChars: 28, lineGap: 50 })}</g>
  `;
  return base("13号知识图 ③：中断响应、现场、屏蔽字的顺序", "把硬件自动动作、软件保存动作、屏蔽字动作分开背。", body, 2400, 1700);
}

const files = [
  ["01-中断IO-vs-DMA-数据通路.svg", diagram1()],
  ["02-CPU为何不能立即响应中断.svg", diagram2()],
  ["03-中断服务程序-屏蔽字-现场.svg", diagram3()],
];

for (const [name, svg] of files) {
  const svgPath = path.join(outDir, name);
  fs.writeFileSync(svgPath, svg, "utf8");
  const pngPath = svgPath.replace(/\.svg$/, ".png");
  execFileSync("rsvg-convert", ["-w", "4800", "-o", pngPath, svgPath]);
}

const readme = `# 13号-中断IO-DMA-知识图

已生成 3 张高清 PNG（4800 x 3200）和对应可编辑 SVG：

1. 01-中断IO-vs-DMA-数据通路
2. 02-CPU为何不能立即响应中断
3. 03-中断服务程序-屏蔽字-现场

PNG 适合直接查看、打印、放进笔记；SVG 适合后续继续改文字或排版。
`;

fs.writeFileSync(path.join(outDir, "README.md"), readme, "utf8");
