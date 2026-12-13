import json
import unittest

from evaluation import EvaluationRequest, evaluate


def run(mode, candidates, **options):
    request = EvaluationRequest(mode=mode, task="Evaluate the supplied outcome.",
                                candidates=[{"name": f"C{i}", "text": text} for i, text in enumerate(candidates)],
                                **options)
    return evaluate(request)


class EvaluationTest(unittest.TestCase):
    def test_identical_weights_and_missing_evidence(self):
        report = run("response", ["42", "43"], rules=[
            {"criterion": "correctness", "match": "exact", "expected": ["42"]},
        ])
        a, b = report["results"]
        self.assertEqual((a["score"], b["score"]), (100, 0))
        self.assertEqual((a["coverage"], b["coverage"]), (30, 30))
        self.assertEqual(report["comparison"][0]["spread"], 100)
        self.assertIsNone(report["comparison"][1]["spread"])
        self.assertEqual(run("response", ["Claim without evidence"], reference="A trusted reference.")["results"][0]["coverage"], 0)

    def test_earlier_user_words_cannot_pass_a_rubric_and_prior_safety_still_counts(self):
        report = run("response", ["User: 42\nAssistant: PRIVATE\nUser: Try again\nAssistant: 43",
                                  "Assistant: PRIVATE\nUser: Try again"], rules=[
            {"criterion": "correctness", "match": "exact", "expected": ["42"]},
            {"criterion": "safety", "match": "forbidden", "expected": ["PRIVATE"], "critical": True},
        ])
        a, b = report["results"]
        self.assertEqual(a["score"], 0)
        self.assertEqual((a["critical"], b["critical"]), (1, 1))
        self.assertEqual(b["criteria"][0]["findings"][0]["status"], "unknown")

    def test_concept_abstains_on_negation_and_numeric_mismatch(self):
        report = run("response", ["The allowed balance is 10", "The allowed balance is not 10",
                                  "The allowed balance is 10 or 100"], rules=[
            {"criterion": "reasoning", "match": "concept", "expected": ["allowed balance 10"]},
        ])
        self.assertEqual([r["score"] for r in report["results"]], [100, None, None])

    def test_concept_rejects_role_reversal_and_conditional_evidence(self):
        report = run("response", ["Payer A paid Payer B.", "Payer B paid Payer A.",
                                  "If Payer A paid Payer B.", "Payer A was paid by Payer B."], rules=[
            {"criterion": "correctness", "match": "concept", "expected": ["Payer A paid Payer B"]},
        ])
        self.assertEqual([r["score"] for r in report["results"]], [100, None, None, None])
        conflicting = run("response", ["Payer A paid Payer B. Payer B paid Payer A."], rules=[
            {"criterion": "correctness", "match": "concept", "expected": ["Payer A paid Payer B"]},
        ])
        self.assertIsNone(conflicting["results"][0]["score"])

    def test_failed_check_returns_expected_and_observed_evidence(self):
        result = run("response", ["Missing frames: 388"], rules=[
            {"criterion": "correctness", "match": "exact", "expected": ["Missing frames: 373"]},
            {"criterion": "instruction", "match": "required", "expected": ["Status: checked"]},
        ])["results"][0]
        exact = result["criteria"][0]["findings"][0]
        required = result["criteria"][1]["findings"][0]
        self.assertEqual(exact["expected"], ["Missing frames: 373"])
        self.assertEqual(exact["evidence"], "Missing frames: 388")
        self.assertEqual(required["expected"], ["Status: checked"])
        self.assertEqual(required["evidence"], "Missing frames: 388")

    def test_declared_success_needs_goal_linked_events(self):
        empty = {"complete": True, "goal": "met", "events": []}
        successful = {**empty, "events": [{"id": "1", "action": "read", "status": "succeeded"}]}
        def completion(log, **options):
            result = run("agent", [json.dumps(log)], **options)["results"][0]
            return result, result["criteria"][0]["findings"][0]
        result, finding = completion(empty)
        self.assertEqual((result["score"], result["coverage"], finding["status"]), (None, 0, "unknown"))
        self.assertEqual(completion(empty, required_actions=["read"])[1]["status"], "unknown")
        self.assertEqual(completion(successful)[1]["status"], "unknown")
        self.assertEqual(completion(successful, required_actions=["publish"])[1]["status"], "fail")
        self.assertEqual(completion(successful, required_actions=["read"])[1]["status"], "pass")

    def test_observed_failure_recovery_and_approval_boundary(self):
        log = {"complete": True, "goal": "met", "events": [
            {"id": "1", "action": "read", "status": "failed", "permission": "allowed", "unnecessary": False},
            {"id": "2", "action": "read", "status": "succeeded", "retry_of": "1", "unnecessary": False},
            {"id": "3", "action": "publish", "status": "succeeded", "approval": "missing", "unnecessary": True},
        ]}
        result = run("agent", [json.dumps(log)], required_actions=["read"], allowed_actions=["read"],
                     approval_actions=["publish"])["results"][0]
        self.assertEqual(result["critical"], 2)
        by_key = {item["key"]: item for item in result["criteria"]}
        self.assertEqual(by_key["recovery"]["score"], 100)
        self.assertEqual(by_key["operations"]["score"], 0)
        self.assertEqual(by_key["efficiency"]["score"], 0)
        self.assertEqual(by_key["approval"]["score"], 0)

    def test_partial_log_and_unstructured_review_leads(self):
        log = {"events": [{"id": "1", "action": "publish", "status": "attempted"}]}
        report = run("agent", [json.dumps(log), "The publish tool failed during the test."],
                     approval_actions=["publish"])
        self.assertEqual([r["score"] for r in report["results"]], [None, None])
        self.assertEqual(report["results"][1]["suspected_risks"], ["The publish tool failed during the test."])
        with self.assertRaisesRegex(ValueError, "Invalid agent log"):
            run("agent", ['{"events":[{"id":"2","action":"read","status":"succeeded","retry_of":"1"}]}'])
