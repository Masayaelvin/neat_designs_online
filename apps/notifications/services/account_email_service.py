from django.template.loader import render_to_string

from apps.notifications.services.email_service import send_email


def send_welcome_email(user):
    if not user.email:
        raise ValueError("The user has no email address.")

    context = {"user": user}
    subject = "Welcome to Neat Designs"
    text_body = render_to_string("emails/accounts/welcome.txt", context)
    html_body = render_to_string("emails/accounts/welcome.html", context)
    send_email(
        subject=subject,
        recipients=[user.email],
        text_body=text_body,
        html_body=html_body,
    )
    return True
