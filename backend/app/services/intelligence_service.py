"""Service orchestrating document summaries and automatic categorization."""

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import ChatLLM, get_openai_chat_client
from app.ai.summarizer import DocumentIntelligenceAI
from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.models.user import User
from app.repositories.category_repository import CategoryRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.job_repository import JobRepository
from app.schemas.category import DocumentCategorizeResponse, DocumentSummaryResponse
from app.security.dependencies import ClientMetadata
from app.services.audit_service import AuditService


class IntelligenceService:
    """Generates and persists summaries (short/detailed/structured) and auto-categories."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        llm_client: ChatLLM | None = None,
    ) -> None:
        self.session = session
        self.docs = DocumentRepository(session)
        self.jobs = JobRepository(session)
        self.categories = CategoryRepository(session)
        self.audit = AuditService(session)
        self.ai = DocumentIntelligenceAI(llm_client or get_openai_chat_client(settings))

    async def _load_completed_document_texts(
        self,
        *,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
    ):
        doc = await self.docs.get_by_id_for_user(document_id=document_id, user_id=user_id)
        if doc is None:
            raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")
        if doc.processing_status != "completed":
            raise ConflictError(
                "Document must finish processing before summarization or categorization.",
                code="DOCUMENT_NOT_PROCESSED",
            )
        chunks, _ = await self.jobs.list_chunks_for_document(
            document_id=doc.id,
            user_id=user_id,
            limit=200,
            offset=0,
        )
        texts = [c.content for c in chunks]
        if not texts and doc.extracted_text_preview:
            texts = [doc.extracted_text_preview]
        if not texts:
            raise ConflictError(
                "Document has no extracted text available.",
                code="DOCUMENT_EMPTY_CONTENT",
            )
        return doc, texts

    async def summarize_document(
        self,
        *,
        current_user: User,
        document_id: uuid.UUID,
        summary_type: str,
        client_meta: ClientMetadata,
    ) -> DocumentSummaryResponse:
        doc, texts = await self._load_completed_document_texts(
            document_id=document_id,
            user_id=current_user.id,
        )
        bundle = await self.ai.summarize(
            document_title=doc.title,
            chunk_texts=texts,
            summary_type=summary_type,
        )

        now = datetime.now(UTC)
        if bundle.short_summary is not None:
            doc.summary = bundle.short_summary
        if bundle.detailed_summary is not None:
            doc.detailed_summary = bundle.detailed_summary
        if bundle.structured_summary is not None:
            doc.structured_summary = bundle.structured_summary.model_dump()
        doc.summary_updated_at = now

        await self.audit.record(
            user_id=current_user.id,
            action="document.summarize",
            status="success",
            resource_type="document",
            resource_id=doc.id,
            client_meta=client_meta,
            details={"summary_type": summary_type, "model": bundle.model_name},
        )
        await self.session.commit()
        await self.session.refresh(doc)

        return DocumentSummaryResponse(
            document_id=doc.id,
            short_summary=doc.summary,
            detailed_summary=doc.detailed_summary,
            structured_summary=doc.structured_summary,
            summary_updated_at=doc.summary_updated_at,
            model_name=bundle.model_name,
        )

    async def categorize_document(
        self,
        *,
        current_user: User,
        document_id: uuid.UUID,
        client_meta: ClientMetadata,
    ) -> DocumentCategorizeResponse:
        doc, texts = await self._load_completed_document_texts(
            document_id=document_id,
            user_id=current_user.id,
        )
        user_cat_names = await self.categories.list_names_for_user(user_id=current_user.id)
        result = await self.ai.categorize(
            document_title=doc.title,
            chunk_texts=texts,
            user_categories=user_cat_names,
        )

        doc.category = result.category
        doc.category_source = "auto"
        doc.tags = result.tags

        await self.audit.record(
            user_id=current_user.id,
            action="document.categorize",
            status="success",
            resource_type="document",
            resource_id=doc.id,
            client_meta=client_meta,
            details={
                "category": result.category,
                "tags": result.tags,
                "model": result.model_name,
            },
        )
        await self.session.commit()

        return DocumentCategorizeResponse(
            document_id=doc.id,
            category=result.category,
            category_source="auto",
            tags=result.tags,
            model_name=result.model_name,
        )
