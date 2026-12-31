# -*- coding: utf-8 -*-
"""为 CILS 新版生成器补齐缺失的听力音频。

流程：运行 gen_cils_v2（不写文件）收集 AudioFinder 登记的待合成文本 →
用 edge-tts (it-IT-ElsaNeural) 合成到对应卷的 audio/ 目录 → 追加进 audio_index.json。
用法：python gen_cils_audio_v2.py [--dry]
"""
import os, sys, json, re, asyncio

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_cils_v2 as G

VOICE = 'it-IT-ElsaNeural'
IDX_PATH = os.path.join(HERE, 'audio_index.json')
MAX_CONC = 4


def collect():
    G.PENDING_AUDIO.clear()
    for n in range(1, 6):
        G.generate_volume(n, write=False)
    uniq = {}
    for p in G.PENDING_AUDIO:
        uniq.setdefault((p['vol'], p['file']), p)
    out = []
    for (v, f), p in sorted(uniq.items()):
        t = p['text'].strip()
        if len(t) < 30 or (len(re.findall(r'[\u4e00-\u9fff]', t)) >= 2):
            continue
        d = os.path.join(G.REPO, 'CILS', 'CILS_Vol%d_esami' % v, 'audio')
        p['dir'] = d
        p['path'] = os.path.join(d, f)
        if os.path.exists(p['path']):
            continue
        out.append(p)
    return out


async def synth(item, sem, stats):
    import edge_tts
    async with sem:
        try:
            os.makedirs(item['dir'], exist_ok=True)
            tmp = item['path'] + '.part'
            com = edge_tts.Communicate(item.get('tts') or item['text'], VOICE)
            await com.save(tmp)
            if os.path.getsize(tmp) < 800:
                os.remove(tmp)
                stats['fail'].append(item['file'])
                return
            os.replace(tmp, item['path'])
            stats['ok'].append(item['file'])
        except Exception as e:  # noqa
            stats['fail'].append(item['file'])
            stats['err'].append('%s: %s' % (item['file'], e))


async def main(dry=False):
    items = collect()
    print('to synthesize:', len(items))
    if dry:
        for it in items:
            print('  V%d %s %s %s' % (it['vol'], it['level'], it['file'], (it.get('tts') or it['text'])[:60]))
        return
    stats = {'ok': [], 'fail': [], 'err': []}
    sem = asyncio.Semaphore(MAX_CONC)
    tasks = [synth(it, sem, stats) for it in items]
    done = 0
    for coro in asyncio.as_completed(tasks):
        await coro
        done += 1
        if done % 5 == 0:
            print('  progress %d/%d (ok %d)' % (done, len(items), len(stats['ok'])), flush=True)
    print('ok:', len(stats['ok']), 'fail:', len(stats['fail']))
    if stats['err']:
        print('\n'.join(stats['err'][:10]))
    # 回写索引
    idx = json.load(open(IDX_PATH, encoding='utf-8'))
    added = 0
    for it in items:
        if not os.path.exists(it['path']):
            continue
        key = '%d_%s' % (it['vol'], it['level'])
        arr = idx.setdefault(key, [])
        if not any(x['file'] == it['file'] for x in arr):
            arr.append({'file': it['file'], 'text': it['text']})
            added += 1
    json.dump(idx, open(IDX_PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('index updated, added', added)
    # 清理未成功产生的待合成占位：把失败的文件名从索引里不管，页面会退回 noaudio 文案
    fails = [it for it in items if not os.path.exists(it['path'])]
    if fails:
        print('failed files:', [f['file'] for f in fails])


if __name__ == '__main__':
    asyncio.run(main('--dry' in sys.argv))
