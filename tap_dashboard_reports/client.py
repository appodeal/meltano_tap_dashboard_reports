import logging
import random
import time

import requests

logger = logging.getLogger(__name__)

# Transient statuses worth retrying: rate limiting and gateway/upstream failures.
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3
BACKOFF_BASE_SECONDS = 5
# Bound only the connection phase; report queries can legitimately run long,
# so the read phase stays unbounded as before.
REQUEST_TIMEOUT = (10, None)


class Client:
    def __init__(self, config):
        token = config.get("auth_token")
        self._url = config.get("api_url")

        self._headers = {
            "Authorization": f"Bearer {token}",
            "Content-type": "application/json",
            "Accept": "text/plain",
        }

    @staticmethod
    def _sleep_before_retry(attempt, reason):
        # Exponential backoff with jitter: ~5s, then ~10s.
        delay = BACKOFF_BASE_SECONDS * 2 ** (attempt - 1)
        delay += random.uniform(0, delay * 0.25)
        logger.warning(
            "Request attempt %d/%d failed (%s), retrying in %.1fs",
            attempt,
            MAX_ATTEMPTS,
            reason,
            delay,
        )
        time.sleep(delay)

    def send(self, query):
        for attempt in range(1, MAX_ATTEMPTS + 1):
            is_last = attempt == MAX_ATTEMPTS
            try:
                response = requests.post(
                    self._url,
                    headers=self._headers,
                    data=query,
                    timeout=REQUEST_TIMEOUT,
                )
            except requests.ConnectionError as e:
                # Includes ConnectTimeout; the request never reached the API.
                if is_last:
                    raise
                self._sleep_before_retry(attempt, f"{type(e).__name__}: {e}")
                continue

            if response.status_code == 200:
                break

            if response.status_code in RETRYABLE_STATUS_CODES and not is_last:
                self._sleep_before_retry(attempt, f"HTTP {response.status_code}")
                continue

            raise Exception(
                f"Error fetching data (HTTP {response.status_code}, "
                f"attempt {attempt}/{MAX_ATTEMPTS}): {response.text}"
            )

        data = response.json()

        if data.get("errors"):
            raise Exception(data.get("errors"))

        return data["data"]["analytics"]["richStats"]["stats"]
