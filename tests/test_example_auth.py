"""Integration test: the auth example rejects tokenless calls."""

import pytest

from a2a import client


def test_auth_required(serve, premium):
    with serve(premium.app, premium.PORT):
        # The card publicly advertises that a bearer token is required.
        card = client.discover(premium.URL)
        assert "securitySchemes" in card

        # Without a token -> rejected.
        with pytest.raises(client.A2AClientError):
            client.send(premium.URL, text="tip")

        # With the token -> success.
        task = client.send(premium.URL, text="tip", token=premium.TOKEN)
        assert "Premium tip" in client.task_text(task)
