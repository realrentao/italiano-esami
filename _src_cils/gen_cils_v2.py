# -*- coding: utf-8 -*-
"""CILS 模拟题库生成器 v2 —— 参考 CELI 版式与交互功能重写。

读取 _src_cils/cils_v{1..5}.md，输出 CILS/CILS.html、CILS/CILS_VolN_esami/index.html 与 A1–C2 页面。
- 清洗源文件中的 HTML 实体 / 粘连换行 / markdown 残留
- 统一按 CELI 组件渲染：模块说明气泡、🎧 音频块（原文折叠）、可交互题目、自动判分、写作/口语参考答案
- 音频复用已有 mp3（按文本哈希/模糊匹配 audio_index.json），不会重新合成
用法：python gen_cils_v2.py [卷号|all] [out_dir]
"""
import re, os, sys, json, html, hashlib, difflib

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
OUT_BASE = os.environ.get('CILS_OUT') or os.path.join(REPO, 'CILS')
SRC_DIR = HERE
sys.path.insert(0, HERE)
import gen_cils_legacy as L

LEVEL_ORDER = ['A1', 'A2', 'B1', 'B2', 'C1', 'C2']
LEVEL_NAMES = {'A1': 'CILS Standard', 'A2': 'CILS', 'B1': 'CILS UNO',
               'B2': 'CILS DUE', 'C1': 'CILS TRE', 'C2': 'CILS QUATTRO'}
MOD_KEYS = ['Ascolto', 'Lettura', 'Analisi', 'Scritta', 'Orale']
MOD_ZH = {'Ascolto': '听力', 'Lettura': '阅读', 'Analisi': '语法分析', 'Scritta': '写作', 'Orale': '口语'}
SEP = ('***', '---', '___', '* * *', '- - -')
CIRC = '①②③④⑤'

_audio_index = json.load(open(os.path.join(HERE, 'audio_index.json'), encoding='utf-8'))


def esc(s):
    return html.escape(str(s), quote=True)


def has_cjk(s):
    return any('\u4e00' <= ch <= '\u9fff' for ch in s)


# =====================================================================
# 1. 源文本清洗
# =====================================================================
def normalize_md(text):
    t = text.replace('\r\n', '\n')
    # 被替换成 HTML 实体的换行：**&#x4C; / _&#x44;
    t = re.sub(r'(\*\*|_)(?=&#x[0-9A-Fa-f]+;)', r'\1\n', t)
    t = html.unescape(t)
    t = t.replace('\u00a0', ' ')
    t = re.sub(r'\\([_.()\[\]!*#])', r'\1', t)
    # 行首下划线斜体标题  _Title_rest
    out = []
    for ln in t.split('\n'):
        s = ln.strip()
        m = re.match(r'^_([^_\n]+)_\s*(.*)$', s)
        if m and '___' not in ln:
            title, rest = m.group(1).strip(), m.group(2).strip()
            if re.match(r'^[DT]\d+\.?$', title):
                s = (title + (' ' + rest if rest else '')).strip()
            elif len(title) < 80 and rest and rest[:1] not in '：:，,。；;':
                out.append('**%s**' % title)
                out.append(rest)
                continue
            else:
                s = '**%s**' % title + (' ' + rest if rest else '')
        # 去掉行尾多余的 "→ ______"
        s = re.sub(r'\s*→\s*_{2,}\s*$', '', s)
        out.append(s)
    t = '\n'.join(out)
    # 粗体紧跟正文：**标题**正文
    t = re.sub(r'(\*\*[^*\n]+\*\*)(?=[A-Za-zÀ-ÿ0-9\u4e00-\u9fff])', r'\1\n', t)
    return t


def strip_md(s):
    s = re.sub(r'^[#>\s]+', '', str(s))
    s = re.sub(r'\*\*(.+?)\*\*', r'\1', s)
    s = re.sub(r'`([^`]+)`', r'\1', s)
    s = re.sub(r'(?<![\w])_([^_\n]+)_(?![\w])', r'\1', s)
    return s.replace('**', '').strip()


TABLE_SEP_RE = re.compile(r'^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$')


def md_text(s):
    """纯文本清洗（用于 <pre> 原文 / 表格 / mnote 等不走 inline() 的地方）：
    去掉行内粗体、斜体下划线、反引号、markdown 表格分隔行，表格行转成 " | " 可读文本。"""
    out = []
    for ln in str(s).split('\n'):
        t = ln.rstrip()
        if TABLE_SEP_RE.match(t):
            continue
        t = re.sub(r'\*\*(.+?)\*\*', r'\1', t)
        t = re.sub(r'(?<![\w*])_([^_\n]+)_(?![\w*])', r'\1', t)
        t = t.replace('**', '').replace('`', '')
        if t.strip().startswith('|') and t.strip().endswith('|') and t.count('|') >= 2:
            cells = [c.strip() for c in t.strip().strip('|').split('|')]
            t = '  ｜  '.join(c for c in cells if c != '')
        out.append(t)
    return '\n'.join(out).strip('\n')


def inline(s):
    """行内 markdown → 安全 HTML（<b>/<code>），去掉残留的斜体下划线与表格分隔行。"""
    s = str(s).strip()
    if TABLE_SEP_RE.match(s):
        return ''
    s = esc(s)
    s = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', s)
    s = re.sub(r'(?<![\w*])_([^_\n]{1,90})_(?![\w*])', r'\1', s)
    s = re.sub(r'`([^`]+)`', r'<code>\1</code>', s)
    return s.replace('**', '').replace('\n', '<br>')


def clean_html_fragment(h):
    """对最终正文 HTML 的文本节点做一次残留清理（标签与属性不动）。"""
    parts = re.split(r'(<[^>]+>)', h)
    for k, p in enumerate(parts):
        if p.startswith('<'):
            continue
        t = re.sub(r'\*\*(.+?)\*\*', r'\1', p)
        t = re.sub(r'(?<![\w*])_([^_\n]{1,90})_(?![\w*])', r'\1', t)
        t = t.replace('**', '')
        t = re.sub(r'(?m)^#{2,4}\s*', '', t)
        parts[k] = t
    return ''.join(parts)


# =====================================================================
# 2. 卷 / 等级 / 模块切分
# =====================================================================
def parse_volume_meta(text):
    mt = re.search(r'^#\s*(.+)$', text, flags=re.M)
    title_full = mt.group(1).strip() if mt else 'CILS'
    vn = re.search(r'第(\d+)卷', title_full)
    vol_num = int(vn.group(1)) if vn else 1
    theme_zh = theme_it = ''
    bar = title_full.split('｜')
    if len(bar) > 1:
        theme_zh = re.sub(r'^主题[:：]\s*', '', bar[1].strip())
    mz = re.match(r'^(.+?)（([^（）]+)）\s*$', theme_zh)
    if mz:
        theme_zh, theme_it = mz.group(1).strip(), mz.group(2).strip()
    return vol_num, title_full, theme_zh, theme_it


def extract_sub_map(text):
    sub = {}

    def put(code, rest):
        rest = rest.strip()
        zh = ''
        mz = re.search(r'[（(]([^（）()]*)[）)]\s*$', rest)
        if mz and has_cjk(mz.group(1)):
            zh = mz.group(1).strip()
            rest = rest[:mz.start()].strip()
        if rest:
            sub[code] = (rest, zh)

    for m in re.finditer(r'^\s*(?:>\s*)?[\*\-]\s*\*\*(A[12]|B[12]|C[12])(?:（[^）]*）)?\*\*\s*[:：—–-]\s*(.+)$', text, re.M):
        put(m.group(1), m.group(2))
    for m in re.finditer(r'^\s*>\s*\*\s*(A[12]|B[12]|C[12])\s*[:：]\s*(.+)$', text, re.M):
        put(m.group(1), m.group(2))
    return sub


LEVEL_RE = re.compile(r'^#{1,2}\s*(A1|A2|B1|B2|C1|C2)\b[^\n]*$', re.M)


def split_levels(text):
    ms = list(LEVEL_RE.finditer(text))
    out = {}
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
        out[m.group(1)] = (m.group(0), text[m.end():end])
    return out


def parse_level_header(line, code, sub_map):
    name = LEVEL_NAMES[code]
    m = re.search(r'（([^）]+)）', line)
    if m and 'CILS' in m.group(1):
        name = m.group(1).strip()
    sub_it, sub_zh = sub_map.get(code, ('', ''))
    if not sub_it:
        mm = re.search(r'(?:子主题|主题)\s*[:：]\s*(.+)$', line)
        if mm:
            txt = re.sub(r'^[—–\-]\s*', '', mm.group(1)).strip()
            mz = re.search(r'[（(]([^（）()]*)[）)]\s*$', txt)
            if mz and has_cjk(mz.group(1)):
                sub_zh = mz.group(1).strip()
                txt = txt[:mz.start()].strip()
            sub_it = txt
        else:
            mm2 = re.search(r'[—–]\s*(.+)$', line)
            if mm2 and 'CILS' not in mm2.group(1):
                sub_it = mm2.group(1).strip()
    return name, sub_it, sub_zh


# =====================================================================
# 3. 答案区解析
# =====================================================================
def mod_from_label(label):
    lb = label.strip()
    if lb.startswith('Ascolto'):
        return ['Ascolto']
    if lb.startswith('Lettura'):
        return ['Lettura']
    if lb.startswith('Analisi'):
        return ['Analisi']
    if lb.startswith('Scrit') or lb.startswith('写作'):
        return ['Scritta']
    if lb.startswith('Orale') or lb.startswith('口语'):
        return ['Orale']
    if '/' in lb and ('Ascolto' in lb or 'Lettura' in lb):
        return [x for x in ('Ascolto', 'Lettura') if x in lb]
    return []


PAIR_HEAD = re.compile(r'(\d{1,3})\s*[\.\-:：、)）]\s*')
VALUE_RE = re.compile(r'(.+?)(?=\s{2,}|\s*[,;；，、|]|\s+\d{1,3}\s*[\.\-:：、)）]|\s*[（(]|\s*$)')


