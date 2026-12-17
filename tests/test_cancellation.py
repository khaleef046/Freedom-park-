from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.extensions import db
from app.models.booking import Booking, BookingSource, BookingStatus
from app.services.cancellation import admin_cancel_refund, customer_cancel_refund


def test_customer_cancel_refund_applies_on_day_before_booking():
    booking = SimpleNamespace(
        booking_date=date(2026, 10, 20),
        amount=Decimal("125.00"),
    )

    assert customer_cancel_refund(
        booking, now=datetime(2026, 10, 19, 23, 59)
    ) == Decimal("62.500")


def test_customer_cancel_refund_is_zero_on_booking_date():
    booking = SimpleNamespace(
        booking_date=date(2026, 10, 20),
        amount=Decimal("125.00"),
    )

    assert customer_cancel_refund(
        booking, now=datetime(2026, 10, 20)
    ) == Decimal("0")


def test_customer_cancel_refund_is_zero_after_booking_date():
    booking = SimpleNamespace(
        booking_date=date(2026, 10, 20),
        amount=Decimal("125.00"),
    )

    assert customer_cancel_refund(
        booking, now=datetime(2026, 10, 21)
    ) == Decimal("0")


def test_admin_cancel_refund_returns_full_amount():
    booking = SimpleNamespace(amount=Decimal("125.00"))

    assert admin_cancel_refund(booking) == Decimal("125.00")


def test_cancel_refund_returns_zero_when_amount_is_missing():
    booking = SimpleNamespace(
        booking_date=date.today() + timedelta(days=1),
        amount=None,
    )

    assert customer_cancel_refund(booking) == Decimal("0")
    assert admin_cancel_refund(booking) == Decimal("0")


def _create_booking(app, booking_uid, *, customer_id=None, booking_date=None):
    with app.app_context():
        booking = Booking(
            booking_uid=booking_uid,
            booking_date=booking_date or date.today() + timedelta(days=1),
            customer_id=customer_id,
            customer_name="Cancellation Test",
            customer_phone="9000000000",
            num_people=2,
            amount=Decimal("2500.00"),
            status=BookingStatus.CONFIRMED,
            source=BookingSource.WEBSITE,
        )
        db.session.add(booking)
        db.session.commit()
        return booking.id


def test_customer_can_cancel_own_booking_before_day(
    client, app, google_customer_login
):
    customer_id = google_customer_login("customer-cancel-before-day")
    booking_id = _create_booking(
        app,
        "FP-CANCEL-BEFORE-DAY",
        customer_id=customer_id,
        booking_date=date.today() + timedelta(days=1),
    )

    response = client.post(f"/my/bookings/{booking_id}/cancel")

    assert response.status_code == 302
    with app.app_context():
        booking = db.session.get(Booking, booking_id)
        assert booking.status == BookingStatus.CANCELLED_BY_CUSTOMER
        assert booking.refund_amount == Decimal("1250.00")
        assert booking.refund_status == "pending"


def test_customer_cancel_on_booking_day_zero_refund(
    client, app, google_customer_login
):
    customer_id = google_customer_login("customer-cancel-on-day")
    booking_id = _create_booking(
        app,
        "FP-CANCEL-ON-DAY",
        customer_id=customer_id,
        booking_date=date.today(),
    )

    response = client.post(f"/my/bookings/{booking_id}/cancel")

    assert response.status_code == 302
    with app.app_context():
        booking = db.session.get(Booking, booking_id)
        assert booking.status == BookingStatus.CANCELLED_BY_CUSTOMER
        assert booking.refund_amount == Decimal("0")
        assert booking.refund_status == "none"


def test_customer_cannot_cancel_other_customers_booking(
    client, app, google_customer_login
):
    google_customer_login("cancellation-requester")
    owner_id = google_customer_login("cancellation-booking-owner")
    booking_id = _create_booking(
        app, "FP-CANCEL-NOT-OWNER", customer_id=owner_id
    )

    client.get("/auth/logout")
    google_customer_login("cancellation-requester")
    response = client.post(f"/my/bookings/{booking_id}/cancel")

    assert response.status_code == 403
    with app.app_context():
        assert db.session.get(Booking, booking_id).status == BookingStatus.CONFIRMED


def test_customer_cannot_cancel_already_cancelled(
    client, app, google_customer_login
):
    customer_id = google_customer_login("customer-cancel-already-cancelled")
    booking_id = _create_booking(
        app, "FP-CANCEL-ALREADY-CANCELLED", customer_id=customer_id
    )
    with app.app_context():
        booking = db.session.get(Booking, booking_id)
        booking.status = BookingStatus.CANCELLED_BY_CUSTOMER
        booking.refund_amount = Decimal("1250.00")
        booking.refund_status = "processed"
        db.session.commit()

    response = client.post(
        f"/my/bookings/{booking_id}/cancel", follow_redirects=True
    )

    assert response.status_code == 200
    assert b"This booking is already cancelled." in response.data
    assert b'class="alert alert-warning"' in response.data
    with app.app_context():
        booking = db.session.get(Booking, booking_id)
        assert booking.status == BookingStatus.CANCELLED_BY_CUSTOMER
        assert booking.refund_amount == Decimal("1250.00")
        assert booking.refund_status == "processed"


def test_admin_cancel_gives_100_percent_refund(client, app):
    booking_id = _create_booking(app, "FP-ADMIN-CANCEL-FULL")
    client.post(
        "/auth/staff-login",
        data={"username": "test_owner", "password": "pass123"},
    )

    response = client.post(
        f"/admin/bookings/{booking_id}/cancel",
        data={"reason": "Park maintenance"},
    )

    assert response.status_code == 302
    with app.app_context():
        booking = db.session.get(Booking, booking_id)
        assert booking.status == BookingStatus.CANCELLED_BY_ADMIN
        assert booking.refund_amount == Decimal("2500.00")
        assert booking.refund_status == "pending"


def test_admin_cancel_requires_reason(client, app):
    booking_id = _create_booking(app, "FP-ADMIN-CANCEL-EMPTY-REASON")
    client.post(
        "/auth/staff-login",
        data={"username": "test_owner", "password": "pass123"},
    )

    response = client.post(
        f"/admin/bookings/{booking_id}/cancel",
        data={"reason": "   "},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"A cancellation reason is required." in response.data
    with app.app_context():
        booking = db.session.get(Booking, booking_id)
        assert booking.status == BookingStatus.CONFIRMED
        assert booking.refund_amount == Decimal("0")
        assert booking.refund_status == "none"


@pytest.mark.parametrize("username", ["test_partner", "test_security"])
def test_non_admin_cannot_use_admin_cancel(client, app, username):
    booking_id = _create_booking(app, f"FP-ADMIN-CANCEL-FORBIDDEN-{username}")
    client.post(
        "/auth/staff-login",
        data={"username": username, "password": "pass123"},
    )

    response = client.post(
        f"/admin/bookings/{booking_id}/cancel",
        data={"reason": "Not authorized"},
    )

    assert response.status_code == 403
    with app.app_context():
        assert db.session.get(Booking, booking_id).status == BookingStatus.CONFIRMED
