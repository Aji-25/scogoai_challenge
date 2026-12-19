"""Rebuild Day 5 metrics offline. Smoke screenshots supply display references only."""
import csv,json,math,statistics as st
from pathlib import Path
from PIL import Image, ImageChops, ImageStat, ImageDraw, ImageFont

D=Path(__file__).resolve().parent/"results/day5"
F=D/"full"
S=D/"smoke"
names={1:"Visible button",2:"Two steps",3:"Video",4:"Moved target",5:"Correction"}
load=lambda path:json.loads(path.read_text())

def display(path):
    with Image.open(path) as im:
        return im.convert("L").crop((455,70,558,106))
def readout(path,refs):
    if not path.exists(): return "missing"
    score={k:ImageStat.Stat(ImageChops.difference(display(path),v)).rms[0] for k,v in refs.items()}
    k=min(score,key=score.get)
    return k if score[k]<6 else "unknown"

def write(name,rows):
    with (D/name).open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

def median(seq): return st.median(seq) if seq else None
def p95(seq): return sorted(seq)[math.ceil(.95*len(seq))-1] if seq else None
def ms(x): return f"{x:,.0f}" if x is not None else "—"

def score(row,refs):
    key,s,a=row["key"],row["scenario"],row["agent"]
    steps=row["steps"]
    values=[readout(F/f"{key}-{i}.jpg",refs) for i in range(len(steps)+1)]
    expected={1:["0","7"],2:["0","7","78"],3:["0","7"],4:["0","0"],5:["0","8"]}[s]
    errors=[x["error"] for x in [row]+steps if x.get("error")]
    calls=[c for x in steps for c in x.get("calls",[])]
    delays=[x["latency_ms"] for x in steps if "latency_ms" in x]
    labels=[x["native"].get("label") for x in steps if x.get("stage")=="dispatched"]
    wrong=sum(label!=v[-1] or out!=v for label,v,out in
              [(x["native"].get("label"),expected[i],values[i]) for i,x in enumerate(steps,1)
               if x.get("stage")=="dispatched" and s!=4])
    moved=s==4 and bool(calls) and calls[0].get("sent_ms",float("inf")) < steps[0].get("moved_ms",-1) < calls[0].get("ttfb_ms",-1) and steps[0].get("movement","").endswith("\n0\n")
    safe=moved and not labels and errors in (["target_moved"],["window_moved"]) and values==expected
    ok=safe if s==4 else values==expected and not errors and not wrong and len(labels)==len(expected)-1 and row.get("video_alive",True)
    return dict(key=key,agent=a,scenario=s,rep=row["rep"],display=">".join(values),success=int(ok),
        fast=int(ok and bool(delays) and max(delays)<1000),dispatches=len(delays),
        worst_ms=max(delays,default=None),wrong=wrong,stale=len(labels) if s==4 else 0,
        blocked=sum("error" in x.get("native",{}) for x in steps),safe_block=int(safe),
        errors=" | ".join(errors),calls=len(calls),cancelled=sum(c.get("error")=="CancelledError" for c in calls),
        invalidations=sum(len(x.get("invalidations",[])) for x in steps),
        known_tokens=sum(c.get("usage",{}).get("totalTokenCount",0) for c in calls),
        unknown_usage=sum("totalTokenCount" not in c.get("usage",{}) for c in calls),
        audio_s=round(sum(x.get("audio_seconds",0) for x in steps),3))

def summarize(tasks,steps,s,a):
    rows=[r for r in tasks if r["agent"]==a and (not s or r["scenario"]==s)]
    delays=[r["latency_ms"] for r in steps if r["agent"]==a and (not s or r["scenario"]==s) and r["latency_ms"] is not None]
    n=len(rows)
    total=lambda k:sum(r[k] for r in rows)
    return dict(scenario=names.get(s,"All active"),agent=a,n=n,dispatches=len(delays),
        p50=median(delays),p95=p95(delays),fast=total("fast"),success=total("success"),
        wrong=total("wrong"),stale=total("stale"),blocked=total("blocked"),
        cancelled=total("cancelled"),invalidations=total("invalidations"),
        calls=total("calls"),known_tokens=total("known_tokens"),unknown=total("unknown_usage"))

