"""Regression checks for exact first-page ranking and continuation."""
import unittest
from unittest.mock import patch

import numpy as np

import compare
from researcher_diversity import DeferredRanking, diversify_researchers


class ProgressiveTest(unittest.TestCase):
    def test_batch_sensitive_model_keeps_original_order_and_evidence(self):
        # Simulate quantization with vectors that depend on all batch members.
        calls = []

        def encode(texts):
            rows = []
            for i in range(0, len(texts), compare.HOSTED_BATCH):
                batch = tuple(texts[i:i + compare.HOSTED_BATCH])
                calls.append(batch)
                rng = np.random.default_rng(sum(map(ord, "|".join(batch))))
                rows.extend(rng.normal(size=(len(batch), 8)))
            vectors = np.array(rows)
            return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

        works = {i: {"title": f"title {i}", "abstract": f"abstract {i}"} for i in range(40)}
        people = [{"id": i, "papers": [{"work_id": i}], "_ranking_institution": str(i % 3)}
                  for i in range(40)]
        duplicate = dict(people[0], id=100)
        with patch("researcher_diversity.encode", encode):
            for count in range(16, 34):
                for queries in (["goal"], ["goal", "rewrite"]):
                    with self.subTest(count=count, queries=queries):
                        calls.clear()
                        expected = diversify_researchers(people[:count], works, queries, 5, 25)
                        batches = calls.copy()
                        calls.clear()
                        plan = DeferredRanking.prepare(people[:count], [duplicate], works, queries, 5, 25)
                        self.assertEqual(plan.first, expected[:5])
                        self.assertLess(len(calls), len(batches))
                        expected = (expected + [duplicate])[:25]
                        full = plan.finish()
                        self.assertEqual(len(full), plan.total)
                        self.assertEqual(full, [dict(id=p["id"], papers=p["papers"]) for p in expected])
                        self.assertIs(full, plan.finish())
                        self.assertCountEqual(calls, batches)
            self.assertIsNone(DeferredRanking.prepare(people[:15], [], works, ["query"], 5, 25))
            self.assertIsNone(DeferredRanking.prepare(people, [], works, ["query"], 5, 5))

    def test_only_identical_batches_hit_cache(self):
        def embed(batch, model_dir):
            return np.full((len(batch), 3), int(batch[0]))

        with patch.object(compare, "HOSTED_DEMO", True), patch.object(compare, "_batch_vectors", compare.OrderedDict()), \
                patch("compare.Path.is_file", return_value=True), patch("compare.Path.stat") as stat, \
                patch.object(compare, "embed", side_effect=embed) as inference:
            stat.return_value.st_mtime_ns = 1
            texts = [str(i) for i in range(10)]
            result = compare.encode(texts)
            result[:] = -1
            self.assertEqual(compare.encode(texts)[0, 0], 0)
            self.assertEqual(inference.call_count, 2)
            compare.encode(texts[:8] + ["9", "8"])
            self.assertEqual(inference.call_count, 3)
            stat.return_value.st_mtime_ns = 2
            compare.encode(texts)
            self.assertEqual(inference.call_count, 5)
