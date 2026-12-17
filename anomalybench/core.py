"""Causal detectors, timestamp alignment and NAB-style scoring (stdlib only)."""
from __future__ import annotations

import csv
import hashlib
import math
from datetime import datetime, timezone
from statistics import median

PROFILES = {
    "standard": {"tpWeight": 1, "fpWeight": 0.11, "fnWeight": 1},
    "reward_low_FP_rate": {"tpWeight": 1, "fpWeight": 0.22, "fnWeight": 1},
    "reward_low_FN_rate": {"tpWeight": 1, "fpWeight": 0.11, "fnWeight": 2},
}


def finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def parse_timestamp(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = dt.astimezone(timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)
        return delta.days * 86400000 + delta.seconds * 1000 + delta.microseconds // 1000
    except (ValueError, OverflowError):
        return None


def parse_series_csv(text):
    lines = [line for line in text.lstrip("\ufeff").splitlines() if line.strip()]
    try:
        rows = list(csv.reader(lines, strict=True))
    except csv.Error as exc:
        raise ValueError("Malformed CSV.") from exc
    if len(rows) < 2:
        raise ValueError("CSV has no observation rows.")
    headers = [x.strip().lower() for x in rows[0]]
    if len(headers) != len(set(headers)) or not {"timestamp", "value"} <= set(headers):
        raise ValueError("CSV requires unique timestamp and value columns.")
    ti, vi = headers.index("timestamp"), headers.index("value")
    records = []
    for n, cells in enumerate(rows[1:], 2):
        if len(cells) != len(headers):
            raise ValueError(f"Row {n} has an unexpected column count.")
        timestamp = cells[ti].strip() or None
        time = parse_timestamp(timestamp)
        value = float(cells[vi].strip())
        if not finite(value) or (timestamp is not None and time is None):
            raise ValueError(f"Row {n} contains invalid data.")
        records.append({"timestamp": timestamp, "time": time, "value": value})
    return records


def validate_values(values, **options):
    if any(not finite(x) for x in values):
        raise ValueError("Detector input must contain finite numbers.")
    for name, value in options.items():
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError(f"{name} must be a positive integer.")


def probability(z):
    return max(0, min(1, 1 - math.exp(-max(0, z) / 5)))


def robust_scale(values, center):
    deviations = [abs(x - center) for x in values]
    mad = median(deviations)
    floor = max(1e-8, abs(center) * 1e-8)
    if mad > floor:
        return 1.4826 * mad
    nonzero = [x for x in deviations if x > floor]
    return max(floor, 1.4826 * median(nonzero)) if len(nonzero) >= 3 else floor


def rolling_mad(values, window=48, min_history=12):
    validate_values(values, window=window, min_history=min_history)
    scores = []
    for i, value in enumerate(values):
        history = values[max(0, i-window):i]
        if len(history) < min_history:
            scores.append(0)
        else:
            center = median(history)
            scores.append(probability(abs(value-center) / robust_scale(history, center)))
    return scores


def adaptive_ewma(values, alpha=0.08, warmup=24):
    validate_values(values, warmup=warmup)
    if not finite(alpha) or not 0 < alpha <= 1:
        raise ValueError("alpha must be in (0,1].")
    scores = [0] * len(values)
    if len(values) <= warmup:
        return scores
    mean = sum(values[:warmup]) / warmup
    variance = sum((x-mean)**2 for x in values[:warmup]) / warmup
    for i in range(warmup, len(values)):
        scale = max(math.sqrt(variance), abs(mean)*1e-8, 1e-8)
        error = values[i] - mean
        scores[i] = probability(abs(error)/scale)
        mean += alpha * error
        variance = (1-alpha) * (variance + alpha*error*error)
    return scores


def seasonal_residual(values, period=48, residual_window=48, min_history=12):
    validate_values(values, period=period, residual_window=residual_window, min_history=min_history)
    scores, residuals = [0]*len(values), []
    for i in range(period, len(values)):
        residual = values[i] - values[i-period]
        history = residuals[-residual_window:]
        if len(history) >= min_history:
            center = median(history)
            scores[i] = probability(abs(residual-center)/robust_scale(history, center))
        residuals.append(residual)
    return scores


DETECTORS = {"Rolling robust z-score": rolling_mad, "Adaptive EWMA residual": adaptive_ewma,
             "Seasonal residual (lag 48)": seasonal_residual}


def scaled_sigmoid(position):
    return -1 if position > 3 else 2/(1+math.exp(5*position))-1


MAX_TP = scaled_sigmoid(-1)


def validate_evaluation(records, scores, threshold, probation):
    if len(records) != len(scores):
        raise ValueError("Records and scores must align.")
    if not finite(threshold) or not 0 <= threshold <= 1 or not finite(probation) or not 0 <= probation < 1:
        raise ValueError("Invalid threshold or probation.")
    if any(not finite(s) or not 0 <= s <= 1 for s in scores):
        raise ValueError("Invalid score.")


def locate_windows(records, raw_windows):
    times = [(i, r["time"]) for i, r in enumerate(records) if finite(r["time"])]
    windows = []
    for pair in raw_windows or []:
        if not isinstance(pair, list) or len(pair) != 2:
            continue
        a, b = map(parse_timestamp, pair)
        if a is None or b is None or b < a:
            continue
        indices = [i for i, t in times if a <= t <= b]
        row = {"rawStart": pair[0], "rawEnd": pair[1]}
        if indices:
            row.update(start=min(indices), end=max(indices))
        elif times:
            i = min(times, key=lambda item: abs(item[1]-(a+b)/2))[0]
            row.update(start=i, end=i, snapped=True)
        else:
            continue
        windows.append(row)
    return sorted(windows, key=lambda w: (w["start"], w["end"]))


def score_nab_profile(records, scores, windows, profile, threshold=0.5, probationary_percent=0.15):
    validate_evaluation(records, scores, threshold, probationary_percent)
    tpw, fpw, fnw = (profile[k] for k in ("tpWeight","fpWeight","fnWeight"))
    probation = int(min(math.floor(probationary_percent*len(records)), probationary_percent*5000))
    active = [w for w in windows if w["end"] >= probation]
    predictions = [i >= probation and finite(r["time"]) and score >= threshold
                   for i, (r, score) in enumerate(zip(records, scores))]
    labels, per_window = [-1]*len(records), [-fnw]*len(active)
    for k,w in enumerate(active):
        start,end = w["start"],w["end"]
        width = end-start+1
        for i in range(max(start,probation),end+1):
            labels[i] = k
            if predictions[i]:
                per_window[k] = max(per_window[k], scaled_sigmoid(-(end-i+1)/width)*tpw/MAX_TP)
    fp_score, previous, cursor = 0,None,0
    for i in range(probation,len(records)):
        while cursor < len(active) and active[cursor]["end"] < i:
            previous = active[cursor]
            cursor += 1
        if not predictions[i] or labels[i] >= 0:
            continue
        if previous is None:
            fp_score -= fpw
        else:
            width = previous["end"]-previous["start"]+1
            fp_score += scaled_sigmoid(abs(previous["end"]-i)/max(width-1,1))*fpw
    return {"raw":sum(per_window)+fp_score,"predictions":predictions,"probation":probation,
            "activeWindows":active,"labels":labels}


def episodes(indices):
    result = []
    for i in indices:
        if result and i == result[-1][1]+1:
            result[-1][1] = i
        else:
            result.append([i,i])
    return result


def match_alerts(alerts, windows):
    matched_windows, matched_alerts = set(), set()
    for a,(start,end) in enumerate(alerts):
        best, overlap = None,0
        for j,w in enumerate(windows):
            n = min(end,w["end"])-max(start,w["start"])+1
            if j not in matched_windows and n > overlap:
                best, overlap = j,n
        if best is not None:
            matched_windows.add(best)
            matched_alerts.add(a)
    return matched_alerts


def ratio(a,b,default=0):
    return a/b if b else default


def evaluate_series(records,scores,raw_windows,threshold=0.5):
    windows = locate_windows(records,raw_windows)
    standard = score_nab_profile(records,scores,windows,PROFILES["standard"],threshold)
    active, prediction, probation = standard["activeWindows"],standard["predictions"],standard["probation"]
    truth = [False]*len(records)
    for w in windows:
        truth[w["start"]:w["end"]+1] = [True]*(w["end"]-w["start"]+1)
    tp=fp=fn=tn=0
    for i,r in enumerate(records):
        if i < probation or not finite(r["time"]):
            continue
        if truth[i] and prediction[i]: tp+=1
        elif truth[i]: fn+=1
        elif prediction[i]: fp+=1
        else: tn+=1
    precision, recall = ratio(tp,tp+fp),ratio(tp,tp+fn)
    delays = []
    for w in active:
        first = max(w["start"],probation)
        hit = next((i for i in range(first,w["end"]+1) if prediction[i]),None)
        if hit is not None: delays.append(hit-first)
    alerts=episodes(i for i,p in enumerate(prediction) if p)
    matched=len(match_alerts(alerts,active))
    return {"threshold":threshold,"probationRows":probation,"windowCount":len(active),
            "rawNabScores":{k:score_nab_profile(records,scores,windows,v,threshold)["raw"] for k,v in PROFILES.items()},
            "tp":tp,"fp":fp,"fn":fn,"tn":tn,"precision":precision,"recall":recall,
            "f1":ratio(2*precision*recall,precision+recall),"eventRecall":ratio(len(delays),len(active),None),
            "detectedEvents":len(delays),"meanDetectionDelayPoints":ratio(sum(delays),len(delays),None),
            "alertEpisodes":len(alerts),"matchedAlertEpisodes":matched,"falseAlertEpisodes":len(alerts)-matched,
            "alertPrecision":ratio(matched,len(alerts),None),"falseAlertEpisodesPer1000CleanPoints":(len(alerts)-matched)/max(tn+fp,1)*1000,
            "prediction":prediction,"windows":active}


def aggregate_nab(series,profile_name):
    profile=PROFILES[profile_name]
    raw=sum(x["rawNabScores"][profile_name] for x in series)
    windows=sum(x["windowCount"] for x in series)
    null=-profile["fnWeight"]*windows
    perfect=profile["tpWeight"]*windows
    return {"raw":raw,"normalized":ratio(100*(raw-null),perfect-null,None),
            "nullScore":null,"perfectScore":perfect,"windowCount":windows}


def assign_development_files(items,fraction=.3):
    if not 0<fraction<1: raise ValueError("Invalid development fraction.")
    groups={}
    for item in items: groups.setdefault(item["category"],[]).append(item)
    for group in groups.values():
        group.sort(key=lambda item:(hashlib.sha256(item["file"].encode()).hexdigest(),item["file"]))
        count=max(1,math.floor(len(group)*fraction))
        for i,item in enumerate(group): item["split"]="development" if i<count else "test"
    return items


def build_series(entry, records, raw_windows, report):
    fields=("precision","recall","f1","eventRecall","detectedEvents","windowCount",
            "meanDetectionDelayPoints","falseAlertEpisodes","alertEpisodes","alertPrecision")
    models={}
    values=[r["value"] for r in records]
    for name,detect in DETECTORS.items():
        scores=detect(values)
        threshold=report["detectors"][name]["threshold"]
        m=evaluate_series(records,scores,raw_windows,threshold)
        models[name]={"threshold":threshold,"scores":scores,"predictions":m["prediction"],
                      "metrics":{"nab":m["rawNabScores"]["standard"],**{k:m[k] for k in fields}}}
    return {**{k:entry[k] for k in ("file","category","split")},"records":records,
            "windows":[[w["start"],w["end"]] for w in locate_windows(records,raw_windows)],"models":models}
