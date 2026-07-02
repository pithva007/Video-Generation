import asyncio
import logging
import time
from typing import Any, Dict, Optional
import httpx
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError

logger = logging.getLogger(__name__)

REPLICATE_API_BASE = "https://api.replicate.com/v1"


class ReplicateClient:
    """Shared helper for calling Replicate's async prediction API.

    Resolves `model_slug` ("owner/name") to its latest version ID, creates a
    prediction against that version (POST /v1/predictions), then polls the
    prediction's `get` URL until it reaches a terminal status, returning the
    raw `output` field.

    Note: the newer "POST /v1/models/{owner}/{name}/predictions" shorthand
    only works reliably for Replicate-official models — it 404s for some
    community-owned models (e.g. lucataco/xtts-v2). Resolving the version and
    using the classic "POST /v1/predictions" endpoint works universally.
    """

    def __init__(self, api_token: Optional[str]):
        self.api_token = api_token

    async def run_prediction(
        self,
        model_slug: str,
        input: Dict[str, Any],
        poll_interval_seconds: float = 2.0,
        timeout_seconds: float = 300.0,
    ) -> Any:
        if not self.api_token:
            raise AdapterUnavailableError("Replicate API token is not configured.")

        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                model_res = await client.get(f"{REPLICATE_API_BASE}/models/{model_slug}", headers=headers)
                if model_res.status_code != 200:
                    logger.error(f"Replicate model lookup error for {model_slug}: {model_res.status_code} - {model_res.text}")
                    raise ExternalServiceError(
                        f"Replicate API returned status {model_res.status_code} looking up model {model_slug}",
                        details={"response": model_res.text}
                    )
                version_id = model_res.json().get("latest_version", {}).get("id")
                if not version_id:
                    raise ExternalServiceError(f"Replicate model {model_slug} has no latest_version.")

                create_res = await client.post(
                    f"{REPLICATE_API_BASE}/predictions",
                    headers=headers,
                    json={"version": version_id, "input": input},
                )

                if create_res.status_code not in (200, 201):
                    logger.error(f"Replicate prediction create error for {model_slug}: {create_res.status_code} - {create_res.text}")
                    raise ExternalServiceError(
                        f"Replicate API returned status {create_res.status_code} creating prediction for {model_slug}",
                        details={"response": create_res.text}
                    )

                prediction = create_res.json()
                get_url = prediction.get("urls", {}).get("get") or f"{REPLICATE_API_BASE}/predictions/{prediction.get('id')}"

                start_time = time.time()
                while True:
                    status = prediction.get("status")
                    if status == "succeeded":
                        return prediction.get("output")
                    if status in ("failed", "canceled"):
                        raise ExternalServiceError(
                            f"Replicate prediction {status} for {model_slug}: {prediction.get('error')}",
                            details={"prediction": prediction}
                        )

                    if time.time() - start_time > timeout_seconds:
                        raise ExternalServiceError(
                            f"Replicate prediction for {model_slug} timed out after {timeout_seconds}s"
                        )

                    await asyncio.sleep(poll_interval_seconds)
                    poll_res = await client.get(get_url, headers=headers)
                    if poll_res.status_code != 200:
                        raise ExternalServiceError(
                            f"Replicate API returned status {poll_res.status_code} polling prediction {prediction.get('id')}"
                        )
                    prediction = poll_res.json()

        except httpx.RequestError as exc:
            logger.error(f"Network request to Replicate API failed: {exc}")
            raise ExternalServiceError(f"Network error calling Replicate API: {str(exc)}")
