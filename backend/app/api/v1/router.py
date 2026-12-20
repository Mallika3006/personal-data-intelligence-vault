"""API v1 router aggregating all versioned route modules."""

from fastapi import APIRouter

from app.api.v1.routes import (
    analytics,
    auth,
    categories,
    chat,
    collections,
    documents,
    health,
    jobs,
    rag,
    search,
    users,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(documents.router)
api_router.include_router(jobs.router)
api_router.include_router(search.router)
api_router.include_router(rag.router)
api_router.include_router(collections.router)
api_router.include_router(categories.router)
api_router.include_router(chat.router)
api_router.include_router(analytics.router)
