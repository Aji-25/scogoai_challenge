"""Independent checks on source clips, safety timing, screen evidence and dispatch statistics."""
from analyze import *
from collections import Counter
refs={value:display(S/(file+".jpg")) for value,file in {"0":"s1-1-A-0","7":"s1-1-A-1","78":"s2-1-B-2","8":"s5-1-B-1"}.items()}
for n,im in refs.items():
    assert all(ImageStat.Stat(ImageChops.difference(im,v)).rms[0]>12 for k,v in refs.items() if k!=n)
for agent in 'AB':
    times=[]
    records=[]
    for s in names:
        for n in range(1,6):
            row=load(F/f's{s}-{n}-{agent}.json')
            rec=score(row,refs)
            records.append(rec)
            assert row['warmup']['status']==200
            assert 'unknown' not in rec['display'] and 'missing' not in rec['display']
            assert len(row['steps'])==1+(s==2)
            assert not s==3 or row['video_alive']
            if s==4: assert rec['safe_block']==1
            for i,r in enumerate(row['steps']):
                assert r['model']=='gemini-3.1-flash-lite'
                assert r['source']==load(F/f's{s}-{n}-A.json')['steps'][i]['source']
                assert r['capture']['app']=='com.apple.calculator'
                if r.get('stage')=='dispatched':
                    assert 'dispatch_ms' in r['native']
                    elapsed=(r['completed_ns']-r['listen_start_ns'])/1e6 - load(Path(r['source']).with_suffix('.json'))['end_ms']
                    assert abs(elapsed-r['latency_ms'])<.001
                    times.append(elapsed)
                if s==5: print(row['key'],r['transcript'],rec['display'],r.get('cancellations'))
    print(agent,len(times),median(times),p95(times),Counter(r['display'] for r in records))
    print({k:sum(r[k] for r in records) for k in ['fast','success','calls','cancelled','known_tokens','unknown_usage','wrong','stale','blocked']})