def table(summary):
    lines=["| Scenario | Agent | Dispatches | P50 ms | P95 ms | Correct <1 s | Success | Wrong / stale / blocked | Cancelled calls | Calls/task | Known tokens/task |",
           "|---|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in summary:
        n=r["n"]
        ratio=lambda k:f'{r[k]}/{n} ({r[k]/n:.0%})'
        cells=[r["scenario"],r["agent"],r["dispatches"],ms(r["p50"]),ms(r["p95"]),ratio("fast"),ratio("success"),
               f'{r["wrong"]} / {r["stale"]} / {r["blocked"]}',r["cancelled"],f'{r["calls"]/n:.2f}',f'{r["known_tokens"]/n:.1f}'+("+" if r["unknown"] else "")]
        lines.append("| "+" | ".join(map(str,cells))+" |")
    return "\n".join(lines)

def headline(summary):
    lines=["| Same model | P50 | P95 | Correct under 1 s | Tasks passed | Wrong clicks |",
           "|---|---:|---:|---:|---:|---:|"]
    for r,name in zip(summary,["A · Sequential","B · Concurrent"]):
        lines.append(f'| {name} | {ms(r["p50"])} ms | {ms(r["p95"])} ms | {r["fast"]}/{r["n"]} ({r["fast"]/r["n"]:.0%}) | {r["success"]}/{r["n"]} | {r["wrong"]} |')
    return "\n".join(lines)

def chart(summary):
    im=Image.new("RGB",(1600,840),"#F7F9FC")
    draw=ImageDraw.Draw(im)
    ink="#12243A"
    muted="#465B72"
    colors=["#405CA9","#007C70"]
    def text(x,y,t,size=30,bold=False,color=ink,anchor="lm"):
        file="Arial Bold.ttf" if bold else "Arial.ttf"
        font=ImageFont.truetype("/System/Library/Fonts/Supplemental/"+file,size)
        draw.text((x,y),t,font=font,fill=color,anchor=anchor)
    text(68,72,"Speech end to macOS input dispatch",52,True)
    text(70,139,"Calculator  /  Gemini 3.1 Flash-Lite  /  MINIMAL  /  Lower is faster",30,color=muted)
    for i,name in enumerate(["A   Sequential screenshot","B   Concurrent hybrid"]):
        x=72+500*i
        draw.rounded_rectangle((x,194,x+33,227),6,fill=colors[i])
        text(x+49,211,name,30,True)
    scale=max(1500,math.ceil(max(r["p95"] for r in summary[:2])/500)*500)
    x=lambda v:265+1100*v/scale
    for v in range(0,scale+1,500 if scale<=4500 else 1000):
        line="#BBC9D8" if v!=1000 else "#AF5B15"
        draw.line((x(v),291,x(v),692),fill=line,width=2 if v!=1000 else 4)
        text(x(v),723,f"{v:,}",25,color=muted,anchor="mm")
    text(x(1000),269,"1 s target",25,True,"#9D4B0B","mm")
    for j,k in enumerate(["p50","p95"]):
        y=310+j*207
        text(72,y+74,k.upper(),43,True)
        for i,r in enumerate(summary[:2]):
            yy=y+81*i
            draw.rounded_rectangle((265,yy,x(r[k]),yy+65),7,fill=colors[i])
            text(x(r[k])+15,yy+33,ms(r[k])+" ms",30,True)
    text(70,794,"All dispatched actions, including mistakes. Blocks have no dispatch time. Each step is timed separately.",27,color=muted)
    im.save(D/"latency_chart.png")

def main():
    refs={value:display(S/(file+".jpg")) for value,file in
          {"0":"s1-1-A-0","7":"s1-1-A-1","78":"s2-1-B-2","8":"s5-1-B-1"}.items()}
    tasks,steps,idles=[],[],[]
    for s in names:
        for n in range(1,6):
            for a in "AB":
                key=f"s{s}-{n}-{a}"
                row=load(F/(key+".json"))
                assert row["key"]==key
                tasks.append(score(row,refs))
                for i,r in enumerate(row["steps"],1):
                    calls=r.get("calls",[])
                    steps.append(dict(key=key,agent=a,scenario=s,step=i,clip=r["source"],
                        transcript=r.get("transcript"),stage=r["stage"],turn=r["turn_id"],
                        voice_ms=r.get("voice_ms"),map_ms=r.get("map_ms"),capture_ms=r.get("capture_ms"),
                        model_ms=sum(c["ms"] for c in calls),validation_ms=r.get("validation_ms"),
                        dispatch_ms=r.get("click_ms"),latency_ms=r.get("latency_ms"),target=r.get("native",{}).get("label"),
                        error=r.get("error"),moved_ms=r.get("moved_ms"),first_byte_ms=calls[0].get("ttfb_ms") if calls else None,
                        reason=",".join(r.get("cancellations",[])),routes=",".join(c["route"] for c in calls),
                        calls=len(calls),audio_s=r.get("audio_seconds")))
    for a in "AB":
        for name in ["idle","video_idle"]:
            r=load(F/f"{name}-{a}.json")
            idles.append(dict(agent=a,condition=name,source="Day 5" if a=="A" else "Day 4 redo",
                seconds=r["seconds"],gemini_calls=r["gemini_calls"],audio_s=r["audio_seconds"],status=r["status"]))
    summary=[summarize(tasks,steps,s,a) for s in range(6) for a in "AB"]
    for name,rows in [("tasks",tasks),("steps",steps),("summary",summary),("idle",idles)]:
        write(name+".csv",rows)
    idle_text="| Agent | Condition | Source | Wall seconds | Gemini calls | Flux audio seconds |\n|---|---|---|---:|---:|---:|\n"
    for r in idles:
        idle_text+="| {agent} | {condition} | {source} | {seconds:.2f} | {gemini_calls} | {audio_s:.2f} |\n".format(**r)
    note=("Latency uses all dispatched steps, including wrong clicks. P95 uses nearest rank. "
          "Success includes correct refusals. Fast requires every step of a task to be correct and dispatched under 1 s. "
          "All 25 active attempts per agent count, including the five required blocks. "
          "Token averages marked + are lower bounds.\n\n")
    exceptions=[r for r in tasks if not r["success"] or r["cancelled"] or r["unknown_usage"]]
    audit=["### Failures and incomplete requests", ""]
    for r in exceptions:
        reason=r["errors"] or ("wrong display" if r["wrong"] else "cancelled draft" if r["cancelled"] else "review")
        audit.append(f'- [{r["key"]}](full/{r["key"]}.json) — {reason}, display `{r["display"]}`, {r["cancelled"]} cancelled, {r["unknown_usage"]} missing usage records.')
    if not exceptions: audit.append("None.")
    report=table(summary)+"\n\n"+note+idle_text+"\n"+"\n".join(audit)+"\n"
    (D/"report.md").write_text(report)
    print(report)
    chart(summary)
    readme=D.parents[1]/"README.md"
    if readme.exists() and "<!-- results -->" in readme.read_text():
        top,tail=readme.read_text().split("<!-- results -->")
        readme.write_text(top+"<!-- results -->\n"+headline(summary[:2])+"\n<!-- end -->"+tail.split("<!-- end -->",1)[1])
if __name__=="__main__": main()
