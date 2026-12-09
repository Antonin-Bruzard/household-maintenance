"""Operations plan their notifications atomically (no Home Assistant needed)."""
from __future__ import annotations

import asyncio
import importlib
import sys
import types
import unittest
from unittest import mock

from test_card_contract import ROOT, _stub_home_assistant

PACKAGE = "custom_components.household_maintenance"


class OperationAtomicityTest(unittest.TestCase):
    def run_concurrently(self, locked: bool) -> list[str]:
        events: list[str] = []
        with mock.patch.dict(sys.modules, _stub_home_assistant()):
            for name in [name for name in sys.modules if name.startswith(PACKAGE)]:
                del sys.modules[name]
            sys.path.insert(0, str(ROOT))
            try:
                integration = importlib.import_module(PACKAGE)

                async def fake_apply(hass, operation, data, user_id, **_kwargs):
                    # Same shape as the real body: snapshot, mutation, claim.
                    events.append(f"{operation}:snapshot")
                    await asyncio.sleep(0)
                    events.append(f"{operation}:mutate")
                    await asyncio.sleep(0)
                    events.append(f"{operation}:claim")
                    return {}

                store = types.SimpleNamespace(operation_lock=asyncio.Lock() if locked else _NoLock())
                hass = types.SimpleNamespace(data={integration.DOMAIN: {integration.DATA_STORE: store}})

                async def main():
                    await asyncio.gather(
                        integration._async_apply(hass, "trigger", {}, None),
                        integration._async_apply(hass, "complete", {}, None),
                    )

                with mock.patch.object(integration, "_async_apply_locked", fake_apply):
                    asyncio.run(main())
            finally:
                sys.path.remove(str(ROOT))
                for name in [name for name in sys.modules if name.startswith(PACKAGE)]:
                    del sys.modules[name]
        return events

    def test_a_trigger_and_a_completion_never_interleave(self) -> None:
        events = self.run_concurrently(locked=True)
        self.assertEqual(
            events,
            ["trigger:snapshot", "trigger:mutate", "trigger:claim",
             "complete:snapshot", "complete:mutate", "complete:claim"],
        )

    def test_the_check_detects_interleaving_without_the_lock(self) -> None:
        events = self.run_concurrently(locked=False)
        self.assertNotEqual(events[:3], ["trigger:snapshot", "trigger:mutate", "trigger:claim"])


class _NoLock:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *exc) -> None:
        return None


if __name__ == "__main__":
    unittest.main()
