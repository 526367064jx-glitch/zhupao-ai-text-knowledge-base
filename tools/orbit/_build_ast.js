const fs = require('fs');
const path = require('path');
let raw = fs.readFileSync(process.argv[2], 'utf8');
if (raw.charCodeAt(0) === 0xFEFF) raw = raw.slice(1);
const tree = JSON.parse(raw);
const palette = ['#a51c30','#7c3aed','#0284c7','#0f766e','#b45309','#be185d','#4338ca','#15803d','#9333ea','#c2410c','#0891b2','#b91c1c'];

const disciplines = [];
let seq = 0;
(tree.domains || []).forEach((d, di) => {
  const discs = {
    id: 'dom' + di,
    code: 'C-' + String(di + 1).padStart(2, '0'),
    name: d.domain,
    perimeter: (d.topics || []).slice(0, 3).map(t => t.topic).join(' · ').slice(0, 48) || d.domain,
    accent: palette[di % palette.length],
    summary: `${d.domain} · ${d.topic_count} 个主题 · ${d.point_count} 个知识点`,
    connections: [],
    skills: []
  };
  (d.topics || []).forEach((t) => {
    seq++;
    const pts = t.points || [];
    const res = pts.map(p => ({
      pid: p.id,
      title: p.title || '',
      desc: p.thesis || '',
      type: (p.tags && p.tags[0]) || d.domain,
      url: '#kt-' + p.id,
      top: (p.importance || 0) >= 4,
      author: '',
      note: ''
    }));
    const firstTitles = pts.slice(0, 2).map(p => p.title).filter(Boolean).join('、');
    discs.skills.push({
      id: 'sk' + seq,
      title: t.topic || ('主题' + seq),
      desc: `共 ${t.point_count} 个知识点` + (firstTitles ? '：' + firstTitles : ''),
      resourceCount: t.point_count,
      resources: res
    });
  });
  disciplines.push(discs);
});

const AST = {
  meta: { title: '助跑AI 知识轮盘', domain: '' },
  series: [{ name: '助跑AI 知识轮盘', url: '#top', current: true }],
  tuitionBenchmarks: [],
  disciplines,
  orbitalTools: [],
  quiz: []
};
fs.writeFileSync(process.argv[3], JSON.stringify(AST), 'utf8');
let totalPts = 0, totalSci = 0;
disciplines.forEach(d => d.skills.forEach(s => { totalPts += s.resources.length; totalSci++; }));
console.log('domains=' + disciplines.length + ' skills(topics)=' + totalSci + ' points(resources)=' + totalPts);
console.log('bytes=' + fs.statSync(process.argv[3]).size);
