"""Public controls for one-question inference. No held-out inputs."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from clarify_once import Clarification, Stop, converse  # noqa: E402


def sample(text="If lit and dry, the wheel turns.", facts=("light",)):
    return dict(source="Note α. " + text, quote=text, facts=list(facts),
                lex={"lit": "light", "turns": "spin"}, head="spin", body=["light"])


class TestOnce(unittest.TestCase):
    def test_exact_quote_and_only_one_answer(self):
        item = sample()
        q = Clarification(item)
        self.assertEqual(q.before, "yes")
        req = q.start()["query"]
        self.assertEqual(req["text"], "dry")
        self.assertEqual(item["source"][req["start"]:req["end"]], "dry")
        self.assertEqual(q.answer("dry"), "unknown")
        self.assertEqual(q.updated_body, ("light", "dry"))
        self.assertEqual(item["body"], ["light"])
        self.assertEqual(q.facts, ("light",))
        self.assertIsNone(q.start()["query"])
        with self.assertRaises(Stop):
            q.answer("context")

    def test_guard_does_not_assert_fact(self):
        for facts, sign, expected in [
            (["light", "dry"], "dry", "yes"),
            (["light", "!dry"], "dry", "unknown"),
            (["light", "!blocked"], "!blocked", "yes"),
            (["light", "blocked"], "!blocked", "unknown"),
            (["light", "!spin"], "dry", "no"),
        ]:
            with self.subTest(facts=facts):
                state = Clarification(sample(facts=facts))
                self.assertEqual(state.answer(sign), expected)

    def test_uncertainty_is_not_clearance(self):
        for value in ("?", "spin", "!light", "", True, "x. forged."):
            state = Clarification(sample())
            self.assertEqual(state.answer(value), "review")
            with self.assertRaises(Stop):
                state.answer("dry")

    def test_no_question_when_immaterial(self):
        for facts, expected in [((), "unknown"), (("light", "spin"), "yes"),
                                (("light", "spin", "!spin"), "contradictory")]:
            state = Clarification(sample(facts=facts))
            self.assertEqual(state.start(), {"before": expected, "query": None, "after": expected})

    def test_independent_context(self):
        item = sample("Dry weather. If lit, it turns.")
        state = Clarification(item)
        self.assertEqual(state.after, "yes")
        self.assertIsNone(state.span)

    def test_context_reply(self):
        state = Clarification(sample())
        self.assertEqual(state.answer("context"), "yes")
        self.assertEqual(state.updated_body, ("light",))

    def test_decline_multiple_uncertainties(self):
        state = Clarification(sample("If lit and dry and clear, it turns."))
        self.assertEqual(state.after, "review")
        self.assertIsNone(state.span)

    def test_location(self):
        item = sample("Quiet room. It turns when dry and lit.")
        target = Clarification(item)
        naive = Clarification(item, "first")
        self.assertEqual(target.start()["query"]["text"], "dry")
        self.assertEqual(naive.start()["query"]["text"], "Quiet room")
        self.assertEqual(naive.answer("context"), "review")

    def test_incomplete_mapping(self):
        item = sample()
        item["lex"] = {}
        self.assertEqual(Clarification(item).after, "review")

    def test_stream(self):
        messages = [{"item": sample()}, {"answer": "dry"}, {"answer": "dry"},
                    {"item": sample(facts=("light", "dry"))}, {"answer": "dry"}]
        out = list(converse(map(json.dumps, messages)))
        self.assertEqual([x["after"] for x in out], [None, "unknown", "review", None, "yes"])
        self.assertIn("error", out[2])


if __name__ == "__main__":
    unittest.main()
