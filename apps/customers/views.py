from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from allauth.account.models import EmailAddress
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.sessions.models import Session
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.db.models import Prefetch
from django.db import transaction
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from allauth.account.adapter import get_adapter
from apps.orders.models import Order, Payment

from apps.accounts.models import UserSession

from .customer_forms import AddressForm, PersonalDetailsForm
from .models import Address, CustomerProfile
from .services import (
    create_address,
    delete_address,
    set_default_address,
)


@login_required
def address_list(request):
    profile = get_object_or_404(CustomerProfile, user=request.user)

    addresses = profile.addresses.all().order_by(
        "-is_default",
        "-created_at",
    )

    return render(
        request,
        "customers/address_list.html",
        {"addresses": addresses},
    )


@login_required
def address_create(request):
    profile = get_object_or_404(CustomerProfile, user=request.user)
    requested_next = (
        request.POST.get("next")
        if request.method == "POST"
        else request.GET.get("next")
    )
    next_url = None
    if requested_next and url_has_allowed_host_and_scheme(
        requested_next,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = requested_next

    if request.method == "POST":
        form = AddressForm(request.POST)

        if form.is_valid():
            create_address(
                customer=profile,
                **form.cleaned_data,
            )

            messages.success(request, "Address saved successfully.")
            if next_url:
                return redirect(next_url)
            return redirect("customers:address_list")

    else:
        form = AddressForm(
            initial={
                "recipient_name": request.user.get_full_name(),
                "recipient_phone": profile.phone_number,
            }
        )

    return render(
        request,
        "customers/address_form.html",
        {
            "form": form,
            "title": "Add delivery address",
            "next_url": next_url,
            "cancel_url": next_url or reverse("customers:address_list"),
        },
    )


@login_required
def address_edit(request, address_id):
    profile = get_object_or_404(CustomerProfile, user=request.user)

    address = get_object_or_404(
        Address,
        pk=address_id,
        customer=profile,
    )

    if request.method == "POST":
        form = AddressForm(request.POST, instance=address)

        if form.is_valid():
            for field, value in form.cleaned_data.items():
                setattr(address, field, value)

            address.save()

            messages.success(request, "Address updated successfully.")
            return redirect("customers:address_list")

    else:
        form = AddressForm(instance=address)

    return render(
        request,
        "customers/address_form.html",
        {"form": form, "title": "Edit delivery address"},
    )


@login_required
def address_delete(request, address_id):
    profile = get_object_or_404(CustomerProfile, user=request.user)

    address = get_object_or_404(
        Address,
        pk=address_id,
        customer=profile,
    )

    if request.method == "POST":
        delete_address(profile, address)
        messages.success(request, "Address deleted successfully.")

    return redirect("customers:address_list")


@login_required
def address_set_default(request, address_id):
    profile = get_object_or_404(CustomerProfile, user=request.user)

    address = get_object_or_404(
        Address,
        pk=address_id,
        customer=profile,
    )

    if request.method == "POST":
        set_default_address(profile, address)
        messages.success(request, "Default address updated.")

    return redirect("customers:address_list")

@login_required
def dashboard(request):
    profile = get_object_or_404(
        CustomerProfile.objects.prefetch_related("addresses"),
        user=request.user,
    )

    default_address = profile.addresses.filter(
        is_default=True
    ).first()

    return render(
        request,
        "customers/account/dashboard.html",
        {
            "profile": profile,
            "default_address": default_address,
        },
    )

# personal details view
@login_required
def profile(request):
    customer_profile = get_object_or_404(
        CustomerProfile,
        user=request.user,
    )

    if request.method == "POST":
        form = PersonalDetailsForm(
            request.POST,
            instance=request.user,
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                "Your personal details have been updated successfully.",
            )
            return redirect("customers:profile")

    else:
        form = PersonalDetailsForm(instance=request.user)

    return render(
        request,
        "customers/account/profile.html",
        {
            "form": form,
            "customer_profile": customer_profile,
        },
    )

@login_required
def security(request):
    if request.method == "POST":
        form = PasswordChangeForm(
            user=request.user,
            data=request.POST,
        )

        if form.is_valid():
            # user = form.save()

            # # Keep the user logged in after changing their password.
            # update_session_auth_hash(request, user)

            # messages.success(
            #     request,
            #     "Your password has been changed successfully.",
            # )
            # return redirect("customers:security")
            user = form.save()
            transaction.on_commit(
                lambda: get_adapter(request).send_notification_mail(
                    "account/email/password_changed",
                    user,
                )
            )

            current_session_key = request.session.session_key

            other_session_keys = UserSession.objects.filter(
                user=user
            ).exclude(
                session__session_key=current_session_key
            ).values_list(
                "session__session_key", flat=True
            )

            Session.objects.filter(
                session_key__in=other_session_keys
            ).delete()

            update_session_auth_hash(request, user)

    else:
        form = PasswordChangeForm(user=request.user)

    email_verified = EmailAddress.objects.filter(
        user=request.user,
        email__iexact=request.user.email,
        verified=True,
    ).exists()

    return render(
        request,
        "customers/account/security.html",
        {
            "form": form,
            "email_verified": email_verified,
        },
    )

@login_required
def active_sessions(request):
    now = timezone.now()

    # Remove expired Django sessions and their tracking records.
    Session.objects.filter(expire_date__lte=now).delete()

    current_session_key = request.session.session_key

    sessions = UserSession.objects.filter(
        user=request.user,
        session__expire_date__gt=now,
    ).select_related("session")

    for tracked_session in sessions:
        tracked_session.is_current = (
            tracked_session.session.session_key == current_session_key
        )

    return render(
        request,
        "customers/account/active_sessions.html",
        {
            "sessions": sessions,
        },
    )


@login_required
@require_POST
def revoke_session(request, session_id):
    tracked_session = get_object_or_404(
        UserSession,
        pk=session_id,
        user=request.user,
    )

    # Never allow this action to delete the current session.
    if tracked_session.session.session_key == request.session.session_key:
        messages.error(
            request,
            "You cannot sign out your current device from this action.",
        )
        return redirect("customers:active_sessions")

    tracked_session.session.delete()

    messages.success(
        request,
        "The selected device has been signed out.",
    )

    return redirect("customers:active_sessions")


@login_required
@require_POST
def revoke_other_sessions(request):
    current_session_key = request.session.session_key

    other_session_keys = list(
        UserSession.objects.filter(
            user=request.user,
        )
        .exclude(session__session_key=current_session_key)
        .values_list("session__session_key", flat=True)
    )

    if other_session_keys:
        Session.objects.filter(
            session_key__in=other_session_keys,
        ).delete()

    messages.success(
        request,
        "All other devices have been signed out.",
    )

    return redirect("customers:active_sessions")

@login_required
def order_history(request):
    """Display orders belonging to the authenticated customer."""

    orders = Order.objects.filter(
        customer=request.user,
    ).prefetch_related(
        "items",
        Prefetch(
            "payments",
            queryset=Payment.objects.order_by("-created_at"),
            to_attr="account_payments",
        ),
    ).order_by("-created_at")

    for order in orders:
        order.latest_payment = (
            order.account_payments[0]
            if order.account_payments
            else None
        )

    return render(
        request,
        "customers/account/orders.html",
        {"orders": orders},
    )


@login_required
def order_detail(request, order_id):
    """Display an individual order belonging to the current customer."""

    order = get_object_or_404(
        Order.objects.prefetch_related(
            "items",
            Prefetch(
                "payments",
                queryset=Payment.objects.order_by("-created_at"),
                to_attr="account_payments",
            ),
        ),
        pk=order_id,
        customer=request.user,
    )

    order.latest_payment = (
        order.account_payments[0]
        if order.account_payments
        else None
    )

    return render(
        request,
        "customers/account/order_detail.html",
        {
            "order": order,
            "latest_payment": order.latest_payment,
        },
    )

# placeholder view for future account pages
@login_required
def account_placeholder(request, page_title):
    return render(
        request,
        "coming_soon.html",
        {"page_title": page_title},
    )

