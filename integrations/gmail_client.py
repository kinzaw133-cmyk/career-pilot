"""Official Gmail API integration with OAuth 2.0, thread history, attachments, and error handling."""

import base64
from email.message import EmailMessage
from email.utils import parseaddr, parsedate_to_datetime
import logging
import mimetypes
from pathlib import Path
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup

from config.settings import get_settings

logger = logging.getLogger("careerpilot.integrations.gmail")

# Minimal OAuth 2.0 scopes: read emails, manage drafts, send authorized replies (no full delete/admin scope)
GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.send",
]


def _extract_body_from_payload(payload: Dict[str, Any]) -> str:
    """Recursively extract plain text (preferring text/plain, falling back to stripped HTML)."""
    mime_type = payload.get("mimeType", "")
    body_data = payload.get("body", {}).get("data")

    if body_data and mime_type == "text/plain":
        return base64.urlsafe_b64decode(body_data.encode("utf-8")).decode(
            "utf-8", errors="replace"
        )

    parts = payload.get("parts", [])
    for part in parts:
        if part.get("mimeType") == "text/plain":
            text = _extract_body_from_payload(part)
            if text:
                return text

    for part in parts:
        text = _extract_body_from_payload(part)
        if text:
            return text

    if body_data:
        decoded = base64.urlsafe_b64decode(body_data.encode("utf-8")).decode(
            "utf-8", errors="replace"
        )
        if "html" in mime_type:
            return BeautifulSoup(decoded, "html.parser").get_text("\n", strip=True)
        return decoded
    return ""


def _parse_headers(payload: Dict[str, Any]) -> Dict[str, str]:
    return {
        h["name"].lower(): h["value"]
        for h in payload.get("headers", [])
        if "name" in h and "value" in h
    }


