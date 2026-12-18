"""Interactive Google OAuth 2.0 setup script for Gmail and Google Calendar."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from google_auth_oauthlib.flow import InstalledAppFlow

from config.settings import get_settings
from integrations.calendar_client import CALENDAR_SCOPES
from integrations.gmail_client import GMAIL_SCOPES


def main() -> None:
    settings = get_settings()
    creds_path = Path(settings.google_client_secrets_file)
    token_path = Path(settings.google_token_file)

    if not creds_path.exists():
        print(f"ERROR: Client secrets JSON not found at: {creds_path}")
        print(
            "Download OAuth 2.0 Desktop Client JSON from Google Cloud Console "
            "and save it to the path configured in GOOGLE_CLIENT_SECRETS_FILE."
        )
        sys.exit(1)

    scopes = sorted(set(GMAIL_SCOPES + CALENDAR_SCOPES))
    flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), scopes)
    creds = flow.run_local_server(port=0)

    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(creds.to_json(), encoding="utf-8")
    print(f"SUCCESS: Saved Google OAuth token to {token_path}")
    print("You can now set GMAIL_ENABLED=true and GOOGLE_CALENDAR_ENABLED=true in .env.")


if __name__ == "__main__":
    main()
