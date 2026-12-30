"""Two actions of one component at the same time: no change of a visitor is lost, and visitors do not wait."""
from __future__ import annotations

import asyncio
import threading

import httpx
import pytest

from tests.visitor_flow import CHANNEL, boot, browser_intent, visit
from ux_behavior import DictBackend
from ux_behavior.fields import Field
from ux_compose import Component, MorphState, action, button, div
from ux_compose.helpers import bind

WAIT_S = 30  # only decides when a hang fails


class Tags(Component):
    tags = MorphState(())

    def __init__(self, **kw):
        super().__init__(**kw)
        self.inside, self.go = threading.Event(), threading.Event()

    def render(self):
        controls = [button(name, **bind(getattr(self, name))) for name in ("slow", "slow_async", "quick")]
        return div(",".join(self.tags), *controls, id=self.id)

    @action(caps=())
    def slow(self):
        tags = self.tags
        self.inside.set()
        assert self.go.wait(WAIT_S)
        self.tags = (*tags, "slow")

    @action(caps=())
    async def slow_async(self):
        tags = self.tags
        self.inside.set()
        assert await asyncio.to_thread(self.go.wait, WAIT_S)
        self.tags = (*tags, "slow")

    @action(caps=())
    def quick(self):
        self.tags = (*self.tags, "quick")


class SharedTags(Tags):
    tags = MorphState((), shared=True)


class KeptTags(Tags):
    tags = MorphState((), backend="store")


class OwnStoreTags(Tags):
    tags = Field((), plane="session", backend=DictBackend())


class NoLongerSharedTags(SharedTags):
    tags = MorphState(())


async def _click(client, visitor, name):
    cookie, html = visitor
    body = {"v": "1", **browser_intent(html, name)}
    headers = {"content-type": CHANNEL, "accept": CHANNEL, "cookie": cookie, "x-channel": "1"}
    answer = await client.post("/ux-channel/action", json=body, headers=headers)
    assert answer.status_code == 200, answer.text


def _while_one_is_inside(asgi, one, first, second, *, waits):
    """Click ``first``, and ``second`` while that one is inside. ``waits``: if the second has to wait for it."""

    async def flow():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=asgi), base_url="http://testserver") as client:
            slow = asyncio.create_task(_click(client, *first))
            while not one.inside.is_set():
                assert not slow.done(), slow.result()
                await asyncio.sleep(0.001)
            quick = asyncio.create_task(_click(client, *second))
            if waits:
                await asyncio.wait([quick], timeout=0.3)  # without turns it ends here, and is lost
            else:
                await asyncio.wait_for(quick, 5)  # less than a click waits for its turn
            one.go.set()
            await asyncio.gather(slow, quick)

    asyncio.run(flow())


@pytest.mark.parametrize("slow", ["slow", "slow_async"])
def test_two_quick_clicks_both_count(slow):
    _app, asgi, tags = boot(Tags(id="tags"))
    ann = visit(asgi)
    _while_one_is_inside(asgi, tags, (ann, f"tags.{slow}"), (ann, "tags.quick"), waits=True)
    assert "slow,quick" in visit(asgi, ann[0])[1]


@pytest.mark.parametrize("slow", ["slow", "slow_async"])
@pytest.mark.parametrize("kind", [Tags, NoLongerSharedTags])
def test_another_visitor_does_not_wait(kind, slow):
    _app, asgi, tags = boot(kind(id="tags"))
    ann, bob = visit(asgi), visit(asgi)
    _while_one_is_inside(asgi, tags, (ann, f"tags.{slow}"), (bob, "tags.quick"), waits=False)
    assert "slow,quick" not in visit(asgi, ann[0])[1] + visit(asgi, bob[0])[1]


@pytest.mark.parametrize("kind", [SharedTags, KeptTags, OwnStoreTags])
@pytest.mark.parametrize("slow", ["slow", "slow_async"])
def test_what_all_visitors_share_counts_every_click(kind, slow):
    _app, asgi, tags = boot(kind(id="tags"))
    ann, bob = visit(asgi), visit(asgi)
    _while_one_is_inside(asgi, tags, (ann, f"tags.{slow}"), (bob, "tags.quick"), waits=True)
    assert "slow,quick" in visit(asgi)[1]


def test_a_store_of_the_app_for_all_plain_fields_counts_every_click():
    app, asgi, tags = boot(Tags(id="tags"))
    app.behavior.state.use("session", DictBackend())  # after the actions are registered
    ann, bob = visit(asgi), visit(asgi)
    _while_one_is_inside(asgi, tags, (ann, "tags.slow"), (bob, "tags.quick"), waits=True)
    assert "slow,quick" in visit(asgi)[1]


def test_a_component_beside_it_does_not_wait():
    class Two(Component):
        id = "two"

        def render(self):
            return div(left, right, id=self.id)

    left, right = Tags(id="left"), Tags(id="right")
    app, asgi, _two = boot(Two)
    app.add(left, right)
    ann = visit(asgi)
    _while_one_is_inside(asgi, left, (ann, "left.slow"), (ann, "right.quick"), waits=False)