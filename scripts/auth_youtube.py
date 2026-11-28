"""
scripts/auth_youtube.py — Công cụ cấp quyền OAuth 2.0 YouTube Data API v3 cho AuraAI.

Hướng dẫn sử dụng:
1. Tải tệp `client_secret_*.json` từ Google Cloud Console -> APIs & Services -> Credentials (Desktop App).
2. Đặt tệp tại `credentials/youtube_client_secrets.json` (hoặc cấu hình biến `YT_CLIENT_SECRETS_FILE` trong `.env`).
3. Chạy: `py -3.11 scripts/auth_youtube.py`
4. Đăng nhập tài khoản Google sở hữu kênh YouTube -> tệp token sẽ được lưu tại `credentials/youtube_token.json`.
"""

import os
import sys
from dotenv import load_dotenv

load_dotenv()

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


def main() -> int:
    secrets_file = os.getenv("YT_CLIENT_SECRETS_FILE", "credentials/youtube_client_secrets.json")
    token_file = os.getenv("YT_TOKEN_FILE", "credentials/youtube_token.json")

    if not os.path.isfile(secrets_file):
        print(f"[ERROR] Không tìm thấy tệp OAuth client secrets tại: {secrets_file}")
        print("Vui lòng tải OAuth 2.0 Desktop credentials từ Google Cloud Console và đặt đúng đường dẫn.")
        return 1

    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print("[ERROR] Thiếu thư viện google-auth-oauthlib. Chạy: pip install google-auth-oauthlib google-api-python-client")
        return 1

    flow = InstalledAppFlow.from_client_secrets_file(secrets_file, SCOPES)
    creds = flow.run_local_server(port=0)

    os.makedirs(os.path.dirname(os.path.abspath(token_file)), exist_ok=True)
    with open(token_file, "w", encoding="utf-8") as f:
        f.write(creds.to_json())

    print(f"[OK] Đã lưu YouTube OAuth token thành công tại: {token_file}")
    print("Hệ thống AuraAI đã sẵn sàng đăng YouTube Shorts và kéo chỉ số thật (mode='live').")
    return 0


if __name__ == "__main__":
    sys.exit(main())