def norm_val(v, upper_letter=True):
    v = v.strip().strip('。.;,，；、')
    v = v.strip('*')
    if not v:
        return ''
    low = v.lower()
    if upper_letter and low in ('vero', 'v'):
        return 'V'
    if upper_letter and low in ('falso', 'f'):
        return 'F'
    if re.fullmatch(r'[A-Da-d]', v):
        return v.upper() if upper_letter else v
    return v


def extract_pairs(text, bucket, upper_letter=True):
    pos = 0
    while True:
        m = PAIR_HEAD.search(text, pos)
        if not m:
            break
        if m.start() > 0 and re.match(r'[\w]', text[m.start() - 1]):
            pos = m.end()
            continue
        vm = VALUE_RE.match(text, m.end())
        if not vm:
            pos = m.end()
            continue
        val = norm_val(vm.group(1), upper_letter)
        if val and not re.match(r'^\d+$', val):
            num = int(m.group(1))
            if num not in bucket:
                bucket[num] = val
        pos = max(vm.end(), m.end())


def scan_answers(content, bucket, upper_letter=True):
    """把一段答案文本按子部分（P1.. / Prova N / ①..）拆开写入 bucket[sub]={num: val}。"""
    sub = None
    for raw in content.split('\n'):
        ln = raw.strip()
        if not ln or ln in SEP:
            continue
        ln = re.sub(r'^\*\s+', '', ln)
        ln = re.sub(r'\*{0,2}(?:P([1-5])|Prova\s*([1-5]))\*{0,2}\s*[:：]',
                    lambda m: '\x00P' + (m.group(1) or m.group(2)) + '\x00', ln)
        for c in CIRC:
            ln = ln.replace(c, '\x00P%d\x00' % (CIRC.index(c) + 1))
        parts = ln.split('\x00')
        for k, seg in enumerate(parts):
            if k % 2 == 1:
                sub = seg
            elif seg.strip():
                extract_pairs(seg, bucket.setdefault(sub, {}), upper_letter)


def parse_answers(key_text):
    """答案区解析：返回 {mod: {subpart(None/P1..): {num: val}}}。"""
    ans = {m: {} for m in MOD_KEYS}
    cur_mods = []
    for raw in key_text.split('\n'):
        s = raw.strip()
        if not s or s in SEP:
            continue
        lm = re.match(r'^(?:[\*\-]\s+)?\*\*(.+?)\*\*\s*[:：]?\s*(.*)$', s)
        if lm and not s.startswith('>'):
            label = lm.group(1)
            mods = mod_from_label(label)
            cur_mods = mods
            rest = lm.group(2).strip()
            lm_sub = re.search(r'P([1-5])\b|Prova\s*([1-5])|([%s])' % CIRC, label)
            sub0 = None
            if lm_sub:
                if lm_sub.group(1) or lm_sub.group(2):
                    sub0 = 'P' + (lm_sub.group(1) or lm_sub.group(2))
                else:
                    sub0 = 'P%d' % (CIRC.index(lm_sub.group(3)) + 1)
            if mods and rest:
                for md in mods:
                    scan_answers((sub0 + ': ' + rest) if sub0 else rest, ans[md], upper_letter=(md != 'Analisi'))
            continue
        if cur_mods:
            for md in cur_mods:
                scan_answers(s, ans[md], upper_letter=(md != 'Analisi'))
    return ans


def _sub_order(k):
    m = re.match(r'P(\d+)', k or '')
    return int(m.group(1)) if m else 99


class Lookup:
    def __init__(self, ans_mod):
        self.ans = ans_mod or {}
        self.bucket = self.ans

    def subs(self):
        return sorted([k for k in self.ans if k], key=_sub_order)

    def __call__(self, num, sub=None):
        a = self.ans
        # 1 直接子部分
        if sub and num in a.get(sub, {}):
            return a[sub][num]
        if num in a.get(None, {}):
            return a[None][num]
        subs = self.subs()
        # 2 编号在整个模块内连续（各子部分题号不重起）：直接在其他子部分找
        for p in subs:
            if p != sub and num in a.get(p, {}):
                return a[p][num]
        # 2b 指定子部分但编号跨部连续：扣除前面子部分题量
        if sub and sub in a:
            off = sum(len(a[p]) for p in subs if _sub_order(p) < _sub_order(sub))
            if off and (num - off) in a[sub]:
                return a[sub][num - off]
        # 3 未知子部分：按累计题量定位（连续编号）
        c = 0
        for p in subs:
            if num - c in a[p]:
                return a[p][num - c]
            c += len(a[p])
        return None


def make_lookup(ans_mod):
    return Lookup(ans_mod)


# =====================================================================
# 4. 题目解析与渲染
# =====================================================================
QNUM = re.compile(r'^(\d{1,3})\s*[\.、\)）]\s*(.*)$')
OPT_MARK = re.compile(r'(?<![\wÀ-ÿ])([A-Da-d])\s*[\)\.．、:：]\s*')
BLANK_RE = re.compile(r'_{2,}\s*(?:\(([^)]*)\))?')
TF_MARK_RE = re.compile(r'[（(]\s*Vero\s*[/／]\s*Falso\s*[）)]|[（(]\s*V\s*[/／]\s*F\s*[）)]')
TF_CHECK_RE = re.compile(r'☐\s*Vero\s*☐\s*Falso|□\s*Vero\s*□\s*Falso')


def split_options(s):
    """返回 (stem, [(letter, text), ...]) 或 None。
    在行内找出最长的「A, B, C...」连续选项段（容忍题干里出现的 "D:" 等干扰标记）。"""
    marks = list(OPT_MARK.finditer(s))
    if len(marks) < 2:
        return None
    best = []
    for k0, m0 in enumerate(marks):
        if m0.group(1).upper() != 'A':
            continue
        seq = [m0]
        exp = ord('B')
        for m in marks[k0 + 1:]:
            if ord(m.group(1).upper()) == exp:
                seq.append(m)
                exp += 1
        if len(seq) > len(best):
            best = seq
    if len(best) < 2:
        return None
    seq = best
    opts = []
    for k, m in enumerate(seq):
        end = seq[k + 1].start() if k + 1 < len(seq) else len(s)
        txt = s[m.end():end].strip()
        if txt[-1:] in ')）' and (txt.count(')') + txt.count('）')) > (txt.count('(') + txt.count('（')):
            txt = re.sub(r'[）)]\s*$', '', txt).strip()
        txt = txt.strip('　 ')
        opts.append((m.group(1).upper(), txt))
    stem = s[:seq[0].start()].strip()
    return stem, opts


def has_opts(s):
    return split_options(s) is not None


def is_opt_line(s):
    s = s.strip()
    if not s:
        return False
    r = split_options(s)
    if r and r[0] == '':
        return True
    # 以 A) 开头的选项行
    m = OPT_MARK.match(s)
    return bool(m and m.group(1).upper() == 'A')


INLINE_TF_RE = re.compile(r'\s*[（(]\s*(Vero|Falso|V|F)\s*[）)]\s*$')


def inline_tf_val(stem):
    m = INLINE_TF_RE.search(stem.strip())
    if not m:
        return ''
    v = m.group(1).lower()
    return 'V' if v in ('v', 'vero') else 'F'


def is_tf_line(s):
    s = s.strip()
    if TF_MARK_RE.search(s) or TF_CHECK_RE.search(s) or '☐ Vero' in s or '□ Vero' in s:
        return True
    return bool(INLINE_TF_RE.search(s))


_RADIO_SEQ = [0]


def _radio_name():
    _RADIO_SEQ[0] += 1
    return 'q%d' % _RADIO_SEQ[0]


def render_mc(num, stem, opts, ans, variant=''):
    idx = -1
    ctext = ''
    if ans:
        a = ans.strip().upper()
        for i, o in enumerate(opts):
            if o[0] == a:
                idx = i
                ctext = o[1]
                break
        if idx < 0:
            # 选项文本本身就是答案（如 "Vero"/"Falso"）
            for i, o in enumerate(opts):
                if o[1].strip().lower() == ans.strip().lower():
                    idx = i
                    ctext = o[1]
                    break
    dc = (' data-correct="%d"' % idx) if idx >= 0 else ' data-correct=""'
    ct = ' data-ctext="%s"' % esc(strip_md(ctext)) if ctext else ' data-ctext=""'
    rn = _radio_name()
    if variant == 'asc':
        opts_html = ''.join(
            '<label class="opt asc-opt"><input type="radio" name="%s" value="%d">'
            '<span class="asc-opt__k">%s</span><span class="asc-opt__v">%s</span></label>' % (
                rn, i, esc(o[0]), inline(o[1])) for i, o in enumerate(opts))
        return ('<div class="q-item asc-q" data-type="mc"%s%s>'
                '<span class="asc-q__no">%d</span><div class="asc-q__main">'
                '<p class="q-stem">%s</p><div class="opts asc-opts">%s</div></div></div>' % (
                    dc, ct, num, inline(stem), opts_html))
    opts_html = ''.join(
        '<label class="opt"><input type="radio" name="%s" value="%d"> %s) %s</label>' % (
            rn, i, esc(o[0]), inline(o[1])) for i, o in enumerate(opts))
    return ('<div class="q-item" data-type="mc"%s%s>'
            '<p class="q-stem">%d. %s</p><div class="opts">%s</div></div>' % (
                dc, ct, num, inline(stem), opts_html))


