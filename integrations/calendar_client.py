"""Official Google Calendar API integration for checking interview availability and creating events."""

from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from config.settings import get_settings

logger = logging.getLogger("careerpilot.integrations.calendar")

CALENDAR_SCOPES = [
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/calendar.events",
]


class GoogleCalendarClient:
    """Manages Google Calendar FreeBusy checks, conflict detection, and interview event creation."""

    def __init__(
        self,
        token_json: Optional[str] = None,
        on_token_refresh: Optional[Any] = None,
        allow_local_file_fallback: bool = True,
    ):
        self.settings = get_settings()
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
            and self.settings.google_calendar_enabled
            and self.token_path.exists()
        )

    def _get_service(self):
        import json
        from google.auth.exceptions import RefreshError
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        if self.token_json:
            info = json.loads(self.token_json)
            creds = Credentials.from_authorized_user_info(info, CALENDAR_SCOPES)
        else:
            if not self.token_path.exists():
                raise RuntimeError(
                    f"Google OAuth token not found at {self.token_path}."
                )
            creds = Credentials.from_authorized_user_file(
                str(self.token_path), CALENDAR_SCOPES
            )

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
                    "Google Calendar OAuth token expired or revoked."
                ) from exc

        return build("calendar", "v3", credentials=creds, cache_discovery=False)

    def get_busy_intervals(
        self, start_dt: datetime, end_dt: datetime
    ) -> List[Tuple[datetime, datetime]]:
        """Query Google Calendar FreeBusy intervals between start_dt and end_dt."""
        if not self.is_configured:
            return []

        try:
            service = self._get_service()
            cal_id = self.settings.google_calendar_id
            body = {
                "timeMin": start_dt.astimezone(timezone.utc).isoformat(),
                "timeMax": end_dt.astimezone(timezone.utc).isoformat(),
                "items": [{"id": cal_id}],
            }
            resp = service.freebusy().query(body=body).execute()
            busy_raw = resp.get("calendars", {}).get(cal_id, {}).get("busy", [])
            intervals: List[Tuple[datetime, datetime]] = []
            for block in busy_raw:
                b_start = datetime.fromisoformat(block["start"].replace("Z", "+00:00"))
                b_end = datetime.fromisoformat(block["end"].replace("Z", "+00:00"))
                intervals.append((b_start, b_end))
            return intervals
        except Exception as exc:
            logger.warning("Google Calendar FreeBusy lookup failed: %s", exc)
            return []

    def check_slot_conflict(
        self,
        start_dt: datetime,
        end_dt: datetime,
        local_busy_intervals: Optional[List[Tuple[datetime, datetime]]] = None,
    ) -> Dict[str, Any]:
        """Verify whether [start_dt, end_dt] conflicts with Google Calendar or local interviews."""
        s_utc = start_dt.replace(tzinfo=timezone.utc) if start_dt.tzinfo is None else start_dt.astimezone(timezone.utc)
        e_utc = end_dt.replace(tzinfo=timezone.utc) if end_dt.tzinfo is None else end_dt.astimezone(timezone.utc)

        busy: List[Tuple[datetime, datetime]] = list(local_busy_intervals or [])
        if self.is_configured:
            busy.extend(self.get_busy_intervals(s_utc - timedelta(minutes=15), e_utc + timedelta(minutes=15)))

        conflicts = []
        for b_s, b_e in busy:
            bs_utc = b_s.replace(tzinfo=timezone.utc) if b_s.tzinfo is None else b_s.astimezone(timezone.utc)
            be_utc = b_e.replace(tzinfo=timezone.utc) if b_e.tzinfo is None else b_e.astimezone(timezone.utc)
            if not (e_utc <= bs_utc or s_utc >= be_utc):
                conflicts.append({"start": bs_utc.isoformat(), "end": be_utc.isoformat()})

        return {
            "has_conflict": len(conflicts) > 0,
            "conflicts": conflicts,
            "source": "google_calendar" if self.is_configured else "local_schedule",
        }

    def find_available_slots(
        self,
        days_ahead: int = 5,
        slot_minutes: int = 45,
        start_hour: int = 9,
        end_hour: int = 17,
        timezone_name: str = "UTC",
        working_days: Optional[List[str]] = None,
        local_busy_intervals: Optional[List[Tuple[datetime, datetime]]] = None,
        max_slots: int = 5,
    ) -> Dict[str, Any]:
        """Compute conflict-free interview slots using Google Calendar + local DB interviews."""
        try:
            tz = ZoneInfo(timezone_name)
        except Exception:
            tz = timezone.utc
            timezone_name = "UTC"

        allowed_days = set(
            working_days
            or ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
        )

        now_local = datetime.now(tz)
        window_start = (now_local + timedelta(days=1)).replace(
            hour=start_hour, minute=0, second=0, microsecond=0
        )
        window_end = window_start + timedelta(days=days_ahead + 2)

        busy: List[Tuple[datetime, datetime]] = list(local_busy_intervals or [])
        if self.is_configured:
            busy.extend(self.get_busy_intervals(window_start, window_end))

        norm_busy: List[Tuple[datetime, datetime]] = []
        for b_s, b_e in busy:
            s_utc = b_s.replace(tzinfo=timezone.utc) if b_s.tzinfo is None else b_s.astimezone(timezone.utc)
            e_utc = b_e.replace(tzinfo=timezone.utc) if b_e.tzinfo is None else b_e.astimezone(timezone.utc)
            norm_busy.append((s_utc, e_utc))

        slots: List[Dict[str, str]] = []
        for day_offset in range(1, days_ahead + 4):
            day_dt = (now_local + timedelta(days=day_offset)).replace(
                hour=start_hour, minute=0, second=0, microsecond=0
            )
            if day_dt.strftime("%A") not in allowed_days:
                continue

            cursor = day_dt
            day_end = day_dt.replace(hour=end_hour, minute=0, second=0, microsecond=0)
            while cursor + timedelta(minutes=slot_minutes) <= day_end:
                cand_end = cursor + timedelta(minutes=slot_minutes)
                cand_s_utc = cursor.astimezone(timezone.utc)
                cand_e_utc = cand_end.astimezone(timezone.utc)

                overlaps = any(
                    not (cand_e_utc <= b_s or cand_s_utc >= b_e)
                    for b_s, b_e in norm_busy
                )
                if not overlaps:
                    slots.append(
                        {
                            "start": cursor.isoformat(),
                            "end": cand_end.isoformat(),
                            "timezone": timezone_name,
                            "label": cursor.strftime("%a %b %d, %H:%M")
                            + f" - {cand_end.strftime('%H:%M')} ({timezone_name})",
                        }
                    )
                    if len(slots) >= max_slots:
                        return {
                            "source": "google_calendar" if self.is_configured else "local_schedule",
                            "timezone": timezone_name,
                            "slots": slots,
                        }
                    cursor += timedelta(minutes=120)
                else:
                    cursor += timedelta(minutes=30)

        return {
            "source": "google_calendar" if self.is_configured else "local_schedule",
            "timezone": timezone_name,
            "slots": slots,
        }

    def create_event(
        self,
        summary: str,
        start_dt: datetime,
        end_dt: datetime,
        description: str = "",
        attendee_email: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create an interview event on Google Calendar."""
        if not self.is_configured:
            return {
                "created": False,
                "mode": "local_only",
                "event_id": None,
            }

        try:
            service = self._get_service()
            event_body: Dict[str, Any] = {
                "summary": summary,
                "description": description,
                "start": {"dateTime": start_dt.astimezone(timezone.utc).isoformat()},
                "end": {"dateTime": end_dt.astimezone(timezone.utc).isoformat()},
            }
            if attendee_email:
                event_body["attendees"] = [{"email": attendee_email}]

            created = (
                service.events()
                .insert(calendarId=self.settings.google_calendar_id, body=event_body)
                .execute()
            )
            return {
                "created": True,
                "mode": "google_calendar",
                "event_id": created.get("id"),
                "html_link": created.get("htmlLink"),
                "meeting_link": created.get("hangoutLink") or created.get("htmlLink") or "",
            }
        except Exception as exc:
            logger.error("Google Calendar event creation failed: %s", exc)
            return {"created": False, "mode": "error", "error": str(exc)}
