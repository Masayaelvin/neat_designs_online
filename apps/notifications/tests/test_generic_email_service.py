from django.core import mail
from django.test import SimpleTestCase, override_settings

from apps.notifications.services.email_service import send_email


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="Neat Designs <test@neatdesigns.co.ke>",
)
class GenericEmailServiceTests(SimpleTestCase):

    def test_sends_plain_text_email(self):
        result = send_email(
            subject="Test subject",
            recipients=["customer@example.com"],
            text_body="Hello customer.",
        )

        self.assertEqual(result, 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "Test subject")
        self.assertEqual(mail.outbox[0].body, "Hello customer.")
        self.assertEqual(
            mail.outbox[0].from_email,
            "Neat Designs <test@neatdesigns.co.ke>",
        )

    def test_sends_html_alternative(self):
        send_email(
            subject="HTML test",
            recipients=["customer@example.com"],
            text_body="Plain text version.",
            html_body="<h1>Hello customer</h1>",
        )

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].alternatives[0][0],
            "<h1>Hello customer</h1>",
        )
        self.assertEqual(
            mail.outbox[0].alternatives[0][1],
            "text/html",
        )

    def test_supports_multiple_recipients(self):
        recipients = [
            "customer@example.com",
            "admin@example.com",
        ]

        send_email(
            subject="Multiple recipients",
            recipients=recipients,
            text_body="Test message.",
        )

        self.assertEqual(mail.outbox[0].to, recipients)

    def test_ignores_empty_recipients(self):
        send_email(
            subject="Recipient filtering",
            recipients=[
                "customer@example.com",
                "",
                None,
            ],
            text_body="Test message.",
        )

        self.assertEqual(
            mail.outbox[0].to,
            ["customer@example.com"],
        )

    def test_rejects_empty_recipient_list(self):
        with self.assertRaisesMessage(
            ValueError,
            "At least one email recipient is required.",
        ):
            send_email(
                subject="No recipient",
                recipients=["", None],
                text_body="Test message.",
            )

        self.assertEqual(len(mail.outbox), 0)

    def test_attaches_file(self):
        send_email(
            subject="Attachment test",
            recipients=["customer@example.com"],
            text_body="Please find the attachment.",
            attachments=[
                ("receipt.txt", "Order receipt", "text/plain"),
            ],
        )

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].attachments[0],
            ("receipt.txt", "Order receipt", "text/plain"),
        )

    def test_supports_custom_sender(self):
        send_email(
            subject="Custom sender",
            recipients=["customer@example.com"],
            text_body="Test message.",
            from_email="support@neatdesigns.co.ke",
        )

        self.assertEqual(
            mail.outbox[0].from_email,
            "support@neatdesigns.co.ke",
        )
