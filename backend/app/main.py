"""FastAPI application entry point for Aangan."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.auth import router as auth_router
from app.api.conversations import router as conversations_router
from app.api.families import router as families_router
from app.api.invitations import router as invitations_router
from app.api.users import router as users_router
from app.api.voice import router as voice_router
from app.api.voice_messages import (
    conversation_router as conversation_voice_messages_router,
    router as voice_messages_router,
)
from app.core.config import get_settings
from app.middleware.upload_size import UploadRequestSizeLimitMiddleware


settings = get_settings()

app = FastAPI(title=settings.application_name)

app.add_middleware(UploadRequestSizeLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(conversations_router, prefix="/api")
app.include_router(families_router, prefix="/api")
app.include_router(invitations_router, prefix="/api")
app.include_router(users_router, prefix="/api")
app.include_router(voice_router, prefix="/api")
app.include_router(conversation_voice_messages_router, prefix="/api")
app.include_router(voice_messages_router, prefix="/api")
