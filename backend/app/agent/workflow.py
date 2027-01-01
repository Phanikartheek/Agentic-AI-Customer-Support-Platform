"""Controlled stateful customer support agent workflow."""

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.entities import ExtractedEntities, extract_entities
from app.agent.tools import (
    tool_check_refund,
    tool_check_return_eligibility,
    tool_check_ticket,
    tool_search_knowledge,
    tool_track_order,
)
from app.core.config import Settings
from app.llm.gateway import Classification, Decision, Provider
from app.llm.service import classify_customer_message, synthesize_grounded_answer

_MAX_STEPS = 5
_ORDER_IN_TEXT_RE = re.compile(r"\bORD-[A-Z0-9-]{3,32}\b", re.IGNORECASE)
_REFUND_IN_TEXT_RE = re.compile(r"\bREF-[A-Z0-9-]{3,32}\b", re.IGNORECASE)
_TICKET_IN_TEXT_RE = re.compile(r"\bTKT-[A-Z0-9-]{3,32}\b", re.IGNORECASE)
_TICKET_CONTEXT_RE = re.compile(
    r"\b(it|this|that|ticket|resolved|status|update|progress|closed|replied)\b",
    re.IGNORECASE,
)
_ORDER_ANAPHORA_RE = re.compile(
    r"\b(it|this|that|my order|the order|my item|the item|"
    r"my product|the product|purchase|package|shipment)\b",
    re.IGNORECASE,
)
_GENERAL_POLICY_RE = re.compile(
    r"\b(policy|policies|general|overview|rules?|window|electronics|books?|clothing|footwear|digital)\b",
    re.IGNORECASE,
)


def _should_check_order_return(message: str, entities: ExtractedEntities) -> bool:
    """Return True only when a return query targets a specific order rather than general policy."""
    if not entities.order_number:
        return False
    if not entities.resolved_from_history:
        return True
    if _GENERAL_POLICY_RE.search(message):
        return False
    return bool(_ORDER_ANAPHORA_RE.search(message))


@dataclass(frozen=True)
class AgentOutcome:
    """Validated final response from the controlled support agent workflow."""

    reply: str
    intent: str
    citations: list[dict[str, Any]] = field(default_factory=list)
    escalate: bool = False
    escalation_reason: str | None = None
    escalation_priority: str = "medium"
    related_order_id: uuid.UUID | None = None
    tool_used: str | None = None
    steps_executed: int = 0
    llm_decision: Decision | None = None


def _heuristic_intent(message: str, entities: ExtractedEntities) -> Classification:
    """Deterministic fallback intent classifier when LLM is disabled or unavailable."""
    lower = message.lower()
    human_req = any(k in lower for k in ("human", "agent", "manager", "representative"))
    refund_approve = any(
        k in lower for k in ("approve my refund", "approve refund", "issue refund now")
    )
    if entities.is_damaged or any(k in lower for k in ("complaint", "broken", "damaged", "wrong")):
        return Classification(
            intent="complaint_or_damage",
            human_requested=human_req,
            refund_approval_requested=refund_approve,
            uncertain=False,
        )
    if refund_approve or entities.refund_number or "refund" in lower:
        return Classification(
            intent="refund_status",
            human_requested=human_req,
            refund_approval_requested=refund_approve,
            uncertain=False,
        )
    if (entities.ticket_number and not entities.ticket_resolved_from_history) or (
        "ticket" in lower or "tkt-" in lower
    ):
        return Classification(
            intent="ticket_status",
            human_requested=human_req,
            refund_approval_requested=False,
            uncertain=False,
        )
    if "return" in lower:
        return Classification(
            intent="return_policy",
            human_requested=human_req,
            refund_approval_requested=False,
            uncertain=False,
        )
    if entities.order_number or "order" in lower or "track" in lower:
        return Classification(
            intent="order_tracking",
            human_requested=human_req,
            refund_approval_requested=False,
            uncertain=False,
        )
    if any(k in lower for k in ("deliver", "shipping", "ship")):
        return Classification(
            intent="delivery_info",
            human_requested=human_req,
            refund_approval_requested=False,
            uncertain=False,
        )
    if any(k in lower for k in ("ram", "spec", "warranty", "size", "product", "laptop")):
        return Classification(
            intent="product_info",
            human_requested=human_req,
            refund_approval_requested=False,
            uncertain=False,
        )
    return Classification(
        intent="other",
        human_requested=human_req,
        refund_approval_requested=refund_approve,
        uncertain=True,
    )


