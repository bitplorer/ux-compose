"""Two visitors inside one ``async def`` action at the same time: each keeps its own state."""
from __future__ import annotations

import asyncio

import httpx

from tests.visitor_flow import CHANNEL, boot, browser_intent, visit
from ux_compose import Component, MorphState, action, button, div, update_with
from ux_compose.helpers import bind


class Slow(Component):
    id = "slow"
    n = MorphState(0)

    def render(self):
        return div(str(self.n), button("+", **bind(self.add)), id=self.id)

    @action(caps=())
    async def add(self, more: int = 0):
        self.n = self.n + more
        await self.meet.wait()  # both visitors are here before either goes on
        self.n = self.n + more
        return update_with(self)


def test_two_visitors_in_one_async_action_keep_their_own_state():
    _app, asgi, slow = boot(Slow)
    seen = [(*visit(asgi), more) for more in (1, 100)]

    async def click(client, cookie, html, more):
        body = {"v": "1", **browser_intent(html, "slow.add"), "form": {"more": str(more)}}
        headers = {"content-type": CHANNEL, "accept": CHANNEL, "cookie": cookie, "x-channel": "1"}
        return await client.post("/ux-channel/action", json=body, headers=headers)

    async def both():
        slow.meet = asyncio.Barrier(2)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=asgi), base_url="http://testserver") as client:
            return await asyncio.wait_for(asyncio.gather(*(click(client, *one) for one in seen)), 60)

    for (cookie, _html, more), answer in zip(seen, asyncio.run(both())):
        assert answer.status_code == 200, answer.text
        assert f">{2 * more}<" in answer.text
        assert f">{2 * more}<" in visit(asgi, cookie)[1]
