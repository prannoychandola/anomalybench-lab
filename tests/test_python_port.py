import json
import math
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request,urlopen

from anomalybench.benchmark import DATA,REFERENCE,compare
from anomalybench.core import (DETECTORS,assign_development_files,parse_series_csv,parse_timestamp,
                              evaluate_series,locate_windows,aggregate_nab,rolling_mad,adaptive_ewma,seasonal_residual)
from anomalybench.dashboard import create_server,build_pages


class PythonPortTests(unittest.TestCase):
    def test_causality_flat_history_and_validation(self):
        values=[0.0]*80+[100.0]+[0.0]*20
        for detect in DETECTORS.values():
            full=detect(values)
            self.assertEqual(full[:81],detect(values[:81]))
            self.assertTrue(all(math.isfinite(x) and 0<=x<=1 for x in full))
            self.assertGreater(full[80],.9)
            with self.assertRaises(ValueError): detect([float("nan")])

    def test_utc_and_csv(self):
        self.assertEqual(parse_timestamp("2015-03-08 02:30:00"),parse_timestamp("2015-03-08T02:30:00Z"))
        rows=parse_series_csv("timestamp,value\n2015-01-01 00:00:00,1\n,2\n")
        self.assertIsNone(rows[1]["time"])
        for text in ("timestamp,value,value\n,1,2","timestamp,value\n,NaN","timestamp,value\nwrong,1"):
            with self.assertRaises(ValueError): parse_series_csv(text)

    def test_reference_split_and_series_metrics(self):
        report=json.loads(REFERENCE.read_text())
        rows=[{"file":x["file"],"category":x["category"]} for x in report["series"]]
        assign_development_files(rows)
        self.assertEqual([r["split"] for r in rows],[r["split"] for r in report["series"]])
        entry=next(x for x in report["series"] if x["split"]=="test")
        records=parse_series_csv((DATA/entry["file"]).read_text())
        labels=json.loads((DATA/"combined_windows.json").read_text())
        for name,detect in DETECTORS.items():
            prev=entry["detectors"][name]
            m=evaluate_series(records,detect([r["value"] for r in records]),labels[entry["file"]],prev["threshold"])
            for field in ("tp","fp","fn","tn","rawNabScores","detectedEvents","windowCount"):
                compare(prev[field],m[field])

    def test_http_and_pages_payload(self):
        server=create_server(port=0,report_path=REFERENCE)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        base=f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(base+"/api/health") as r: self.assertEqual(json.load(r)["series"],58)
            with urlopen(base+"/api/report") as r: report=json.load(r)
            file=next(x["file"] for x in report["series"] if x["split"]=="test")
            with urlopen(base+"/api/series?file="+quote(file)) as r: data=json.load(r)
            self.assertEqual(data["file"],file)
            with urlopen(base+"/api/series?file="+quote(file)) as r: self.assertEqual(json.load(r),data)
            with self.assertRaises(HTTPError) as raised: urlopen(base+"/api/series?file=../secret")
            self.assertEqual(raised.exception.code,404)
            with self.assertRaises(HTTPError) as raised: urlopen(Request(base+"/api/report",data=b""))
            self.assertEqual(raised.exception.code,405)
        finally:
            server.shutdown();server.server_close();thread.join()
        # Build a small report containing only the series requested above.
        original=json.loads(REFERENCE.read_text())
        original["series"]=[x for x in original["series"] if x["file"]==file]
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); report_path=root/"report.json"
            report_path.write_text(json.dumps(original))
            build_pages(root/"site",report_path)
            self.assertEqual(json.loads((root/"site/data/series"/(file+".json")).read_text()),data)


    def test_window_alignment_probation_and_episode_matching(self):
        records=[{"time":i*60000,"value":0} for i in range(100)]
        window=[["1970-01-01T00:30:00Z","1970-01-01T00:39:00Z"]]
        aligned=locate_windows(records,window)
        self.assertEqual((aligned[0]["start"],aligned[0]["end"]),(30,39))
        scores=[0.0]*100
        missed=evaluate_series(records,scores,window)
        self.assertEqual(missed["rawNabScores"]["standard"],-1)
        scores[0]=scores[30]=scores[36]=.99
        detected=evaluate_series(records,scores,window)
        self.assertEqual(detected["eventRecall"],1)
        self.assertEqual(detected["meanDetectionDelayPoints"],0)
        self.assertEqual(detected["alertEpisodes"],2)
        self.assertEqual(detected["matchedAlertEpisodes"],1)
        self.assertEqual(detected["falseAlertEpisodes"],1)
        self.assertFalse(detected["prediction"][0])
        self.assertEqual(aggregate_nab([{"rawNabScores":{"standard":-1},"windowCount":1}],"standard")["normalized"],0)
        self.assertEqual(aggregate_nab([{"rawNabScores":{"standard":1},"windowCount":1}],"standard")["normalized"],100)
        irregular=locate_windows(records[::3],window)
        self.assertEqual((irregular[0]["start"],irregular[0]["end"]),(10,13))
        with self.assertRaises(ValueError):evaluate_series(records,[1],window)

    def test_detector_parameters_and_csv_edges(self):
        for detect,kwargs in ((rolling_mad,{"window":0}),(adaptive_ewma,{"alpha":0}),
                              (seasonal_residual,{"period":-1})):
            with self.assertRaises(ValueError):detect([1,2],**kwargs)
        records=parse_series_csv('timestamp,value,note\n"2024-01-02 00:00:00","3.5","note: ""ok"""\n2024-01-01 00:00:00,2,earlier\n')
        self.assertEqual([r["value"] for r in records],[3.5,2])
        self.assertGreater(records[0]["time"],records[1]["time"])
        with self.assertRaises(ValueError):parse_series_csv('timestamp,value\n"unterminated,1')
        with self.assertRaises(ValueError):parse_series_csv("timestamp,value\n,1,2")

    def test_labels_and_split_are_complete(self):
        labels=json.loads((DATA/"combined_windows.json").read_text())
        files=sorted(p.relative_to(DATA).as_posix() for p in DATA.rglob("*.csv"))
        self.assertEqual(len(files),58)
        self.assertEqual(set(files),set(labels))
        items=[{"file":file,"category":file.split("/")[0]} for file in files]
        a=assign_development_files([dict(x) for x in items])
        b=assign_development_files([dict(x) for x in reversed(items)])
        self.assertEqual({x["file"]:x["split"] for x in a},{x["file"]:x["split"] for x in b})
        self.assertEqual(sum(x["split"]=="test" for x in a),43)

    def test_server_cache_invalidation_and_missing_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); file="category/example.csv"; csv=root/file
            csv.parent.mkdir()
            csv.write_text("timestamp,value\n2024-01-01T00:00:00Z,1\n")
            (root/"combined_windows.json").write_text(json.dumps({file:[]}))
            report=root/"report.json"
            report.write_text(json.dumps({"dataset":{"seriesCount":1},"methodology":{},"development":{},"test":{},
                "testCategories":{},"detectors":{name:{"threshold":.9} for name in DETECTORS},
                "series":[{"file":file,"category":"category","split":"test","rows":1,"scorableWindows":0}]}))
            server=create_server(port=0,data=root,report_path=report,cache_size=1)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f"http://127.0.0.1:{server.server_port}"
            try:
                query=base+"/api/series?file="+quote(file)
                with urlopen(query) as response:self.assertEqual(len(json.load(response)["records"]),1)
                with csv.open("a") as out:out.write("2024-01-01T00:00:01Z,99\n")
                with urlopen(query) as response:self.assertEqual(json.load(response)["records"][-1]["value"],99)
                csv.write_text("timestamp,value\ninvalid,1\n")
                with self.assertRaises(HTTPError) as raised:urlopen(query)
                self.assertEqual(raised.exception.code,500)
                report.unlink()
                with self.assertRaises(HTTPError) as raised:urlopen(base+"/api/health")
                self.assertEqual(raised.exception.code,503)
                with urlopen(base+"/") as response:self.assertEqual(response.status,200)
            finally:
                server.shutdown();server.server_close();thread.join()


if __name__=="__main__":unittest.main()