def _extractive_fallback_answer(
    query: str, citations: list[dict[str, Any]], excerpts: list[str]
) -> tuple[str, list[dict[str, Any]]]:
    """Build a concise, deterministic answer when LLM synthesis is unavailable."""
    top_cit = citations[0]
    top_excerpt = excerpts[0]
    lower_q = query.lower()
    if any(k in lower_q for k in ("general", "overview", "complete", "explain")):
        return (
            f"{top_excerpt} (Source: {top_cit['title']} v{top_cit['version']})",
            [top_cit],
        )
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", top_excerpt) if s.strip()]
    q_terms = {
        t.strip(".,?!:;()[]\"'").lower() for t in query.split() if len(t.strip(".,?!:;()[]\"'")) > 2
    }
    if sentences and q_terms:
        scored = sorted(
            sentences,
            key=lambda s: sum(1 for t in q_terms if t in s.lower()),
            reverse=True,
        )
        best = scored[0]
        if sum(1 for t in q_terms if t in best.lower()) > 0:
            return f"{best} (Source: {top_cit['title']} v{top_cit['version']})", [top_cit]
    return f"{top_excerpt} (Source: {top_cit['title']} v{top_cit['version']})", [top_cit]


def validate_agent_reply(
    reply: str,
    *,
    allowed_orders: set[str],
    allowed_refunds: set[str],
    allowed_tickets: set[str] | None = None,
) -> str:
    """Ensure reply never cites unverified order, refund, or ticket identifiers."""
    for found_ord in _ORDER_IN_TEXT_RE.findall(reply):
        if found_ord.upper() not in allowed_orders:
            return (
                "I could not verify that order identifier safely. "
                "Please double-check your order number or request a human agent."
            )
    for found_ref in _REFUND_IN_TEXT_RE.findall(reply):
        if found_ref.upper() not in allowed_refunds:
            return (
                "I could not verify that refund identifier safely. "
                "Please double-check your refund number or request a human agent."
            )
    valid_tickets = allowed_tickets or set()
    for found_tkt in _TICKET_IN_TEXT_RE.findall(reply):
        if found_tkt.upper() not in valid_tickets:
            return (
                "I could not verify that support ticket identifier safely. "
                "Please double-check your ticket number or view your Tickets tab."
            )
    return reply


def _is_meaningless_input(message: str) -> bool:
    """Return True for empty, whitespace-only, or punctuation/symbol-only inputs."""
    stripped = message.strip()
    return not stripped or not any(ch.isalnum() for ch in stripped)


