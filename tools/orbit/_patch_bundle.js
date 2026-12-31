const fs = require('fs');
const src = process.argv[2], dataFile = process.argv[3], outFile = process.argv[4];
let s = fs.readFileSync(src, 'utf8');
const ast = fs.readFileSync(dataFile, 'utf8').replace(/^\uFEFF/, '');

// 1) neutralize the later `window.AST.DATA.orbitalTools=[ ... ]` reassignment
const otMarker = 'window.AST.DATA.orbitalTools=';
let oi = s.lastIndexOf(otMarker);
if (oi >= 0) {
  const start = s.indexOf('[', oi);
  let i = start, depth = 0, inStr = false, q = '', esc = false;
  for (; i < s.length; i++) {
    const c = s[i];
    if (inStr) { if (esc) esc = false; else if (c === '\\') esc = true; else if (c === q) inStr = false; continue; }
    if (c === '"' || c === "'") { inStr = true; q = c; continue; }
    if (c === '[') depth++;
    else if (c === ']') { depth--; if (depth === 0) { i++; break; } }
  }
  s = s.slice(0, start) + '[]' + s.slice(i);
  console.log('orbitalTools reassignment neutralized at ' + start);
}

// 2) replace the DATA literal
const marker = 'window.AST.DATA=';
const mi = s.indexOf(marker);
const start = s.indexOf('{', mi);
let i = start, depth = 0, inStr = false, q = '', esc = false;
for (; i < s.length; i++) {
  const c = s[i];
  if (inStr) { if (esc) esc = false; else if (c === '\\') esc = true; else if (c === q) inStr = false; continue; }
  if (c === '"' || c === "'") { inStr = true; q = c; continue; }
  if (c === '{') depth++;
  else if (c === '}') { depth--; if (depth === 0) { i++; break; } }
}
s = s.slice(0, start) + ast + s.slice(i);

// 3) neutralize original addDescriptions({orig keys}) data injection (else k[id] undefined throws)
const adMarker = 'window.AST.addDescriptions(';
const ai = s.indexOf(adMarker);
if (ai >= 0) {
  const ast2 = s.indexOf('{', ai);
  let j = ast2, dd = 0, inS2 = false, q2 = '', esc2 = false;
  for (; j < s.length; j++) {
    const c = s[j];
    if (inS2) { if (esc2) esc2 = false; else if (c === '\\') esc2 = true; else if (c === q2) inS2 = false; continue; }
    if (c === '"' || c === "'") { inS2 = true; q2 = c; continue; }
    if (c === '{') dd++; else if (c === '}') { dd--; if (dd === 0) { j++; break; } }
  }
  s = s.slice(0, ast2) + '{}' + s.slice(j);
  console.log('addDescriptions data call neutralized at ' + ai);
}

// 4) localize the original UI microcopy (template strings only; data was replaced above)
function R(a, b, expect) {
  const n = s.split(a).length - 1;
  if (n === 0) { console.log('!! MISSING: ' + a.slice(0, 60)); return; }
  if (expect != null && n !== expect) { console.log('!! COUNT ' + n + ' (want ' + expect + '): ' + a.slice(0, 60)); }
  s = s.split(a).join(b);
}
R('data-nav="home">Back to full map</button>', 'data-nav="home">← 返回全景</button>', 1);
R('data-nav="disc">Back to ${f(n.disciplineName)}</button>', 'data-nav="disc">← 返回 ${f(n.disciplineName)}</button>', 1);
R('<strong>${V} of ${I}</strong> learned \\xB7 <strong>${Q.toLocaleString("en-US")}</strong> free materials</div>', '<strong>${V} / ${I} 已掌握</strong> · <strong>${Q.toLocaleString("en-US")}</strong> 个知识点</div>', 1);
R('<div class="sb-sec">Skills</div>', '<div class="sb-sec">主题</div>', 1);
R('u=s===1?"material":"materials"', 'u="个知识点"', 1);
R('title="Mark whole skill as learned"', 'title="标记整个主题为已掌握"', 1);
R('\\xB7 ${Z.done} done`', '\\xB7 已掌握 ${Z.done}`', 1);
R('Connected disciplines', '关联领域', 1);
R('Mark all ${I} learned', '全部标记为已掌握', 1);
R('Mark remaining ${w} learned', '标记其余 ${w} 个为已掌握', 1);
R('>Reset</button>', '>重置</button>', 1);
R('"free material":"free materials"', '"个知识点":"个知识点"', 2);
R('placeholder="Filter ${n.resources.length.toLocaleString("en-US")} materials..."', 'placeholder="搜索 ${n.resources.length.toLocaleString("en-US")} 个知识点..."', 1);
R('No materials match this filter.', '没有匹配的知识点。', 1);
R('"Learned (click to undo)":"Mark as learned"', '"已掌握（点击撤销）":"标记为已掌握"', 1);
R('"Mark as unread"', '"取消已掌握"', 1);
R('Mark material as learned', '标记为已掌握', 1);
R('Show more (${Q.toLocaleString("en-US")} remaining)', '加载更多（剩余 ${Q.toLocaleString("en-US")} 个）', 1);
R('"Discipline",F.name', '"领域",F.name', 1);
R('learned \\xB7 Click to open', '已掌握 · 点击打开', 1);
R('free materials \\xB7 Click to open', '个知识点 · 点击打开', 1);
R('"Free Material",a.title,"Click to open"', '"知识点",a.title,"点击查看"', 1);
R('>Map</button>', '>全景</button>', 2);
R('kind:"Discipline",title:w.name,sub:`${w.skills.length} skills`', 'kind:"领域",title:w.name,sub:`${w.skills.length} 个主题`', 1);
R('} materials`,action:', '} 个知识点`,action:', 1);
R('Loading materials\\u2026', '加载知识点…', 1);
R('Could not load materials. Retry', '加载失败，点击重试', 1);
R('Loading\\u2026', '加载中…', 2);
R('Retry search', '重试搜索', 1);
R('Clear all ${I}', '清空全部 ${I}', 1);
R('Searching materials\\u2026', '正在检索知识点…', 1);
R('Some materials are unavailable.', '部分知识点暂不可用。', 1);
// canvas labels
R('${so===1?"material":"materials"}${Le?" \\xB7 Learned":""}', '${so===1?"个知识点":"个知识点"}${Le?" · 已掌握":""}', 1);
R('e.d.materialsLabel+" materials"', 'e.d.materialsLabel+" 个知识点"', 1);
R('`${e.learnedCount}/${e.d.skills.length} \\xB7 ${e.d.materialsLabel} materials`', '`${e.learnedCount}/${e.d.skills.length} · ${e.d.materialsLabel} 个知识点`', 1);
// resource-level search results: open our in-panel detail instead of a blank tab
R('action:()=>{xe(),window.open(H.url,"_blank","noopener")}', 'action:()=>{xe(),H.url.startsWith("#kt-")?window.__ktOpen(H.url.slice(4)):window.open(H.url,"_blank","noopener")}', 1);

fs.writeFileSync(outFile, s, 'utf8');
console.log('patched bundle bytes=' + Buffer.byteLength(s));
// sanity: verify operable
try { new Function('window', 'document', s); console.log('syntax OK(won\'t run)'); } catch (e) { console.log('SYNTAX ERR: ' + e.message); }
