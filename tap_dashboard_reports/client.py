import logging
import random
import time

import requests

logger = logging.getLogger(__name__)

# Transient statuses worth retrying: rate limiting and gateway/upstream failures.
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class Client:
    def __init__(self, config):
        token = config.get("auth_token")
        self._url = config.get("api_url")
        self._max_attempts = int(config.get("max_attempts", 6))
        self._backoff_base = float(config.get("backoff_base_seconds", 5))
        self._backoff_max = float(config.get("backoff_max_seconds", 120))
        self._timeout = float(config.get("request_timeout_seconds", 600))

        self._headers = {
            "Authorization": f"Bearer {token}",
            "Content-type": "application/json",
            "Accept": "text/plain",
        }

    def _sleep_before_retry(self, attempt, reason):
        # Exponential backoff with jitter: ~5s, 10s, 20s, 40s, 80s (capped).
        delay = min(self._backoff_base * 2 ** (attempt - 1), self._backoff_max)
        delay += random.uniform(0, delay * 0.25)
        logger.warning(
            "Request attempt %d/%d failed (%s), retrying in %.1fs",
            attempt,
            self._max_attempts,
            reason,
            delay,
        )
        time.sleep(delay)

    def send(self, query):
        for attempt in range(1, self._max_attempts + 1):
            is_last = attempt == self._max_attempts
            try:
                response = requests.post(
                    self._url,
                    headers=self._headers,
                    data=query,
                    timeout=self._timeout,
                )
            except (requests.ConnectionError, requests.Timeout) as e:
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
                f"attempt {attempt}/{self._max_attempts}): {response.text}"
            )

        data = response.json()

        if data.get("errors"):
            raise Exception(data.get("errors"))

        return data["data"]["analytics"]["richStats"]["stats"]
