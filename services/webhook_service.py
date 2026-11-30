from urllib.parse import urlparse

import httpx

_REQUEST_TIMEOUT = 5.0


def is_valid_webhook_url(url: str) -> bool:
    if not url or not isinstance(url, str):
        return False
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _build_payload(anomaly: dict) -> dict:
    return {
        "event": "anomaly",
        "source": "KubeCopilot",
        "severity": anomaly.get("severity"),
        "category": anomaly.get("category"),
        "namespace": anomaly.get("namespace"),
        "resource_type": anomaly.get("resource_type"),
        "resource_name": anomaly.get("resource_name"),
        "node_name": anomaly.get("node_name"),
        "message": anomaly.get("message"),
        "details": anomaly.get("details"),
        "logs": anomaly.get("logs"),
        "timestamp": anomaly.get("timestamp"),
    }


def send_anomaly_webhook(webhook_url: str, anomaly: dict) -> bool:
    if not is_valid_webhook_url(webhook_url):
        print("❌ Refusing to send webhook alert: invalid webhook URL")
        return False

    try:
        with httpx.Client(timeout=_REQUEST_TIMEOUT) as client:
            response = client.post(webhook_url, json=_build_payload(anomaly))
            response.raise_for_status()
        print(
            f"💬 Webhook alert sent for {anomaly.get('category')} "
            f"in {anomaly.get('namespace')}"
        )
        return True
    except Exception as e:
        print(f"❌ Failed to send webhook alert: {e}")
        return False


def send_test_webhook(webhook_url: str) -> tuple[bool, str]:
    if not is_valid_webhook_url(webhook_url):
        return False, "Invalid webhook URL."

    payload = {
        "event": "test",
        "source": "KubeCopilot",
        "message": "Your webhook is configured correctly. Alert notifications will appear here.",
    }

    try:
        with httpx.Client(timeout=_REQUEST_TIMEOUT) as client:
            response = client.post(webhook_url, json=payload)
            response.raise_for_status()
        return True, "Test message sent to webhook."
    except httpx.HTTPStatusError as e:
        return False, f"Webhook rejected the test message (HTTP {e.response.status_code})."
    except Exception as e:
        return False, f"Could not reach webhook: {e}"
