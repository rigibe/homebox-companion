"""Homebox item writes respect its UTF-8 description limit."""

import json

import httpx
import pytest

from homebox_companion import HomeboxClient, ItemCreate

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("description", ["a" * 1000, "a" * 1001, "a" * 999 + "é", "😀" * 251])
@pytest.mark.parametrize("method", ["create", "update"])
@pytest.mark.asyncio
async def test_item_description_limit(description: str, method: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sent = []

    def handle(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        sent.append(payload)
        if len(payload.get("description", "").encode("utf-8")) > 1000:
            return httpx.Response(500, json={"error": "Unknown Error"})
        return httpx.Response(200, json=payload)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as transport:
        async with HomeboxClient(base_url="http://homebox.test", client=transport) as client:
            if method == "create":

                async def resolve(*args, **kwargs):
                    return "item-type"

                monkeypatch.setattr(client, "_resolve_entity_type_id", resolve)
                await client.create_item("token", ItemCreate(name="item", description=description))
            else:
                data = {"description": description}
                await client.update_item("token", "id", data)
                assert data["description"] == description

    expected = description.encode("utf-8")[:1000].decode("utf-8", errors="ignore")
    assert sent[0]["description"] == expected
