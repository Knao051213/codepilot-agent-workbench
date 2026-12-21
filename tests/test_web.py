import asyncio
import json

import httpx

from codepilot import web


def test_http(monkeypatch, tmp_path):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    original = web.run
    monkeypatch.setattr(
        web, "run", lambda key, mode: original(key, mode, directory=tmp_path)
    )

    async def exercise():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=web.app), base_url="http://127.0.0.1:8765"
        ) as client:
            lab = (await client.get("/api/lab")).json()
            assert not lab["flash"]
            for c in lab["cases"].values():
                assert c["replay"][-1]["data"]["status"] == "passed"
            headers = {"X-CodePilot": "lab"}
            data = {"mode": "offline", "case": "stock"}
            assert (await client.post("/api/run", json=data)).status_code == 403
            response = await client.post(
                "/api/run",
                json=data,
                headers={**headers, "Origin": "https://example.org"},
            )
            assert response.status_code == 403
            response = await client.post(
                "/api/run", json={**data, "mode": "flash"}, headers=headers
            )
            assert response.status_code == 409
            response = await client.post(
                "/api/run", json={**data, "case": "../"}, headers=headers
            )
            assert response.status_code == 422
            response = await client.post("/api/run", json=data, headers=headers)
            assert (
                json.loads(response.text.splitlines()[-1])["data"]["status"] == "passed"
            )

    asyncio.run(exercise())
