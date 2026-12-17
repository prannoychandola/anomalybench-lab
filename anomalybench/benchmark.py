"""Reproduce the original held-out NAB benchmark in Python, with parity verification."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from .core import (DETECTORS,PROFILES,aggregate_nab,assign_development_files,evaluate_series,
                   finite,locate_windows,parse_series_csv,ratio,score_nab_profile)

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data/nab"
REFERENCE=ROOT/"results/nab-v1.1-report.json"
THRESHOLDS=[0.5,0.65,0.75,0.85,0.9,0.925,0.95,0.975,0.99,0.995]


def aggregate_detector(items,name):
    rows=[x["detectors"][name] for x in items]
    def total(key):
        return sum(x[key] for x in rows if finite(x[key]))
    tp,fp,fn,tn=(total(k) for k in ("tp","fp","fn","tn"))
    precision,recall=ratio(tp,tp+fp),ratio(tp,tp+fn)
    events,detected,alerts,matched=(total(k) for k in (
        "windowCount","detectedEvents","alertEpisodes","matchedAlertEpisodes"))
    delays=sum(x["meanDetectionDelayPoints"]*x["detectedEvents"] for x in rows if x["meanDetectionDelayPoints"] is not None)
    observations=sum(x["rows"] for x in items)
    runtime=total("runtimeMs")
    return {"nab":{p:aggregate_nab(rows,p) for p in PROFILES},
            "point":{"precision":precision,"recall":recall,"f1":ratio(2*precision*recall,precision+recall),
                     "tp":tp,"fp":fp,"fn":fn,"tn":tn},
            "events":{"total":events,"detected":detected,"recall":ratio(detected,events,None),
                      "meanDelayPoints":ratio(delays,detected,None),"alertEpisodes":alerts,
                      "matchedAlertEpisodes":matched,"alertPrecision":ratio(matched,alerts,None),
                      "falseAlertsPer1000CleanPoints":total("falseAlertEpisodes")/max(tn+fp,1)*1000},
            "runtime":{"milliseconds":runtime,"observations":observations,"observationsPerSecond":observations/(runtime/1000 or 1)},
            "files":len(items)}


def bootstrap(items,name,iterations=1000):
    if len(items)<2: return None
    seed=name+"|"+"|".join(sorted(x["file"] for x in items))
    state=int.from_bytes(hashlib.sha256(seed.encode()).digest()[:4],"little")
    metrics={k:[] for k in ("nabStandard","eventRecall","pointF1","falseAlertsPer1000CleanPoints")}
    for _ in range(iterations):
        sample=[]
        for _ in items:
            state=(state*1664525+1013904223)&0xffffffff
            sample.append(items[int(state/0x100000000*len(items))])
        r=aggregate_detector(sample,name)
        for k,v in zip(metrics,(r["nab"]["standard"]["normalized"],r["events"]["recall"],
                                r["point"]["f1"],r["events"]["falseAlertsPer1000CleanPoints"])):
            if finite(v): metrics[k].append(v)
    intervals={}
    for k,values in metrics.items():
        values.sort()
        intervals[k]={"lower95":values[math.floor(.025*len(values))],
                      "upper95":values[min(len(values)-1,math.floor(.975*len(values)))]} if values else None
    return {"method":"series-level percentile bootstrap","replicates":iterations,"intervals":intervals}


def summarize(items):
    summaries={}
    for name in DETECTORS:
        summaries[name]=aggregate_detector(items,name)
        summaries[name]["confidenceIntervals"]=bootstrap(items,name)
    return {"files":len(items),"observations":sum(x["rows"] for x in items),
            "windows":sum(x["labeledWindows"] for x in items),"detectors":summaries}


def run(data=DATA):
    labels=json.loads((data/"combined_windows.json").read_text(encoding="utf-8"))
    filenames=sorted(p.relative_to(data).as_posix() for p in data.rglob("*.csv"))
    if set(filenames)!=set(labels): raise ValueError("Dataset/label mismatch.")
    items=[]
    for file in filenames:
        records=parse_series_csv((data/file).read_text(encoding="utf-8-sig"))
        values=[r["value"] for r in records]
        windows=locate_windows(records,labels[file])
        scores,runtimes={},{}
        for name,detect in DETECTORS.items():
            start=perf_counter(); scores[name]=detect(values); runtimes[name]=(perf_counter()-start)*1000
        items.append({"file":file,"category":file.split("/")[0],"rows":len(records),
                      "labeledWindows":len(labels[file]),"scorableWindows":len(windows),
                      "nonMonotonicTransitions":sum(finite(a["time"]) and finite(b["time"]) and b["time"]<a["time"]
                                                    for a,b in zip(records,records[1:])),
                      "records":records,"locatedWindows":windows,"scores":scores,"runtimeMs":runtimes})
    assign_development_files(items)
    selections={}
    dev=[x for x in items if x["split"]=="development"]
    for name in DETECTORS:
        curve=[{"threshold":threshold,"raw":sum(score_nab_profile(x["records"],x["scores"][name],x["locatedWindows"],
                                                                  PROFILES["standard"],threshold)["raw"] for x in dev)}
               for threshold in THRESHOLDS]
        selections[name]={"threshold":max(curve,key=lambda x:(x["raw"],x["threshold"]))["threshold"],"developmentCurve":curve}
    fields=("threshold","rawNabScores","windowCount","detectedEvents","meanDetectionDelayPoints",
            "alertEpisodes","matchedAlertEpisodes","falseAlertEpisodes","tp","fp","fn","tn")
    public=[]
    for x in items:
        detectors={}
        for name in DETECTORS:
            m=evaluate_series(x["records"],x["scores"][name],labels[x["file"]],selections[name]["threshold"])
            detectors[name]={**{k:m[k] for k in fields},"runtimeMs":x["runtimeMs"][name]}
        public.append({**{k:x[k] for k in ("file","category","split","rows","labeledWindows","scorableWindows","nonMonotonicTransitions")},
                       "detectors":detectors})
    dev,test=([x for x in public if x["split"]==s] for s in ("development","test"))
    dev_summary,test_summary=summarize(dev),summarize(test)
    revision=re.search(r"revision ([0-9a-f]{40})",(data/"SOURCE.txt").read_text(encoding="utf-8"),re.I)
    return {"project":"AnomalyBench Lab","schemaVersion":3,"generatedAt":datetime.now(timezone.utc).isoformat(),
        "dataset":{"name":"Numenta Anomaly Benchmark","version":"v1.1","revision":revision.group(1) if revision else "unknown",
                   "seriesCount":len(public),"observations":sum(x["rows"] for x in public),
                   "labeledWindows":sum(x["labeledWindows"] for x in public),"scorableWindows":sum(x["scorableWindows"] for x in public),
                   "source":"https://github.com/numenta/NAB","license":"MIT; see data/nab/LICENSE.txt"},
        "methodology":{"split":"Deterministic 30% development / 70% held-out test split, stratified by NAB data category using SHA-256 file ordering.",
                       "thresholdSelection":"One global threshold per detector selected by maximizing the NAB standard-profile score on development files only; applied unchanged to held-out files.",
                       "thresholds":selections,"thresholdCandidates":THRESHOLDS,"scoreTransform":"1 - exp(-z / 5)",
                       "probationaryFraction":0.15,"labelsUsedForFinalTestSelection":False,"sourceRowOrderPreserved":True,
                       "nonMonotonicTransitions":sum(x["nonMonotonicTransitions"] for x in public),"nabProfiles":list(PROFILES),
                       "confidenceIntervals":"95% percentile cluster bootstrap over held-out series, 1,000 deterministic replicates; intervals summarize between-series variation.",
                       "scoreCaveat":"Uses the NAB time-window scoring formulation and corpus-local null/perfect normalization. Scores are not leaderboard results; NAB leaderboard protocols optimize thresholds over their full corpus."},
        "development":dev_summary,"test":test_summary,
        "testCategories":{c:summarize([x for x in test if x["category"]==c]) for c in sorted({x["category"] for x in test})},
        "detectors":{name:{"threshold":selections[name]["threshold"],"test":test_summary["detectors"][name]} for name in DETECTORS},
        "series":public}


def compare(expected,actual,path=()):
    key=path[-1] if path else ""
    if path==("generatedAt",) or (len(path)>1 and path[-2]=="runtime" and key in ("milliseconds","observationsPerSecond")) or (path[:1]==("series",) and key=="runtimeMs"):
        return
    if finite(expected) and finite(actual):
        if not math.isclose(expected,actual,rel_tol=1e-9,abs_tol=1e-9):
            raise AssertionError(f"Report mismatch at {path}: {expected} != {actual}")
    elif isinstance(expected,dict) and isinstance(actual,dict) and expected.keys()==actual.keys():
        for k in expected: compare(expected[k],actual[k],path+(k,))
    elif isinstance(expected,list) and isinstance(actual,list) and len(expected)==len(actual):
        for i,(a,b) in enumerate(zip(expected,actual)): compare(a,b,path+(i,))
    elif type(expected) is not type(actual) or expected!=actual:
        raise AssertionError(f"Report mismatch at {path}: {str(expected)[:100]} != {str(actual)[:100]}")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=ROOT/"results/nab-python-report.json")
    parser.add_argument("--verify",type=Path,help="Compare with a reference report; ignore runtime and generation timestamp.")
    args=parser.parse_args()
    report=run()
    if args.verify:
        compare(json.loads(args.verify.read_text(encoding="utf-8")),report)
        print("Verified numerical and structural parity against the reference report.")
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    for name,summary in report["test"]["detectors"].items():
        print(f"{name}: NAB standard {summary['nab']['standard']['normalized']:.2f}; event recall {summary['events']['recall']:.1%}")


if __name__=="__main__": main()
