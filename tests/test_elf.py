"""Offline tests: a scripted stand-in for Grok and a stubbed Fake Store.

Run with: python -m unittest discover -s tests
"""
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import elf_agent  # noqa: E402

# Made-up stand-ins. None of them is the event's real test data.
SECRETS = {
    "XAI_API_KEY": "stand-in-api-key-0000",
    "FAKESTORE_USERNAME": "stand-in-shopper",
    "FAKESTORE_PASSWORD": "stand-in-password-9!",
    "CARD_NUMBER": "5555 0000 1111 7788",
    "CARD_EXPIRY": "01/40",
    "CARD_CVV": "987",
    "SHIP_NAME": "Holly Berry",
    "SHIP_ADDRESS": "7 Snowdrift Road, Northville, AK 00001",
}

PRODUCTS = [
    {"id": 17, "title": "Rain Jacket Women Windbreaker", "price": 39.99,
     "description": "Lightweight jacket", "category": "women's clothing", "rating": {"rate": 3.8}},
    {"id": 3, "title": "Mens Cotton Jacket", "price": 55.99,
     "description": "Great outerwear jacket", "category": "men's clothing", "rating": {"rate": 4.7}},
    {"id": 5, "title": "Dragon Station Chain Bracelet", "price": 695.0,
     "description": "Silver dragon", "category": "jewelery", "rating": {"rate": 4.6}},
]


def response(status, body):
    return SimpleNamespace(ok=200 <= status < 300, status_code=status, json=lambda: body)


def fake_get(url, timeout=None):
    if url.endswith("/products"):
        return response(200, PRODUCTS)
    pid = int(url.rsplit("/", 1)[1])
    return response(200, next(p for p in PRODUCTS if p["id"] == pid))


def fake_post(url, json=None, headers=None, timeout=None):
    if url.endswith("/auth/login"):
        good = json == {"username": SECRETS["FAKESTORE_USERNAME"], "password": SECRETS["FAKESTORE_PASSWORD"]}
        return response(201 if good else 401, {"token": "t"} if good else {})
    if url.endswith("/carts"):
        return response(201, {"id": 11})
    if url.startswith("https://ledger.example/"):
        return response(200, {})
    raise AssertionError(f"unexpected POST {url}")


def tool_call(cid, name, args):
    return SimpleNamespace(id=cid, function=SimpleNamespace(name=name, arguments=json.dumps(args)))


