"""Run with python -m unittest test_search_queue. No external network or model."""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Event, Thread
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import serve
from search_queue import SearchBusy, SearchQueue


class HostedSearchTests(unittest.TestCase):
    def setUp(self):
        self.queue = SearchQueue()
        self.release = Event()
        self.calls = []

        class Handler(serve.Handler):
            def log_message(self, *args):
                pass

        Handler.searches = self.queue
        self.enterContext(patch.object(serve, "HOSTED_DEMO", True))
        self.enterContext(patch.object(serve, "discover_people", self.fake_discovery))
        self.server = self.enterContext(serve.ResearchServer(("127.0.0.1", 0), Handler))
        Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.pool = self.enterContext(ThreadPoolExecutor(max_workers=12))
        self.addCleanup(self.release.set)

    def fake_discovery(self, goal, scope, work_type, period, today, bucket, place, role, education, *args):
        self.calls.append((goal, education))
        if not self.release.wait(5):
            raise AssertionError("Test did not unblock the workers")
        return {"topic": goal, "schools": dict(education), "people": []}

    def request(self, goal=None, endpoint="/api/research/discover", **kwargs):
        data = {"goal": goal, **kwargs} if goal else kwargs
        req = Request(f"http://127.0.0.1:{self.server.server_port}{endpoint}",
                      data=json.dumps(data).encode() if data else None,
                      headers={"Content-Type": "application/json"})
        try:
            response = urlopen(req, timeout=8)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.load(response), response.headers

    def wait_for(self, condition):
        deadline = time.monotonic() + 3
        while not condition():
            if time.monotonic() > deadline:
                self.fail("Expected queue state was never reached")
            time.sleep(0.005)

    def test_two_active_four_fifo_and_overload(self):
        clients = []
        for i in range(6):
            clients.append(self.pool.submit(self.request, f"subject {i}"))
            self.wait_for(lambda: len(self.queue.jobs) == i + 1)
        self.wait_for(lambda: len(self.calls) == 2)
        self.assertEqual(len(self.queue.line), 4)
        status, body, headers = self.request("subject 6")
        self.assertEqual((status, body["code"], headers["Retry-After"]), (429, "search_busy", "5"))
        self.assertEqual(self.request(endpoint="/health")[0], 200)
        self.assertEqual(self.request("bad")[0], 400)
        self.release.set()
        results = [client.result()[1] for client in clients]
        self.assertEqual([r["topic"] for r in results], [f"subject {i}" for i in range(6)])
        self.assertEqual(len({r["feedback_id"] for r in results}), 6)
        self.assertFalse(self.queue.jobs)

    def test_same_search_once_but_independent_feedback_and_school_context(self):
        schools = ["UMich"] * 5 + ["CUHK"]
        with patch.object(serve, "monotonic", return_value=100):
            clients = [self.pool.submit(self.request, "urban heat", education={"master": s}) for s in schools]
            self.wait_for(lambda: len(self.calls) == 2 and self.queue.joined == 4)
            self.release.set()
            timings = [client.result()[2]["Server-Timing"] for client in clients]
            self.assertEqual(sum("shared" in header for header in timings), 4)
            self.assertEqual(sum("compute" in header for header in timings), 2)
            results = [client.result()[1] for client in clients]
        self.assertEqual(len(self.calls), 2)
        self.assertEqual([r["schools"]["master"] for r in results], schools)
        self.assertEqual(len({r["feedback_id"] for r in results}), 6)
        self.assertEqual(self.queue.joined, 0)

    def test_timeout_does_not_run_an_abandoned_job(self):
        self.queue.workers = 1
        self.queue.wait_seconds = 0.1
        first = self.pool.submit(self.request, "urban heat")
        self.wait_for(lambda: len(self.calls) == 1)
        self.assertEqual(self.request("wildlife monitoring")[0], 429)
        self.release.set()
        self.assertEqual(first.result()[0], 200)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.request("wildlife monitoring")[0], 200)

    def test_waiters_keep_their_place(self):
        self.queue.workers = 1
        clients = []
        topics = ["forest health", "urban design", "income inequality", "medieval art"]
        for i, topic in enumerate(topics):
            clients.append(self.pool.submit(self.request, topic))
            self.wait_for(lambda: len(self.queue.jobs) == i + 1)
        self.release.set()
        for client in clients:
            self.assertEqual(client.result()[0], 200)
        self.assertEqual([goal for goal, schools in self.calls], topics)

    def test_failure_releases_waiters_and_allows_retry(self):
        def fail():
            self.release.wait(4)
            raise ValueError("upstream")
        first = self.pool.submit(self.queue.run, fail)
        second = self.pool.submit(self.queue.run, fail)
        self.wait_for(lambda: self.queue.joined == 1)
        self.queue.followers = 1
        with self.assertRaises(SearchBusy):
            self.queue.run(fail)
        self.release.set()
        for job in (first, second):
            with self.assertRaisesRegex(ValueError, "upstream"):
                job.result(timeout=2)
        self.assertEqual(self.queue.run(lambda: 7), 7)
        self.assertFalse(self.queue.jobs)

    def test_profile_lookup_can_overlap_search(self):
        pending = self.pool.submit(self.request, "urban heat")
        self.wait_for(lambda: len(self.calls) == 1)
        with patch.object(serve, "lookup_profile", return_value={"profile": {"id": "A1"}}):
            result = self.request(endpoint="/api/research/profile", name="Alice Smith", author="A1")
        self.assertEqual(result[1]["profile"]["id"], "A1")
        self.release.set()
        self.assertEqual(pending.result()[0], 200)

    def test_paging_tokens_are_separate_and_expire(self):
        class Plan:
            def finish(self):
                return list(range(12))

        payload = {"_pending": Plan(), "people": list(range(5)), "total_people": 12}
        with patch.object(serve, "discover_people", return_value=payload), patch.object(serve, "monotonic", return_value=1):
            first = self.request("urban heat", first_page=True, limit=25)[1]
            second = self.request("urban heat", first_page=True, limit=25)[1]
            self.assertNotIn("_pending", first)
            self.assertNotEqual(first["continuation"], second["continuation"])
            endpoint = "/api/research/more"
            args = dict(endpoint=endpoint, continuation=first["continuation"])
            self.assertEqual(self.request(**args)[1]["people"][:5], first["people"])
            self.assertEqual(self.request(endpoint=endpoint, continuation="invalid")[0], 400)
        with patch.object(serve, "monotonic", return_value=902):
            self.assertEqual(self.request(**args)[0], 410)