class GmailClient:
    """OAuth 2.0 Gmail client that monitors threads, fetches history, and sends ONLY authorized replies."""

    def __init__(
        self,
        token_json: Optional[str] = None,
        on_token_refresh: Optional[Any] = None,
        allow_local_file_fallback: bool = True,
    ):
        self.settings = get_settings()
        self.creds_path = Path(self.settings.google_client_secrets_file)
        self.token_path = Path(self.settings.google_token_file)
        self.token_json = token_json
        self.on_token_refresh = on_token_refresh
        self.allow_local_file_fallback = allow_local_file_fallback

    @property
    def is_configured(self) -> bool:
        if self.token_json:
            return True
        return (
            self.allow_local_file_fallback
            and self.settings.gmail_enabled
            and self.token_path.exists()
        )

    def _load_credentials(self):
        import json
        from google.auth.exceptions import RefreshError
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        if self.token_json:
            info = json.loads(self.token_json)
            creds = Credentials.from_authorized_user_info(info, GMAIL_SCOPES)
        else:
            if not self.token_path.exists():
                raise RuntimeError(
                    f"Google OAuth token not found at {self.token_path}. Connect Google via Settings first."
                )
            creds = Credentials.from_authorized_user_file(str(self.token_path), GMAIL_SCOPES)

        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                refreshed = creds.to_json()
                if self.token_json:
                    self.token_json = refreshed
                    if self.on_token_refresh:
                        self.on_token_refresh(refreshed)
                else:
                    self.token_path.write_text(refreshed, encoding="utf-8")
            except RefreshError as exc:
                raise RuntimeError(
                    "Gmail OAuth token expired or revoked. Please reconnect your Google account."
                ) from exc
        if not creds or not creds.valid:
            raise RuntimeError("Gmail OAuth credentials are invalid or expired.")
        return creds

    def _get_service(self):
        from googleapiclient.discovery import build

        creds = self._load_credentials()
        return build("gmail", "v1", credentials=creds, cache_discovery=False)

    def get_oauth_status(self) -> Dict[str, Any]:
        """Inspect Gmail OAuth 2.0 readiness and connected account profile safely."""
        status: Dict[str, Any] = {
            "gmail_enabled": self.settings.gmail_enabled,
            "configured_user_email": self.settings.user_email if self.allow_local_file_fallback else "",
            "credentials_file_present": self.creds_path.exists(),
            "token_file_present": bool(self.token_json) or (self.allow_local_file_fallback and self.token_path.exists()),
            "scopes": GMAIL_SCOPES,
            "connected": False,
            "connected_email": None,
            "error": None,
        }
        if not self.is_configured:
            return status

        try:
            service = self._get_service()
            profile = service.users().getProfile(userId="me").execute()
            status["connected"] = True
            status["connected_email"] = profile.get("emailAddress")
        except Exception as exc:
            status["error"] = str(exc)
        return status

    def _parse_gmail_message(self, full_msg: Dict[str, Any]) -> Dict[str, Any]:
        payload = full_msg.get("payload", {})
        headers = _parse_headers(payload)
        sender_name, sender_email = parseaddr(headers.get("from", ""))
        _, recipient_email = parseaddr(headers.get("to", ""))
        received_at = None
        if headers.get("date"):
            try:
                received_at = parsedate_to_datetime(headers["date"])
            except Exception:
                received_at = None

        labels = set(full_msg.get("labelIds", []))
        direction = "outbound" if "SENT" in labels and "INBOX" not in labels else "inbound"

        return {
            "gmail_message_id": full_msg["id"],
            "gmail_thread_id": full_msg.get("threadId"),
            "rfc_message_id": headers.get("message-id", ""),
            "list_unsubscribe": headers.get("list-unsubscribe", ""),
            "label_ids": list(labels),
            "sender_name": sender_name or sender_email,
            "sender_email": sender_email,
            "recipient_email": recipient_email or self.settings.user_email,
            "subject": headers.get("subject", "(No Subject)"),
            "body": _extract_body_from_payload(payload)[:12000],
            "direction": direction,
            "received_at": received_at,
        }

    def fetch_recruiter_messages(
        self,
        max_results: Optional[int] = None,
        query: str = (
            "in:inbox -category:promotions -category:social -in:spam -in:trash "
            "(interview OR recruiter OR application OR developer OR hiring OR offer OR assessment OR cv OR portfolio)"
        ),
    ) -> Dict[str, Any]:
        """Fetch recent non-promotional emails from Gmail."""
        if not self.is_configured:
            return {
                "mode": "offline",
                "messages": [],
                "note": "Gmail integration disabled or OAuth token missing. Set GMAIL_ENABLED=true and run scripts/google_auth_setup.py.",
            }

        limit = max_results or self.settings.email_max_fetch_results
        try:
            service = self._get_service()
            listed = (
                service.users()
                .messages()
                .list(userId="me", q=query, maxResults=limit)
                .execute()
            )
            refs = listed.get("messages", [])
            parsed_messages: List[Dict[str, Any]] = []

            for ref in refs:
                full_msg = (
                    service.users()
                    .messages()
                    .get(userId="me", id=ref["id"], format="full")
                    .execute()
                )
                parsed_messages.append(self._parse_gmail_message(full_msg))
            return {"mode": "gmail_api", "messages": parsed_messages}
        except Exception as exc:
            logger.error("Failed to fetch Gmail messages: %s", exc)
            return {"mode": "error", "messages": [], "error": str(exc)}

    def fetch_thread_messages(self, thread_id: str) -> List[Dict[str, Any]]:
        """Fetch all messages in a Gmail conversation thread in chronological order."""
        if not self.is_configured or not thread_id:
            return []
        try:
            service = self._get_service()
            thread = (
                service.users()
                .threads()
                .get(userId="me", id=thread_id, format="full")
                .execute()
            )
            return [self._parse_gmail_message(m) for m in thread.get("messages", [])]
        except Exception as exc:
            logger.warning("Failed fetching Gmail thread %s: %s", thread_id, exc)
            return []

    def _build_mime_message(
        self,
        to_email: str,
        subject: str,
        body: str,
        in_reply_to: Optional[str] = None,
        attachment_path: Optional[str] = None,
    ) -> EmailMessage:
        msg = EmailMessage()
        msg["To"] = to_email
        msg["Subject"] = subject
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
            msg["References"] = in_reply_to
        msg.set_content(body)

        if attachment_path:
            path = Path(attachment_path)
            if path.exists() and path.is_file():
                ctype, _ = mimetypes.guess_type(str(path))
                maintype, subtype = (ctype or "application/octet-stream").split("/", 1)
                msg.add_attachment(
                    path.read_bytes(),
                    maintype=maintype,
                    subtype=subtype,
                    filename=path.name,
                )
        return msg

    def create_draft(
        self,
        to_email: str,
        subject: str,
        body: str,
        thread_id: Optional[str] = None,
        in_reply_to: Optional[str] = None,
        attachment_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create a Gmail draft inside the user's account without sending."""
        if not self.is_configured:
            return {"mode": "offline", "drafted": False}
        try:
            service = self._get_service()
            msg = self._build_mime_message(
                to_email, subject, body, in_reply_to=in_reply_to, attachment_path=attachment_path
            )
            encoded = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
            message_obj: Dict[str, Any] = {"raw": encoded}
            if thread_id:
                message_obj["threadId"] = thread_id
            created = (
                service.users()
                .drafts()
                .create(userId="me", body={"message": message_obj})
                .execute()
            )
            return {"mode": "gmail_api", "drafted": True, "draft_id": created.get("id")}
        except Exception as exc:
            logger.error("Failed to create Gmail draft: %s", exc)
            return {"mode": "error", "drafted": False, "error": str(exc)}

    def send_reply(
        self,
        to_email: str,
        subject: str,
        body: str,
        thread_id: Optional[str] = None,
        in_reply_to: Optional[str] = None,
        attachment_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send an authorized reply (with optional preserved CV attachment) through Gmail API."""
        if not self.is_configured:
            return {
                "mode": "local_recorded",
                "sent": False,
                "note": "Gmail disabled; reply recorded locally without external email dispatch.",
            }

        try:
            service = self._get_service()
            msg = self._build_mime_message(
                to_email, subject, body, in_reply_to=in_reply_to, attachment_path=attachment_path
            )
            encoded = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
            payload: Dict[str, Any] = {"raw": encoded}
            if thread_id:
                payload["threadId"] = thread_id

            sent = (
                service.users()
                .messages()
                .send(userId="me", body=payload)
                .execute()
            )
            return {
                "mode": "gmail_api",
                "sent": True,
                "gmail_message_id": sent.get("id"),
                "gmail_thread_id": sent.get("threadId"),
                "attachment_included": bool(attachment_path),
            }
        except Exception as exc:
            logger.error("Failed to send Gmail reply: %s", exc)
            return {"mode": "error", "sent": False, "error": str(exc)}
