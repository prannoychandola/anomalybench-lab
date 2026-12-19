import json
import unittest
from urllib.parse import urlencode
from wsgiref.util import setup_testing_defaults

from anomalybench.hosted import create_app
from anomalybench.dashboard import Dashboard


class HostedTests(unittest.TestCase):
    def setUp(self):
        self.state = Dashboard()
        self.app = create_app(self.state)

    def request(self, path, query="", method="GET"):
        env = {}
        setup_testing_defaults(env)
        env.update(PATH_INFO=path, QUERY_STRING=query, REQUEST_METHOD=method)
        output = []
        body = b"".join(self.app(env, lambda status, headers: output.extend([status, dict(headers)])))
        return output[0], output[1], body

    def test_real_python_score_and_read_only_api(self):
        status, headers, body = self.request("/api/health")
        self.assertEqual(status, "200 OK")
        self.assertEqual(json.loads(body), {"series": 58, "status": "ready", "mode": "live-python"})
        report = json.loads(self.request("/api/report")[2])
        file = next(item["file"] for item in report["series"] if item["split"] == "test")
        score = self.request("/api/series", urlencode({"file": file}))
        self.assertEqual(score[0], "200 OK")
        self.assertEqual(score[2], self.state.series(file, self.state.get_report()))
        self.assertEqual(self.request("/api/series", "file=../secret")[0], "404 Not Found")
        self.assertEqual(self.request("/api/series", "file=x&file=y")[0], "404 Not Found")
        self.assertEqual(self.request("/api/report", method="POST")[0], "405 Method Not Allowed")
        self.assertEqual(self.request("/", method="HEAD")[2], b"")
        self.assertEqual(self.request("/")[0], "200 OK")
