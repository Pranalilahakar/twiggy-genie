from contextlib import asynccontextmanager
from fastapi.middleware.cors import CORSMiddleware
from fastapi import FastAPI

from app.config import settings
from app.api.eval import router as eval_router
from app.api.auth import router as auth_router
from app.api.restaurants import router as restaurant_router
from app.api.menu import router as menu_router
from app.api.cart import router as cart_router
from app.api.orders import router as orders_router
from app.api.agent import router as agent_router
from app.mcp_server.server import build_mcp_asgi_app, mcp_server


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with mcp_server.session_manager.run():
        yield


app = FastAPI(
    title=settings.APP_NAME,
    description="Twiggy Genie - AI Food Ordering Platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Register API routers
app.include_router(eval_router)
app.include_router(auth_router)
app.include_router(restaurant_router)
app.include_router(menu_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(agent_router)

# Mount authenticated MCP Streamable HTTP server at /mcp
app.mount("/mcp", build_mcp_asgi_app())


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "message": "Twiggy Genie backend is running!"
    }
