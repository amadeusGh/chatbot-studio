"""Broadcast campaigns: audience preview, scheduling and delivery progress."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..deps import get_current_admin, get_db
from ..models import (
    Admin,
    Bot,
    Campaign,
    CampaignRecipient,
    Conversation,
    ConversationTag,
    ConversationTagMap,
    Message,
    OutboxMessage,
    Subscriber,
)
from ..schemas import CampaignIn, CampaignPreviewIn
from ..serializers import (
    serialize_campaign,
    serialize_campaign_recipient,
    serialize_subscriber,
)
from ..services.logs import log_event

router = APIRouter(prefix="/api", tags=["campaigns"])

PAGE_SIZE = 20
RECIPIENT_PAGE_SIZE = 100


def _get_bot(db: Session, bot_id: int) -> Bot:
    bot = db.get(Bot, bot_id)
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    return bot


def _get_campaign(db: Session, campaign_id: int) -> Campaign:
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


def _naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _audience_query(
    bot_id: int,
    segment_type: str,
    segment_days: int,
    segment_tag_id: int | None,
):
    """Return (Subscriber, Conversation) rows for the selected segment."""
    query = (
        select(Subscriber, Conversation)
        .join(
            Conversation,
            and_(
                Conversation.subscriber_id == Subscriber.id,
                Conversation.bot_id == Subscriber.bot_id,
            ),
        )
        .where(Subscriber.bot_id == bot_id, Subscriber.is_blocked.is_(False))
    )
    if segment_type == "active":
        cutoff = utcnow() - timedelta(days=max(1, segment_days))
        query = query.where(Subscriber.last_seen_at >= cutoff)
    elif segment_type == "tag":
        if not segment_tag_id:
            raise HTTPException(status_code=400, detail="Choose a tag for this segment")
        query = query.join(
            ConversationTagMap,
            ConversationTagMap.conversation_id == Conversation.id,
        ).where(ConversationTagMap.tag_id == segment_tag_id)
    return query.order_by(Subscriber.id.asc())


def _validate_segment(db: Session, bot_id: int, payload: CampaignPreviewIn) -> None:
    if payload.segment_type == "tag":
        if not payload.segment_tag_id:
            raise HTTPException(status_code=400, detail="Choose a tag for this segment")
        tag = db.get(ConversationTag, payload.segment_tag_id)
        if tag is None or tag.bot_id != bot_id:
            raise HTTPException(status_code=404, detail="Tag not found")


def _recount(db: Session, campaign: Campaign) -> dict[str, int]:
    rows = db.execute(
        select(CampaignRecipient.status, func.count())
        .where(CampaignRecipient.campaign_id == campaign.id)
        .group_by(CampaignRecipient.status)
    ).all()
    counts = {status: amount for status, amount in rows}
    campaign.sent_count = counts.get("sent", 0)
    campaign.failed_count = counts.get("failed", 0) + counts.get("blocked", 0)
    campaign.cancelled_count = counts.get("cancelled", 0) + counts.get("skipped", 0)
    return counts


def _cancel_outbound(db: Session, recipient: CampaignRecipient) -> None:
    """Cancel an outbox row that has not been picked up by the worker yet."""
    if not recipient.message_id:
        recipient.status = "cancelled"
        return
    message = db.get(Message, recipient.message_id)
    outbox = db.scalar(
        select(OutboxMessage).where(OutboxMessage.message_id == recipient.message_id)
    )
    if outbox is not None and outbox.status == "sending":
        # Already in flight: let it settle naturally instead of lying about it.
        return
    if outbox is not None:
        outbox.status = "cancelled"
        outbox.error = "Cancelled because the campaign was cancelled"
        outbox.locked_by = None
        outbox.locked_at = None
    if message is not None:
        message.status = "cancelled"
        message.error = "Cancelled because the campaign was cancelled"
    recipient.status = "cancelled"


# ------------------------------------------------------------------ endpoints


def _serialize(
    db: Session, campaign: Campaign, bot: Bot | None = None
) -> dict[str, Any]:
    tag_name = None
    if campaign.segment_tag_id:
        tag = db.get(ConversationTag, campaign.segment_tag_id)
        tag_name = tag.name if tag is not None else None
    return serialize_campaign(
        campaign, bot_name=bot.name if bot is not None else None, tag_name=tag_name
    )


@router.get("/campaigns")
def list_campaigns(
    bot_id: int | None = None,
    status: str = "",
    search: str = "",
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=PAGE_SIZE, ge=1, le=100),
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    query = (
        select(Campaign, Bot.name, ConversationTag.name)
        .join(Bot, Bot.id == Campaign.bot_id)
        .outerjoin(ConversationTag, ConversationTag.id == Campaign.segment_tag_id)
    )
    if bot_id:
        query = query.where(Campaign.bot_id == bot_id)
    if status:
        if status == "finished":
            query = query.where(
                Campaign.status.in_(("completed", "cancelled", "failed"))
            )
        elif status == "active":
            query = query.where(Campaign.status.in_(("running", "scheduled")))
        else:
            query = query.where(Campaign.status == status)
    if search.strip():
        term = f"%{search.strip()}%"
        query = query.where(or_(Campaign.name.ilike(term), Campaign.message_text.ilike(term)))

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.execute(
        query.order_by(Campaign.created_at.desc(), Campaign.id.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    ).all()
    return {
        "items": [
            serialize_campaign(campaign, bot_name=bot_name, tag_name=tag_name)
            for campaign, bot_name, tag_name in rows
        ],
        "total": total,
        "page": page,
        "limit": limit,
    }


@router.post("/bots/{bot_id}/campaigns/preview")
def preview_campaign(
    bot_id: int,
    payload: CampaignPreviewIn,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    _get_bot(db, bot_id)
    _validate_segment(db, bot_id, payload)
    query = _audience_query(
        bot_id, payload.segment_type, payload.segment_days, payload.segment_tag_id
    )
    count = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    sample = db.execute(query.limit(10)).all()
    return {
        "count": count,
        "sample": [serialize_subscriber(subscriber) for subscriber, _conv in sample],
    }


@router.post("/bots/{bot_id}/campaigns")
def create_campaign(
    bot_id: int,
    payload: CampaignIn,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    bot = _get_bot(db, bot_id)
    _validate_segment(db, bot_id, payload)

    text = payload.message_text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Message text is required")

    rows = db.execute(
        _audience_query(
            bot_id, payload.segment_type, payload.segment_days, payload.segment_tag_id
        )
    ).all()
    if not rows:
        raise HTTPException(status_code=400, detail="This segment has no reachable subscribers")

    now = utcnow()
    scheduled_at = _naive_utc(payload.scheduled_at)
    starts_later = bool(scheduled_at and scheduled_at > now)

    campaign = Campaign(
        bot_id=bot_id,
        name=payload.name.strip() or f"Broadcast {now:%b %d, %H:%M}",
        message_text=text,
        segment_type=payload.segment_type,
        segment_days=payload.segment_days,
        segment_tag_id=payload.segment_tag_id if payload.segment_type == "tag" else None,
        status="scheduled" if starts_later else "running",
        total_recipients=len(rows),
        scheduled_at=scheduled_at if starts_later else None,
        started_at=None if starts_later else now,
        created_by=str(admin.id),
    )
    db.add(campaign)
    db.flush()

    for subscriber, conversation in rows:
        db.add(
            CampaignRecipient(
                campaign_id=campaign.id,
                subscriber_id=subscriber.id,
                conversation_id=conversation.id,
                telegram_id=subscriber.telegram_id,
                status="pending",
            )
        )

    log_event(
        db,
        "campaign.scheduled" if starts_later else "campaign.started",
        bot_id=bot_id,
        actor_type="admin",
        actor_id=admin.id,
        message=(
            f"Scheduled broadcast '{campaign.name}' to {campaign.total_recipients} subscribers"
            if starts_later
            else f"Started broadcast '{campaign.name}' to {campaign.total_recipients} subscribers"
        ),
        details={
            "campaign_id": campaign.id,
            "segment_type": campaign.segment_type,
            "total_recipients": campaign.total_recipients,
        },
    )
    bot.last_activity_at = now
    db.commit()
    return _serialize(db, campaign, bot)


@router.get("/campaigns/{campaign_id}")
def get_campaign(
    campaign_id: int,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    campaign = _get_campaign(db, campaign_id)
    bot = db.get(Bot, campaign.bot_id)
    return _serialize(db, campaign, bot)


@router.get("/campaigns/{campaign_id}/recipients")
def list_campaign_recipients(
    campaign_id: int,
    status: str = "",
    search: str = "",
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=RECIPIENT_PAGE_SIZE, ge=1, le=200),
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    campaign = _get_campaign(db, campaign_id)
    query = (
        select(CampaignRecipient, Subscriber)
        .join(Subscriber, Subscriber.id == CampaignRecipient.subscriber_id)
        .where(CampaignRecipient.campaign_id == campaign.id)
    )
    if status == "failed":
        query = query.where(
            CampaignRecipient.status.in_(("failed", "blocked"))
        )
    elif status == "cancelled":
        query = query.where(CampaignRecipient.status.in_(("cancelled", "skipped")))
    elif status:
        query = query.where(CampaignRecipient.status == status)
    if search.strip():
        term = f"%{search.strip()}%"
        query = query.where(
            or_(
                Subscriber.first_name.ilike(term),
                Subscriber.last_name.ilike(term),
                Subscriber.username.ilike(term),
            )
        )

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.execute(
        query.order_by(CampaignRecipient.id.asc())
        .offset((page - 1) * limit)
        .limit(limit)
    ).all()
    return {
        "items": [
            serialize_campaign_recipient(recipient, subscriber)
            for recipient, subscriber in rows
        ],
        "total": total,
        "page": page,
        "limit": limit,
    }


@router.post("/campaigns/{campaign_id}/send-now")
def send_campaign_now(
    campaign_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    campaign = _get_campaign(db, campaign_id)
    if campaign.status != "scheduled":
        raise HTTPException(status_code=400, detail="Only scheduled campaigns can be sent now")
    campaign.status = "running"
    campaign.scheduled_at = None
    campaign.started_at = utcnow()
    log_event(
        db,
        "campaign.send_now",
        bot_id=campaign.bot_id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Started scheduled broadcast '{campaign.name}' immediately",
        details={"campaign_id": campaign.id},
    )
    db.commit()
    bot = db.get(Bot, campaign.bot_id)
    return _serialize(db, campaign, bot)


@router.post("/campaigns/{campaign_id}/cancel")
def cancel_campaign(
    campaign_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    campaign = _get_campaign(db, campaign_id)
    if campaign.status not in ("scheduled", "running"):
        raise HTTPException(status_code=400, detail="This campaign is not active")

    recipients = list(
        db.scalars(
            select(CampaignRecipient).where(
                CampaignRecipient.campaign_id == campaign.id,
                CampaignRecipient.status.in_(("pending", "queued", "sending")),
            )
        )
    )
    for recipient in recipients:
        _cancel_outbound(db, recipient)

    campaign.status = "cancelled"
    campaign.completed_at = utcnow()
    db.flush()
    _recount(db, campaign)
    log_event(
        db,
        "campaign.cancelled",
        bot_id=campaign.bot_id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Cancelled broadcast '{campaign.name}'",
        details={"campaign_id": campaign.id},
    )
    db.commit()
    bot = db.get(Bot, campaign.bot_id)
    return _serialize(db, campaign, bot)


@router.delete("/campaigns/{campaign_id}")
def delete_campaign(
    campaign_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    campaign = _get_campaign(db, campaign_id)
    if campaign.status == "running":
        raise HTTPException(
            status_code=400, detail="Cancel the campaign before deleting it"
        )
    name = campaign.name
    db.delete(campaign)
    log_event(
        db,
        "campaign.deleted",
        bot_id=campaign.bot_id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Deleted broadcast '{name}'",
    )
    db.commit()
    return {"ok": True}
