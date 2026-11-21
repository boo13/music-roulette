from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from getpass import getpass
from typing import Any

from roulette.types import DeliveryError, MatchedTrack, Playlist

SCOPE = "https://www.googleapis.com/auth/youtube"


def _token_data(config: Any) -> dict[str, Any]:
    try:
        data = json.loads(config.oauth_path.read_text())
    except FileNotFoundError as exc:
        raise DeliveryError(f"Setup missing: YouTube OAuth file not found at {config.oauth_path}") from exc
    except (json.JSONDecodeError, OSError) as exc:
        raise DeliveryError(f"Setup invalid: cannot read YouTube OAuth file at {config.oauth_path}") from exc
    required = ("refresh_token", "client_id", "client_secret")
    if not isinstance(data, dict) or any(not str(data.get(key) or "").strip() for key in required):
        raise DeliveryError("Setup incomplete: OAuth file needs refresh_token, client_id and client_secret")
    return data


def _credentials(data: dict[str, Any]):
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
    except ImportError as exc:
        raise DeliveryError("YouTube library mode needs `uv sync --extra library`") from exc
    creds = Credentials(
        token=data.get("access_token"),
        refresh_token=data["refresh_token"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=data["client_id"],
        client_secret=data["client_secret"],
        scopes=[SCOPE],
    )
    if not creds.valid:
        creds.refresh(Request())
    return creds


def get_client(config: Any) -> Any:
    data = _token_data(config)
    creds = _credentials(data)
    try:
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise DeliveryError("YouTube library mode needs `uv sync --extra library`") from exc
    return build("youtube", "v3", credentials=creds)


RETRY_DELAY_S = 3.0


def _insert(yt: Any, playlist_id: str, video_id: str) -> bool:
    try:
        yt.playlistItems().insert(
            part="snippet",
            body={"snippet": {"playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}},
        ).execute()
        return True
    except Exception:
        return False


def bulk_add_video_ids(yt: Any, playlist_id: str, tracks: list[MatchedTrack]) -> tuple[int, list[str]]:
    added = 0
    failed: list[str] = []
    retry: list[tuple[int, str, str]] = []
    for position, track in enumerate(tracks):
        is_track = isinstance(track, MatchedTrack)
        video_id = track.video_id if is_track else str(track.get("video_id", ""))
        name = f"{track.artist} - {track.title}" if is_track else video_id
        if not video_id:
            failed.append(name)
        elif _insert(yt, playlist_id, video_id):
            added += 1
        else:
            retry.append((position, video_id, name))
    if retry:
        # The first insert into a playlist created a moment ago can fail before YouTube has propagated it.
        time.sleep(RETRY_DELAY_S)
    for position, video_id, name in retry:
        if _insert_at(yt, playlist_id, video_id, position):
            added += 1
        else:
            failed.append(name)
    return added, failed


def _insert_at(yt: Any, playlist_id: str, video_id: str, position: int) -> bool:
    try:
        yt.playlistItems().insert(
            part="snippet",
            body={"snippet": {"playlistId": playlist_id, "position": position, "resourceId": {"kind": "youtube#video", "videoId": video_id}}},
        ).execute()
        return True
    except Exception:
        return _insert(yt, playlist_id, video_id)


def create_playlist(title: str, description: str, tracks: list[MatchedTrack], config: Any) -> Playlist:
    yt = get_client(config)
    try:
        response = yt.playlists().insert(
            part="snippet,status",
            body={"snippet": {"title": title, "description": description or ""}, "status": {"privacyStatus": config.privacy}},
        ).execute()
        playlist_id = str(response.get("id") or "")
    except Exception as exc:
        raise DeliveryError(f"Could not create YouTube playlist: {exc}") from exc
    if not playlist_id:
        raise DeliveryError("YouTube returned no playlist ID")
    added, failed = bulk_add_video_ids(yt, playlist_id, tracks)
    needed = min(int(getattr(config, "min_tracks", 1)), len(tracks))
    if added < needed:
        raise DeliveryError(
            f"Created playlist {playlist_id}, but only {added} tracks were added ({len(failed)} failed)",
            playlist_id=playlist_id,
        )
    note = f"{added} of {len(tracks)} tracks were added; YouTube refused: {'; '.join(failed)}" if failed else ""
    return Playlist("library", f"https://music.youtube.com/playlist?list={playlist_id}", playlist_id, title, note)


def check(config: Any) -> tuple[bool, str]:
    try:
        data = _token_data(config)
    except DeliveryError as exc:
        return False, str(exc)
    warning = " Warning: refresh_token_expires_in is present; the Google app is still in Testing and sign-in will expire in 7 days." if "refresh_token_expires_in" in data else ""
    try:
        client = get_client(config)
        response = client.channels().list(part="id", mine=True, maxResults=1).execute()
        if not response.get("items"):
            return False, "Setup incomplete: the authorized account has no YouTube channel." + warning
        return True, "YouTube authorization works." + warning
    except DeliveryError as exc:
        return False, str(exc) + warning
    except Exception as exc:
        name = type(exc).__name__
        content = getattr(exc, "content", b"")
        body = content.decode(errors="replace") if isinstance(content, bytes) else str(content)
        text = f"{exc} {body}".lower()
        status = getattr(getattr(exc, "resp", None), "status", None)
        compact = text.replace("_", "").replace(" ", "")
        if status == 403 and any(reason.lower() in compact for reason in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded")):
            return False, "YouTube quota is exhausted; retry tomorrow." + warning
        if name == "RefreshError" or status in (401, 403) or "invalid_grant" in text:
            return False, "Authorization rejected: run YouTube setup again." + warning
        return False, "YouTube verification unavailable: check the network and try again." + warning


def setup(config: Any) -> bool:
    config.oauth_path.parent.mkdir(parents=True, exist_ok=True)
    client_id = os.environ.get("YTM_CLIENT_ID", "").strip() or input("Client ID: ").strip()
    client_secret = os.environ.get("YTM_CLIENT_SECRET", "").strip() or getpass("Client Secret: ").strip()
    if not client_id or not client_secret:
        raise DeliveryError("Both client ID and client secret are required")
    data = urllib.parse.urlencode({"client_id": client_id, "scope": SCOPE}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/device/code", data=data, method="POST"), timeout=20) as response:
            code_data = json.loads(response.read())
    except Exception as exc:
        raise DeliveryError(f"Could not start YouTube sign-in: {exc}") from exc
    verification_url = code_data.get("verification_uri_complete") or code_data.get("verification_uri") or "https://google.com/device"
    print(f"Open this URL: {verification_url}")
    if code_data.get("user_code"):
        print(f"Code: {code_data['user_code']}")
    webbrowser.open(verification_url)
    input("Press Enter once sign-in is complete...")
    token_body = urllib.parse.urlencode({
        "client_id": client_id,
        "client_secret": client_secret,
        "device_code": code_data.get("device_code", ""),
        "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
    }).encode()
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=token_body, method="POST"), timeout=20) as response:
                token_data = json.loads(response.read())
            break
        except urllib.error.HTTPError as exc:
            error = json.loads(exc.read()).get("error", "")
            if error == "authorization_pending" and attempt < 2:
                time.sleep(int(code_data.get("interval", 5)))
                continue
            raise DeliveryError(f"Token exchange failed: {error}") from exc
    else:
        raise DeliveryError("Timed out waiting for authorization")
    if not token_data.get("access_token") or not token_data.get("refresh_token"):
        raise DeliveryError("Google returned an incomplete OAuth token")
    token_data.update({"client_id": client_id, "client_secret": client_secret})
    config.oauth_path.write_text(json.dumps(token_data, indent=2) + "\n")
    return True