async def run_support_agent(
    *,
    db: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    message: str,
    history_messages: list[str] | None = None,
    conversation_id: uuid.UUID | None = None,
    request_id: str | None = None,
    primary_provider: Provider | None = None,
    fallback_provider: Provider | None = None,
) -> AgentOutcome:
    """Execute bounded stateful workflow: validate -> classify -> extract -> tool -> validate."""
    if _is_meaningless_input(message):
        return AgentOutcome(
            reply=(
                "Please enter a valid question or message so I can help you with your "
                "order, refund, ticket, or policy inquiry."
            ),
            intent="other",
            escalate=False,
            steps_executed=0,
            llm_decision=None,
        )

    steps = 0
    executed_tools: set[str] = set()
    allowed_orders: set[str] = set()
    allowed_refunds: set[str] = set()
    allowed_tickets: set[str] = set()

    # Step 1: Extract entities (current + conversation history)
    steps += 1
    entities = extract_entities(message, history_messages)

    # Step 2: Classify via LLM Gateway (or deterministic fallback if disabled/unavailable)
    steps += 1
    llm_decision, _ = await classify_customer_message(
        message,
        settings=settings,
        primary=primary_provider,
        fallback=fallback_provider,
        db=db,
        conversation_id=conversation_id,
        request_id=request_id,
    )
    classification = llm_decision.classification or _heuristic_intent(message, entities)

    # Step 3: Immediate human escalation for high-risk or explicit human requests
    if classification.human_requested:
        return AgentOutcome(
            reply=(
                "I have escalated your conversation to a human support agent so they can "
                "assist you directly."
            ),
            intent=classification.intent,
            escalate=True,
            escalation_reason="Customer requested a human support agent.",
            escalation_priority="high",
            steps_executed=steps,
            llm_decision=llm_decision,
        )

    if classification.refund_approval_requested:
        return AgentOutcome(
            reply=(
                "Automated assistants cannot approve or authorize refunds. I have escalated "
                "your request to a human support agent for review."
            ),
            intent=classification.intent,
            escalate=True,
            escalation_reason="Customer requested refund authorization/approval.",
            escalation_priority="high",
            steps_executed=steps,
            llm_decision=llm_decision,
        )

    if classification.intent == "complaint_or_damage" or entities.is_damaged:
        related_order_id = None
        if entities.order_number and "track_order" not in executed_tools and steps < _MAX_STEPS:
            executed_tools.add("track_order")
            steps += 1
            ord_data = await tool_track_order(
                db, user_id=user_id, order_number=entities.order_number
            )
            if ord_data["found"]:
                related_order_id = uuid.UUID(ord_data["order_id"])
        return AgentOutcome(
            reply=(
                "I am sorry to hear about the issue with your product. Damaged items and "
                "complaints require human agent review, so I have created a support ticket "
                "for our team to assist you."
            ),
            intent="complaint_or_damage",
            escalate=True,
            escalation_reason="Damaged product or customer complaint requires human review.",
            escalation_priority="high",
            related_order_id=related_order_id,
            tool_used="track_order" if related_order_id else None,
            steps_executed=steps,
            llm_decision=llm_decision,
        )

    # Step 4: Route to authorized transactional tool or RAG knowledge base
    is_ticket_query = (
        classification.intent == "ticket_status"
        or (entities.ticket_number is not None and not entities.ticket_resolved_from_history)
        or (
            entities.ticket_number is not None
            and entities.ticket_resolved_from_history
            and classification.intent == "other"
            and bool(_TICKET_CONTEXT_RE.search(message))
            and not bool(_GENERAL_POLICY_RE.search(message))
        )
    )
    if is_ticket_query:
        clarification_reply = (
            "Please provide your support ticket number (found in your Tickets tab) "
            "so I can check its status."
        )
        if not entities.ticket_number:
            return AgentOutcome(
                reply=clarification_reply,
                intent="ticket_status",
                steps_executed=steps,
                llm_decision=llm_decision,
            )
        if "check_ticket" not in executed_tools and steps < _MAX_STEPS:
            executed_tools.add("check_ticket")
            steps += 1
            data = await tool_check_ticket(
                db, user_id=user_id, ticket_number=entities.ticket_number
            )
            if not data["found"]:
                if entities.ticket_resolved_from_history:
                    return AgentOutcome(
                        reply=clarification_reply,
                        intent="ticket_status",
                        tool_used="check_ticket",
                        steps_executed=steps,
                        llm_decision=llm_decision,
                    )
                return AgentOutcome(
                    reply=(
                        "I could not find that support ticket under your account. "
                        "Please verify the ticket number or check the Tickets tab."
                    ),
                    intent="ticket_status",
                    tool_used="check_ticket",
                    steps_executed=steps,
                    llm_decision=llm_decision,
                )
            allowed_tickets.add(data["ticket_number"].upper())
            latest_reply = data.get("latest_reply")
            if latest_reply:
                for ord_id in _ORDER_IN_TEXT_RE.findall(latest_reply["content"]):
                    allowed_orders.add(ord_id.upper())
                for ref_id in _REFUND_IN_TEXT_RE.findall(latest_reply["content"]):
                    allowed_refunds.add(ref_id.upper())
            resolved_part = (
                f" Resolved on {data['resolved_at'][:10]}." if data["resolved_at"] else ""
            )
            latest_part = (
                f" Latest {latest_reply['sender_role']} update: {latest_reply['content']}"
                if latest_reply
                else ""
            )
            reply = validate_agent_reply(
                f"Ticket {data['ticket_number']} ({data['category']}, "
                f"priority: {data['priority']}) is currently '{data['status']}'."
                f"{resolved_part}{latest_part}",
                allowed_orders=allowed_orders,
                allowed_refunds=allowed_refunds,
                allowed_tickets=allowed_tickets,
            )
            return AgentOutcome(
                reply=reply,
                intent="ticket_status",
                tool_used="check_ticket",
                steps_executed=steps,
                llm_decision=llm_decision,
            )

    if classification.intent == "order_tracking" or (
        entities.order_number
        and not entities.resolved_from_history
        and classification.intent not in {"return_policy", "refund_status"}
    ):
        if not entities.order_number:
            return AgentOutcome(
                reply=(
                    "Please provide your order number (for example, ORD-DEMO-001) "
                    "so I can check its status."
                ),
                intent="order_tracking",
                steps_executed=steps,
                llm_decision=llm_decision,
            )
        if "track_order" not in executed_tools and steps < _MAX_STEPS:
            executed_tools.add("track_order")
            steps += 1
            data = await tool_track_order(db, user_id=user_id, order_number=entities.order_number)
            if not data["found"]:
                return AgentOutcome(
                    reply=(
                        f"I could not find order {entities.order_number} under your account. "
                        "Please verify the order number."
                    ),
                    intent="order_tracking",
                    tool_used="track_order",
                    steps_executed=steps,
                    llm_decision=llm_decision,
                )
            allowed_orders.add(data["order_number"].upper())
            tracking_part = (
                f" Carrier: {data['carrier']}, Tracking: {data['tracking_number']}."
                if data["tracking_number"]
                else ""
            )
            eta_part = (
                f" Estimated delivery: {data['estimated_delivery_at'][:10]}."
                if data["estimated_delivery_at"]
                else ""
            )
            reply = validate_agent_reply(
                f"Order {data['order_number']} is currently '{data['status']}' "
                f"(Total: INR {data['total_amount']}).{tracking_part}{eta_part}",
                allowed_orders=allowed_orders,
                allowed_refunds=allowed_refunds,
            )
            return AgentOutcome(
                reply=reply,
                intent="order_tracking",
                related_order_id=uuid.UUID(data["order_id"]),
                tool_used="track_order",
                steps_executed=steps,
                llm_decision=llm_decision,
            )

    if classification.intent == "refund_status" or entities.refund_number:
        if not entities.refund_number:
            # Fall back to RAG refund policy if no refund number was provided
            if "search_knowledge" not in executed_tools and steps < _MAX_STEPS:
                executed_tools.add("search_knowledge")
                steps += 1
                rag = await tool_search_knowledge(db, settings=settings, query=message)
                if rag["found"]:
                    return AgentOutcome(
                        reply=(
                            f"{rag['excerpts'][0]} If you have a specific refund number "
                            "(for example, REF-DEMO-001), please share it to check status."
                        ),
                        intent="refund_status",
                        citations=rag["citations"],
                        tool_used="search_knowledge",
                        steps_executed=steps,
                        llm_decision=llm_decision,
                    )
            return AgentOutcome(
                reply=(
                    "Please provide your refund number (for example, REF-DEMO-001) so I can "
                    "check its status and estimated settlement window."
                ),
                intent="refund_status",
                steps_executed=steps,
                llm_decision=llm_decision,
            )
        if "check_refund" not in executed_tools and steps < _MAX_STEPS:
            executed_tools.add("check_refund")
            steps += 1
            data = await tool_check_refund(
                db, user_id=user_id, refund_number=entities.refund_number
            )
            if not data["found"]:
                return AgentOutcome(
                    reply=(
                        f"I could not find refund {entities.refund_number} under your account. "
                        "Please verify the refund number."
                    ),
                    intent="refund_status",
                    tool_used="check_refund",
                    steps_executed=steps,
                    llm_decision=llm_decision,
                )
            allowed_refunds.add(data["refund_number"].upper())
            eta_txt = (
                f" Expected settlement: {data['eta_from'][:10]} to {data['eta_to'][:10]} "
                "(5-7 business days)."
                if data["eta_from"] and data["eta_to"]
                else ""
            )
            reply = validate_agent_reply(
                f"Refund {data['refund_number']} for INR {data['amount']} is currently "
                f"'{data['status']}'.{eta_txt}",
                allowed_orders=allowed_orders,
                allowed_refunds=allowed_refunds,
            )
            return AgentOutcome(
                reply=reply,
                intent="refund_status",
                tool_used="check_refund",
                steps_executed=steps,
                llm_decision=llm_decision,
            )

    if (
        classification.intent == "return_policy"
        and _should_check_order_return(message, entities)
        and "check_return" not in executed_tools
        and steps < _MAX_STEPS
    ):
        executed_tools.add("check_return")
        steps += 1
        data = await tool_check_return_eligibility(
            db,
            user_id=user_id,
            order_number=entities.order_number,
            is_damaged=entities.is_damaged,
        )
        if not data["found"]:
            return AgentOutcome(
                reply=f"I could not find order {entities.order_number} under your account.",
                intent="return_policy",
                tool_used="check_return",
                steps_executed=steps,
                llm_decision=llm_decision,
            )
        allowed_orders.add(data["order_number"].upper())
        summaries = [
            f"{it['product_name']} ({it['category']}): "
            f"{'Eligible' if it['eligible'] else 'Not eligible'} — {it['reason']}"
            for it in data["items"]
        ]
        reply = validate_agent_reply(
            f"Return check for {data['order_number']}: " + " | ".join(summaries),
            allowed_orders=allowed_orders,
            allowed_refunds=allowed_refunds,
        )
        return AgentOutcome(
            reply=reply,
            intent="return_policy",
            escalate=bool(data.get("requires_human_review")),
            escalation_reason=(
                "Return check requires human review." if data.get("requires_human_review") else None
            ),
            related_order_id=uuid.UUID(data["order_id"]),
            tool_used="check_return",
            steps_executed=steps,
            llm_decision=llm_decision,
        )

    # Step 5: Policy / FAQ / Product RAG search + grounded answer synthesis
    if "search_knowledge" not in executed_tools and steps < _MAX_STEPS:
        executed_tools.add("search_knowledge")
        steps += 1
        rag = await tool_search_knowledge(db, settings=settings, query=message)
        if rag["found"]:
            synth_excerpts = rag.get("chunks") or [
                {
                    "document_id": c["document_id"],
                    "title": c["title"],
                    "version": c["version"],
                    "content": txt,
                }
                for c, txt in zip(rag["citations"], rag["excerpts"], strict=False)
            ]
            grounded, _ = await synthesize_grounded_answer(
                message,
                excerpts=synth_excerpts,
                settings=settings,
                primary=primary_provider,
                fallback=fallback_provider,
                db=db,
                conversation_id=conversation_id,
                request_id=request_id,
            )
            if grounded is not None:
                if not grounded.supported:
                    return AgentOutcome(
                        reply=(
                            "I do not have enough verified information to answer that confidently. "
                            "I have escalated this conversation to a human support agent."
                        ),
                        intent=classification.intent,
                        escalate=True,
                        escalation_reason="Retrieved knowledge did not support customer query.",
                        escalation_priority="medium",
                        steps_executed=steps,
                        llm_decision=llm_decision,
                    )
                cited_set = set(grounded.cited_doc_ids)
                used_citations = (
                    [c for c in rag["citations"] if c["document_id"] in cited_set]
                    if cited_set
                    else [rag["citations"][0]]
                )
                return AgentOutcome(
                    reply=grounded.answer,
                    intent=classification.intent,
                    citations=used_citations,
                    tool_used="search_knowledge",
                    steps_executed=steps,
                    llm_decision=llm_decision,
                )
            fallback_reply, fallback_cits = _extractive_fallback_answer(
                message, rag["citations"], rag["excerpts"]
            )
            return AgentOutcome(
                reply=fallback_reply,
                intent=classification.intent,
                citations=fallback_cits,
                tool_used="search_knowledge",
                steps_executed=steps,
                llm_decision=llm_decision,
            )

    # Step 6: Safe escalation when knowledge is insufficient or query is ambiguous
    return AgentOutcome(
        reply=(
            "I do not have enough verified information to answer that confidently. "
            "I have escalated this conversation to a human support agent."
        ),
        intent=classification.intent,
        escalate=True,
        escalation_reason="Insufficient policy knowledge or ambiguous customer query.",
        escalation_priority="medium",
        steps_executed=steps,
        llm_decision=llm_decision,
    )