def render_tf(num, stem, ans, variant=''):
    val = ''
    ctxt = ''
    if ans:
        a = ans.strip().upper()[:1]
        if a == 'V':
            val, ctxt = '0', 'Vero'
        elif a == 'F':
            val, ctxt = '1', 'Falso'
    dc = (' data-correct="%s"' % val) if val else ' data-correct=""'
    ct = (' data-ctext="%s"' % ctxt) if ctxt else ' data-ctext=""'
    rn = _radio_name()
    if variant == 'asc':
        opts_html = ('<label class="opt asc-opt"><input type="radio" name="%s" value="0">'
                     '<span class="asc-opt__k">V</span><span class="asc-opt__v">Vero</span></label>'
                     '<label class="opt asc-opt"><input type="radio" name="%s" value="1">'
                     '<span class="asc-opt__k">F</span><span class="asc-opt__v">Falso</span></label>' % (rn, rn))
        return ('<div class="q-item asc-q" data-type="tf"%s%s>'
                '<span class="asc-q__no">%d</span><div class="asc-q__main">'
                '<p class="q-stem">%s</p><div class="opts asc-opts">%s</div></div></div>' % (
                    dc, ct, num, inline(stem), opts_html))
    opts_html = ('<label class="opt"><input type="radio" name="%s" value="0"> Vero</label>'
                 '<label class="opt"><input type="radio" name="%s" value="1"> Falso</label>' % (rn, rn))
    return ('<div class="q-item" data-type="tf"%s%s>'
            '<p class="q-stem">%d. %s</p><div class="opts">%s</div></div>' % (
                dc, ct, num, inline(stem), opts_html))


def render_cloze_line(num, body, ans, variant=''):
    blanks = list(BLANK_RE.finditer(body))
    if not blanks:
        return None
    parts_ans = [a.strip() for a in ans.split('/')] if ans else []
    out = []
    last = 0
    for k, m in enumerate(blanks):
        out.append(esc(body[last:m.start()]))
        hint = (m.group(1) or '').strip()
        if ans:
            if len(blanks) > 1 and len(parts_ans) == len(blanks):
                dc = parts_ans[k]
            elif len(blanks) > 1 and len(parts_ans) * 2 == len(blanks):
                # 如 3 空答案 "il/i" 之类无法一一对应 → 共享
                dc = ans
            else:
                dc = ans
        else:
            dc = ''
        inp = '<input class="blank" size="%d"' % (max(10, min(22, len(dc) + 4)) if dc else 12)
        if dc:
            inp += ' data-correct="%s"' % esc(dc)
        inp += '>'
        if hint:
            inp += ' <span class="blank-hint">(%s)</span>' % inline(hint)
        out.append(inp)
        last = m.end()
    out.append(esc(body[last:]))
    inner = ''.join(out)
    if variant == 'asc':
        return ('<div class="q-item asc-q" data-type="cloze">'
                '<span class="asc-q__no">%d</span><div class="asc-q__main">'
                '<p class="q-stem">%s</p></div></div>' % (num, inner))
    return '<div class="q-item" data-type="cloze"><p class="q-stem">%d. %s</p></div>' % (num, inner)


def build_question(num, text, ans, variant=''):
    """返回一道题的 HTML；解析不出题则返回 None。"""
    t = text.strip()
    if not t:
        return None
    # TF：末尾 (Vero / Falso) 或 ☐ Vero ☐ Falso
    if is_tf_line(t):
        inline_v = inline_tf_val(t)
        stem = INLINE_TF_RE.sub('', t)
        stem = TF_MARK_RE.sub('', stem)
        stem = TF_CHECK_RE.sub('', stem)
        stem = re.sub(r'[☐□]\s*Vero\s*[☐□]\s*Falso', '', stem)
        stem = stem.replace('☐', '').replace('□', '').strip()
        stem = re.sub(r'^[（(]\s*[）)]\s*', '', stem).strip()
        stem = re.sub(r'^\d{1,3}\s*[\.、\)）]\s*', '', stem).strip()
        if not ans and inline_v:
            ans = inline_v
        return render_tf(num, stem, ans, variant)
    # 单选（含选项那行被拼进来的情况）
    r = split_options(t)
    if r:
        stem, opts = r
        stem = re.sub(r'^\d{1,3}\s*[\.、\)）]\s*', '', stem).strip()
        md = re.search(r'[（(]\s*D\s*[:：]\s*(.+)$', stem)
        if md:
            head = re.sub(r'[（(]\s*$', '', stem[:md.start()]).strip()
            q = md.group(1).strip().rstrip('）)')
            stem = (head + '\n▶ ' + q) if head else q
        if opts and len(opts) >= 2:
            return render_mc(num, stem, opts, ans, variant)
    # 填空
    if re.search(r'_{2,}', t):
        return render_cloze_line(num, t, ans, variant)
    # 无下划线、但括号内给出一对备选（如 "Qualora (loro / venire), …"）→ 视作填空
    m = re.search(r'\(([^()]{1,60}\/[^()]{1,60})\)', t)
    if m:
        t2 = t[:m.start()] + '___' + t[m.start():]
        return render_cloze_line(num, t2, ans, variant)
    # 无下划线但有参考答案：改写 / 开放题（与 CELI rewrite 组件一致）
    if ans:
        stem = re.sub(r'^\d{1,3}\s*[\.、\)）]\s*', '', t).strip()
        return ('<div class="q-item q-subj" data-type="rewrite"><p class="q-stem">%d. %s</p>'
                '<textarea class="ans" rows="3" placeholder="La tua risposta..."></textarea>'
                '<div class="ref" hidden><b>参考答案：</b><br>%s</div></div>' % (num, inline(stem), inline(ans)))
    return None


def detect_sub_any(txt):
    m = re.search(r'(?:Prova|Parte|Modulo)\s*([1-5])|P([1-5])\b', txt)
    if m:
        return 'P' + (m.group(1) or m.group(2))
    m = re.search(r'(?:Prova|Parte|Modulo)\s*([A-C])\b', txt)
    if m:
        return 'P%d' % (ord(m.group(1)) - 64)
    m = re.search(r'([%s])' % CIRC, txt)
    if m:
        return 'P%d' % (CIRC.index(m.group(1)) + 1)
    return None


INLINE_NUM_RE = re.compile(r'(?<=\s)(\d{1,3})\s*[\.、\)）]\s+(?=\S)')
PAIR_LINE_RE = re.compile(r'^(\d{1,3})\s*[\.、\)）]\s*(.+?)\s*(?:[—–\-]|->|→)\s*([a-j])\s*[\)\.]\s*(.+)$')
LETTER_PAIR_RE = re.compile(r'^([A-J])\s*[\.\)]\s*(.+?)\s*[—–\-]\s*(\d{1,2})\s*[\.\)]\s*(.+)$')
OPT_DEF_RE = re.compile(r'^([a-j])\s*[\.\)．、]\s+(.+)$')
MARK_RE = re.compile(r'^\x01M\x01(.*)$')


def split_inline_numbered(lines):
    """把「1. … 2. … 3. …」挤在同一行的题目拆成多行（要求编号严格递增）。"""
    out = []
    for raw in lines:
        s = raw.rstrip()
        starts = []
        m0 = re.match(r'^(\d{1,3})\s*[\.、\)）]\s+\S', s)
        if not m0:
            out.append(raw)
            continue
        starts.append((0, int(m0.group(1))))
        last = int(m0.group(1))
        for m in INLINE_NUM_RE.finditer(s, m0.end()):
            k = int(m.group(1))
            if k == last + 1:
                starts.append((m.start(), k))
                last = k
        if len(starts) <= 1:
            out.append(raw)
            continue
        for idx, (pos, _k) in enumerate(starts):
            end = starts[idx + 1][0] if idx + 1 < len(starts) else len(s)
            seg = s[pos:end].strip()
            if seg:
                out.append(seg)
    return out


def _is_simple_q(t):
    if not QNUM.match(t):
        return False
    if has_opts(t) or re.search(r'_{2,}', t) or is_tf_line(t):
        return False
    if re.match(r'^\d{1,3}\s*[\.、\)）]\s*[a-j]\s*[\)\.]\s', t):
        return False
    return True


_PAIR_MAPS = {}


def key_pair_map(lookup):
    """答案解析出的配对型答案：'A-1'（字母-数字）或 'A1=B6'（两列配对）。"""
    mp = {}
    mp.update(_PAIR_MAPS.get(id(getattr(lookup, 'ans', None)), {}))
    ans = getattr(lookup, 'ans', None) or {}
    for sub, d in ans.items():
        for num, val in (d or {}).items():
            for part in re.split(r'[\s,;，；]+', str(val)):
                part = part.strip('*')
                mm = re.match(r'^(A\d+)=(B\d+)$', part)
                if mm:
                    mp[mm.group(1)] = mm.group(2)
                    continue
                mm = re.match(r'^([A-J])-(\d+)$', part)
                if mm:
                    mp[mm.group(1)] = mm.group(2)
    return mp


def _tagged_items(t, tag):
    parts = re.split(r'\s*(?=\b%s\d+\)\s)' % tag, t)
    out = []
    for p in parts:
        m = re.match(r'^%s(\d+)\)\s*(.+)$' % tag, p.strip())
        if m:
            out.append((int(m.group(1)), m.group(2).strip()))
    return out


