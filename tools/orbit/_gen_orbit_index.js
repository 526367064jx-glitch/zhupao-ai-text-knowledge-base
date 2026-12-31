const fs = require('fs');
const orig = fs.readFileSync(process.argv[2], 'utf8');
const style = fs.readFileSync(process.argv[3], 'utf8');
const app = fs.readFileSync(process.argv[4], 'utf8');
let fontCss = '';
try { fontCss = fs.readFileSync(process.argv[6], 'utf8'); } catch (e) {}
let s = orig;
s = s.replace(/\s*<script>try\{localStorage[\s\S]*?<\/script>\s*/, '\n');
s = s.replace(/\s*<link rel="stylesheet" href="styles\/gate\.css">\s*/, '\n');
s = s.replace(/\s*<script defer src="src\/gate\.js[^"]*"><\/script>\s*/, '\n');
s = s.replace(/\s*<link rel="preconnect" href="https:\/\/fonts\.googleapis\.com" \/>\s*/, '\n');
s = s.replace(/\s*<link rel="preconnect" href="https:\/\/fonts\.gstatic\.com"[^>]*>\s*/, '\n');
s = s.replace(/\s*<link href="https:\/\/fonts\.googleapis\.com[^>]*>\s*/, '\n');
s = s.replace(/<dialog id="access"[\s\S]*?<\/dialog>\s*/, '');
s = s.replace('<html lang="en">', '<html lang="zh-CN">');
s = s.replace(/<title>[^<]*<\/title>/, '<title>助跑AI 知识轮盘</title>');
// 可见 HTML 文案本地化
function H(a, b) { if (s.indexOf(a) < 0) { console.log('!! HTML MISSING: ' + a.slice(0, 50)); return; } s = s.split(a).join(b); }
H('<button class="tab active" data-lens="skills">Skills</button>', '<button class="tab active" data-lens="skills">知识轮盘</button>');
H('<button class="tab" data-lens="tools">Tools</button>', '<button class="tab" data-lens="tools">工具</button>');
H('id="btnBack">Back <kbd>[Esc]</kbd></button>', 'id="btnBack">返回 <kbd>[Esc]</kbd></button>');
H('id="btnFind">Find <kbd>[F]</kbd></button>', 'id="btnFind">搜索 <kbd>[F]</kbd></button>');
H('placeholder="Search 19,000+ materials, skills, disciplines, or tools..."', 'placeholder="搜索知识点 / 主题 / 领域…"');
H('<span>Jump directly to any discipline, skill, or tool</span>', '<span>直接跳转到任一领域、主题或知识点</span>');
H('<span>Press <kbd>Esc</kbd> to close</span>', '<span>按 <kbd>Esc</kbd> 关闭</span>');
s = s.replace(/<div class="search-chips">[\s\S]*?<\/button>\s*<\/div>/, function (m) {
  return '<div class="search-chips">\n          <button class="chip" data-chip="叙事写作">叙事写作</button>\n          <button class="chip" data-chip="内容创作">内容创作</button>\n          <button class="chip" data-chip="AI应用">AI应用</button>\n          <button class="chip" data-chip="认知方法">认知方法</button>\n          <button class="chip" data-chip="商业思维">商业思维</button>\n        </div>';
});
s = s.replace('</head>', '  <style>\n' + fontCss + '\n' + style + '\n  </style>\n</head>');
const tail = `
  <script>
` + app + `
  </script>
</body>`;
s = s.replace('</body>', tail);
fs.writeFileSync(process.argv[5], s, 'utf8');
console.log('written bytes=' + Buffer.byteLength(s));
console.log('checks: gate=' + /gate\.js/.test(s) + ' dialog=' + /<dialog id="access"/.test(s) + ' fontface=' + /@font-face/.test(s) + ' localfonts=' + /\.\/fonts\//.test(s));
