/* ============================================================
   学习工具层（CILS / CELI 通用；源文件 _src_cils/study_tools.js）
   1) 作答自动保存 / 刷新后恢复（localStorage，按页面路径隔离）
   2) 吸顶模块导航：模块 chips + 阅读进度条 + 回到顶部
   3) 听力音频倍速（0.75×–1.5×）与 ±5 秒快进 / 快退
   ============================================================ */
(function(){
  'use strict';
  if (window.__itaStudy) return;
  window.__itaStudy = true;

  var LS = null;
  try { window.localStorage.setItem('__ita_t', '1'); window.localStorage.removeItem('__ita_t'); LS = window.localStorage; } catch(e){ LS = null; }

  var PAGE_KEY = 'itaExam:v1:' + location.pathname;
  var RATE_KEY = 'itaExam:rate';
  var RATES = [0.75, 1, 1.25, 1.5];

  function esc(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function $all(sel, root){ return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function clamp(v, a, b){ return v < a ? a : (v > b ? b : v); }

  /* ================= 1. 作答保存 / 恢复 ================= */
  var ctrls = [];

  function collect(){
    ctrls = [];
    $all('main input, main select, main textarea').forEach(function(el){
      var tag = el.tagName, type = (el.type || '').toLowerCase();
      if (tag === 'INPUT' && (type === 'button' || type === 'submit' || type === 'reset' || type === 'hidden' || type === 'image' || type === 'file')) return;
      if (el.closest && el.closest('#result')) return;
      ctrls.push(el);
    });
  }

  function snapshot(){
    var out = [];
    for (var i = 0; i < ctrls.length; i++){
      var el = ctrls[i];
      if (el.tagName === 'SELECT') out.push(el.selectedIndex);
      else if (el.type === 'radio' || el.type === 'checkbox') out.push(el.checked ? 1 : 0);
      else out.push(el.value);
    }
    return out;
  }

  var saveTimer = 0, noSave = false;
  function save(){
    if (noSave || !LS || !ctrls.length) return;
    try { LS.setItem(PAGE_KEY, JSON.stringify({ v: snapshot(), t: Date.now() })); } catch(e){}
  }
  function saveSoon(){
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer = setTimeout(function(){ saveTimer = 0; save(); flashStat(); }, 260);
  }
  function clearSaved(){
    noSave = true;
    if (saveTimer){ clearTimeout(saveTimer); saveTimer = 0; }
    if (!LS) return;
    try { LS.removeItem(PAGE_KEY); } catch(e){}
  }

  function restore(){
    if (!LS) return 0;
    var raw = null, data = null;
    try { raw = LS.getItem(PAGE_KEY); } catch(e){ return 0; }
    if (!raw) return 0;
    try { data = JSON.parse(raw); } catch(e){ return 0; }
    if (!data || !data.v || data.v.length !== ctrls.length) return 0;
    var n = 0;
    for (var i = 0; i < ctrls.length; i++){
      var el = ctrls[i], v = data.v[i];
      if (el.tagName === 'SELECT'){
        if (typeof v === 'number' && v >= 0 && v < el.options.length){ el.selectedIndex = v; if (v > 0) n++; }
      } else if (el.type === 'radio'){
        if (v === 1){ el.checked = true; n++; }
      } else if (el.type === 'checkbox'){
        el.checked = !!v; if (v) n++;
      } else if (typeof v === 'string' && v !== ''){
        if (el.value !== v) el.value = v;
        n++;
      }
    }
    return n;
  }

  /* 重做按钮：清空存档后再刷新（覆盖页面脚本里的 resetta） */
  function hookReset(){
    window.resetta = function(){ clearSaved(); location.reload(); };
  }

  /* ================= 提示条 / 状态 ================= */
  var toastEl = null, toastTimer = 0;
  function toast(html, ms){
    if (!toastEl){
      toastEl = document.createElement('div');
      toastEl.id = 'st-toast';
      toastEl.className = 'st-toast';
      toastEl.setAttribute('role', 'status');
      document.body.appendChild(toastEl);
    }
    toastEl.innerHTML = html;
    requestAnimationFrame(function(){ toastEl.classList.add('on'); });
    if (toastTimer) clearTimeout(toastTimer);
    if (ms) toastTimer = setTimeout(function(){ toastEl.classList.remove('on'); }, ms);
  }

  var statEl = null, statTimer = 0;
  function flashStat(){
    if (!statEl) return;
    statEl.textContent = '✓ 已保存';
    statEl.classList.add('on');
    if (statTimer) clearTimeout(statTimer);
    statTimer = setTimeout(function(){ statEl.classList.remove('on'); }, 1500);
  }

  /* ================= 2. 吸顶模块导航 ================= */
  var nav = null, chipEls = [], secs = [], progI = null, curIdx = -1;

  function chipLabel(h2){
    var t = (h2 ? (h2.textContent || '') : '').replace(/\s+/g, ' ').trim();
    var num = '';
    var m = /^(\d+)\s*[.、．]\s*/.exec(t);
    if (m){ num = m[1]; t = t.slice(m[0].length); }
    var zh = /（([^（）]+)）\s*$/.exec(t);
    var lab = zh ? zh[1] : t;
    if (zh) lab = lab.split(/[，,、]/)[0];
    lab = lab.replace(/\s+/g, ' ').trim();
    if (!lab) lab = t || '模块';
    if (lab.length > 12) lab = lab.slice(0, 11) + '…';
    return { num: num, lab: lab };
  }

  function revealChip(chip){
    var chips = document.getElementById('st-chips');
    if (!chips) return;
    var l = chip.offsetLeft, r = l + chip.offsetWidth, sl = chips.scrollLeft, w = chips.clientWidth;
    if (l < sl + 6) chips.scrollLeft = Math.max(0, l - 6);
    else if (r > sl + w - 6) chips.scrollLeft = r - w + 6;
  }

  function buildNav(){
    secs = $all('section.module');
    if (!secs.length) return;

    nav = document.createElement('nav');
    nav.id = 'st-nav';
    nav.className = 'st-nav';
    nav.setAttribute('aria-label', '模块导航');

    var inner = document.createElement('div');
    inner.className = 'st-nav-in';

    var chips = document.createElement('div');
    chips.className = 'st-chips';
    chips.id = 'st-chips';

    secs.forEach(function(sec, i){
      var h2 = sec.querySelector('h2');
      var lb = chipLabel(h2);
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'st-chip';
      b.innerHTML = (lb.num ? '<b>' + esc(lb.num) + '</b>' : '') + '<span>' + esc(lb.lab) + '</span>';
      b.addEventListener('click', function(){ goTo(i); });
      chips.appendChild(b);
      chipEls.push(b);
    });

    statEl = document.createElement('span');
    statEl.className = 'st-stat';
    statEl.id = 'st-stat';

    var up = document.createElement('button');
    up.type = 'button';
    up.className = 'st-up';
    up.id = 'st-up';
    up.title = '回到顶部';
    up.setAttribute('aria-label', '回到顶部');
    up.textContent = '↑';
    up.addEventListener('click', function(){ smoothTo(0); });

    inner.appendChild(chips);
    inner.appendChild(statEl);
    inner.appendChild(up);

    var prog = document.createElement('div');
    prog.className = 'st-prog';
    progI = document.createElement('i');
    prog.appendChild(progI);

    nav.appendChild(inner);
    nav.appendChild(prog);
    document.body.appendChild(nav);

    bindScroll();
  }

  function smoothTo(y){
    y = Math.max(0, Math.round(y));
    try { window.scrollTo({ top: y, behavior: 'smooth' }); } catch(e){ window.scrollTo(0, y); }
  }

  function goTo(i){
    var el = secs[i];
    if (!el) return;
    var off = (nav ? nav.offsetHeight : 0) + 12;
    var top = el.getBoundingClientRect().top + (window.pageYOffset || document.documentElement.scrollTop) - off;
    smoothTo(top);
  }

  function showAt(){
    var h = document.querySelector('header.top') || document.querySelector('header');
    if (!h) return 110;
    return Math.max(64, Math.round(h.offsetHeight * 0.62));
  }

  function update(){
    if (!nav) return;
    var y = window.pageYOffset || document.documentElement.scrollTop || 0;
    if (y > showAt()) nav.classList.add('on'); else nav.classList.remove('on');

    var dh = document.documentElement.scrollHeight - window.innerHeight;
    progI.style.width = (dh > 0 ? clamp(y / dh * 100, 0, 100) : 0).toFixed(1) + '%';

    var probe = (nav.offsetHeight || 46) + 16;
    var idx = 0;
    for (var k = 0; k < secs.length; k++){
      if (secs[k].getBoundingClientRect().top <= probe) idx = k; else break;
    }
    if (idx !== curIdx){
      curIdx = idx;
      for (var j = 0; j < chipEls.length; j++){
        if (j === idx) chipEls[j].classList.add('on'); else chipEls[j].classList.remove('on');
      }
      if (chipEls[idx]) revealChip(chipEls[idx]);
      if (chipEls[idx]) chipEls[idx].setAttribute('aria-current', 'true');
      for (var j2 = 0; j2 < chipEls.length; j2++){ if (j2 !== idx) chipEls[j2].removeAttribute('aria-current'); }
    }
  }

  function bindScroll(){
    var ticking = false;
    window.addEventListener('scroll', function(){
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(function(){ ticking = false; update(); });
    }, { passive: true });
    window.addEventListener('resize', update);
    update();
  }

  /* ================= 3. 听力音频倍速 ================= */
  var RATE = 1;

  function loadRate(){
    if (!LS) return;
    var r = parseFloat(LS.getItem(RATE_KEY));
    if (r >= 0.5 && r <= 2) RATE = r;
  }
  function saveRate(){
    if (!LS) return;
    try { LS.setItem(RATE_KEY, String(RATE)); } catch(e){}
  }
  function applyRate(au){
    try { au.defaultPlaybackRate = RATE; au.playbackRate = RATE; } catch(e){}
  }
  function applyAll(){
    $all('audio').forEach(applyRate);
    $all('.st-audio .st-ab[data-rate]').forEach(function(b){
      if (parseFloat(b.dataset.rate) === RATE) b.classList.add('on'); else b.classList.remove('on');
    });
  }
  function setRate(r){
    RATE = r; saveRate(); applyAll();
  }
  function seek(au, d){
    var t = (au.currentTime || 0) + d;
    if (t < 0) t = 0;
    var dur = au.duration;
    if (isFinite(dur) && dur > 0 && t > dur) t = dur;
    try { au.currentTime = t; } catch(e){}
  }

  function initAudio(){
    $all('audio').forEach(function(au){
      if (au.getAttribute('data-st') === '1') return;
      au.setAttribute('data-st', '1');
      var bar = document.createElement('div');
      bar.className = 'st-audio';
      var h = '';
      RATES.forEach(function(r){
        h += '<button type="button" class="st-ab' + (r === RATE ? ' on' : '') + '" data-rate="' + r + '" aria-label="倍速 ' + r + '">' + (r === 1 ? '1×' : r + '×') + '</button>';
      });
      h += '<span class="st-audio-sep"></span>';
      h += '<button type="button" class="st-ab" data-seek="-5" title="后退 5 秒" aria-label="后退 5 秒">−5s</button>';
      h += '<button type="button" class="st-ab" data-seek="5" title="前进 5 秒" aria-label="前进 5 秒">+5s</button>';
      bar.innerHTML = h;
      au.parentNode.insertBefore(bar, au.nextSibling);
      bar.addEventListener('click', function(e){
        var b = e.target && e.target.closest ? e.target.closest('button') : null;
        if (!b) return;
        if (b.dataset.rate){ setRate(parseFloat(b.dataset.rate)); }
        else if (b.dataset.seek){ seek(au, parseFloat(b.dataset.seek)); }
      });
      au.addEventListener('play', function(){ applyRate(au); });
      au.addEventListener('loadedmetadata', function(){ applyRate(au); });
    });
    applyAll();
  }

  /* ================= 启动 ================= */
  function init(){
    collect();
    hookReset();
    loadRate();
    initAudio();
    buildNav();

    document.addEventListener('input', saveSoon, true);
    document.addEventListener('change', saveSoon, true);
    window.addEventListener('pagehide', save);
    window.addEventListener('beforeunload', save);

    var n = restore();
    if (n > 0){
      toast('<span>💾 已恢复上次作答（' + n + ' 处）</span><button type="button" id="st-clear">清空重做</button>', 9000);
      var cb = document.getElementById('st-clear');
      if (cb) cb.addEventListener('click', function(){ clearSaved(); location.reload(); });
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
