from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


CHALLENGE_MARKERS = (
    "captcha",
    "pardon the interruption",
    "challenge",
    "robot",
    "security check",
    "security measure",
    "verify yourself",
    "complete the security check",
    "to help keep ebay a safe place",
    "enter the characters you see",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def build_status_payload(component: str, state: str, **fields: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "component": component,
        "state": state,
        "updated_at_utc": utc_now(),
    }
    started_at_utc = fields.pop("started_at_utc", None)
    if started_at_utc is not None:
        payload["started_at_utc"] = started_at_utc
    payload.update(fields)
    return payload


def write_status_json(path_text: str, payload: dict[str, Any]) -> None:
    if not path_text:
        return
    path = Path(path_text)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    tmp_path.replace(path)


def stop_requested(path_text: str) -> bool:
    if not path_text:
        return False
    return Path(path_text).expanduser().exists()


def looks_like_challenge(*texts: str) -> bool:
    haystack = " ".join(text or "" for text in texts).lower()
    return any(marker in haystack for marker in CHALLENGE_MARKERS)


def browser_preflight_report(args: Any) -> dict[str, Any]:
    issues: list[str] = []
    warnings: list[str] = []

    query_path = Path(getattr(args, "queries", "") or "")
    if getattr(args, "queries", "") and not query_path.exists():
        issues.append(f"queries file not found: {query_path}")

    chrome_binary = getattr(args, "chrome_binary", "") or ""
    if chrome_binary and not Path(chrome_binary).expanduser().exists():
        issues.append(f"chrome binary not found: {chrome_binary}")

    chromedriver = getattr(args, "chromedriver", "") or ""
    if chromedriver and not Path(chromedriver).expanduser().exists():
        issues.append(f"chromedriver not found: {chromedriver}")

    user_data_dir = getattr(args, "user_data_dir", "") or ""
    profile_directory = getattr(args, "profile_directory", "") or ""
    if user_data_dir:
        user_data_path = Path(user_data_dir).expanduser()
        if user_data_path.exists() and not user_data_path.is_dir():
            issues.append(f"user-data-dir is not a directory: {user_data_path}")
        if "Library/Application Support/Google/Chrome" in str(user_data_path) and profile_directory == "Default":
            warnings.append(
                "using the live Chrome Default profile is fragile; prefer a dedicated user-data-dir for scraping"
            )
        if not user_data_path.exists():
            warnings.append(f"user-data-dir does not exist yet and will be created: {user_data_path}")
    elif profile_directory:
        warnings.append("--profile-directory is ignored unless --user-data-dir is set")

    output_path_text = getattr(args, "output", "") or getattr(args, "output_html", "") or ""
    if output_path_text:
        output_path = Path(output_path_text).expanduser()
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
        except Exception as exc:  # noqa: BLE001
            issues.append(f"cannot create output directory {output_path.parent}: {exc}")

    status_json = getattr(args, "status_json", "") or ""
    if status_json:
        status_path = Path(status_json).expanduser()
        try:
            status_path.parent.mkdir(parents=True, exist_ok=True)
        except Exception as exc:  # noqa: BLE001
            issues.append(f"cannot create status directory {status_path.parent}: {exc}")

    return {
        "component": "browser_preflight",
        "state": "failed" if issues else "ok",
        "checked_at_utc": utc_now(),
        "issues": issues,
        "warnings": warnings,
    }
