"""Bound request-body buffering for private voice-message uploads."""

from __future__ import annotations

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.services import audio_upload


MAX_MULTIPART_OVERHEAD_BYTES = 1024 * 1024


class UploadRequestSizeLimitMiddleware:
    """Limit actual streamed multipart body bytes on the voice upload route."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self._is_voice_message_upload(scope):
            await self.app(scope, receive, send)
            return

        maximum_body_size = audio_upload.effective_max_upload_bytes() + MAX_MULTIPART_OVERHEAD_BYTES
        received_size = 0

        async def limited_receive() -> Message:
            nonlocal received_size
            message = await receive()
            if message["type"] == "http.request":
                received_size += len(message.get("body", b""))
                if received_size > maximum_body_size:
                    raise UploadBodyTooLarge
            return message

        try:
            await self.app(scope, limited_receive, send)
        except UploadBodyTooLarge:
            body = b'{"detail":"The upload request exceeds the allowed size limit."}'
            await send(
                {
                    "type": "http.response.start",
                    "status": 413,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})

    @staticmethod
    def _is_voice_message_upload(scope: Scope) -> bool:
        if scope["type"] != "http" or scope["method"] != "POST":
            return False
        parts = scope["path"].split("/")
        return len(parts) == 5 and parts[1] == "api" and parts[2] == "families" and parts[4] == "messages"


class UploadBodyTooLarge(Exception):
    """Raised when an upload request body exceeds the allowed streamed size."""
