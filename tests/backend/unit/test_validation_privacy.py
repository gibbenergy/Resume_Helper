"""
Test Suite: Private Data Out of Validation Logs and Replies

When a request is malformed, the server must log only which fields failed
validation and must never echo the submitted values (such as API keys or
resume content) in logs or error replies.
"""
import logging


FAKE_API_KEY = "sk-secret-validation-leak-test-99999"
FAKE_RESUME_TEXT = "TopSecretCandidateName_DoNotLog_98765"


class TestValidationPrivacy:
    def test_malformed_request_with_api_key_not_logged_or_echoed(self, client, caplog):
        """A malformed request containing an API key leaves no trace in logs or reply."""
        with caplog.at_level(logging.DEBUG, logger="backend.api.main"):
            # Missing required 'provider' field, but includes a sensitive api_key
            response = client.post(
                "/api/ai/test-api-key",
                json={"api_key": FAKE_API_KEY, "model": "gpt-4"},
            )

        assert response.status_code == 422
        body = response.json()
        assert "body" not in body
        assert FAKE_API_KEY not in response.text
        assert FAKE_API_KEY not in caplog.text
        assert any("provider" in str(err.get("loc", "")) for err in body["detail"])

    def test_wrong_type_field_value_not_logged_or_echoed(self, client, caplog):
        """Invalid field values (e.g., wrong type for a field) are stripped from input."""
        with caplog.at_level(logging.DEBUG, logger="backend.api.main"):
            # Send a string where an int (salary_min) is expected, embedding private text
            response = client.post(
                "/api/applications",
                json={
                    "job_url": "https://example.com/job/privacy-test",
                    "company": "Sample Co",
                    "position": "Tester",
                    "salary_min": FAKE_RESUME_TEXT,
                },
            )

        assert response.status_code == 422
        body = response.json()
        assert "body" not in body
        assert FAKE_RESUME_TEXT not in response.text
        assert FAKE_RESUME_TEXT not in caplog.text
        for err in body["detail"]:
            assert "input" not in err

    def test_invalid_json_body_not_logged_or_echoed(self, client, caplog):
        """Unparseable JSON containing a secret does not leak in logs or reply."""
        raw_payload = f'{{"api_key": "{FAKE_API_KEY}", "broken": '
        with caplog.at_level(logging.DEBUG, logger="backend.api.main"):
            response = client.post(
                "/api/ai/test-api-key",
                content=raw_payload,
                headers={"Content-Type": "application/json"},
            )

        assert response.status_code == 422
        assert FAKE_API_KEY not in response.text
        assert FAKE_API_KEY not in caplog.text
        assert "body" not in response.json()