def prep_matches(lines, lookup=None):
    """把匹配题块转成 MARK 行，供 stream_questions 渲染为 data-type="match" 的 select 题卡。
       形态 A：56. 题干 — a) 选项（成对依次排列）
       形态 B：连续编号题干 + 随后 a.–j. 选项定义
       形态 C：A. 题干 — 1. 选项（字母题干、数字选项）
       形态 D：A1)…A10) 与 B1)…B10) 两列配对（每行可多个）"""
    kmap = key_pair_map(lookup) if lookup is not None else {}
    lines = [re.sub(r'^>\s?', '', l.strip()) for l in lines]
    n = len(lines)
    out = []
    i = 0
    while i < n:
        t = lines[i].strip()
        # 形态 D：两列 A#) / B#)
        if re.match(r'^A1\)', t) and _tagged_items(t, 'A'):
            stems, j = [], i
            while j < n:
                tt = lines[j].strip()
                if not tt:
                    j += 1
                    continue
                got = _tagged_items(tt, 'A')
                if not got:
                    break
                stems.extend(got)
                j += 1
            opts, k3 = {}, j
            while k3 < n:
                tt = lines[k3].strip()
                if not tt:
                    k3 += 1
                    continue
                got = _tagged_items(tt, 'B')
                if not got:
                    break
                for kk, vv in got:
                    opts['B%d' % kk] = vv
                k3 += 1
            if len(stems) >= 3 and len(opts) >= 3:
                for kk, stem in stems:
                    lab = 'A%d' % kk
                    out.append('\x01M\x01' + json.dumps({
                        'num': kk, 'label': lab, 'stem': stem, 'opts': opts,
                        'correct': kmap.get(lab, '')}, ensure_ascii=False))
                i = k3
                continue
        # 形态 C：字母题干 + 数字选项
        mc = LETTER_PAIR_RE.match(t)
        if mc:
            grp, j = [], i
            while j < n:
                tt = lines[j].strip()
                if not tt:
                    j += 1
                    continue
                mm = LETTER_PAIR_RE.match(tt)
                if not mm:
                    break
                grp.append(mm)
                j += 1
            if len(grp) >= 3:
                opts = {}
                for g in grp:
                    opts[g.group(3)] = g.group(4).strip()
                for g in grp:
                    lab = g.group(1).upper()
                    corr = kmap.get(lab) or g.group(3)
                    out.append('\x01M\x01' + json.dumps({
                        'num': ord(lab) - 64, 'label': lab, 'stem': g.group(2).strip(),
                        'opts': opts, 'correct': corr}, ensure_ascii=False))
                i = j
                continue
        # 形态 A：题号 + 题干 — a) 选项（成对依次排列）
        if PAIR_LINE_RE.match(t):
            grp, j = [], i
            while j < n:
                tt = lines[j].strip()
                if not tt:
                    j += 1
                    continue
                mm = PAIR_LINE_RE.match(tt)
                if not mm:
                    break
                grp.append(mm)
                j += 1
            letters = [g.group(3) for g in grp]
            if len(grp) >= 3 and len(set(letters)) >= 3:
                opts = {}
                for g in grp:
                    opts.setdefault(g.group(3), g.group(4).strip())
                for g in grp:
                    out.append('\x01M\x01' + json.dumps({
                        'num': int(g.group(1)), 'stem': g.group(2).strip(),
                        'opts': opts, 'pair': g.group(3)}, ensure_ascii=False))
                i = j
                continue
        # 形态 B：连续编号题干 + 随后 a.–j. 选项定义
        if _is_simple_q(t):
            stems, j, last = [], i, None
            while j < n:
                tt = lines[j].strip()
                if not tt:
                    j += 1
                    continue
                mm = QNUM.match(tt)
                if not mm or not _is_simple_q(tt):
                    break
                k = int(mm.group(1))
                if last is not None and k != last + 1:
                    break
                stems.append((k, re.sub(r'^\d{1,3}\s*[\.、\)）]\s*', '', tt).strip()))
                last = k
                j += 1
            k2 = j
            while k2 < n:
                tt = lines[k2].strip()
                if not tt:
                    k2 += 1
                    continue
                if OPT_DEF_RE.match(tt):
                    break
                if QNUM.match(tt) or tt.startswith(('**', '#')):
                    break
                k2 += 1
            opts, k3 = {}, k2
            while k3 < n:
                tt = lines[k3].strip()
                if not tt:
                    k3 += 1
                    continue
                mm = OPT_DEF_RE.match(tt)
                if not mm:
                    break
                opts[mm.group(1)] = mm.group(2).strip()
                k3 += 1
            want = [chr(97 + q) for q in range(len(opts))]
            if len(stems) >= 3 and len(opts) >= 5 and sorted(opts.keys()) == want:
                for num, stem in stems:
                    out.append('\x01M\x01' + json.dumps({
                        'num': num, 'stem': stem, 'opts': opts, 'pair': ''}, ensure_ascii=False))
                i = k3
                continue
            for num, stem in stems:
                out.append('%d. %s' % (num, stem))
            i = j
            continue
        out.append(lines[i])
        i += 1
    return out


def render_match(payload, ans, variant=''):
    stem = payload['stem']
    opts = payload['opts']  # value -> text
    corr = ''
    a = (ans or '').strip()
    if isinstance(ans, str) and a:
        # 答案可能是 "A-1" / "1" / "B6" 等写法
        if a in opts:
            corr = a
        else:
            mm = re.match(r'^[A-J]-(\d+)$', a)
            if mm and mm.group(1) in opts:
                corr = mm.group(1)
    if not corr and payload.get('correct') and payload['correct'] in opts:
        corr = payload['correct']
    if not corr and payload.get('pair') and payload['pair'] in opts:
        corr = payload['pair']
    keys = sorted(opts.keys())
    seed = payload.get('num', 1) + (sum(ord(c) for c in payload.get('label', '')) if payload.get('label') else 0)
    if len(keys) > 2:
        k = (seed * 7 + 3) % len(keys)
        keys = keys[k:] + keys[:k]
    opt_html = '<option value="">— scegli —</option>' + ''.join(
        '<option value="%s">%s</option>' % (esc(K), esc(strip_md(opts[K]) if not re.fullmatch(r'[a-j]|B?\d+|[A-J]', K) else '%s. %s' % (K, strip_md(opts[K])))) for K in keys)
    ct = esc(strip_md(opts.get(corr, ''))) if corr else ''
    label = payload.get('label')
    shown = ('%s. %s' % (label, stem)) if label else ('%d. %s' % (payload['num'], stem))
    return ('<div class="q-item" data-type="match" data-correct="%s" data-ctext="%s">'
            '<p class="q-stem">%s</p><select class="match-sel">%s</select></div>' % (
                esc(corr), ct, inline(shown), opt_html))


def stream_questions(lines, lookup, variant='', state=None):
    """处理一段以题目为主的文本流：题目 → 渲染卡片；标题 → h3；其余 → mnote。
    state['sub'] 跟踪当前 Prova/Parte 子部分，用于编号在同模块内重新从 1 开始的卷。"""
    out = []
    state = state if state is not None else {'sub': None, 'rendered': 0}
    lines = explode_compressed(lines)
    lines = split_inline_numbered(lines)
    lines = prep_matches(lines, lookup)
    i = 0
    n = len(lines)
    subs = lookup.subs() if hasattr(lookup, 'subs') else []
    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if s in SEP:
            i += 1
            continue
        if re.fullmatch(r'[→>\-\s]*(?:[A-J]\d+\s*=\s*_{1,}\s*)+', s):
            i += 1
            continue
        mmk = MARK_RE.match(s)
        if mmk:
            pl = json.loads(mmk.group(1))
            num = pl['num']
            ans = lookup(num, state.get('sub')) if callable(lookup) else None
            out.append(render_match(pl, ans, variant))
            state['rendered'] = state.get('rendered', 0) + 1
            i += 1
            continue
        if s.startswith('>'):
            inner = re.sub(r'^>\s?', '', s).strip()
            if inner and (QNUM.match(inner) or re.search(r'_{2,}', inner) or is_tf_line(inner)) \
                    and not OPT_DEF_RE.match(inner) and len(re.findall(r'[。.!?]\s+\d{1,3}\.', inner)) < 2:
                s = inner
            else:
                out.append('<div class="mnote">%s</div>' % inline(inner))
                i += 1
                continue
        hm = re.match(r'^#{2,4}\s*(.+)$', s)
        if hm:
            txt = hm.group(1)
            out.append('<h3>%s</h3>' % inline(txt))
            ns = detect_sub_any(strip_md(txt))
            if ns:
                state['sub'] = ns
                state['rendered'] = 0
            i += 1
            continue
        if s.startswith('**'):
            m = re.match(r'^\*\*(.+?)\*\*\s*(.*)$', s)
            txt = m.group(1).strip()
            rest = m.group(2).strip()
            if re.match(r'^(题目?|Domande|Questions?|理解题|问题)', txt, re.I) and not rest:
                i += 1
                continue
            ns = detect_sub_any(txt)
            out.append('<h3>%s</h3>' % inline(txt + (' ' + rest if rest else '')))
            if ns:
                state['sub'] = ns
                state['rendered'] = 0
            i += 1
            continue
        m = QNUM.match(s)
        if m:
            num = int(m.group(1))
            rest = m.group(2).strip()
            block = [rest]
            j = i + 1
            while j < n:
                t = lines[j].strip()
                if not t:
                    k = j + 1
                    while k < n and not lines[k].strip():
                        k += 1
                    if k < n and not has_opts(' '.join(block)) and (is_opt_line(lines[k]) or is_tf_line(lines[k])):
                        j = k
                        continue
                    break
                if QNUM.match(t):
                    break
                joined_so_far = ' '.join(x for x in block if x)
                if not has_opts(joined_so_far) and (is_opt_line(t) or is_tf_line(t)):
                    block.append(t)
                    j += 1
                    continue
                if not has_opts(joined_so_far) and not t.startswith(('**', '#')) and not is_cloze_hint_line(t):
                    if not (is_opt_line(lines[j + 1].strip()) if j + 1 < n else False):
                        block.append(t)
                        j += 1
                        continue
                break
            joined = ' '.join(x for x in block if x)
            # 同一模块内编号重新从 1 开始：推进到下一个子部分
            if num == 1 and subs:
                cand = [p for p in subs if 1 in lookup.ans.get(p, {})]
                cur = state.get('sub')
                if cur is None:
                    if cand:
                        state['sub'] = cand[0]
                elif state.get('rendered', 0) > 0:
                    if cur in cand:
                        idx = cand.index(cur)
                        if idx + 1 < len(cand):
                            state['sub'] = cand[idx + 1]
                    else:
                        nxt = [p for p in cand if _sub_order(p) > _sub_order(cur)]
                        if nxt:
                            state['sub'] = nxt[0]
                state['rendered'] = 0
            sub_now = state.get('sub')
            ans = lookup(num, sub_now) if callable(lookup) else None
            h = build_question(num, joined, ans, variant)
            if h:
                out.append(h)
            else:
                out.append('<div class="mnote">%s</div>' % inline('%d. %s' % (num, joined)))
            state['rendered'] = state.get('rendered', 0) + 1
            i = j
            continue
        if s.startswith('>'):
            out.append('<div class="mnote">%s</div>' % inline(s.lstrip('> ').strip()))
            i += 1
            continue
        out.append('<div class="mnote">%s</div>' % inline(s))
        i += 1
    return out


