from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, RequestFactory, override_settings
from django.utils import timezone

from apps.cart.models import Cart, CartItem
from apps.catalogue.models import Product, ProductVariant
from apps.customers.models import Address
from apps.delivery.choices import DeliveryMethod
from apps.delivery.models import Courier, CourierDestination
from apps.orders.choices import OrderStatus
from apps.orders.services import create_order_from_cart
from apps.orders.services.expiration_service import (
    expire_order,
    expire_pending_orders,
)
from unittest.mock import patch
from django.urls import reverse
from apps.orders.services.paystack_service import verify_and_process_payment
from apps.orders.providers.paystack_provider import PaystackError
from apps.orders.services.inventory_service import get_available_stock
from apps.orders.models import Order, OrderItem, Payment
from apps.orders.payment_choices import PaymentMethod, PaymentStatus
from apps.orders.services.payment_service import (
    initiate_payment,
    start_mpesa_payment,
)
from apps.orders.providers.daraja_provider import DarajaError
import hashlib
import hmac
import json

User = get_user_model()

class CreateOrderFromCartTests(TestCase):
    """Tests for creating orders from authenticated customer carts."""

    def setUp(self):
        self.user = User.objects.create_user(
            email="customer@example.com",
            password="TestPassword123!",
        )

        self.profile = self.user.customer_profile

        self.address = Address.objects.create(
            customer=self.profile,
            recipient_name="Test Customer",
            recipient_phone="+254712345678",
            county="Kiambu",
            town="Ruiru",
            estate="Gwa Kairo",
        )

        self.product = Product.objects.create(
            name="Classic Ladies Handbag",
            brand="Neat Designs",
            base_price=Decimal("1500.00"),
            status=Product.Status.ACTIVE,
        )

        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku="ND-BAG-001",
            price_override=Decimal("1800.00"),
            stock_quantity=10,
            is_active=True,
        )

        self.cart = Cart.objects.create(user=self.user)

        self.cart_item = CartItem.objects.create(
            cart=self.cart,
            variant=self.variant,
            quantity=2,
            unit_price=Decimal("1500.00"),
        )

    def create_shop_collection_order(self):
        """Create an order using the shop collection delivery method."""
        return create_order_from_cart(
            user=self.user,
            address_id=self.address.pk,
            delivery_method=DeliveryMethod.SHOP_COLLECTION,
        )

    def test_creates_order_successfully(self):
        order = self.create_shop_collection_order()

        self.assertEqual(order.customer, self.user)
        self.assertEqual(
            order.delivery_method,
            DeliveryMethod.SHOP_COLLECTION,
        )
        self.assertEqual(order.status, OrderStatus.PENDING_PAYMENT)
        self.assertTrue(order.order_number.startswith("ND-"))

        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(order.items.count(), 1)

    def test_creates_order_using_any_active_courier_destination(self):
        courier = Courier.objects.create(name="Swift Courier")
        destination = CourierDestination.objects.create(
            courier=courier,
            county="Kiambu",
            town="Ruiru",
            destination_name="Ruiru office",
            courier_fee=Decimal("90.00"),
            handling_fee=Decimal("25.00"),
        )

        order = create_order_from_cart(
            user=self.user,
            address_id=self.address.pk,
            delivery_method=DeliveryMethod.COURIER_DELIVERY,
            destination_id=destination.pk,
        )

        self.assertEqual(order.delivery_method, DeliveryMethod.COURIER_DELIVERY)
        self.assertEqual(order.courier_name, courier.name)
        self.assertEqual(order.destination_name, destination.destination_name)
        self.assertEqual(order.delivery_fee, Decimal("115.00"))

    def test_checkout_lists_active_couriers_and_requires_a_choice(self):
        courier = Courier.objects.create(name="Swift Courier")
        destination = CourierDestination.objects.create(
            courier=courier,
            county="Kiambu",
            town="Ruiru",
            destination_name="Ruiru office",
            courier_fee=Decimal("90.00"),
            handling_fee=Decimal("25.00"),
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse("orders:checkout"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_delivery_option"], "")
        self.assertEqual(response.context["courier_options"][0]["name"], courier.name)
        self.assertRegex(
            response.content.decode(),
            r'id="deliveryDestinationStep"\s+hidden',
        )

        response = self.client.post(
            reverse("orders:checkout"),
            {
                "action": "estimate",
                "address_id": str(self.address.pk),
                "delivery_option": f"courier:{courier.pk}",
                "destination_id": str(destination.pk),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_courier_id"], str(courier.pk))
        self.assertEqual(response.context["delivery_fee"], Decimal("115.00"))
        self.assertEqual(response.context["estimated_total"], Decimal("3715.00"))
        self.assertNotRegex(
            response.content.decode(),
            r'id="deliveryDestinationStep"\s+hidden',
        )

        response = self.client.post(
            reverse("orders:checkout"),
            {
                "action": "estimate",
                "address_id": str(self.address.pk),
                "delivery_option": DeliveryMethod.SHOP_COLLECTION,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_courier_id"], "")
        self.assertEqual(response.context["delivery_fee"], Decimal("0.00"))
        self.assertRegex(
            response.content.decode(),
            r'id="deliveryDestinationStep"\s+hidden',
        )

    def test_uses_current_variant_price_not_cart_price(self):
        order = self.create_shop_collection_order()

        order_item = order.items.get()

        self.assertEqual(
            order_item.unit_price,
            Decimal("1800.00"),
        )
        self.assertEqual(
            order_item.line_total,
            Decimal("3600.00"),
        )
        self.assertEqual(
            order.subtotal,
            Decimal("3600.00"),
        )
        self.assertEqual(
            order.total,
            Decimal("3600.00"),
        )

    def test_saves_product_details_as_order_snapshot(self):
        order = self.create_shop_collection_order()

        order_item = order.items.get()

        self.assertEqual(
            order_item.product_name,
            "Classic Ladies Handbag",
        )
        self.assertEqual(order_item.product_brand, "Neat Designs")
        self.assertEqual(order_item.sku, "ND-BAG-001")
        self.assertEqual(order_item.quantity, 2)

    def test_reserves_stock_without_deducting_it(self):
        order = self.create_shop_collection_order()

        self.variant.refresh_from_db()

        self.assertEqual(self.variant.stock_quantity, 10)

        reservation_expires_at = order.reservation_expires_at
        self.assertIsNotNone(reservation_expires_at)
        assert reservation_expires_at is not None
        self.assertGreater(
            reservation_expires_at,
            timezone.now(),
        )

        self.assertEqual(
            get_available_stock(self.variant),
            8,
        )

    def test_clears_cart_after_order_creation(self):
        self.create_shop_collection_order()

        self.assertFalse(
            CartItem.objects.filter(cart=self.cart).exists()
        )

    def test_rejects_insufficient_stock(self):
        self.variant.stock_quantity = 1
        self.variant.save(update_fields=["stock_quantity"])

        with self.assertRaises(ValidationError):
            self.create_shop_collection_order()

        self.assertEqual(Order.objects.count(), 0)
        self.assertTrue(
            CartItem.objects.filter(pk=self.cart_item.pk).exists()
        )

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 1)

    def test_rejects_inactive_product(self):
        self.product.status = Product.Status.ARCHIVED
        self.product.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            self.create_shop_collection_order()

        self.assertEqual(Order.objects.count(), 0)

    def test_rejects_address_belonging_to_another_customer(self):
        another_user = User.objects.create_user(
            email="another@example.com",
            password="TestPassword123!",
        )

        another_address = Address.objects.create(
            customer=another_user.customer_profile,
            recipient_name="Another Customer",
            recipient_phone="+254712345679",
            county="Nairobi",
            town="Nairobi",
            estate="Westlands",
        )

        with self.assertRaises(ValidationError):
            create_order_from_cart(
                user=self.user,
                address_id=another_address.pk,
                delivery_method=DeliveryMethod.SHOP_COLLECTION,
            )

        self.assertEqual(Order.objects.count(), 0)

    def test_rejects_empty_cart(self):
        self.cart_item.delete()

        with self.assertRaises(ValidationError):
            self.create_shop_collection_order()

        self.assertEqual(Order.objects.count(), 0)

    def test_active_reservation_prevents_overselling(self):
        self.create_shop_collection_order()

        CartItem.objects.create(
            cart=self.cart,
            variant=self.variant,
            quantity=9,
            unit_price=Decimal("1500.00"),
        )

        with self.assertRaises(ValidationError):
            self.create_shop_collection_order()

        self.assertEqual(Order.objects.count(), 1)


    def test_expired_reservation_releases_available_stock(self):
        order = self.create_shop_collection_order()

        order.reservation_expires_at = (
            timezone.now() - timedelta(minutes=1)
        )
        order.save(update_fields=["reservation_expires_at"])

        self.variant.refresh_from_db()

        self.assertEqual(
            get_available_stock(self.variant),
            10,
        )


    def test_expires_order_after_reservation_deadline(self):
        order = self.create_shop_collection_order()

        expired_at = timezone.now() - timedelta(minutes=1)
        order.reservation_expires_at = expired_at
        order.save(update_fields=["reservation_expires_at"])

        result = expire_order(order.pk)

        self.assertTrue(result)

        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.EXPIRED)

        self.assertEqual(
            get_available_stock(self.variant),
            10,
        )

    @patch(
        "apps.orders.services.expiration_service.notify_order_expired"
    )
    def test_expiration_notification_runs_after_commit(self, mock_notify):
        order = self.create_shop_collection_order()
        order.reservation_expires_at = (
            timezone.now() - timedelta(minutes=1)
        )
        order.save(update_fields=["reservation_expires_at"])

        with self.captureOnCommitCallbacks(execute=True):
            result = expire_order(order.pk)

        self.assertTrue(result)
        mock_notify.assert_called_once()

    def test_does_not_expire_order_before_deadline(self):
        order = self.create_shop_collection_order()

        result = expire_order(order.pk)

        self.assertFalse(result)

        order.refresh_from_db()
        self.assertEqual(
            order.status,
            OrderStatus.PENDING_PAYMENT,
        )

        self.assertEqual(
            get_available_stock(self.variant),
            8,
        )

    def test_does_not_expire_paid_order(self):
        order = self.create_shop_collection_order()

        order.status = OrderStatus.PAID
        order.reservation_expires_at = (
            timezone.now() - timedelta(minutes=1)
        )
        order.save(
            update_fields=[
                "status",
                "reservation_expires_at",
            ]
        )

        result = expire_order(order.pk)

        self.assertFalse(result)

        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.PAID)

    def test_expires_pending_orders_in_batch(self):
        order = self.create_shop_collection_order()

        order.reservation_expires_at = (
            timezone.now() - timedelta(minutes=1)
        )
        order.save(update_fields=["reservation_expires_at"])

        expired_count = expire_pending_orders()

        self.assertEqual(expired_count, 1)

        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.EXPIRED)

        self.assertEqual(
            get_available_stock(self.variant),
            10,
        )
    

    
    def test_initiates_payment_successfully(self):
        order = self.create_shop_collection_order()

        original_reservation_expiry = order.reservation_expires_at

        payment = initiate_payment(
            order_id=order.pk,
            user=self.user,
            method=PaymentMethod.MPESA,
        )

        order.refresh_from_db()
        payment.refresh_from_db()

        self.assertEqual(payment.order, order)
        self.assertEqual(payment.method, PaymentMethod.MPESA)
        self.assertEqual(payment.status, PaymentStatus.PENDING)
        self.assertEqual(payment.amount, order.total)
        self.assertEqual(payment.currency, order.currency)

        # Payment and stock reservation must share the same deadline.
        self.assertIsNotNone(payment.expires_at)
        self.assertEqual(
            payment.expires_at,
            order.reservation_expires_at,
        )

        # Payment initiation should extend the original reservation.
        self.assertGreater(
            order.reservation_expires_at,
            original_reservation_expiry,
        )

        # The payment window should be approximately ten minutes.
        expected_expiry = payment.created_at + timedelta(minutes=10)
        self.assertLessEqual(
            abs((payment.expires_at - expected_expiry).total_seconds()),
            2,
        )

        self.assertEqual(
            Payment.objects.filter(order=order).count(),
            1,
        )

    def test_rejects_duplicate_active_payment_attempt(self):
        order = self.create_shop_collection_order()

        initiate_payment(
            order_id=order.pk,
            user=self.user,
            method=PaymentMethod.MPESA,
        )

        with self.assertRaises(ValidationError):
            initiate_payment(
                order_id=order.pk,
                user=self.user,
                method=PaymentMethod.CARD,
            )

        self.assertEqual(Payment.objects.filter(order=order).count(), 1)

    def test_rejects_payment_for_expired_order(self):
        order = self.create_shop_collection_order()

        order.reservation_expires_at = (
            timezone.now() - timedelta(minutes=1)
        )
        order.save(update_fields=["reservation_expires_at"])

        with self.assertRaises(ValidationError):
            initiate_payment(
                order_id=order.pk,
                user=self.user,
                method=PaymentMethod.MPESA,
            )

        order.refresh_from_db()

        self.assertEqual(order.status, OrderStatus.EXPIRED)
        self.assertFalse(
            Payment.objects.filter(order=order).exists()
        )

    def test_rejects_payment_from_another_customer(self):
        order = self.create_shop_collection_order()

        another_user = User.objects.create_user(
            email="another@example.com",
            password="TestPassword123!",
        )

        with self.assertRaises(ValidationError):
            initiate_payment(
                order_id=order.pk,
                user=another_user,
                method=PaymentMethod.MPESA,
            )

        self.assertFalse(
            Payment.objects.filter(order=order).exists()
        )

    def test_rejects_invalid_payment_method(self):
        order = self.create_shop_collection_order()

        with self.assertRaises(ValidationError):
            initiate_payment(
                order_id=order.pk,
                user=self.user,
                method="bitcoin",
            )

        self.assertFalse(
            Payment.objects.filter(order=order).exists()
        )


    def test_expires_payment_and_order_after_payment_deadline(self):
        order = self.create_shop_collection_order()

        payment = initiate_payment(
            order_id=order.pk,
            user=self.user,
            method=PaymentMethod.MPESA,
        )

        expired_at = timezone.now() - timedelta(minutes=1)

        payment.expires_at = expired_at
        payment.save(update_fields=["expires_at"])

        order.reservation_expires_at = expired_at
        order.save(update_fields=["reservation_expires_at"])

        result = expire_order(order.pk, now=timezone.now())

        self.assertTrue(result)

        order.refresh_from_db()
        payment.refresh_from_db()

        self.assertEqual(order.status, OrderStatus.EXPIRED)
        self.assertEqual(payment.status, PaymentStatus.EXPIRED)

        self.assertEqual(
            get_available_stock(self.variant),
            10,
        )


    def test_does_not_expire_order_while_payment_is_still_active(self):
        order = self.create_shop_collection_order()

        payment = initiate_payment(
            order_id=order.pk,
            user=self.user,
            method=PaymentMethod.MPESA,
        )

        future_expiry = timezone.now() + timedelta(minutes=5)

        # Simulate an inconsistent order deadline.
        order.reservation_expires_at = (
            timezone.now() - timedelta(minutes=1)
        )
        order.save(update_fields=["reservation_expires_at"])

        payment.expires_at = future_expiry
        payment.save(update_fields=["expires_at"])

        result = expire_order(order.pk)

        self.assertFalse(result)

        order.refresh_from_db()
        payment.refresh_from_db()

        self.assertEqual(
            order.status,
            OrderStatus.PENDING_PAYMENT,
        )
        self.assertEqual(
            payment.status,
            PaymentStatus.PENDING,
        )
        self.assertEqual(
            order.reservation_expires_at,
            future_expiry,
        )


    def create_card_payment(self):
        order = self.create_shop_collection_order()

        payment = initiate_payment(
            order_id=order.pk,
            user=self.user,
            method=PaymentMethod.CARD,
        )

        return order, payment

    def get_successful_paystack_response(self, payment):
        return {
            "id": 123456789,
            "reference": payment.provider_reference,
            "status": "success",
            "amount": int(payment.amount * 100),
            "currency": payment.currency,
        }

    @patch("apps.orders.services.paystack_service.verify_transaction")
    def test_successful_payment_deducts_stock(self, mock_verify):
        order, payment = self.create_card_payment()

        mock_verify.return_value = (
            self.get_successful_paystack_response(payment)
        )

        result = verify_and_process_payment(
            reference=payment.provider_reference,
        )

        order.refresh_from_db()
        payment.refresh_from_db()
        self.variant.refresh_from_db()

        self.assertEqual(result.pk, payment.pk)
        self.assertEqual(payment.status, PaymentStatus.SUCCESSFUL)
        self.assertEqual(order.status, OrderStatus.PAID)
        self.assertEqual(self.variant.stock_quantity, 8)
        self.assertIsNone(order.reservation_expires_at)
        self.assertEqual(payment.provider_transaction_id, "123456789")

    @patch("apps.orders.services.paystack_service.verify_transaction")
    def test_duplicate_callback_does_not_deduct_stock_twice(
        self,
        mock_verify,
    ):
        order, payment = self.create_card_payment()

        mock_verify.return_value = (
            self.get_successful_paystack_response(payment)
        )

        verify_and_process_payment(
            reference=payment.provider_reference,
        )

        verify_and_process_payment(
            reference=payment.provider_reference,
        )

        self.variant.refresh_from_db()

        self.assertEqual(self.variant.stock_quantity, 8)
        self.assertEqual(
            Payment.objects.filter(
                order=order,
                status=PaymentStatus.SUCCESSFUL,
            ).count(),
            1,
        )

    @patch("apps.orders.services.paystack_service.verify_transaction")
    def test_rejects_payment_with_wrong_amount(self, mock_verify):
        order, payment = self.create_card_payment()

        response = self.get_successful_paystack_response(payment)
        response["amount"] += 100
        mock_verify.return_value = response

        with self.assertRaises(ValidationError):
            verify_and_process_payment(
                reference=payment.provider_reference,
            )

        self.variant.refresh_from_db()
        order.refresh_from_db()
        payment.refresh_from_db()

        self.assertEqual(self.variant.stock_quantity, 10)
        self.assertEqual(order.status, OrderStatus.PENDING_PAYMENT)
        self.assertEqual(payment.status, PaymentStatus.PENDING)

    @patch("apps.orders.services.paystack_service.verify_transaction")
    def test_rejects_payment_with_wrong_currency(self, mock_verify):
        order, payment = self.create_card_payment()

        response = self.get_successful_paystack_response(payment)
        response["currency"] = "USD"
        mock_verify.return_value = response

        with self.assertRaises(ValidationError):
            verify_and_process_payment(
                reference=payment.provider_reference,
            )

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 10)

    @patch("apps.orders.services.paystack_service.verify_transaction")
    def test_rejects_payment_with_wrong_reference(self, mock_verify):
        order, payment = self.create_card_payment()

        response = self.get_successful_paystack_response(payment)
        response["reference"] = "ND-WRONG-REFERENCE"
        mock_verify.return_value = response

        with self.assertRaises(ValidationError):
            verify_and_process_payment(
                reference=payment.provider_reference,
            )

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 10)

    @patch("apps.orders.services.paystack_service.verify_transaction")
    def test_failed_paystack_verification_does_not_deduct_stock(
        self,
        mock_verify,
    ):
        order, payment = self.create_card_payment()

        mock_verify.side_effect = PaystackError(
            "Could not verify the transaction with Paystack."
        )

        with self.assertRaises(PaystackError):
            verify_and_process_payment(
                reference=payment.provider_reference,
            )

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 10)

    @patch("apps.orders.services.paystack_service.verify_transaction")
    def test_late_successful_payment_requires_review(self, mock_verify):
        order, payment = self.create_card_payment()

        order.reservation_expires_at = (
            timezone.now() - timedelta(minutes=1)
        )
        order.save(update_fields=["reservation_expires_at"])

        mock_verify.return_value = (
            self.get_successful_paystack_response(payment)
        )

        verify_and_process_payment(
            reference=payment.provider_reference,
        )

        order.refresh_from_db()
        payment.refresh_from_db()
        self.variant.refresh_from_db()

        self.assertEqual(payment.status, PaymentStatus.SUCCESSFUL)
        self.assertEqual(order.status, OrderStatus.PAYMENT_REVIEW)
        self.assertEqual(self.variant.stock_quantity, 10)

    @patch("apps.orders.services.paystack_service.verify_transaction")
    def test_insufficient_stock_requires_payment_review(self, mock_verify):
        order, payment = self.create_card_payment()

        self.variant.stock_quantity = 1
        self.variant.save(update_fields=["stock_quantity"])

        mock_verify.return_value = (
            self.get_successful_paystack_response(payment)
        )

        verify_and_process_payment(
            reference=payment.provider_reference,
        )

        order.refresh_from_db()
        payment.refresh_from_db()
        self.variant.refresh_from_db()

        self.assertEqual(payment.status, PaymentStatus.SUCCESSFUL)
        self.assertEqual(order.status, OrderStatus.PAYMENT_REVIEW)
        self.assertEqual(self.variant.stock_quantity, 1)

    @patch("apps.orders.views.start_card_payment")
    def test_proceed_to_payment_routes_card_to_paystack(
        self,
        mock_start_payment,
    ):
        order = self.create_shop_collection_order()
        self.client.force_login(self.user)

        checkout_url = "https://checkout.paystack.com/test-session"
        mock_start_payment.return_value = {
            "payment": None,
            "authorization_url": checkout_url,
        }

        response = self.client.post(
            reverse(
                "orders:proceed_to_payment",
                kwargs={"order_id": order.pk},
            ),
            {"payment_method": "card"},
        )

        self.assertRedirects(
            response,
            checkout_url,
            fetch_redirect_response=False,
        )
        mock_start_payment.assert_called_once()

    @patch("apps.orders.views.start_mpesa_payment")
    def test_proceed_to_payment_routes_mpesa_to_daraja(
        self,
        mock_start_payment,
    ):
        order = self.create_shop_collection_order()
        self.client.force_login(self.user)

        mock_start_payment.return_value = {
            "payment": None,
            "customer_message": "STK Push sent.",
            "pending_confirmation": False,
        }

        response = self.client.post(
            reverse(
                "orders:proceed_to_payment",
                kwargs={"order_id": order.pk},
            ),
            {
                "payment_method": "mpesa",
                "phone_number": "0712345678",
            },
        )

        self.assertRedirects(
            response,
            reverse(
                "orders:confirmation",
                kwargs={"order_id": order.pk},
            ),
        )
        mock_start_payment.assert_called_once()
        self.assertEqual(
            mock_start_payment.call_args.kwargs["phone_number"],
            "0712345678",
        )

    def test_proceed_to_payment_rejects_invalid_method(self):
        order = self.create_shop_collection_order()
        self.client.force_login(self.user)

        response = self.client.post(
            reverse(
                "orders:proceed_to_payment",
                kwargs={"order_id": order.pk},
            ),
            {"payment_method": "bitcoin"},
        )

        self.assertRedirects(
            response,
            reverse(
                "orders:confirmation",
                kwargs={"order_id": order.pk},
            ),
        )
        self.assertTrue(
            any(
                "valid payment method" in str(message)
                for message in response.wsgi_request._messages
            )
        )

    def test_proceed_to_payment_requires_login(self):
        order = self.create_shop_collection_order()

        response = self.client.post(
            reverse(
                "orders:proceed_to_payment",
                kwargs={"order_id": order.pk},
            ),
            {"payment_method": "card"},
        )

        self.assertEqual(response.status_code, 302)

    def test_customer_cannot_proceed_with_another_customers_order(self):
        order = self.create_shop_collection_order()

        other_user = get_user_model().objects.create_user(
            email="other-payment@example.com",
            password="test-password",
        )
        order.customer = other_user
        order.save(update_fields=["customer"])

        self.client.force_login(self.user)

        response = self.client.post(
            reverse(
                "orders:proceed_to_payment",
                kwargs={"order_id": order.pk},
            ),
            {"payment_method": "card"},
        )

        self.assertEqual(response.status_code, 404)

    def test_proceed_to_payment_rejects_get_requests(self):
        order = self.create_shop_collection_order()
        self.client.force_login(self.user)

        response = self.client.get(
            reverse(
                "orders:proceed_to_payment",
                kwargs={"order_id": order.pk},
            )
        )

        self.assertEqual(response.status_code, 405)

    @patch("apps.orders.views.start_card_payment")
    def test_customer_can_start_card_payment(
        self,
        mock_start_payment,
    ):
        order = self.create_shop_collection_order()
        self.client.force_login(self.user)

        checkout_url = "https://checkout.paystack.com/test-session"

        mock_start_payment.return_value = {
            "payment": None,
            "authorization_url": checkout_url,
        }

        response = self.client.post(
            reverse(
                "orders:start_card_payment",
                kwargs={"order_id": order.pk},
            )
        )

        self.assertRedirects(
            response,
            checkout_url,
            fetch_redirect_response=False,
        )

        mock_start_payment.assert_called_once()

    @patch("apps.orders.views.start_mpesa_payment")
    def test_customer_can_start_mpesa_payment(self, mock_start_payment):
        order = self.create_shop_collection_order()
        self.client.force_login(self.user)

        mock_start_payment.return_value = {
            "payment": None,
            "customer_message": "STK Push sent.",
            "pending_confirmation": False,
        }

        response = self.client.post(
            reverse(
                "orders:start_mpesa_payment",
                kwargs={"order_id": order.pk},
            ),
            {"phone_number": "0712345678"},
        )

        self.assertRedirects(
            response,
            reverse(
                "orders:confirmation",
                kwargs={"order_id": order.pk},
            ),
        )

        mock_start_payment.assert_called_once()
        self.assertEqual(
            mock_start_payment.call_args.kwargs["phone_number"],
            "0712345678",
        )

    @patch("apps.orders.views.start_mpesa_payment")
    def test_uncertain_mpesa_initiation_returns_to_confirmation(
        self,
        mock_start_payment,
    ):
        order = self.create_shop_collection_order()
        self.client.force_login(self.user)

        mock_start_payment.return_value = {
            "payment": None,
            "customer_message": "Please wait. Do not retry yet.",
            "pending_confirmation": True,
        }

        response = self.client.post(
            reverse(
                "orders:start_mpesa_payment",
                kwargs={"order_id": order.pk},
            ),
            {"phone_number": "0712345678"},
        )

        self.assertRedirects(
            response,
            reverse(
                "orders:confirmation",
                kwargs={"order_id": order.pk},
            ),
        )

        self.assertTrue(
            any(
                "Do not retry yet." in str(message)
                for message in response.wsgi_request._messages
            )
        )

    @patch("apps.orders.views.start_mpesa_payment")
    def test_mpesa_validation_error_returns_to_confirmation(
        self,
        mock_start_payment,
    ):
        order = self.create_shop_collection_order()
        self.client.force_login(self.user)

        mock_start_payment.side_effect = ValidationError(
            "Invalid phone number."
        )

        response = self.client.post(
            reverse(
                "orders:start_mpesa_payment",
                kwargs={"order_id": order.pk},
            ),
            {"phone_number": "invalid"},
        )

        self.assertRedirects(
            response,
            reverse(
                "orders:confirmation",
                kwargs={"order_id": order.pk},
            ),
        )

    @patch("apps.orders.views.start_mpesa_payment")
    def test_mpesa_provider_error_returns_to_confirmation(
        self,
        mock_start_payment,
    ):
        order = self.create_shop_collection_order()
        self.client.force_login(self.user)

        mock_start_payment.side_effect = DarajaError(
            "Provider rejected the request."
        )

        response = self.client.post(
            reverse(
                "orders:start_mpesa_payment",
                kwargs={"order_id": order.pk},
            ),
            {"phone_number": "0712345678"},
        )

        self.assertRedirects(
            response,
            reverse(
                "orders:confirmation",
                kwargs={"order_id": order.pk},
            ),
        )

    def test_customer_cannot_start_another_customers_mpesa_payment(self):
        order = self.create_shop_collection_order()

        other_user = get_user_model().objects.create_user(
            email="other-mpesa@example.com",
            password="test-password",
        )

        order.customer = other_user
        order.save(update_fields=["customer"])

        self.client.force_login(self.user)

        response = self.client.post(
            reverse(
                "orders:start_mpesa_payment",
                kwargs={"order_id": order.pk},
            ),
            {"phone_number": "0712345678"},
        )

        self.assertEqual(response.status_code, 404)

    def test_mpesa_payment_requires_login(self):
        order = self.create_shop_collection_order()

        response = self.client.post(
            reverse(
                "orders:start_mpesa_payment",
                kwargs={"order_id": order.pk},
            ),
            {"phone_number": "0712345678"},
        )

        self.assertEqual(response.status_code, 302)

    def test_mpesa_payment_rejects_get_requests(self):
        order = self.create_shop_collection_order()
        self.client.force_login(self.user)

        response = self.client.get(
            reverse(
                "orders:start_mpesa_payment",
                kwargs={"order_id": order.pk},
            )
        )

        self.assertEqual(response.status_code, 405)

    def test_customer_cannot_start_another_customers_payment(self):
        order = self.create_shop_collection_order()

        other_user = get_user_model().objects.create_user(
            email="other@example.com",
            password="test-password",
        )

        order.customer = other_user
        order.save(update_fields=["customer"])

        self.client.force_login(self.user)

        response = self.client.post(
            reverse(
                "orders:start_card_payment",
                kwargs={"order_id": order.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    @patch("apps.orders.views.verify_and_process_payment")
    def test_paystack_callback_verifies_payment_reference(
        self,
        mock_verify,
    ):
        order, payment = self.create_card_payment()
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("orders:paystack_callback"),
            {"reference": payment.provider_reference},
        )

        self.assertRedirects(
            response,
            reverse(
                "orders:confirmation",
                kwargs={"order_id": order.pk},
            ),
        )

        mock_verify.assert_called_once_with(
            reference=payment.provider_reference,
        )

    def test_customer_cannot_access_another_customers_payment_callback(self):
        order, payment = self.create_card_payment()

        other_user = get_user_model().objects.create_user(
            email="other@example.com",
            password="test-password",
        )

        order.customer = other_user
        order.save(update_fields=["customer"])

        self.client.force_login(self.user)

        response = self.client.get(
            reverse("orders:paystack_callback"),
            {"reference": payment.provider_reference},
        )

        self.assertEqual(response.status_code, 404)

    
    def make_webhook_signature(self, payload):
        secret = "sk_test_webhook_secret"

        return hmac.new(
            secret.encode("utf-8"),
            payload,
            hashlib.sha512,
        ).hexdigest()

    @override_settings(PAYSTACK_SECRET_KEY="sk_test_webhook_secret")
    @patch("apps.orders.views.verify_and_process_payment")
    def test_valid_charge_success_webhook_processes_payment(
        self,
        mock_process,
    ):
        order, payment = self.create_card_payment()

        payload = json.dumps({
            "event": "charge.success",
            "data": {
                "reference": payment.provider_reference,
            },
        }).encode("utf-8")

        response = self.client.post(
            reverse("orders:paystack_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_X_PAYSTACK_SIGNATURE=self.make_webhook_signature(payload),
        )

        self.assertEqual(response.status_code, 200)
        mock_process.assert_called_once_with(
            reference=payment.provider_reference,
        )

    @override_settings(PAYSTACK_SECRET_KEY="sk_test_webhook_secret")
    @patch("apps.orders.views.verify_and_process_payment")
    def test_webhook_rejects_invalid_signature(
        self,
        mock_process,
    ):
        payload = json.dumps({
            "event": "charge.success",
            "data": {"reference": "ND-UNKNOWN"},
        }).encode("utf-8")

        response = self.client.post(
            reverse("orders:paystack_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_X_PAYSTACK_SIGNATURE="invalid-signature",
        )

        self.assertEqual(response.status_code, 400)
        mock_process.assert_not_called()

    @override_settings(PAYSTACK_SECRET_KEY="sk_test_webhook_secret")
    @patch("apps.orders.views.verify_and_process_payment")
    def test_webhook_rejects_missing_signature(
        self,
        mock_process,
    ):
        payload = json.dumps({
            "event": "charge.success",
            "data": {"reference": "ND-UNKNOWN"},
        }).encode("utf-8")

        response = self.client.post(
            reverse("orders:paystack_webhook"),
            data=payload,
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        mock_process.assert_not_called()

    @override_settings(PAYSTACK_SECRET_KEY="sk_test_webhook_secret")
    @patch("apps.orders.views.verify_and_process_payment")
    def test_webhook_ignores_irrelevant_events(
        self,
        mock_process,
    ):
        payload = json.dumps({
            "event": "transfer.success",
            "data": {},
        }).encode("utf-8")

        response = self.client.post(
            reverse("orders:paystack_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_X_PAYSTACK_SIGNATURE=self.make_webhook_signature(payload),
        )

        self.assertEqual(response.status_code, 200)
        mock_process.assert_not_called()

    @override_settings(PAYSTACK_SECRET_KEY="sk_test_webhook_secret")
    @patch("apps.orders.views.verify_and_process_payment")
    def test_webhook_acknowledges_unknown_payment_reference(
        self,
        mock_process,
    ):
        payload = json.dumps({
            "event": "charge.success",
            "data": {"reference": "ND-UNKNOWN"},
        }).encode("utf-8")

        response = self.client.post(
            reverse("orders:paystack_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_X_PAYSTACK_SIGNATURE=self.make_webhook_signature(payload),
        )

        self.assertEqual(response.status_code, 200)
        mock_process.assert_not_called()

    @override_settings(PAYSTACK_SECRET_KEY="sk_test_webhook_secret")
    @patch("apps.orders.views.verify_and_process_payment")
    def test_webhook_returns_500_when_paystack_verification_fails(
        self,
        mock_process,
    ):
        order, payment = self.create_card_payment()

        mock_process.side_effect = PaystackError(
            "Could not verify the transaction with Paystack."
        )

        payload = json.dumps({
            "event": "charge.success",
            "data": {"reference": payment.provider_reference},
        }).encode("utf-8")

        response = self.client.post(
            reverse("orders:paystack_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_X_PAYSTACK_SIGNATURE=self.make_webhook_signature(payload),
        )

        self.assertEqual(response.status_code, 500)
        mock_process.assert_called_once_with(
            reference=payment.provider_reference,
        )

    @override_settings(PAYSTACK_SECRET_KEY="sk_test_webhook_secret")
    @patch("apps.orders.views.verify_and_process_payment")
    def test_webhook_rejects_malformed_json(self, mock_process):
        payload = b'{"event": "charge.success", invalid}'

        response = self.client.post(
            reverse("orders:paystack_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_X_PAYSTACK_SIGNATURE=self.make_webhook_signature(payload),
        )

        self.assertEqual(response.status_code, 400)
        mock_process.assert_not_called()


    @override_settings(PAYSTACK_SECRET_KEY="sk_test_webhook_secret")
    @patch("apps.orders.services.paystack_service.verify_transaction")
    def test_callback_then_webhook_does_not_deduct_stock_twice(
        self,
        mock_verify,
    ):
        order, payment = self.create_card_payment()

        mock_verify.return_value = (
            self.get_successful_paystack_response(payment)
        )

        self.client.force_login(self.user)

        # First notification: customer returns from Paystack.
        callback_response = self.client.get(
            reverse("orders:paystack_callback"),
            {"reference": payment.provider_reference},
        )

        self.assertRedirects(
            callback_response,
            reverse(
                "orders:confirmation",
                kwargs={"order_id": order.pk},
            ),
        )

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 8)

        # Second notification: Paystack sends its webhook.
        payload = json.dumps({
            "event": "charge.success",
            "data": {
                "reference": payment.provider_reference,
            },
        }).encode("utf-8")

        webhook_response = self.client.post(
            reverse("orders:paystack_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_X_PAYSTACK_SIGNATURE=self.make_webhook_signature(payload),
        )

        self.assertEqual(webhook_response.status_code, 200)

        # Stock must only have been deducted once.
        self.variant.refresh_from_db()
        order.refresh_from_db()
        payment.refresh_from_db()

        self.assertEqual(self.variant.stock_quantity, 8)
        self.assertEqual(order.status, OrderStatus.PAID)
        self.assertEqual(payment.status, PaymentStatus.SUCCESSFUL)

    @override_settings(
        DARAJA_CALLBACK_URL="https://testserver/checkout/payment/daraja/callback/"
    )
    @patch("apps.orders.services.payment_service.initiate_stk_push")
    def test_mpesa_payment_uses_configured_callback_url(
        self,
        mock_stk_push,
    ):
        mock_stk_push.return_value = {
            "merchant_request_id": "MERCHANT123",
            "checkout_request_id": "CHECKOUT123",
            "customer_message": "Success. Request accepted.",
        }

        order = self.create_shop_collection_order()
        request = RequestFactory().post("/checkout/")

        result = start_mpesa_payment(
            order_id=order.pk,
            user=self.user,
            phone_number="0712345678",
            request=request,
        )

        self.assertEqual(result["payment"].status, PaymentStatus.PROCESSING)
        self.assertFalse(result["pending_confirmation"])

        self.assertEqual(
            mock_stk_push.call_args.kwargs["callback_url"],
            "https://testserver/checkout/payment/daraja/callback/",
        )

    @override_settings(DARAJA_CALLBACK_URL="")
    @patch("apps.orders.services.payment_service.initiate_stk_push")
    def test_mpesa_payment_falls_back_to_request_callback_url(
        self,
        mock_stk_push,
    ):
        mock_stk_push.return_value = {
            "merchant_request_id": "MERCHANT123",
            "checkout_request_id": "CHECKOUT123",
            "customer_message": "Success. Request accepted.",
        }

        order = self.create_shop_collection_order()
        request = RequestFactory().post(
            "/checkout/",
            HTTP_HOST="testserver",
            secure=True,
        )

        start_mpesa_payment(
            order_id=order.pk,
            user=self.user,
            phone_number="0712345678",
            request=request,
        )

        self.assertEqual(
            mock_stk_push.call_args.kwargs["callback_url"],
            "https://testserver/checkout/payment/daraja/callback/",
        )

    @override_settings(
        DARAJA_CALLBACK_URL="http://payments.example.com/payment/daraja/callback/"
    )
    @patch("apps.orders.services.payment_service.initiate_stk_push")
    def test_mpesa_payment_rejects_non_https_callback_url(
        self,
        mock_stk_push,
    ):
        order = self.create_shop_collection_order()
        request = RequestFactory().post("/checkout/", secure=True)

        with self.assertRaises(ValidationError):
            start_mpesa_payment(
                order_id=order.pk,
                user=self.user,
                phone_number="0712345678",
                request=request,
            )

        mock_stk_push.assert_not_called()
        self.assertEqual(Payment.objects.count(), 0)    