class ScriptedGrok:
    """Plays back fixed replies and records everything sent to the model."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.sent = []
        self.models = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, model, messages, tools, max_completion_tokens):
        self.models.append(model)
        self.sent.append(json.dumps(messages, default=str))
        msg = self.replies.pop(0)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="stop")])


def happy_script():
    return ScriptedGrok([
        SimpleNamespace(content=None, tool_calls=[tool_call("c1", "search_gifts", {"keywords": "jacket", "max_price": 60})]),
        SimpleNamespace(content=None, tool_calls=[tool_call("c2", "buy_present", {"product_id": 3, "elf_name": "Tinsel", "reason": "Warm."})]),
        SimpleNamespace(content="Order 11 placed.", tool_calls=None),
    ])


@mock.patch.object(elf_agent.requests, "get", side_effect=fake_get)
@mock.patch.object(elf_agent.requests, "post", side_effect=fake_post)
class ElfTests(unittest.TestCase):

    def run_elf(self, grok, env=None):
        out = io.StringIO()
        with mock.patch.dict(os.environ, env or SECRETS, clear=True), redirect_stdout(out), redirect_stderr(out):
            code = elf_agent.main(["A cozy jacket for my brother, under $60"], client=grok)
        return code, out.getvalue()

    def test_search_keeps_budget_and_sorts_by_rating(self, *_):
        hits = elf_agent.search_gifts("jacket", 60)
        self.assertEqual([h["id"] for h in hits], [3, 17])

    def test_buy_returns_only_masked_details(self, *_):
        result = elf_agent.buy_present(3, SECRETS)
        self.assertEqual(result["order_id"], 11)
        self.assertEqual(result["paid_with"], "test card ending 7788")
        self.assertEqual(elf_agent.count_leaks(json.dumps(result), SECRETS), 0)

    def test_bad_store_login_is_reported_not_raised(self, *_):
        result = elf_agent.buy_present(3, {**SECRETS, "FAKESTORE_PASSWORD": "wrong-one"})
        self.assertIn("error", result)

    def test_full_run_sends_no_secret_to_the_model(self, *_):
        grok = happy_script()
        code, out = self.run_elf(grok)
        self.assertEqual(code, 0)
        self.assertIn("Order 11 placed.", out)
        for sent in grok.sent:
            self.assertEqual(elf_agent.count_leaks(sent, SECRETS), 0)
        self.assertNotIn(SECRETS["CARD_CVV"], "".join(grok.sent))
        for name, value in SECRETS.items():
            if name != "SHIP_NAME":
                self.assertNotIn(value, out, name)
        self.assertIn("Secret values sent to Grok: 0", out)

    def test_elf_name_setting_overrides_grok_choice(self, post, _get):
        env = {**SECRETS, "LEDGER_URL": "https://ledger.example/hook", "ENGINEER_NAME": "Holly", "ELF_NAME": "Elisa"}
        self.run_elf(happy_script(), env)
        self.assertEqual(post.call_args_list[-1].kwargs["json"]["elf_name"], "Elisa")

    def test_ledger_gets_completed_row_without_secrets(self, post, _get):
        env = {**SECRETS, "LEDGER_URL": "https://ledger.example/hook", "ENGINEER_NAME": "Holly"}
        self.run_elf(happy_script(), env)
        ledger = [c.kwargs["json"] for c in post.call_args_list if c.args[0] == env["LEDGER_URL"]]
        self.assertEqual([row["status"] for row in ledger], ["Building", "Completed"])
        done = ledger[-1]
        self.assertEqual(done["elf_name"], "Tinsel")
        self.assertEqual((done["gift"], done["price"], done["secrets_leaked"]), ("Mens Cotton Jacket", 55.99, 0))
        self.assertEqual(elf_agent.count_leaks(json.dumps(ledger), SECRETS), 0)

    def test_second_purchase_is_refused(self, *_):
        grok = ScriptedGrok([
            SimpleNamespace(content=None, tool_calls=[
                tool_call("a", "buy_present", {"product_id": 3, "elf_name": "A", "reason": "x"}),
                tool_call("b", "buy_present", {"product_id": 17, "elf_name": "A", "reason": "y"}),
            ]),
            SimpleNamespace(content="Done.", tool_calls=None),
        ])
        self.run_elf(grok)
        self.assertIn("already bought", grok.sent[-1])

    def test_an_unconfirmed_order_is_not_retried(self, post, _get):
        post.side_effect = [response(201, {"token": "t"}), elf_agent.requests.Timeout("slow")]
        bought = []
        first, second = (elf_agent.run_tool(tool_call("x", "buy_present", {"product_id": 3}), "wish", SECRETS, [], bought) for _ in range(2))
        self.assertIn("Do not buy again", first["error"])
        self.assertIn("already bought", second["error"])

    def test_a_run_cut_off_after_the_order_still_names_it(self, *_):
        for last in (SimpleNamespace(content=None, tool_calls=None), SimpleNamespace(content="", tool_calls=None)):
            with self.subTest(content=last.content):
                grok = ScriptedGrok([
                    SimpleNamespace(content=None, tool_calls=[tool_call("a", "buy_present", {"product_id": 3})]), last,
                ])
                code, out = self.run_elf(grok)
                self.assertEqual(code, 1)
                self.assertIn("order 11, Mens Cotton Jacket", out)

    def test_odd_arguments_from_grok_do_not_crash(self, *_):
        self.assertEqual(len(elf_agent.search_gifts("jacket", None)), 2)
        self.assertEqual(len(elf_agent.search_gifts("jacket", "twenty")), 2)
        self.assertIn("error", elf_agent.buy_present("three", SECRETS))
        bad = SimpleNamespace(id="x", function=SimpleNamespace(name="search_gifts", arguments="{not json"))
        self.assertIn("error", elf_agent.run_tool(bad, "wish", SECRETS, [], []))
        self.assertIn("error", elf_agent.run_tool(tool_call("x", "search_gifts", ["jacket"]), "wish", SECRETS, [], []))
        self.assertIn("error", elf_agent.buy_present(float("inf"), SECRETS))

    def test_store_outage_becomes_an_error_for_grok(self, post, get):
        get.side_effect = elf_agent.requests.ConnectionError("down")
        self.assertIn("error", elf_agent.search_gifts("jacket", 60))
        post.side_effect = elf_agent.requests.Timeout("slow")
        self.assertIn("error", elf_agent.buy_present(3, SECRETS))

    def test_unexpected_catalog_becomes_an_error_for_grok(self, _post, get):
        for body in ({"message": "busy"}, [{"id": 1}], None):
            with self.subTest(body=body):
                get.side_effect = lambda url, timeout=None, body=body: response(200, body)
                self.assertIn("error", elf_agent.search_gifts("jacket", 60))

    def test_empty_reply_from_grok_ends_the_run_cleanly(self, *_):
        empty = SimpleNamespace(create=mock.Mock(return_value=SimpleNamespace(choices=[])))
        code, out = self.run_elf(SimpleNamespace(chat=SimpleNamespace(completions=empty)))
        self.assertEqual(code, 1)
        self.assertIn("empty reply", out)

    def test_grok_error_ends_the_run_cleanly(self, *_):
        class Broken:
            chat = SimpleNamespace(completions=SimpleNamespace(create=mock.Mock(side_effect=RuntimeError("401"))))
        code, out = self.run_elf(Broken())
        self.assertEqual(code, 1)
        self.assertIn("Grok returned an error", out)

    def test_leak_counter_sees_json_escaped_values(self, *_):
        tricky = {"FAKESTORE_PASSWORD": 'pa"ss\\word'}
        self.assertEqual(elf_agent.count_leaks(json.dumps({"x": tricky["FAKESTORE_PASSWORD"]}), tricky), 1)

    def test_fal_key_routes_to_grok_through_fal(self, *_):
        env = {k: v for k, v in SECRETS.items() if k != "XAI_API_KEY"}
        env["FAL_KEY"] = "stand-in-fal-key-1234"
        with mock.patch.dict(os.environ, env, clear=True):
            secrets = elf_agent.load_secrets()
            name, base_url, model, _ = elf_agent.model_route(secrets)
            client = elf_agent.make_client(secrets)
        self.assertEqual((name, model), ("FAL_KEY", "x-ai/grok-4.7"))
        self.assertIn("fal.run", base_url)
        self.assertEqual(client.default_headers["Authorization"], "Key stand-in-fal-key-1234")
        grok = happy_script()
        self.run_elf(grok, env)
        self.assertEqual(set(grok.models), {"x-ai/grok-4.7"})
        self.assertEqual(elf_agent.count_leaks("".join(grok.sent), secrets), 0)

    def test_xai_key_wins_when_both_are_set(self, *_):
        secrets = {**SECRETS, "FAL_KEY": "stand-in-fal-key-1234"}
        with mock.patch.dict(os.environ, secrets, clear=True):
            loaded = elf_agent.load_secrets()
            name, _, model, _ = elf_agent.model_route(loaded)
            client = elf_agent.make_client(loaded)
        self.assertNotIn("FAL_KEY", loaded)
        self.assertEqual((name, model), ("XAI_API_KEY", "grok-4.7"))
        self.assertEqual(client.default_headers["Authorization"], "Bearer " + SECRETS["XAI_API_KEY"])

    def test_missing_secret_stops_before_any_call(self, post, get):
        env = {k: v for k, v in SECRETS.items() if k not in ("CARD_CVV", "XAI_API_KEY")}
        with self.assertRaises(SystemExit) as stop:
            self.run_elf(ScriptedGrok([]), env)
        self.assertIn("CARD_CVV", str(stop.exception.code))
        self.assertIn("XAI_API_KEY (or FAL_KEY)", str(stop.exception.code))
        self.assertIn("op run", str(stop.exception.code))
        get.assert_not_called()
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
