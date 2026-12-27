from django.test.runner import DiscoverRunner


class SafeDiscoverRunner(DiscoverRunner):
    """Block live payment-provider traffic during a test suite."""

    def run_suite(self, suite, **kwargs):
        import requests

        original_request = requests.sessions.Session.request

        def block_payment_requests(session, method, url, *args, **request_kwargs):
            lowered_url = str(url).lower()
            if (
                "safaricom.co.ke" in lowered_url
                or "paystack.co" in lowered_url
                or "example.invalid" in lowered_url
            ):
                raise AssertionError(
                    "Live or payment-provider network requests are blocked during tests."
                )
            return original_request(
                session,
                method,
                url,
                *args,
                **request_kwargs,
            )

        requests.sessions.Session.request = block_payment_requests
        try:
            return super().run_suite(suite, **kwargs)
        finally:
            requests.sessions.Session.request = original_request
