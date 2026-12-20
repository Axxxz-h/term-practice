import asyncio
from typing import Any

import httpx
from fastapi import FastAPI


class ASGITestClient:
    """Synchronous test facade over HTTPX's ASGI transport."""

    def __init__(self, app: FastAPI, client: tuple[str, int] = ("127.0.0.1", 12345)) -> None:
        self.app = app
        self.client_address = client
        self.cookies = httpx.Cookies()

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        async def send() -> httpx.Response:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.app, client=self.client_address),
                base_url="http://test",
                cookies=self.cookies,
            ) as client:
                response = await client.request(method, url, **kwargs)
                self.cookies.update(response.cookies)
                return response

        return asyncio.run(send())

    def get(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("POST", url, **kwargs)

    def delete(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("DELETE", url, **kwargs)
