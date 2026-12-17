from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.extensions import db
from app.models.booking import Booking, BookingSource, BookingStatus


def _create_booking(app, booking_uid="FP-ADMIN-CANCEL"):
    with app.app_context():
        booking = Booking(
            booking_uid=booking_uid,
            booking_date=date.today() + timedelta(days=5),
            customer_name="Admin Cancellation Test",
            customer_phone="9000000000",
            num_people=2,
            amount=Decimal("2500.00"),
            status=BookingStatus.CONFIRMED,
            source=BookingSource.WEBSITE,
        )
        db.session.add(booking)
        db.session.commit()
        return booking.id


@pytest.mark.parametrize("username", ["test_owner", "test_superadmin"])
def test_admin_booking_cancel_sets_full_refund_and_redirects_to_booking(
    client, app, username, caplog
):
    caplog.set_level("INFO")
    booking_id = _create_booking(app)
    client.post(
        "/auth/staff-login",
        data={"username": username, "password": "pass123"},
    )

    response = client.post(
        f"/admin/bookings/{booking_id}/cancel",
        data={"reason": "Park maintenance"},
    )

    assert response.status_code == 302
    assert response.location.endswith(f"/admin/bookings?q=FP-ADMIN-CANCEL")
    with app.app_context():
        booking = db.session.get(Booking, booking_id)
        assert booking.status == BookingStatus.CANCELLED_BY_ADMIN
        assert booking.cancelled_by_user_id is not None
        assert booking.cancelled_at is not None
        assert booking.cancellation_reason == "Park maintenance"
        assert booking.refund_amount == Decimal("2500.00")
        assert booking.refund_status == "pending"
    assert f"cancelled booking FP-ADMIN-CANCEL (id={booking_id})" in caplog.text


def test_admin_booking_cancel_rejects_blank_reason(client, app):
    booking_id = _create_booking(app, "FP-ADMIN-CANCEL-EMPTY")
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
def test_non_admin_staff_cannot_cancel_booking(client, app, username):
    booking_id = _create_booking(app, f"FP-FORBIDDEN-{username}")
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
