
from django.conf import settings
from django.core.mail import EmailMultiAlternatives


def send_email(
    *,
    subject,
    recipients,
    text_body,
    html_body=None,
    attachments=None,
    from_email=None,
):
    """
    Send a provider-independent email using Django's configured backend.

    The configured backend determines the actual delivery provider.
    """
    recipients = [
        recipient
        for recipient in recipients
        if recipient
    ]

    if not recipients:
        raise ValueError("At least one email recipient is required.")

    email = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=from_email or settings.DEFAULT_FROM_EMAIL,
        to=recipients,
    )

    if html_body:
        email.attach_alternative(html_body, "text/html")

    for attachment in attachments or []:
        if isinstance(attachment, tuple):
            email.attach(*attachment)
        else:
            email.attach(attachment)

    return email.send(fail_silently=False)