def is_cloze_hint_line(t):
    return bool(re.match(r'^[A-Da-d]\s*[\)\.．、:：]\s*', t)) or t.startswith(('A.', 'B.', 'a)'))


# ---------------------------------------------------------------- instruction
def take_instr(lines):
    instr = []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if s in SEP:
            i += 1
            continue
        if s.startswith('#'):
            break
        if s.startswith('>'):
            t = re.sub(r'^>\s?', '', s).strip()
            if t:
                instr.append(t)
            i += 1
            continue
        if re.match(r'^\*\*(?:说明|题型说明|考试说明|评分|命题)', s) or (
                has_cjk(s) and not s.startswith('**') and not QNUM.match(s) and '___' not in s and '____' not in s
                and not re.match(r'^[（(]?\s*[①②③④]', s)):
            instr.append(s)
            i += 1
            continue
        break
    return instr, lines[i:]


def instr_html(instr):
    if not instr:
        return ''
    head = ''
    body = []
    for j, s in enumerate(instr):
        t = strip_md(s)
        if j == 0:
            # "说明：xxx" 拆成 head + body
            m = re.match(r'^([^：:]{1,14})[：:]\s*(.*)$', t)
            if m:
                head = m.group(1).strip()
                if m.group(2).strip():
                    body.append(m.group(2).strip())
            else:
                head = t
        else:
            body.append(t)
    h = '<div class="mod-instr">'
    if head:
        h += '<div class="mod-instr-h">%s</div>' % esc(head)
    if body:
        h += '<div class="mod-instr-b">%s</div>' % esc('\n'.join(body))
    return h + '</div>'


# =====================================================================
# 5. 音频匹配
# =====================================================================
def norm_audio_text(s):
    t = re.sub(r'<[^>]+>', ' ', s)
    t = html.unescape(t).replace('\u00a0', ' ')
    return re.sub(r'\s+', ' ', t).strip().lower()


PENDING_AUDIO = []


class AudioFinder:
    def __init__(self, vol_num, level_code):
        self.vol = vol_num
        self.level = level_code
        self.items = _audio_index.get('%d_%s' % (vol_num, level_code), [])
        self.by_hash = {hashlib.md5(x['text'].encode('utf-8')).hexdigest()[:16]: x['file'] for x in self.items}
        self.used = set()

    def find(self, text):
        nt = norm_audio_text(text)
        h = hashlib.md5(nt.encode('utf-8')).hexdigest()[:16]
        if h in self.by_hash and h not in self.used:
            self.used.add(h)
            return self.by_hash[h]
        # 模糊匹配
        best, bf = '', 0.0
        for x in self.items:
            if x['file'] in self.used:
                continue
            r = difflib.SequenceMatcher(None, nt, x['text']).ratio()
            if r > bf:
                bf, best = r, x['file']
        if bf >= 0.80 and best:
            self.used.add(best)
            return best
        # 未命中：登记待合成（文件名 = 规整文本 md5 前 16 位）
        fn = h + '.mp3'
        self.used.add(fn)
        PENDING_AUDIO.append({'vol': self.vol, 'level': self.level, 'file': fn,
                              'text': nt, 'tts': re.sub(r'\s+', ' ', str(text)).strip(), 'title': ''})
        return fn


# =====================================================================
# 6. 各模块渲染
# =====================================================================
def audio_block_html(title, text, finder, heading_emoji='🎧'):
    fn = finder.find(text) if finder else ''
    h = '<div class="audio-block"><h4>%s %s</h4>' % (heading_emoji, inline(title))
    if fn:
        h += '<audio controls preload="none" src="audio/%s" type="audio/mpeg"></audio>' % fn
    else:
        h += '<p class="noaudio">🔇 本段音频尚未生成，请对照下方原文自测。</p>'
    h += ('<details class="transcript"><summary><span class="t-closed">📝 显示听力原文</span>'
          '<span class="t-open">📝 隐藏听力原文</span></summary><pre>%s</pre></details></div>' % esc(text))
    return h


def explode_compressed(lines):
    """展开「* P1: 1. … a) … b) …；2. …」这类压行题面（听力部分常见）。"""
    out = []
    for raw in lines:
        s = raw.strip()
        m = re.match(r'^\*\s*P(\d+)\s*[:：]\s*(.+)$', s)
        if m and re.search(r'\d{1,3}\s*[\.．]\s*', m.group(2)):
            for seg in re.split(r'[；;]+', m.group(2)):
                seg = seg.strip()
                if seg:
                    out.append(seg)
            continue
        out.append(raw)
    return out


def _is_q_start(t):
    if not QNUM.match(t):
        return False
    if re.match(r'^\d{1,3}\s*[\.、\)）]\s*D\d', t):
        return False
    return bool(has_opts(t) or is_tf_line(t) or re.search(r'_{2,}', t))


def _strip_spk_prefix(t):
    return re.sub(r'^(?:Testo ascoltato|Testo|Audio|Ascolto)\s*[:：]\s*', '', t.strip())


def clean_md_tables(text):
    """把残留的 markdown 表格（如填表任务）压成可读的一行字段说明。"""
    lines = text.split('\n')
    out, i, n = [], 0, len(lines)
    while i < n:
        if lines[i].strip().startswith('|'):
            j = i
            while j < n and lines[j].strip():
                j += 1
            block = ''.join(x.strip() for x in lines[i:j])
            cells = [c.strip() for c in block.split('|')]
            cells = [re.sub(r'^\*+|\*+$', '', c).strip() for c in cells]
            cells = [c for c in cells if c and not re.fullmatch(r':?-{2,}:?', c) and c.strip('\u200b').strip()]
            if cells:
                out.append(' / '.join(cells))
            i = j
            continue
        out.append(lines[i])
        i += 1
    return '\n'.join(out)


def render_ascolto(lines, ans_mod, ctx):
    """听力模块：按 Prova 顺序切分「标题 → 音频原文块 → 题目」，分别渲染 🎧 音频块与交互题卡。"""
    instr, rest = take_instr(lines)
    finder = ctx['finder']
    lookup = make_lookup(ans_mod)
    out = [instr_html(instr)]
    st = {'sub': None, 'rendered': 0}
    pending = None      # 待定标题（下一段内容决定它是音频块标题还是 h3）
    audio = None        # {'title','lines'}
    qbuf = []

    def emit_pending():
        nonlocal pending
        if pending:
            out.append('<h3>%s</h3>' % inline(pending))
        pending = None

    def flush_audio():
        nonlocal audio
        if audio:
            txt = '\n'.join(audio['lines']).strip()
            if txt:
                out.append(audio_block_html(audio.get('title') or 'Ascolto', md_text(txt), finder))
        audio = None

    def flush_q():
        nonlocal qbuf
        if qbuf:
            out.extend(stream_questions(qbuf, lookup, variant='asc', state=st))
        qbuf = []

    def open_audio():
        nonlocal audio, pending
        audio = {'title': pending or 'Ascolto', 'lines': []}
        pending = None
        return audio

    def _next_ne(idx):
        k = idx + 1
        while k < len(rest) and (not rest[k].strip() or rest[k].strip() in SEP):
            k += 1
        return rest[k].strip() if k < len(rest) else ''

    for _ri, raw in enumerate(rest):
        s = raw.strip()
        if not s or s in SEP:
            continue
        hm = re.match(r'^#{2,4}\s*(.+)$', s)
        bm = None if hm else re.match(r'^\*\*(.+?)\*\*\s*(.*)$', s)
        if hm or bm:
            flush_q(); flush_audio(); emit_pending()
            title = (hm.group(1) if hm else bm.group(1)).strip()
            same = '' if hm else bm.group(2).strip()
            plain_t = strip_md(title)
            if re.search(r'(听力原文|模拟音频)', plain_t) or re.match(r'^原文$', plain_t):
                continue
            if re.match(r'^(题目?|Domande|Questions?|理解题|问题)\s*[（(]?.*[）)]?$', plain_t, re.I) and not same:
                continue
            if bm and same and len(same) >= 60:
                audio = {'title': strip_md(title), 'lines': [_strip_spk_prefix(same)]}
                pending = None
                continue
            full = title + (' ' + same if same else '')
            pending = strip_md(full)
            ns = detect_sub_any(pending)
            if ns:
                st['sub'] = ns
                st['rendered'] = 0
            continue
        if s.startswith('>'):
            t = re.sub(r'^>\s?', '', s).strip()
            if not t:
                continue
            if t.startswith('「') or re.match(r'^(domande|questions?|题目?)\b', t, re.I):
                flush_audio()
                out.append('<div class="mnote">%s</div>' % inline(t))
                continue
            if qbuf:
                flush_q()
            if audio is None:
                open_audio()
            audio['lines'].append(_strip_spk_prefix(t))
            continue
        _nxt = _next_ne(_ri)
        _isq = _is_q_start(s) or (QNUM.match(s) and is_opt_line(_nxt)) or bool(re.match(r'^\*\s*P\d\s*[:：]', s))
        if qbuf or _isq:
            if qbuf:
                qbuf.append(s)
            else:
                flush_audio()
                emit_pending()
                qbuf.append(s)
            continue
        # 说明性文字（项目符号 / 中文注记）不并入音频原文
        if not audio and (s.startswith(('*', '「', '（', '-')) or (has_cjk(s) and len(s) < 60)
                               or re.match(r'^(domande|questions?)\b', s, re.I)):
            out.append('<div class="mnote">%s</div>' % inline(s))
            continue
        # 普通文本行：作为音频原文追加
        if audio is None:
            open_audio()
        audio['lines'].append(_strip_spk_prefix(s))

    flush_q(); flush_audio(); emit_pending()
    return '\n'.join(out)


