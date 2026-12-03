"""Pydantic request models for the admin API."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


class BotCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    token: str = Field(min_length=10, max_length=200)
    launch_mode: Literal["polling", "webhook"] = "polling"
    description: str = Field(default="", max_length=2000)
    ai_provider: str = "openai"
    ai_base_url: str = "https://api.openai.com/v1"
    ai_model: str = "gpt-4o-mini"
    ai_api_key: str = ""
    ai_daily_budget_usd: float = Field(default=0, ge=0, le=10000)
    system_prompt: str = "You are a helpful assistant."
    welcome_message: str = "Hi! I'm here to help. Ask me anything."
    help_message: str = (
        "Send me a text message and I'll reply. Use /reset to clear the conversation."
    )

    @field_validator("token")
    @classmethod
    def token_strip(cls, value: str) -> str:
        return value.strip()


class BotUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    token: str | None = Field(default=None, min_length=10, max_length=200)
    launch_mode: Literal["polling", "webhook"] | None = None

    ai_provider: str | None = None
    ai_base_url: str | None = Field(default=None, max_length=255)
    ai_model: str | None = Field(default=None, max_length=120)
    ai_api_key: str | None = Field(default=None, max_length=500)
    clear_ai_api_key: bool = False
    ai_temperature: float | None = Field(default=None, ge=0, le=2)
    ai_max_tokens: int | None = Field(default=None, ge=1, le=32768)
    ai_daily_budget_usd: float | None = Field(default=None, ge=0, le=10000)
    system_prompt: str | None = Field(default=None, max_length=20000)
    welcome_message: str | None = Field(default=None, max_length=4000)
    help_message: str | None = Field(default=None, max_length=4000)
    history_limit: int | None = Field(default=None, ge=0, le=100)
    context_max_chars: int | None = Field(default=None, ge=1000, le=200000)

    @field_validator("token")
    @classmethod
    def token_strip(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class ContextTextIn(BaseModel):
    filename: str = Field(default="context.md", min_length=1, max_length=255)
    content: str = Field(min_length=1, max_length=2_000_000)


class ContextUpdateIn(BaseModel):
    filename: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = Field(default=None, max_length=2_000_000)


class AdminMessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=10000)


class ConversationUpdateIn(BaseModel):
    is_archived: bool | None = None


class SettingsIn(BaseModel):
    public_base_url: str = Field(default="", max_length=255)
    default_ai_base_url: str = Field(default="", max_length=255)


class TestAIIn(BaseModel):
    prompt: str = Field(default="Reply with a short greeting to confirm you are working.", max_length=4000)


class TestTelegramIn(BaseModel):
    token: str | None = Field(default=None, max_length=200)


class MaintenanceIn(BaseModel):
    action: Literal["cleanup_updates", "cleanup_logs", "requeue_failed_jobs"]
    older_than_days: int = Field(default=30, ge=1, le=3650)


class ModelPriceIn(BaseModel):
    model: str = Field(min_length=1, max_length=120)
    input_per_million: float = Field(default=0, ge=0, le=10000)
    output_per_million: float = Field(default=0, ge=0, le=10000)


class AIPricingIn(BaseModel):
    items: list[ModelPriceIn] = Field(default_factory=list)


class CampaignPreviewIn(BaseModel):
    segment_type: Literal["all", "active", "tag"] = "all"
    segment_days: int = Field(default=30, ge=1, le=3650)
    segment_tag_id: int | None = None


class CampaignIn(CampaignPreviewIn):
    name: str = Field(min_length=1, max_length=160)
    message_text: str = Field(min_length=1, max_length=20000)
    scheduled_at: datetime | None = None

