/* ============================================================
   CELI 评分引擎（提交后判分 · 与 CILS 引擎同源）
   - 客观题：单选 / 判断 / 匹配 / 完形（按空计分）→ 模块折算
   - 改写 / 开放题：对照参考答案二选一自评，计入所在模块
   - 写作：3 维度自评 + 文本体检 → 模块折算
   - 口语：4 维度自评（各 0–5，合计 20）→ 模块折算
   - 模块满分：卷面标注「权重 N%」时按权重折算（总分 100）；
     无权重标注时每模块 20 分，总分按百分制折算
   ============================================================ */
var CELI = (function(){
  'use strict';
  var BASE_MOD = 20, PASSR = 0.55;
  var STATE = null, SEQ = 0;

  /* ---------------- 基础工具 ---------------- */
  function esc(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function norm(s){ return String(s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9]/g, ''); }
  function f1(n){ return (Math.round(n * 10) / 10).toFixed(1); }
  function pct(a, b){ return b ? Math.round(a / b * 100) : 0; }
  function each(list, fn){ Array.prototype.forEach.call(list, fn); }
  function mk(tag, cls, html){ var d = document.createElement(tag); if(cls) d.className = cls; if(html != null) d.innerHTML = html; return d; }
  function gradeOf(p){
    if(p >= 85) return ['Eccellente', '#1b7a3d'];
    if(p >= 70) return ['Buono', '#2e7d32'];
    if(p >= 55) return ['Discreto', '#b8860b'];
    if(p >= 40) return ['Insufficiente', '#c0392b'];
    return ['Grave', '#7b1e2b'];
  }

  /* ---------------- 答案比较 ---------------- */
  function cleanAlt(a){ return String(a || '').replace(/[｜|]\s*$/, '').trim(); }
  function blankAlts(corr){
    return String(corr || '').split('/').map(cleanAlt).filter(function(x){ return norm(x).length > 0; });
  }
  function blankOk(val, corr){
    var v = norm(val);
    if(!v) return false;
    return blankAlts(corr).some(function(a){ return norm(a) === v; });
  }
  function blankShow(corr){ return blankAlts(corr).join(' / '); }

  /* ---------------- 选项 / 题号 ---------------- */
  function optText(lbl){
    if(!lbl) return '';
    var k = lbl.querySelector('.asc-opt__k'), v = lbl.querySelector('.asc-opt__v');
    if(k && v) return (k.textContent || '').trim() + ') ' + (v.textContent || '').trim();
    return (lbl.textContent || '').replace(/\s+/g, ' ').trim();
  }
  function userChoice(el, type){
    if(type === 'match'){
      var sel = el.querySelector('select');
      if(sel && sel.value){
        var o = sel.options[sel.selectedIndex];
        return { v: sel.value, t: o ? o.textContent.trim() : sel.value };
      }
      return { v: '', t: '' };
    }
    var inp = el.querySelector('input:checked');
    if(inp) return { v: inp.value, t: optText(inp.closest('label')) };
    return { v: '', t: '' };
  }
  function rightChoice(el, type){
    var corr = el.dataset.correct || '';
    if(type === 'match'){
      var sel = el.querySelector('select');
      if(sel && corr){
        for(var i = 0; i < sel.options.length; i++){
          if(sel.options[i].value === corr) return sel.options[i].textContent.trim();
        }
      }
      return el.dataset.ctext || corr;
    }
    var inps = el.querySelectorAll('input');
    for(var j = 0; j < inps.length; j++){
      if(inps[j].value === corr){
        var t = optText(inps[j].closest('label'));
        if(t) return t;
      }
    }
    return el.dataset.ctext || corr;
  }
  function qNum(el){
    var no = el.querySelector('.asc-q__no');
    if(no) return (no.textContent || '').trim();
    var st = el.querySelector('.q-stem');
    if(st){
      var s = (st.textContent || '').trim();
      var m = /^(V\/F\s*\d+|[A-Z]\.\d+(?:-\d+)?|\d{1,3})\s*[\.．、:：\-—)]/.exec(s);
      if(m) return m[1].replace(/\s+/g, ' ');
    }
    return '';
  }

  /* ---------------- 模块 / 分部识别 ---------------- */
  var SKIP_HEAD = '.text, .transcript, .otranscript, .ref, .oral-ref, .q-subj, .q-oral, .oral-scoring, .mod-instr, .selfscore';
  function cleanHead(h){
    var t = (h.textContent || '').replace(/\s+/g, ' ').trim();
    t = t.replace(/^[^\w\u4e00-\u9fff]+/, '');
    return t || '题组';
  }
  function partHeads(sec){
    return Array.prototype.filter.call(sec.querySelectorAll('h3, h4'), function(h){ return !h.closest(SKIP_HEAD); });
  }
  function findPart(item, heads){
    var cur = '';
    for(var i = 0; i < heads.length; i++){
      if(heads[i].compareDocumentPosition(item) & Node.DOCUMENT_POSITION_FOLLOWING) cur = cleanHead(heads[i]);
      else break;
    }
    return cur;
  }
  function modName(sec, i){
    var h2 = sec.querySelector('h2');
    var t = h2 ? (h2.textContent || '').replace(/\s+/g, ' ').trim() : '';
    t = t.replace(/^\d+\s*[\.、．]\s*/, '');
    return t || ('模块 ' + (i + 1));
  }
  function modKind(sec){
    if(sec.querySelector('.q-oral')) return 'oral';
    if(sec.querySelector('.q-subj[data-type="write"]')) return 'write';
    return 'obj';
  }
  function weightOf(title){
    var m = /权重\s*(\d{1,3})\s*%/.exec(title || '');
    return m ? +m[1] : 0;
  }
  function partOf(mod, name){
    name = name || '题目';
    for(var i = 0; i < mod.parts.length; i++) if(mod.parts[i].name === name) return mod.parts[i];
    var p = { name: name, correct: 0, total: 0 };
    mod.parts.push(p);
    return p;
  }
  function addNote(el, cls, html){
    var n = mk('div', cls, html);
    el.appendChild(n);
    return n;
  }

  /* ---------------- 客观题判分 ---------------- */
  function scoreObjective(sec, mod){
    var heads = partHeads(sec);
    each(sec.querySelectorAll('.q-item'), function(el){
      var type = el.dataset.type || '';
      var partName = findPart(el, heads) || '题目';
      el.id = el.id || ('qi' + (++SEQ));
      if(type === 'mc' || type === 'tf' || type === 'match'){
        each(el.querySelectorAll('input,select'), function(i){ i.disabled = true; });
        var corr = el.dataset.correct || '';
        if(!corr){
          mod.missing++;
          addNote(el, 'q-note ans', '⚠️ 题库未提供本题答案，未计入统计');
          return;
        }
        var uc = userChoice(el, type);
        var ok = uc.v === corr;
        var p = partOf(mod, partName);
        p.total++; if(ok) p.correct++;
        el.classList.add(ok ? 'correct' : 'wrong');
        el.classList.add('graded');
        if(ok) addNote(el, 'q-note ok', '✅ 正确 <span class="q-pts">+1</span>');
        else addNote(el, 'q-note no', (uc.t ? '❌ 你的答案：' + esc(uc.t) : '❌ 未作答') + ' ｜ 正确答案：' + esc(rightChoice(el, type)));
        mod.units.push({ ok: ok, self: false, kind: type, item: el, part: partName, num: qNum(el), user: uc.t, corr: rightChoice(el, type) });
        return;
      }
      if(type === 'cloze'){
        var p2 = partOf(mod, partName);
        var n = 0, good = 0;
        each(el.querySelectorAll('input.blank'), function(inp){
          inp.disabled = true;
          var c = inp.dataset.correct || '';
          if(!c) return;
          n++;
          var ok2 = blankOk(inp.value, c);
          if(ok2) good++;
          inp.classList.add(ok2 ? 'correct' : 'wrong');
          if(!ok2){
            var sp = document.createElement('span');
            sp.className = 'blank-ans';
            sp.textContent = '✓ ' + blankShow(c);
            inp.insertAdjacentElement('afterend', sp);
          }
          mod.units.push({ ok: ok2, self: false, kind: 'cloze', item: el, part: partName, num: qNum(el),
            user: (inp.value || '').trim(), corr: blankShow(c) });
        });
        each(el.querySelectorAll('select.blank-sel'), function(sel){
          sel.disabled = true;
          var c2 = sel.dataset.correct || '';
          if(!c2) return;
          n++;
          var ok3 = !!sel.value && sel.value === c2;
          if(ok3) good++;
          sel.classList.add(ok3 ? 'correct' : 'wrong');
          if(!ok3){
            var sp2 = document.createElement('span');
            sp2.className = 'blank-ans';
            sp2.textContent = '✓ ' + blankShow(c2);
            sel.insertAdjacentElement('afterend', sp2);
          }
          mod.units.push({ ok: ok3, self: false, kind: 'cloze', item: el, part: partName, num: qNum(el),
            user: sel.value || '', corr: blankShow(c2) });
        });
        p2.total += n; p2.correct += good;
        if(!n){
          mod.missing++;
          addNote(el, 'q-note ans', '⚠️ 题库未提供本题答案，未计入统计');
        } else if(good === n){
          el.classList.add('correct');
          el.classList.add('graded');
          addNote(el, 'q-note ok', '✅ 全部正确（' + n + '/' + n + ' 空）<span class="q-pts">+' + n + '</span>');
        } else {
          el.classList.add(good ? 'partial' : 'wrong');
          el.classList.add('graded');
          addNote(el, 'q-note ' + (good ? 'ans' : 'no'), '答对 ' + good + '/' + n + ' 空');
        }
        return;
      }
      if(type === 'rewrite' || type === 'open'){
        var p3 = partOf(mod, partName);
        p3.total++;
        var u = { ok: null, self: true, kind: type, item: el, part: partName, num: qNum(el) };
        mod.units.push(u);
        addSelfCheck(el, mod, u, p3);
      }
    });
  }

  /* ---------------- 改写 / 开放题自评 ---------------- */
  function addSelfCheck(el, mod, unit, part){
    var box = mk('div', 'selfcheck');
    box.innerHTML = '<span class="sc-t">🧑‍🏫 对照参考答案自评：</span>' +
      '<button type="button" class="sc-btn" data-v="1">✓ 写对了（+1）</button>' +
      '<button type="button" class="sc-btn" data-v="0">✗ 没写对（0）</button>' +
      '<span class="sc-res">未自评（暂按 0 分）</span>';
    el.appendChild(box);
    each(box.querySelectorAll('.sc-btn'), function(btn){
      btn.addEventListener('click', function(){
        each(box.querySelectorAll('.sc-btn'), function(b){ b.classList.remove('on'); });
        btn.classList.add('on');
        var val = btn.dataset.v === '1';
        if(unit.ok === true) part.correct--;
        unit.ok = val;
        if(val) part.correct++;
        box.querySelector('.sc-res').textContent = val ? '✅ 已计入 +1 分' : '✗ 本题 0 分';
        renderResult();
      });
    });
  }

  /* ---------------- 主观题自评量表 ---------------- */
  var WRITE_DIMS = [
    { key: 'contenuto', name: '任务完成与内容切题', max: 4, desc: [
      '未作答 / 完全跑题',
      '明显偏题，信息量严重不足，字数远低于要求',
      '基本切题，但内容单薄或部分要求未完成',
      '切题，内容完整，覆盖题目要求，字数基本达标',
      '切题且充实，细节与观点丰富，完全符合题意与字数要求'] },
    { key: 'lingua', name: '语法与词汇的准确性、丰富性', max: 3, desc: [
      '错误密集，难以理解',
      '错误较多，部分影响理解',
      '有少量不影响理解的错误；句式与词汇较单一',
      '基本准确，句式与词汇有一定变化'] },
    { key: 'coesione', name: '连贯、语域与格式', max: 3, desc: [
      '句子零散，不成篇',
      '衔接生硬；语域或格式多处不符（如书信缺称呼 / 结束语）',
      '基本连贯；语域与格式大体恰当',
      '衔接自然；语域与格式完全符合文体要求'] }
  ];
  var ORAL_SCALE = ['未体现 / 无法完成', '严重不足，严重影响理解', '明显不足，部分影响理解',
    '基本达标，不影响理解', '良好，较自然准确', '优秀，自然流畅'];
  var ORAL_DIMS = [
    { key: 'efficacia', name: '任务完成与交际互动', max: 5, hint: '是否完成题目要求的任务，互动是否自然有效' },
    { key: 'lingua', name: '语法与词汇的准确性、丰富性', max: 5, hint: '时态、句法、词汇是否准确且有变化' },
    { key: 'pronuncia', name: '语音语调与流利度', max: 5, hint: '发音可懂度、语调自然度、停顿与流利程度' },
    { key: 'coerenza', name: '连贯与语篇组织', max: 5, hint: '话语结构、衔接与逻辑展开' }
  ];
  each(ORAL_DIMS, function(d){ d.scale = ORAL_SCALE; });

  function dimScaleText(d, v){
    if(d.scale) return v + ' · ' + d.scale[v];
    return v + ' · ' + ((d.desc && d.desc[v]) || '');
  }

  function buildRubric(container, dims, opts){
    var box = mk('div', 'selfscore' + (opts.cls ? ' ' + opts.cls : ''));
    var head = mk('div', 'ss-head', opts.headHtml + ' <span class="ss-sum">' + (opts.sumText || '未评') + '</span>');
    box.appendChild(head);
    var state = { vals: dims.map(function(){ return null; }), done: false, sum: 0 };
    dims.forEach(function(d, di){
      var dEl = mk('div', 'ss-dim');
      var btns = '';
      for(var v = 0; v <= d.max; v++) btns += '<button type="button" class="ss-b" data-v="' + v + '">' + v + '</button>';
      dEl.innerHTML = '<div class="ss-dim-head"><b>' + esc(d.name) + '</b><span class="ss-range">0–' + d.max + ' 分</span></div>' +
        (d.hint ? '<div class="ss-hint">' + esc(d.hint) + '</div>' : '') +
        '<div class="ss-btns">' + btns + '</div><div class="ss-desc"></div>';
      box.appendChild(dEl);
      var descEl = dEl.querySelector('.ss-desc');
      each(dEl.querySelectorAll('.ss-b'), function(btn){
        btn.addEventListener('click', function(){
          each(dEl.querySelectorAll('.ss-b'), function(b){ b.classList.remove('on'); });
          btn.classList.add('on');
          var v = +btn.dataset.v;
          descEl.textContent = dimScaleText(d, v);
          state.vals[di] = v;
          var sum = 0, done = true;
          state.vals.forEach(function(x){ if(x === null) done = false; else sum += x; });
          state.sum = sum; state.done = done;
          opts.onChange(state);
        });
      });
    });
    container.appendChild(box);
    return { box: box, state: state, stateRef: state, head: head, sumEl: head.querySelector('.ss-sum') };
  }

  /* ---------- 写作文本体检（仅作参考） ---------- */
  var CONNECTIVES = ['perché', 'poiché', 'quindi', 'perciò', 'dunque', 'allora', 'ma', 'però', 'tuttavia',
    'eppure', 'invece', 'mentre', 'quando', 'sebbene', 'nonostante', 'benché', 'affinché', 'così', 'anche',
    'inoltre', 'in più', 'poi', 'infatti', 'cioè', 'ad esempio', 'in particolare', 'soprattutto', 'infine',
    'in conclusione', 'in primo luogo', 'da un lato', "dall'altro", 'grazie a', 'secondo me', 'a mio parere'];
  function textCheckHTML(txt, minW, maxW){
    var t = String(txt || '').trim();
    if(!t) return '<div class="wcheck-t">📊 文本体检（不计分，仅作自评参考）</div><div class="wc-note">还没有填写回答——写完后这里会给出词数、句长、词汇多样性与衔接词参考。</div>';
    var words = t.split(/\s+/).map(function(w){ return w.replace(/^[^\p{L}']+|[^\p{L}']+$/gu, ''); }).filter(function(w){ return w.length > 0; });
    var wc = words.length;
    var sents = t.split(/[.!?…]+/).map(function(s){ return s.trim(); }).filter(function(s){ return s.length > 1; });
    var ns = sents.length || (wc ? 1 : 0);
    var avg = ns ? wc / ns : 0;
    var toks = words.map(function(w){ return w.toLowerCase().replace(/[^a-zàèéìíîòóùú]/g, ''); }).filter(Boolean);
    var uniq = {}; toks.forEach(function(w){ uniq[w] = 1; });
    var nUniq = Object.keys(uniq).length;
    var ttr = toks.length ? Math.round(nUniq / toks.length * 100) : 0;
    var low = ' ' + t.toLowerCase().replace(/\s+/g, ' ') + ' ';
    var used = CONNECTIVES.filter(function(c){ return low.indexOf(' ' + c + ' ') >= 0 || low.indexOf(' ' + c + ',') >= 0; });
    var chips = [];
    if(minW && maxW){
      var cls = 'ok', lab = '达标';
      if(wc < minW){ cls = wc < minW * 0.8 ? 'bad' : 'warn'; lab = '偏少，差 ' + (minW - wc) + ' 词'; }
      else if(wc > maxW){ cls = 'warn'; lab = '偏多 ' + (wc - maxW) + ' 词'; }
      chips.push('<span class="wc-chip ' + cls + '">词数 ' + wc + '（要求 ' + minW + '–' + maxW + '）· ' + lab + '</span>');
    } else {
      chips.push('<span class="wc-chip">词数 ' + wc + '</span>');
    }
    chips.push('<span class="wc-chip">句数 ' + ns + '</span>');
    chips.push('<span class="wc-chip' + (avg > 26 ? ' warn' : '') + '">平均句长 ' + f1(avg) + ' 词</span>');
    chips.push('<span class="wc-chip' + (ttr < 40 && wc >= 25 ? ' warn' : '') + '">词汇多样性 ' + ttr + '%（不重复词 ' + nUniq + '/' + toks.length + '）</span>');
    var html = '<div class="wcheck-t">📊 文本体检（不计分，仅作自评参考）</div><div class="wc-chips">' + chips.join('') + '</div>';
    html += '<div class="wc-note">衔接词：' + (used.length ? used.map(function(c){ return '<b>' + esc(c) + '</b>'; }).join('、') + '（共 ' + used.length + ' 个）'
      : '未检出常用衔接词，可适当使用 perché / però / quindi / inoltre / infine 等') + '</div>';
    return html;
  }

  function wordRange(stem){
    var m = /字数[：:]\s*(?:约\s*)?(\d+)\s*(?:[–\-—~]\s*(\d+))?/.exec(stem || '');
    if(!m) return [0, 0];
    if(m[2]) return [+m[1], +m[2]];
    var n = +m[1];
    return [Math.round(n * 0.9), Math.round(n * 1.1)];
  }

  function addWriteRubric(mod, el, tmax){
    var stemEl = el.querySelector('.q-stem');
    var rw = wordRange(stemEl ? stemEl.textContent : '');
    var minW = rw[0], maxW = rw[1];
    var ta = el.querySelector('textarea');
    var task = { el: el, max: tmax, rawMax: 10, done: false, raw: 0, score: 0 };
    var r = buildRubric(el, WRITE_DIMS, {
      headHtml: '🧑‍🏫 写作自评 · 本题满分 <b>' + f1(tmax) + '</b> 分',
      cls: '',
      sumText: '未评',
      onChange: function(st){
        task.done = st.done;
        task.raw = st.sum;
        task.score = st.done ? (st.sum / 10) * tmax : 0;
        r.sumEl.textContent = st.done ? ('自评 ' + st.sum + '/10 → 得 ' + f1(task.score) + ' 分') : '待评完 3 个维度';
        renderResult();
      }
    });
    var wc = mk('div', 'wcheck');
    r.box.insertBefore(wc, r.box.children[1] || null);
    function refresh(){ wc.innerHTML = textCheckHTML(ta ? ta.value : '', minW, maxW); }
    refresh();
    if(ta) ta.addEventListener('input', refresh);
    mod.tasks.push(task);
  }

  function addOralRubric(mod){
    var task = { el: null, max: mod.max, rawMax: 20, done: false, raw: 0, score: 0 };
    var r = buildRubric(mod.el, ORAL_DIMS, {
      headHtml: '🧑‍🏫 口语自评 · 按 4 个维度打分（满分 <b>' + f1(mod.max) + '</b> 分）',
      cls: 'ss-oral',
      sumText: '未评',
      onChange: function(st){
        task.done = st.done;
        task.raw = st.sum;
        task.score = st.done ? (st.sum / 20) * mod.max : 0;   /* 4 维各 0–5，合计 20 折算到模块满分 */
        r.sumEl.textContent = st.done ? ('自评 ' + st.sum + '/20 → 得 ' + f1(task.score) + ' 分') : '待评完 4 个维度';
        renderResult();
      }
    });
    mod.tasks.push(task);
  }

  /* ---------------- 模块汇总 ---------------- */
  function modScore(mod){
    if(mod.kind === 'obj'){
      if(!mod.units.length) return { score: 0, max: 0, ready: true, pending: 0, good: 0, total: 0, objGood: 0, objTotal: 0, selfGood: 0, selfTotal: 0, tasks: [] };
      var good = 0, pend = 0, selfGood = 0, selfTotal = 0, objGood = 0, objTotal = 0;
      mod.units.forEach(function(u){
        if(u.self){
          selfTotal++;
          if(u.ok === null) pend++;
          else if(u.ok){ good++; selfGood++; }
        } else {
          objTotal++;
          if(u.ok){ good++; objGood++; }
        }
      });
      return { score: mod.max * good / mod.units.length, max: mod.max, ready: pend === 0, pending: pend,
               good: good, total: mod.units.length, objGood: objGood, objTotal: objTotal, selfGood: selfGood, selfTotal: selfTotal, tasks: [] };
    }
    if(mod.tasks.length){
      var s = 0, undone = 0;
      mod.tasks.forEach(function(t){ if(t.done) s += t.score; else undone++; });
      return { score: s, max: mod.max, ready: undone === 0, pending: undone, good: 0, total: 0, tasks: mod.tasks };
    }
    return { score: 0, max: 0, ready: true, pending: 0, good: 0, total: 0, tasks: [] };
  }

  /* ---------------- 提交入口 ---------------- */
  function build(){
    var mods = [];
    each(document.querySelectorAll('section.module'), function(sec, mi){
      var h2 = sec.querySelector('h2');
      var ttl = h2 ? (h2.textContent || '').replace(/\s+/g, ' ').trim() : '';
      mods.push({ idx: mi, el: sec, name: modName(sec, mi), kind: modKind(sec), parts: [], units: [], tasks: [], missing: 0,
                  h2: h2, weight: weightOf(ttl), max: BASE_MOD });
    });
    /* 卷面标注权重时按权重折算（总分 100）；其余模块按剩余权重均分 */
    var known = 0, unk = [];
    mods.forEach(function(m){ if(m.weight > 0) known += m.weight; else unk.push(m); });
    if(known > 0 && known < 100 && unk.length){
      var rest = (100 - known) / unk.length;
      unk.forEach(function(m){ m.weight = rest; });
    }
    mods.forEach(function(m){
      m.max = m.weight > 0 ? m.weight : BASE_MOD;
      if(m.kind === 'obj'){
        scoreObjective(m.el, m);
      } else if(m.kind === 'write'){
        var ws = m.el.querySelectorAll('.q-subj[data-type="write"]');
        var tmax = ws.length ? m.max / ws.length : 0;
        each(ws, function(el){ addWriteRubric(m, el, tmax); });
      } else {
        addOralRubric(m);
      }
    });
    return mods;
  }

  function verifica(){
    if(STATE) return;
    var box = document.getElementById('result');
    try {
      STATE = { mods: build(), submitted: true };
      each(document.querySelectorAll('.q-subj .ref'), function(r){ r.hidden = false; });
      each(document.querySelectorAll('.q-oral .oral-ref'), function(r){ r.hidden = false; });
      each(document.querySelectorAll('details.otranscript'), function(d){ d.open = true; });
      each(STATE.mods, function(mod, i){
        if(mod.h2){
          var b = mk('span', 'mod-score');
          b.id = 'modscore-' + i;
          mod.h2.appendChild(b);
        }
      });
      initBoxEvents();
      renderResult();
      box.hidden = false;
      box.scrollIntoView({ behavior: 'smooth', block: 'start' });
      var bc = document.getElementById('btn-check'); if(bc) bc.hidden = true;
      var br = document.getElementById('btn-reset'); if(br) br.hidden = false;
    } catch (err) {
      box.hidden = false;
      box.innerHTML = '<div class="res-note">⚠️ 判分脚本出错：' + esc((err && err.message) || err) + '</div>';
      throw err;
    }
  }

  /* ---------------- 结果面板 ---------------- */
  function initBoxEvents(){
    var box = document.getElementById('result');
    if(!box || box.dataset.bound) return;
    box.dataset.bound = '1';
    box.addEventListener('click', function(e){
      var j = e.target && e.target.closest ? e.target.closest('.q-jump') : null;
      if(!j) return;
      e.preventDefault();
      var t = document.getElementById(j.dataset.target);
      if(t){
        t.scrollIntoView({ behavior: 'smooth', block: 'center' });
        t.classList.remove('flash');
        void t.offsetWidth;
        t.classList.add('flash');
      }
    });
  }

  function renderResult(){
    if(!STATE) return;
    var box = document.getElementById('result');
    var mods = STATE.mods;
    var totalMax = 0, totalScore = 0, pending = 0, missing = 0, anyMod = false;
    var objGood = 0, objTotal = 0, selfGood = 0, selfTotal = 0, writeS = 0, writeMax = 0, oralS = 0, oralMax = 0;
    var typeMap = { mc: ['单选', 0, 0], tf: ['判断', 0, 0], match: ['匹配 / 排序', 0, 0], cloze: ['完形填空（按空）', 0, 0], rewrite: ['改写 / 开放（自评）', 0, 0], open: ['改写 / 开放（自评）', 0, 0] };
    var typeOrder = ['mc', 'tf', 'match', 'cloze', 'rewrite'];
    var wrongItems = [];
    var modRows = '';
    var weighted = false;

    each(mods, function(mod, i){
      if(mod.weight > 0) weighted = true;
      var ms = modScore(mod);
      mod.last = ms;
      missing += mod.missing || 0;
      if(ms.max > 0){
        anyMod = true;
        totalMax += ms.max;
        totalScore += ms.score;
        if(!ms.ready) pending += ms.pending;
      }
      if(mod.kind === 'obj'){
        each(mod.units, function(u){
          var tm = typeMap[u.kind === 'open' ? 'rewrite' : u.kind];
          if(tm){
            tm[2]++;
            if(u.self){ if(u.ok === true) tm[1]++; }
            else if(u.ok) tm[1]++;
          }
          if(u.self){ selfTotal++; if(u.ok === true) selfGood++; }
          else {
            objTotal++; if(u.ok) objGood++;
            if(!u.ok) wrongItems.push(u);
          }
        });
      }
      if(mod.kind === 'write'){ writeS += ms.score; if(ms.max) writeMax += ms.max; }
      if(mod.kind === 'oral'){ oralS += ms.score; if(ms.max) oralMax += ms.max; }

      /* 模块标题徽标 */
      var badge = document.getElementById('modscore-' + i);
      if(badge){
        if(ms.max === 0){ badge.className = 'mod-score wait'; badge.textContent = '无题不计分'; }
        else if(!ms.ready){ badge.className = 'mod-score wait'; badge.textContent = '待自评 ' + f1(ms.score) + '/' + f1(ms.max); }
        else { badge.className = 'mod-score ' + (ms.score >= ms.max * PASSR - 1e-9 ? 'ok' : 'bad'); badge.textContent = '得分 ' + f1(ms.score) + ' / ' + f1(ms.max); }
      }

      /* 模块得分行 */
      if(ms.max > 0){
        var p = pct(ms.score, ms.max);
        var thr = f1(ms.max * PASSR);
        var status, barCls = '';
        if(!ms.ready){ status = '⏳ 待完成自评（未评部分暂按 0 分计）'; barCls = 'wait'; }
        else if(ms.score >= ms.max * PASSR - 1e-9){ status = '✅ 达标（≥ ' + thr + ' 分）'; }
        else { status = '❌ 未达标（需 ≥ ' + thr + ' 分）'; barCls = 'bad'; }
        var sub;
        if(mod.kind === 'obj'){
          sub = '客观 ' + ms.objGood + '/' + ms.objTotal + ' 题';
          if(ms.selfTotal) sub += ' · 自评 ' + ms.selfGood + '/' + ms.selfTotal;
          sub += ' · ' + status;
        } else if(mod.kind === 'write'){
          var doneT = ms.tasks.filter(function(t){ return t.done; }).length;
          sub = '写作自评 ' + doneT + '/' + ms.tasks.length + ' 题完成 · ' + status;
        } else {
          sub = '口语 4 维度自评 · ' + status;
        }
        modRows += '<div class="res-mod"><div class="rm-top"><span class="rm-name">' + esc(mod.name) + '</span><span class="rm-val">' + f1(ms.score) + ' / ' + f1(ms.max) + '</span></div>' +
          '<div class="rm-bar"><i class="' + barCls + '" style="width:' + Math.max(0, Math.min(100, p)) + '%"></i></div>' +
          '<div class="rm-sub">' + sub + '</div></div>';
      } else {
        modRows += '<div class="res-mod"><div class="rm-top"><span class="rm-name">' + esc(mod.name) + '</span><span class="rm-val">—</span></div>' +
          '<div class="rm-sub">该模块在当前题库中未拆分出题目，不计入总分</div></div>';
      }
    });

    var tp = totalMax ? Math.round(totalScore / totalMax * 100) : 0;
    var g = gradeOf(tp);
    var passOK = anyMod && totalScore >= totalMax * PASSR - 1e-9 &&
      mods.every(function(mod){ return !mod.last || mod.last.max === 0 || mod.last.score >= mod.last.max * PASSR - 1e-9; });
    var vCls, vTxt;
    if(!anyMod){ vCls = 'wait'; vTxt = '无可评分模块'; }
    else if(pending > 0){ vCls = 'wait'; vTxt = '⏳ 待完成自评（当前为暂估分）'; }
    else if(passOK){ vCls = 'ok'; vTxt = '✅ 达到通过参考线'; }
    else { vCls = 'bad'; vTxt = '❌ 未达通过参考线'; }

    var stats = [];
    if(objTotal) stats.push('<span class="rs"><b>客观题</b>' + objGood + '/' + objTotal + '（' + pct(objGood, objTotal) + '%）</span>');
    if(selfTotal) stats.push('<span class="rs"><b>改写自评</b>' + selfGood + '/' + selfTotal + '</span>');
    if(writeMax) stats.push('<span class="rs"><b>写作自评</b>' + f1(writeS) + '/' + f1(writeMax) + '</span>');
    if(oralMax) stats.push('<span class="rs"><b>口语自评</b>' + f1(oralS) + '/' + f1(oralMax) + '</span>');

    var typeChips = [];
    each(typeOrder, function(k){
      var tm = typeMap[k];
      if(tm[2]) typeChips.push('<span class="rt">' + tm[0] + ' ' + tm[1] + '/' + tm[2] + ' · ' + pct(tm[1], tm[2]) + '%</span>');
    });

    var ptRows = '';
    each(mods, function(mod){
      if(mod.kind !== 'obj' || !mod.last || !mod.last.total) return;
      each(mod.parts, function(p){
        if(!p.total) return;
        var pScore = mod.max * p.correct / mod.last.total;
        var pMax = mod.max * p.total / mod.last.total;
        ptRows += '<tr><td>' + esc(mod.name) + '</td><td>' + esc(p.name) + '</td><td class="num">' + p.correct + '/' + p.total + '</td><td class="num">' + pct(p.correct, p.total) + '%</td><td class="num">' + f1(pScore) + ' / ' + f1(pMax) + '</td></tr>';
      });
    });

    var wrongHtml = '';
    if(wrongItems.length){
      wrongHtml = '<details class="res-box"><summary>❌ 错题回顾（' + wrongItems.length + ' 处）</summary><ol class="res-wrong">' +
        wrongItems.map(function(u){
          var tag = u.kind === 'cloze' ? '完形填空' : (u.kind === 'tf' ? '判断' : (u.kind === 'match' ? '匹配 / 排序' : '单选'));
          var label = (u.num ? '第 ' + u.num + ' 题' : '题目') + ' · ' + tag;
          return '<li><span class="wq">' + esc(label) + '</span> ｜ ' + (u.user ? '你的答案：<span class="wu">' + esc(u.user) + '</span>' : '未作答') +
            ' ｜ 正确答案：<span class="wc">' + esc(u.corr) + '</span> <a href="javascript:void(0)" class="q-jump" data-target="' + u.item.id + '">↩ 查看</a></li>';
        }).join('') + '</ol></details>';
    }

    var rule = weighted ? '各模块按卷面「权重」折算（总分 100）' : '每模块满分 20';
    var html = '';
    html += '<div class="res-head"><div class="res-total">总分 <b>' + f1(totalScore) + '</b> / ' + f1(totalMax) + '</div>' +
            '<div class="res-grade" style="background:' + g[1] + '">' + g[0] + '</div></div>';
    html += '<div style="text-align:center"><span class="res-verdict ' + vCls + '">' + vTxt + '</span></div>';
    html += '<div class="res-sub">' + (totalMax ? '百分制折算 ' + tp + ' / 100 · ' : '') + rule + '；单模块得分率 ≥ ' + Math.round(PASSR * 100) + '% 且总分 ≥ ' + Math.round(PASSR * 100) + '% 为通过参考线（以官方最新说明为准）</div>';
    if(pending > 0) html += '<div class="res-pending">⏳ 还有 <b>' + pending + '</b> 项主观题未自评 / 未评完，当前总分按 0 分暂估。请回到对应题目完成自评，模块得分与总分将实时更新。</div>';
    html += '<div class="res-mods">' + modRows + '</div>';
    if(stats.length) html += '<div class="res-stats">' + stats.join('') + '</div>';
    if(typeChips.length) html += '<div class="res-types">' + typeChips.join('') + '</div>';
    if(ptRows) html += '<details class="res-box"><summary>📑 分部得分明细</summary><table class="res-tbl"><thead><tr><th>模块</th><th>分部 / 题组</th><th class="num">答对</th><th class="num">正确率</th><th class="num">折算分</th></tr></thead><tbody>' + ptRows + '</tbody></table></details>';
    if(wrongHtml) html += wrongHtml;
    html += '<div class="res-note"><b>计分说明：</b>客观题（单选 / 判断 / 匹配）每题计 1 单位，完形填空按「空」计分，改写 / 开放题对照参考答案自评后计入所在模块；模块得分 = 模块满分 × 答对单位 ÷ 总单位（卷面标注权重时满分按权重，否则为 20）。写作按 3 个维度自评（内容 0–4、语法词汇 0–3、连贯语域 0–3）折算；口语按 4 个维度自评（各 0–5，合计 20）。' +
            (missing ? ' 注：有 ' + missing + ' 题题库仅提供参考答案文本、未给出逐题答案，未计入统计。' : '') + '</div>';
    html += '<div class="res-actions"><button type="button" class="res-copy" id="btn-copy">📋 复制成绩单</button></div>';
    box.innerHTML = html;
    var cp = document.getElementById('btn-copy');
    if(cp) cp.addEventListener('click', function(){ copyReport(cp); });
  }

  function copyReport(btn){
    if(!STATE) return;
    var lines = [document.title + ' — 成绩单'];
    var totalMax = 0, totalScore = 0, pending = 0;
    each(STATE.mods, function(mod){
      var ms = mod.last || modScore(mod);
      if(ms.max > 0){
        totalMax += ms.max; totalScore += ms.score;
        if(!ms.ready) pending += ms.pending;
        lines.push((ms.ready ? '✓' : '…') + ' ' + mod.name + '：' + f1(ms.score) + '/' + f1(ms.max));
      } else {
        lines.push('- ' + mod.name + '：未计分');
      }
    });
    lines.push('总分：' + f1(totalScore) + '/' + f1(totalMax) + '（' + Math.round(totalScore / (totalMax || 1) * 100) + '%）' + (pending ? '，尚有 ' + pending + ' 项主观题未自评' : ''));
    var txt = lines.join('\n');
    function done(ok){
      if(!btn) return;
      var old = btn.textContent;
      btn.textContent = ok ? '✅ 已复制' : '⚠️ 复制失败';
      setTimeout(function(){ btn.textContent = old; }, 1600);
    }
    if(navigator.clipboard && navigator.clipboard.writeText){
      navigator.clipboard.writeText(txt).then(function(){ done(true); }, function(){ done(fallbackCopy(txt)); });
    } else {
      done(fallbackCopy(txt));
    }
  }
  function fallbackCopy(txt){
    try {
      var ta = document.createElement('textarea');
      ta.value = txt; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      var ok = document.execCommand('copy');
      document.body.removeChild(ta);
      return ok;
    } catch(e){ return false; }
  }

  return { verifica: verifica, modScore: modScore, _state: function(){ return STATE; } };
})();

function verifica(){ CELI.verifica(); }
function resetta(){ location.reload(); }
/* 单一播放：播放任意音频时暂停其他音频，避免重叠 */
document.addEventListener('play', function(e){
  if(e.target && e.target.tagName === 'AUDIO'){
    document.querySelectorAll('audio').forEach(function(a){ if(a !== e.target) a.pause(); });
  }
}, true);
