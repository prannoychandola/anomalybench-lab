"""Python HTTP dashboard and static GitHub Pages export."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import RLock
from urllib.parse import parse_qs, urlparse

from .benchmark import ROOT, DATA, REFERENCE
from .core import DETECTORS, build_series, finite, parse_series_csv

class UnknownSeries(ValueError):
    """An API request references a series absent from the trusted report."""


PYTHON_REPORT = ROOT/"results/nab-python-report.json"
STATIC={"/":("index.html","text/html"),"/index.html":("index.html","text/html"),
        "/app.js":("app.js","text/javascript"),"/style.css":("style.css","text/css")}
REPORT_FIELDS=("dataset","methodology","development","test","testCategories","detectors")


def default_report():
    return PYTHON_REPORT if PYTHON_REPORT.exists() else REFERENCE


def public_report(report):
    return {**{k:report[k] for k in REPORT_FIELDS},
            "series":[{k:item[k] for k in ("file","category","split","rows","scorableWindows")} for item in report["series"]]}


def read_report(path):
    report=json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(report,dict) or any(k not in report for k in REPORT_FIELDS) or
            not isinstance(report.get("series"),list) or any(
                not finite(report["detectors"][name]["threshold"]) or not 0<=report["detectors"][name]["threshold"]<=1
                for name in DETECTORS)):
        raise ValueError("Invalid benchmark report.")
    return report


def series_path(data,file):
    if not isinstance(file,str) or not re.fullmatch(r"[\w.-]+/[\w.-]+\.csv",file) or ".." in file:
        raise UnknownSeries("Unknown benchmark series.")
    path=(data/file).resolve()
    if not path.is_relative_to(data.resolve()):
        raise UnknownSeries("Series path escapes data directory.")
    return path


def revision(path):
    stat=path.stat()
    return (stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)


def payload(data,entry,report,labels):
    path=series_path(data,entry["file"])
    return build_series(entry,parse_series_csv(path.read_text(encoding="utf-8-sig")),
                        labels[entry["file"]],report)


class Dashboard:
    def __init__(self,data=DATA,report_path=None,cache_size=4):
        if not isinstance(cache_size,int) or isinstance(cache_size,bool) or not 0<=cache_size<=16:
            raise ValueError("Invalid cache size.")
        self.data=Path(data)
        self.report_path=Path(report_path) if report_path is not None else default_report()
        self.cache_size=cache_size
        self.lock=RLock()
        self.report=None
        self.report_revision=None
        self.cache=OrderedDict()

    def get_report(self):
        current=revision(self.report_path)
        if current!=self.report_revision:
            self.report=read_report(self.report_path)
            self.report_revision=current
            self.cache.clear()
        return self.report

    def series(self,file,report):
        entry=next((x for x in report["series"] if x["file"]==file),None)
        if entry is None: raise UnknownSeries(file)
        path=series_path(self.data,file)
        labels_path=self.data/"combined_windows.json"
        key=(self.report_revision,revision(path),revision(labels_path))
        hit=self.cache.get(file)
        if hit is not None and hit[0]==key:
            self.cache.move_to_end(file)
            return hit[1]
        body=json.dumps(payload(self.data,entry,report,json.loads(labels_path.read_text(encoding="utf-8"))),
                        separators=(",",":"),allow_nan=False).encode()
        if self.cache_size:
            self.cache[file]=(key,body)
            self.cache.move_to_end(file)
            while len(self.cache)>self.cache_size: self.cache.popitem(last=False)
        return body


def create_server(host="127.0.0.1",port=8000,**options):
    state=Dashboard(**options)

    class Handler(BaseHTTPRequestHandler):
        timeout=10
        def log_message(self,*args): pass
        def send_bytes(self,status,content_type,body,allow=None):
            self.send_response(status)
            self.send_header("Content-Type",content_type+"; charset=utf-8")
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            if allow: self.send_header("Allow",allow)
            self.end_headers()
            if self.command!="HEAD": self.wfile.write(body)

        def send_json(self,status,value,allow=None):
            self.send_bytes(status,"application/json",json.dumps(value,allow_nan=False).encode(),allow)

        def reject(self):
            self.send_json(405,{"error":"Only GET requests are supported."},"GET")

        do_POST=do_PUT=do_DELETE=do_PATCH=do_HEAD=do_OPTIONS=reject

        def do_GET(self):
            url=urlparse(self.path)
            if url.path in STATIC:
                file,kind=STATIC[url.path]
                self.send_bytes(200,kind,(ROOT/"web"/file).read_bytes())
                return
            if url.path not in ("/api/health","/api/report","/api/series"):
                self.send_json(404,{"error":"Not found"}); return
            with state.lock:
                try:
                    report=state.get_report()
                except (OSError,ValueError,KeyError,TypeError):
                    state.report=None; state.report_revision=None; state.cache.clear()
                    self.send_json(503,{"error":"Benchmark report unavailable. Run python -m anomalybench.benchmark."})
                    return
                if url.path=="/api/health":
                    self.send_json(200,{"status":"ready","series":len(report["series"])});return
                if url.path=="/api/report":
                    self.send_json(200,public_report(report));return
                file=parse_qs(url.query).get("file",[""])[0]
                try:
                    body=state.series(file,report)
                except UnknownSeries:
                    self.send_json(404,{"error":"Unknown or invalid benchmark series."});return
                except (OSError,TypeError,KeyError,ValueError):
                    self.send_json(500,{"error":"Could not load benchmark series."});return
                self.send_bytes(200,"application/json",body)

    return ThreadingHTTPServer((host,port),Handler)


def build_pages(output,report_path=None,data=DATA):
    output=Path(output)
    report=read_report(Path(report_path) if report_path else default_report())
    labels=json.loads((data/"combined_windows.json").read_text(encoding="utf-8"))
    # Never recursively delete a caller-supplied directory.
    shutil.copytree(ROOT/"web",output,dirs_exist_ok=True)
    def write(path,value):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(value,separators=(",",":"),allow_nan=False),encoding="utf-8")
    write(output/"data/report.json",public_report(report))
    for entry in report["series"]:
        if entry["split"]=="test":
            series_path(data,entry["file"])
            write(output/"data/series"/(entry["file"]+".json"),payload(data,entry,report,labels))
    (output/".nojekyll").touch()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=int(os.environ.get("PORT","8000")))
    parser.add_argument("--report",type=Path)
    parser.add_argument("--build-pages",type=Path)
    args=parser.parse_args()
    if args.build_pages:
        build_pages(args.build_pages,args.report);return
    with create_server(port=args.port,report_path=args.report) as server:
        print(f"AnomalyBench Lab running at http://127.0.0.1:{server.server_port}")
        try: server.serve_forever()
        except KeyboardInterrupt: pass


if __name__=="__main__": main()
