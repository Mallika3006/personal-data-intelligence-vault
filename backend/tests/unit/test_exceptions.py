"""Unit tests for domain exceptions and centralized FastAPI error handling."""

from app.core.exceptions import ConflictError, NotFoundError
from app.main import create_app
from fastapi import APIRouter
from httpx import ASGITransport, AsyncClient


async def test_app_error_and_unhandled_error_return_standard_envelope(test_settings) -> None:
    non_debug_settings = test_settings.model_copy(update={"debug": False})
    app = create_app(settings=non_debug_settings)
    router = APIRouter()

    @router.get("/raise-not-found")
    async def raise_not_found() -> None:
        raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")

    @router.get("/raise-conflict")
    async def raise_conflict() -> None:
        raise ConflictError("Duplicate email.", code="EMAIL_EXISTS")

    @router.get("/raise-unexpected")
    async def raise_unexpected() -> None:
        raise RuntimeError("sensitive internal detail")

    app.include_router(router)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        res_nf = await client.get("/raise-not-found", headers={"X-Request-ID": "req-404"})
        assert res_nf.status_code == 404
        assert res_nf.json() == {
            "error": {
                "code": "DOCUMENT_NOT_FOUND",
                "message": "Document not found.",
                "request_id": "req-404",
                "details": None,
            }
        }

        res_conflict = await client.get("/raise-conflict")
        assert res_conflict.status_code == 409
        assert res_conflict.json()["error"]["code"] == "EMAIL_EXISTS"

        res_500 = await client.get("/raise-unexpected", headers={"X-Request-ID": "req-500"})
        assert res_500.status_code == 500
        body = res_500.json()
        assert body["error"]["code"] == "INTERNAL_SERVER_ERROR"
        assert body["error"]["request_id"] == "req-500"
        assert "sensitive internal detail" not in body["error"]["message"]
