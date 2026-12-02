"""Intelligence query endpoint routes."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import TenantContext, get_db, require_permission
from app.infrastructure.embeddings import EmbeddingProvider, get_embedding_provider
from app.infrastructure.llm import LLMMessage, LLMProvider, get_llm_provider
from app.modules.chat.context_builder import format_analytics_evidence, format_rag_evidence
from app.modules.intelligence.orchestrator import gather_orchestrated_evidence
from app.modules.intelligence.schemas import (
    IntelligenceQueryRequest,
    IntelligenceQueryResponse,
)
from app.modules.members.permissions import Permission

intelligence_router = APIRouter(
    prefix="/organizations/{organization_id}", tags=["intelligence"]
)


@intelligence_router.post("/query", response_model=IntelligenceQueryResponse)
async def query_organization_intelligence(
    payload: IntelligenceQueryRequest,
    tenant: TenantContext = Depends(require_permission(Permission.DATASETS_VIEW)),
    db: Session = Depends(get_db),
    llm_provider: LLMProvider = Depends(get_llm_provider),
    embedding_provider: EmbeddingProvider = Depends(get_embedding_provider),
) -> IntelligenceQueryResponse:
    """Answer a natural-language question using verified DuckDB SQL and/or Document RAG."""
    evidence = await gather_orchestrated_evidence(
        db,
        organization_id=tenant.organization.id,
        question=payload.query,
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
        dataset_ids=payload.dataset_ids,
        include_documents=payload.include_documents,
    )

    rag_block = format_rag_evidence(
        evidence.retrieved_chunks, has_indexed_docs=evidence.has_indexed_docs
    )
    sql_block = format_analytics_evidence(
        evidence.analytics, analytics_error=evidence.analytics_error
    )

    system_prompt = (
        f"You are Vyntara, the Enterprise Intelligence Analyst for '{tenant.organization.name}'.\n"
        "Answer accurately using ONLY the verified SQL query outputs and document evidence below.\n"
        "Never invent numbers or citations. Distinguish verified facts from hypotheses."
        f"{sql_block}{rag_block}"
    )
    reply = await llm_provider.generate(
        [
            LLMMessage(role="system", content=system_prompt),
            LLMMessage(role="user", content=payload.query),
        ],
        temperature=0.1,
    )

    warnings: list[str] = []
    if evidence.analytics and evidence.analytics.get("warnings"):
        warnings.extend(evidence.analytics["warnings"])
    if evidence.analytics_error:
        warnings.append(evidence.analytics_error)

    return IntelligenceQueryResponse(
        intent=evidence.intent,
        answer=reply.content,
        analytics=evidence.analytics,
        citations=evidence.citations,
        warnings=warnings,
    )