def is_text_heading(s):
    t = s.strip()
    if re.match(r'^#{2,4}\s*(Testo|Prova|Brano|Lettura|Scheda)\b', t, re.I):
        return (re.sub(r'^#{2,4}\s*', '', t)).strip()
    m = re.match(r'^\*\*(Testo|Prova|Brano|Lettura)\b(.+?)\*\*\s*(.*)$', t, re.I)
    if m:
        return (m.group(0)[:m.end(1)] if False else ('%s%s' % (m.group(1), m.group(2)))).strip(), m.group(3).strip()
    return None


def parse_text_heading(s):
    t = s.strip()
    m = re.match(r'^#{2,4}\s*(Testo|Prova|Brano|Lettura)\b(.+)$', t, re.I)
    if m:
        return (m.group(1) + m.group(2)).strip(), ''
    m = re.match(r'^\*\*(Testo|Prova|Brano|Lettura)\b(.+?)\*\*\s*(.*)$', t, re.I)
    if m:
        return (m.group(1) + m.group(2)).strip(), m.group(3).strip()
    return None


ORDER_FRAG_RE = re.compile(r'^([A-N])\.\s+(.+)$')
ORDER_SOL_RE = re.compile(r'^>?\s*\*{0,2}(?:✅\s*)?Ordine corretto\*{0,2}\s*[:：]\s*(.+)$')


def order_block_html(frags, letters):
    """句子排序题：打乱的句子（A–N）各配一个「位置」下拉，复用 data-type=match 的判分。"""
    n = len(frags)
    pos = {L: k + 1 for k, L in enumerate(letters)}
    opts_html = '<option value="">— posizione —</option>' + ''.join(
        '<option value="%d">%d° posto</option>' % (k, k) for k in range(1, n + 1))
    out = []
    for letter, text in frags:
        c = pos.get(letter, 0)
        out.append(
            '<div class="q-item" data-type="match" data-correct="%s" data-ctext="%s">'
            '<p class="q-stem"><b>%s.</b> %s</p><select class="match-sel">%s</select></div>' % (
                str(c) if c else '', esc('%d° posto' % c) if c else '',
                esc(letter), inline(text), opts_html))
    return out


def render_lettura(lines, ans_mod, ctx):
    """阅读模块：文本段落（含引用块）→ .text 卡片；题目 → 交互题卡；标题按后文决定 h4/h3。"""
    instr, rest = take_instr(lines)
    lookup = make_lookup(ans_mod)
    out = [instr_html(instr)]
    st = {'sub': None, 'rendered': 0}
    qbuf, tbuf = [], []
    pending = [None]

    def flush_q():
        if qbuf:
            out.extend(stream_questions(qbuf, lookup, variant='', state=st))
            qbuf.clear()

    def flush_text():
        if tbuf:
            body = '\n'.join(tbuf).strip()
            if body:
                h = '<h4>%s</h4>' % inline(pending[0]) if pending[0] else ''
                out.append('<div class="text">%s<pre>%s</pre></div>' % (h, esc(md_text(body))))
            tbuf.clear()
            pending[0] = None
        elif pending[0]:
            out.append('<h3>%s</h3>' % inline(pending[0]))
            pending[0] = None

    def flush_all():
        flush_q()
        flush_text()

    skip_until = -1
    for ridx, raw in enumerate(rest):
        if ridx <= skip_until:
            continue
        s = raw.strip()
        if not s or s in SEP:
            continue
        mfrag = ORDER_FRAG_RE.match(s)
        if mfrag:
            # 连续 ≥5 条「A. …」句子 + 紧随其后的「✅ Ordine corretto: …」→ 渲染为交互排序题
            frags, j = [], ridx
            while j < len(rest):
                tj = rest[j].strip()
                if not tj:
                    j += 1
                    continue
                mj = ORDER_FRAG_RE.match(tj)
                if not mj:
                    break
                frags.append((mj.group(1), mj.group(2).strip()))
                j += 1
            k = j
            while k < len(rest) and not rest[k].strip():
                k += 1
            sol = ORDER_SOL_RE.match(rest[k].strip()) if k < len(rest) else None
            letters = re.findall(r'[A-N]', sol.group(1)) if sol else []
            if len(frags) >= 5 and len(letters) == len(frags) and set(letters) == {L for L, _ in frags}:
                flush_all()
                out.extend(order_block_html(frags, letters))
                skip_until = k
                continue
        hm = re.match(r'^#{2,4}\s*(.+)$', s)
        bm = None if hm else re.match(r'^\*\*(.+?)\*\*\s*(.*)$', s)
        if hm or bm:
            flush_all()
            title = (hm.group(1) if hm else bm.group(1)).strip()
            same = '' if hm else bm.group(2).strip()
            plain = strip_md(title)
            if re.match(r'^(题目?|Domande|Questions?|理解题|问题)', plain, re.I) and not same:
                continue
            pending[0] = title
            ns = detect_sub_any(plain)
            if ns:
                st['sub'] = ns
                st['rendered'] = 0
            if same:
                tbuf.append(same)
            continue
        inner = re.sub(r'^>\s?', '', s).strip() if s.startswith('>') else s
        isq = bool(QNUM.match(inner)) and (has_opts(inner) or is_tf_line(inner) or bool(re.search(r'_{2,}', inner))) \
            and not OPT_DEF_RE.match(inner)
        if qbuf or isq:
            if not qbuf:
                flush_text()
                flush_q()
            qbuf.append(inner if s.startswith('>') else s)
            continue
        if inner == s and s.startswith('**'):
            qbuf.append(s)
            continue
        tbuf.append(inner)

    flush_all()
    return '\n'.join(out)


CLOZE_P_A = re.compile(r'\((\d{1,3})\.?\s*_{2,}\s*\)\s*')                       # (21. ___) A) … B) …
CLOZE_P_B = re.compile(r'_{2,}\s*\((\d{1,3})\)\s*(?:\(([^)]*)\))?')          # ___ (1) (sono/è)
CLOZE_P_C = re.compile(r'\((\d{1,3})\)\s*_{2,}\s*(?:\(([^)]*)\))?')          # (1) ___ (sono/è)


def _opts_run(s):
    """从 s 中找连续的 A) B) C)… 选项串，返回 ([(letter, text)], start, end)。"""
    marks = list(OPT_MARK.finditer(s))
    for k0, m0 in enumerate(marks):
        if m0.group(1).upper() != 'A':
            continue
        seq = [m0]
        exp = ord('B')
        for m in marks[k0 + 1:]:
            if ord(m.group(1).upper()) == exp:
                seq.append(m)
                exp += 1
        if len(seq) >= 2:
            opts = []
            for k, m in enumerate(seq):
                end = seq[k + 1].start() if k + 1 < len(seq) else len(s)
                txt = s[m.end():end].strip()
                if k + 1 == len(seq):
                    txt = re.split(r'(?<=[.!?])\s+(?=[A-ZÀ-Ý«])|(?<=[a-zà-ÿ])\s+(?=[A-ZÀ-Ý])', txt)[0].strip()
                opts.append((m.group(1).upper(), txt))
            last_end = seq[-1].end() + len(re.split(
                r'(?<=[.!?])\s+(?=[A-ZÀ-Ý«])|(?<=[a-zà-ÿ])\s+(?=[A-ZÀ-Ý])', s[seq[-1].end():])[0])
            return opts, seq[0].start(), last_end
    return None


def render_cloze_select_para(text, lookup, sub=None):
    """整段完形（形态 A）：(21. ___) A) … B) … 在句中内嵌 <select>，保留句子上下文。"""
    marks = list(CLOZE_P_A.finditer(text))
    if not marks:
        return None
    parts = []
    cur = 0
    filled = 0
    for idx, m in enumerate(marks):
        nxt = marks[idx + 1].start() if idx + 1 < len(marks) else len(text)
        chunk = text[cur:m.start()]
        ro = _opts_run(chunk)
        if ro and re.match(r'^\s*[A-Da-d]\s*[\)\.．、:：]\s*', chunk):
            chunk = chunk[ro[2]:]
            chunk = re.sub(r'^\s*[.。;；,，]\s*', '', chunk)
        parts.append(esc(chunk))
        seg = text[m.end():nxt]
        ro = _opts_run(seg)
        num = int(m.group(1))
        if not ro:
            parts.append('___')
            cur = m.end()
            continue
        opts, _s0, e0 = ro
        ans = (lookup(num, sub) or '').strip()
        letters = [L for L, _t in opts]
        ok_ans = ans.upper() if ans.upper() in letters else (ans.upper()[:1] if ans.upper()[:1] in letters else '')
        sel = ['<select class="blank-sel" data-num="%d"%s>' % (num, (' data-correct="%s"' % esc(ok_ans)) if ok_ans else '')]
        sel.append('<option value="">—</option>')
        for L, txt in opts:
            sel.append('<option value="%s">%s) %s</option>' % (esc(L), esc(L), esc(txt)))
        sel.append('</select>')
        parts.append(''.join(sel))
        filled += 1
        cur = m.end() + e0
    parts.append(esc(text[cur:]))
    if not filled:
        return None
    return ['<div class="q-item" data-type="cloze"><p class="q-stem">%s</p></div>' % ''.join(parts)]


def render_cloze_paragraph(text, ans_mod, lookup, sub=None):
    """整段完形：
       形态 A：(21. ___) A) … B) … → 句内 select；
       形态 B：___ (1) (sono/è) ；形态 C：(1) ___ (sono/è) → 段内行内填空，提示为备选项。"""
    r = render_cloze_select_para(text, lookup, sub)
    if r:
        return r
    pats = list(CLOZE_P_B.finditer(text))
    if not pats:
        pats = list(CLOZE_P_C.finditer(text))
    if len(pats) >= 1 and len(pats) <= 60:
        html_parts = []
        last = 0
        for m in pats:
            num = int(m.group(1))
            if m.start() < last:
                continue
            html_parts.append(esc(text[last:m.start()]))
            ans = lookup(num, sub) or ''
            html_parts.append('<input class="blank" size="%d"%s>' % (
                max(8, min(18, len(ans) + 4)) if ans else 10,
                (' data-correct="%s"' % esc(ans)) if ans else ''))
            hint = (m.group(2) or '').strip()
            if hint:
                html_parts.append(' <span class="blank-hint">(%s)</span>' % esc(hint))
            last = m.end()
        html_parts.append(esc(text[last:]))
        return ['<div class="q-item" data-type="cloze"><p class="q-stem">%s</p></div>' % ''.join(html_parts)]
    return None


