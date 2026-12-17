"""Review changes to the public API before updating either baseline."""
import difflib
import json
import unittest
from pathlib import Path

from fastapi import routing

from backend.api import app


FIXTURES = Path(__file__).with_name("contracts")


class ApiContractTests(unittest.TestCase):
    def test_registered_routes(self):
        # Older FastAPI versions flatten included routers at registration time.
        routes = getattr(routing, "iter_route_contexts", iter)(app.routes)
        actual = [
            f"{method} {route.path}"
            for route in routes
            for method in sorted(route.methods)
        ]
        expected = (FIXTURES / "routes.txt").read_text(encoding="utf-8").splitlines()
        self.assertCountEqual(actual, expected)
        self.assertEqual(actual, expected, "Route registration order changed")

    def test_openapi_contract(self):
        expected = json.loads((FIXTURES / "openapi.json").read_text(encoding="utf-8"))
        baseline = json.dumps(expected, indent=2, sort_keys=True).splitlines()
        actual = json.dumps(app.openapi(), indent=2, sort_keys=True).splitlines()
        if baseline != actual:
            diff = difflib.unified_diff(
                baseline, actual, fromfile="contracts/openapi.json", tofile="app.openapi()", lineterm=""
            )
            self.fail("OpenAPI contract changed\n" + "\n".join(diff))
