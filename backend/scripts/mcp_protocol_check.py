import json
import hashlib
import os
import sys
import urllib.request
from pathlib import Path

import anyio
import httpx2

from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


async def run_check(base_url: str, token: str) -> dict:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json, text/event-stream",
    }

    async with httpx2.AsyncClient(headers=headers) as http:
        async with streamable_http_client(
            f"{base_url.rstrip('/')}/mcp/",
            http_client=http,
        ) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                initialized = await session.initialize()
                listed = await session.list_tools()
                cart = await session.call_tool("view_cart", {})
                invalid = await session.call_tool(
                    "add_to_cart",
                    {"dish_id": "", "quantity": 0},
                )

                return {
                    "server_name": initialized.server_info.name,
                    "tool_names": [tool.name for tool in listed.tools],
                    "cart_result": cart.structured_content,
                    "invalid_add_result": invalid.structured_content,
                }


def create_test_profile(base_url: str) -> str:
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/eval/token",
        data=json.dumps(
            {
                "diet": "veg",
                "allergens": [],
                "city": "Pune",
                "budget": 500,
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))["token"]


def main() -> None:
    base_url = os.getenv("TWIGGY_MCP_BASE_URL", "http://127.0.0.1:8001")
    token = create_test_profile(base_url)
    try:
        result = anyio.run(run_check, base_url, token)
        print(
            json.dumps(
                {
                    "server_name": result["server_name"],
                    "tool_count": len(result["tool_names"]),
                    "tool_names": result["tool_names"],
                    "cart_result": result["cart_result"],
                    "invalid_add_result": result["invalid_add_result"],
                },
                ensure_ascii=False,
            )
        )
    finally:
        from app.database import SessionLocal
        from app.models import User

        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        db = SessionLocal()
        try:
            db.query(User).filter(User.token_hash == token_hash).delete(
                synchronize_session=False
            )
            db.commit()
        finally:
            db.close()


if __name__ == "__main__":
    main()