def render_analisi(lines, ans_mod, ctx):
    instr, rest = take_instr(lines)
    out = [instr_html(instr)]
    lookup = make_lookup(ans_mod)
    st = {'sub': None, 'rendered': 0}
    seg = []

    def flush():
        if seg:
            out.extend(stream_questions(seg, lookup, variant='', state=st))
            seg.clear()

    for s in rest:
        t = s.strip()
        if not t or t in SEP:
            continue
        body = re.sub(r'^>\s?', '', t).strip() if t.startswith('>') else t
        is_head = bool(re.match(r'^#{2,4}\s+', t) or (re.match(r'^\*\*[^*]+\*\*', t) and not t.startswith('>')))
        nb = len(re.findall(r'_{2,}\s*\(\d{1,3}\)|\(\d{1,3}\)\s*_{2,}', body))
        na = len(re.findall(r'\(\d{1,3}\.?\s*_{2,}\s*\)', body))
        is_para_cloze = (na >= 2) or (nb >= 2 and not QNUM.match(body))
        if is_head:
            flush()
            plain = strip_md(t)
            ns = detect_sub_any(plain)
            if ns:
                st['sub'] = ns
                st['rendered'] = 0
            out.append('<h3>%s</h3>' % inline(re.sub(r'^#{2,4}\s*', '', t)))
            continue
        if is_para_cloze:
            flush()
            res = render_cloze_paragraph(body, ans_mod, lookup, st.get('sub'))
            if res:
                out.extend(res)
            else:
                out.append('<div class="mnote">%s</div>' % inline(body))
            continue
        seg.append(s)
    flush()
    return '\n'.join(out)


# =====================================================================
# 7. 页面组装
# =====================================================================
CILS_CSS = L.CILS_CSS + """
select.blank-sel{font:inherit;padding:2px 4px;border:1px solid #b9c6bb;border-radius:6px;background:#fff;max-width:220px}
select.blank-sel.correct{border-color:#2e7d32;background:#e8f5e9}
select.blank-sel.wrong{border-color:#c62828;background:#fdecea}

.blank-hint{color:#666;font-size:13.5px;margin-left:2px}
.noaudio{color:#b06a00;font-weight:600;font-size:13.5px;margin:4px 0}
header.top .home{color:#fff;text-decoration:none;font-size:13px;opacity:.9;border:1px solid rgba(255,255,255,.5);border-radius:999px;padding:2px 12px;display:inline-block;margin-bottom:6px}
header.top .home:hover{opacity:1;background:rgba(255,255,255,.12)}
footer{text-align:center;color:#999;font-size:13px;padding:20px}
footer a{color:var(--wine);text-decoration:none}
"""

CILS_JS = """var SUBJMAX=20;
function norm(s){return (s||'').toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,'').replace(/[^a-z0-9]/g,'');}
function gradeOf(p){if(p>=85)return['Eccellente','#1b7a3d'];if(p>=70)return['Buono','#2e7d32'];if(p>=55)return['Discreto','#b8860b'];if(p>=40)return['Insufficiente','#c0392b'];return['Grave','#7b1e2b'];}
function verifica(){
  var items=document.querySelectorAll('.q-item');
  var score=0,total=0,missing=0;
  items.forEach(function(el){
    var t=el.dataset.type;
    var corr=el.dataset.correct;
    if(t==='mc'||t==='tf'||t==='match'){
      el.querySelectorAll('input,select').forEach(function(i){i.disabled=true;});
      if(!corr){missing++;return;}
      total++;
      var ok=false;
      if(t==='match'){var sel=el.querySelector('select');if(sel&&sel.value===corr)ok=true;}
      else{var inp=el.querySelector('input:checked');if(inp&&inp.value===corr)ok=true;}
      if(ok)score++;
      el.classList.add(ok?'correct':'wrong');
      var n=document.createElement('div');n.className='q-note '+(ok?'ok':'no');
      var ctext=el.dataset.ctext||'';
      n.textContent=ok?'✅ Corretto':'❌ Risposta corretta: '+(ctext||corr);
      el.appendChild(n);
    } else if(t==='cloze'){
      var ans=[];var anyKey=false;
      el.querySelectorAll('input.blank').forEach(function(inp){
        if(!inp.dataset.correct){inp.disabled=true;return;}
        anyKey=true;total++;
        var v=norm(inp.value);
        var alts=String(inp.dataset.correct).split('/');
        var ok2=v.length>0 && alts.some(function(a){return v.indexOf(norm(a))>=0;});
        if(ok2)score++;
        inp.classList.add(ok2?'correct':'wrong');
        ans.push(inp.dataset.correct);
        inp.disabled=true;
      });
      el.querySelectorAll('select.blank-sel').forEach(function(sel){
        sel.disabled=true;
        if(!sel.dataset.correct)return;
        anyKey=true;total++;
        var ok2 = sel.value && sel.value===sel.dataset.correct;
        if(ok2)score++;
        sel.classList.add(ok2?'correct':'wrong');
        ans.push(sel.dataset.correct);
      });
      if(!anyKey){missing++;el.querySelectorAll('input').forEach(function(i){i.disabled=true;});return;}
      if(ans.length){
        var cn=document.createElement('div');cn.className='q-note ans';
        cn.textContent='📝 正确答案：'+ans.join('　');
        el.appendChild(cn);
      }
    } else {
      el.querySelectorAll('input,select').forEach(function(i){i.disabled=true;});
    }
  });
  document.querySelectorAll('.q-subj').forEach(function(el){el.querySelectorAll('.ref').forEach(function(r){r.hidden=false;});});
  document.querySelectorAll('.q-oral').forEach(function(el){el.querySelectorAll('.oral-ref').forEach(function(r){r.hidden=false;});});
  var pct= total? Math.round(score/total*100):0;
  var g=gradeOf(pct);
  var box=document.getElementById('result');
  box.hidden=false;
  box.innerHTML='<div class="res-score">客观题正确率：<b>'+score+' / '+total+'</b> （'+pct+'%）</div>'+
    '<div class="res-grade" style="background:'+g[1]+'">'+g[0]+'</div>'+
    '<div class="res-note">写作 / 口语请在上方展开的参考答案与评分要点自评（本卷主观题满分 '+SUBJMAX+' 分）。'+(missing? '<br>注：有 '+missing+' 题源题库仅提供参考答案文本、未给出逐题答案，未计入统计。':'')+'</div>';
  box.scrollIntoView({behavior:'smooth'});
  document.getElementById('btn-check').hidden=true;
  document.getElementById('btn-reset').hidden=false;
}
function resetta(){location.reload();}
document.addEventListener('play', function(e){
  if(e.target && e.target.tagName === 'AUDIO'){
    document.querySelectorAll('audio').forEach(function(a){ if(a!==e.target) a.pause(); });
  }
}, true);"""


def render_level(level_code, level_raw, level_line, sub_it, sub_zh, vol_num, theme_it, vol_label=''):
    _RADIO_SEQ[0] = 0
    lines = level_raw.split('\n')
    key_start = None
    for idx, s in enumerate(lines):
        if re.match(r'^\s*#{1,3}\s*✅', s) or ('✅' in s and '答案' in s and s.strip().startswith('#')):
            key_start = idx
            break
    if key_start is None:
        for idx, s in enumerate(lines):
            if '✅' in s and '答案与评分' in s:
                key_start = idx
                break
    main_lines = lines[:key_start] if key_start is not None else lines
    key_text = '\n'.join(lines[key_start:]) if key_start is not None else ''

    # 模块切分
    mods = []
    cur = None
    for s in main_lines:
        mm = re.match(r'^#{2,3}\s*(\d+)\s*\.\s*(.+)$', s.strip())
        if mm and 1 <= int(mm.group(1)) <= 5:
            cur = {'n': int(mm.group(1)), 'title': mm.group(2).strip(), 'lines': []}
            mods.append(cur)
        elif cur is not None:
            cur['lines'].append(s)

    answers = parse_answers(key_text)
    _PAIR_MAPS[id(answers.get('Analisi'))] = {
        m.group(1): m.group(2) for m in re.finditer(r'\b(A\d+)\s*=\s*(B\d+)\b', key_text)}
    try:
        write_refs, oral_scoring, oral_dims, oral_answers, oral_max = L.parse_subjective_refs(key_text)
    except Exception:
        write_refs, oral_scoring, oral_dims, oral_answers, oral_max = [], '', [], {}, '20'
    subj = {'write': write_refs, 'oral': oral_scoring, 'oral_dims': oral_dims,
            'oral_answers': oral_answers, 'oral_max': oral_max}

    finder = AudioFinder(vol_num, level_code)
    ctx = {'finder': finder, 'vol': vol_num, 'level': level_code}
    mod_html = []
    for j, m in enumerate(mods):
        mk = MOD_KEYS[m['n'] - 1]
        body_text = '\n'.join(m['lines'])
        if mk == 'Ascolto':
            body = render_ascolto(m['lines'], answers.get('Ascolto', {}), ctx)
        elif mk == 'Lettura':
            body = render_lettura(m['lines'], answers.get('Lettura', {}), ctx)
        elif mk == 'Analisi':
            body = render_analisi(m['lines'], answers.get('Analisi', {}), ctx)
        else:
            if mk == 'Scritta' and not write_refs:
                ex = L._extract_body_examples(body_text)
                if ex:
                    sj = dict(subj)
                    sj['write'] = ex
                else:
                    sj = subj
            else:
                sj = subj
            body_text = clean_md_tables(body_text)
            body = L.render_subjective(mk, body_text, sj, level_code, vol_num)
        title = '%d. %s（%s）' % (m['n'], mk, MOD_ZH[mk])
        mod_html.append('<section class="module"><h2>%s</h2>%s</section>' % (esc(title), clean_html_fragment(body)))

    name, _, _ = parse_level_header(level_line, level_code, {})
    sub = strip_md(sub_it)
    if sub_zh:
        sub = (sub + ' · ' + sub_zh) if sub else sub_zh
    intro = ''
    if theme_it:
        intro += '本级主题：%s。' % esc(theme_it)
    intro += ('CILS 五大模块：听力（Ascolto，真人意大利语音频 + 可折叠原文）、阅读（Lettura）、语法分析（Analisi delle strutture）、'
              '写作（Produzione scritta）、口语（Produzione orale）。提交后客观题自动判分；写作 / 口语点击「Verifica le risposte」后展开参考答案与评分要点供自评。')
    return ('<!DOCTYPE html><html lang="it"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>CILS %s — %s%s</title><style>%s</style></head><body>'
            '<header class="top"><nav class="topnav">'
            '<a href="index.html" class="back">← Indice CILS Vol.%d</a>'
            '<a href="../CILS.html" class="back">🏠 CILS 导航页</a></nav>'
            '<div class="ttl"><span class="lvl">%s</span> %s</div>'
            '<div class="sub">%s</div></header><main>'
            '<p class="intro">%s</p>%s'
            '<button id="btn-check" onclick="verifica()">Verifica le risposte（提交判分）</button>'
            '<button id="btn-reset" hidden onclick="resetta()">Ricomincia（重做）</button>'
            '<div id="result" hidden></div></main>'
            '<script>%s</script></body></html>' % (
                level_code, esc(name), (' · ' + esc(vol_label)) if vol_label else '', CILS_CSS,
                vol_num, level_code, esc(name), esc(sub), intro, '\n'.join(mod_html), CILS_JS))


def render_volume_index(vol_num, theme_zh, theme_it, sub_map):
    cards = []
    for code in LEVEL_ORDER:
        it, zh = sub_map.get(code, ('', ''))
        sub = it + (' · ' + zh if zh else '')
        cards.append('<a class="card" href="%s.html"><span class="lvl">%s</span>'
                     '<div class="nm">%s</div><div class="sb">%s</div></a>' % (
                         code, code, LEVEL_NAMES[code], esc(sub)))
    mz = re.match(r'^([^\w\s]+)\s*(.*)$', theme_zh or '')
    zh_body = mz.group(2) if mz else (theme_zh or '')
    emo = mz.group(1) if mz else VOL_EMOJI.get(vol_num, '')
    sub_line = ' '.join(x for x in (emo, ' · '.join(x for x in (theme_it, zh_body) if x)) if x)
    return ('<!DOCTYPE html><html lang="it"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>CILS 模拟题库 · 第%d卷（A1–C2）</title><style>%s</style></head><body>'
            '<header class="top"><nav class="topnav">'
            '<a href="../CILS.html" class="back">🏠 CILS 导航页</a></nav>'
            '<div class="ttl">CILS 模拟题库 · 第%d卷</div>'
            '<div class="sub">%s — 六个等级（A1–C2）考试页面</div></header>'
            '<main><p class="intro">本卷严格按锡耶纳大学（CILS）五大模块结构命题，宏观主题为「%s」，六级子主题螺旋上升。'
            '点击任意等级进入对应考试页面：含听力（真人发音音频 · 原文可折叠）、阅读、语法分析、写作、口语。'
            '提交后客观题自动判分，写作 / 口语展开参考答案与评分要点供自评。</p>'
            '<div class="index-grid">%s</div></main></body></html>' % (
                vol_num, CILS_CSS, vol_num, esc(sub_line), esc(theme_zh), '\n'.join(cards)))


VOL_EMOJI = {1: '🌍', 2: '👨‍👩‍👧‍👦', 3: '🏙️', 4: '🎓', 5: '🎭'}


def render_hub(meta):
    """CILS 导航页：与 CELI 导航页同版式，5 张卷卡片。"""
    cards = []
    for vn, tz, ti in meta:
        emo = VOL_EMOJI.get(vn, '')
        if emo and not re.match(r'^[^\w\s]', tz):
            tz = emo + ' ' + tz
        cards.append('<a class="vol" href="CILS_Vol%d_esami/index.html"><span class="vno">Vol.%d</span>'
                     '<div class="vt">%s</div><div class="vs">%s</div><div class="vgo">进入 →</div></a>' % (
                         vn, vn, esc(tz), esc(ti)))
    hub_css = """
:root{--wine:#0f766e;--wine2:#14b8a6;--ink:#23211f;--paper:#fbf8f4;--line:#e4ddd2}
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,"Segoe UI",Roboto,"Helvetica Neue","PingFang SC","Microsoft YaHei",sans-serif;color:var(--ink);background:var(--paper);line-height:1.65}
header.top{background:linear-gradient(135deg,var(--wine),var(--wine2));color:#fff;padding:34px 20px;text-align:center;box-shadow:0 2px 10px rgba(0,0,0,.15)}
header.top .home{display:inline-block;color:#eafffb;text-decoration:none;font-size:13px;border:1px solid rgba(255,255,255,.5);border-radius:999px;padding:3px 14px;margin-bottom:10px}
header.top .home:hover{background:rgba(255,255,255,.15)}
header.top .ttl{font-size:30px;font-weight:800}
header.top .sub{opacity:.92;margin-top:8px;font-size:15px}
main{max-width:980px;margin:0 auto;padding:30px 18px 90px}
.intro{background:#fff;border:1px solid var(--line);border-radius:14px;padding:16px 20px;color:#555;font-size:14px;line-height:1.8}
.vol-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:18px;margin-top:24px}
.vol{display:block;text-decoration:none;color:inherit;background:#fff;border:1px solid var(--line);border-radius:16px;padding:22px;box-shadow:0 1px 4px rgba(0,0,0,.05);transition:.15s}
.vol:hover{transform:translateY(-3px);border-color:var(--wine)}
.vol .vno{display:inline-block;background:var(--wine);color:#fff;border-radius:8px;padding:3px 12px;font-weight:800;font-size:14px}
.vol .vt{font-weight:700;margin:10px 0 6px;font-size:18px}
.vol .vs{font-size:13px;color:#666}
.vol .vgo{margin-top:12px;font-weight:700;color:var(--wine);font-size:14px}
footer{text-align:center;color:#999;font-size:13px;padding:20px}
footer a{color:var(--wine);text-decoration:none}
"""
    return ('<!DOCTYPE html>\n<html lang="it">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>CILS 模拟题库 · 全套（Vol.1–5，A1–C2）</title>\n<style>%s</style>\n</head>\n<body>\n'
            '<header class="top">\n  <a class="home" href="../index.html">← 返回首页 italiano-esami</a>\n'
            '  <div class="ttl">CILS 模拟题库 · 全套</div>\n'
            '  <div class="sub">Vol.1 – Vol.5 · 每卷 A1–C2 六级 · 真人意大利语发音音频 + 自动判分 + 口语评分系统</div>\n</header>\n<main>\n'
            '  <div class="intro">\n    本套题库严格按 CILS（锡耶纳大学 Università per Stranieri di Siena）近年真题五大模块结构命题，每卷一个宏观主题，六级子主题螺旋上升。'
            '每卷含听力（Ascolto，edge-tts 真人发音音频 + 可折叠原文）、阅读（Lettura）、语法分析（Analisi delle strutture）、写作（Produzione scritta）、口语（Produzione orale）五大模块。'
            '提交后客观题自动判分，写作 / 口语展开参考答案与评分要点供自评。点击任意卷进入对应考试页面。\n  </div>\n'
            '  <div class="vol-grid">\n%s\n  </div>\n</main>\n'
            '<footer>CILS 模拟题库生成系统 · 音频由 edge-tts (it-IT-ElsaNeural) 生成</footer>\n</body>\n</html>\n' % (
                hub_css, '\n'.join(cards)))


# =====================================================================
# 8. 主流程
# =====================================================================
def generate_volume(n, write=True):
    p = os.path.join(SRC_DIR, 'cils_v%d.md' % n)
    raw = open(p, encoding='utf-8').read()
    text = normalize_md(raw)
    vol_num, title_full, theme_zh, theme_it = parse_volume_meta(text)
    sub_map = extract_sub_map(text)
    levels = split_levels(text)
    vdir = os.path.join(OUT_BASE, 'CILS_Vol%d_esami' % vol_num)
    if write:
        os.makedirs(vdir, exist_ok=True)
        open(os.path.join(vdir, 'index.html'), 'w', encoding='utf-8').write(
            render_volume_index(vol_num, theme_zh, theme_it, sub_map))
    stats = {}
    for code in LEVEL_ORDER:
        if code not in levels:
            print('  !! missing level', code)
            continue
        hdr_line, body = levels[code]
        name, sub_it, sub_zh = parse_level_header(hdr_line, code, sub_map)
        doc = render_level(code, body, hdr_line, sub_it, sub_zh, vol_num, theme_it)
        if write:
            open(os.path.join(vdir, code + '.html'), 'w', encoding='utf-8').write(doc)
        stats[code] = len(doc)
    return vol_num, theme_zh, theme_it, stats


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if len(sys.argv) > 2:
        global OUT_BASE
        OUT_BASE = sys.argv[2]
    nums = list(range(1, 6)) if arg == 'all' else [int(arg)]
    meta = []
    for n in nums:
        print('Generating CILS Vol', n)
        vn, tz, ti, st = generate_volume(n)
        meta.append((vn, tz, ti))
        print('   sizes', st)
    if arg == 'all':
        hub = render_hub(meta)
        os.makedirs(OUT_BASE, exist_ok=True)
        open(os.path.join(OUT_BASE, 'CILS.html'), 'w', encoding='utf-8').write(hub)
        print('hub written', len(meta), 'volumes')


if __name__ == '__main__':
    main()
