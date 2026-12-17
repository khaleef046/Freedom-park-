from datetime import date, datetime, timedelta
from decimal import Decimal

from app.extensions import db
from app.models.booking import Booking, BookingSource, BookingStatus


def _create_customer_booking(
    app, customer_id, booking_uid="FP-CANCEL-TEST", booking_date=None
):
    with app.app_context():
        booking = Booking(
            booking_uid=booking_uid,
            booking_date=booking_date or date.today() + timedelta(days=2),
            customer_id=customer_id,
            customer_name="Test Customer",
            customer_phone="9876543210",
            num_people=2,
            amount=Decimal("2000.00"),
            status=BookingStatus.CONFIRMED,
            source=BookingSource.WEBSITE,
        )
        db.session.add(booking)
        db.session.commit()
        return booking.id


def test_customer_cancel_preview_and_post(client, app, google_customer_login):
    customer_id = google_customer_login()
    booking_id = _create_customer_booking(app, customer_id)

    preview = client.get(f"/my/bookings/{booking_id}/cancel")
    assert preview.status_code == 200
    assert b'name="csrf_token"' in preview.data
    assert b"Refund preview" in preview.data
    assert b"8:00 AM" in preview.data
    assert b"Visitors: 2" in preview.data
    assert b"Amount paid:" in preview.data
    assert b"You will receive" in preview.data
    assert b"within 3\xe2\x80\x935 business days" in preview.data
    assert b'maxlength="500"' in preview.data
    assert b"Keep My Booking" in preview.data

    response = client.post(
        f"/my/bookings/{booking_id}/cancel",
        data={"reason": "Schedule changed", "refund_amount": "999999"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Cancelled Bookings" in response.data

    with app.app_context():
        booking = db.session.get(Booking, booking_id)
        assert booking.status == BookingStatus.CANCELLED_BY_CUSTOMER
        assert booking.cancelled_by_user_id == customer_id
        assert booking.cancellation_reason == "Schedule changed"
        assert booking.refund_amount == Decimal("1000.00")
        assert booking.refund_status == "pending"


def test_customer_cancel_rejects_other_customers_booking(
    client, app, google_customer_login
):
    google_customer_login("booking-owner")
    booking_owner_id = google_customer_login("different-customer")
    booking_id = _create_customer_booking(app, booking_owner_id, "FP-CANCEL-OTHER")

    client.get("/auth/logout")
    google_customer_login("booking-owner")
    response = client.get(f"/my/bookings/{booking_id}/cancel")

    assert response.status_code == 403
    with app.app_context():
        assert db.session.get(Booking, booking_id).status == BookingStatus.CONFIRMED


def test_customer_cancel_preview_explains_zero_refund(client, app, google_customer_login):
    customer_id = google_customer_login()
    booking_id = _create_customer_booking(
        app,
        customer_id,
        "FP-CANCEL-NO-REFUND",
        date.today(),
    )

    response = client.get(f"/my/bookings/{booking_id}/cancel")

    assert response.status_code == 200
    assert b"No refund" in response.data
    assert b"within 24 hours of the booking date" in response.data


def test_customer_cancel_rejects_non_confirmed_booking(
    client, app, google_customer_login
):
    customer_id = google_customer_login()
    booking_uid = "FP-CANCEL-REPEAT"
    booking_id = _create_customer_booking(app, customer_id, booking_uid)

    with app.app_context():
        booking = db.session.get(Booking, booking_id)
        booking.status = BookingStatus.CANCELLED_BY_CUSTOMER
        db.session.commit()

    response = client.post(f"/my/bookings/{booking_id}/cancel")
    assert response.status_code == 302
    assert client.get(f"/my/pay/{booking_uid}").status_code == 302
    with app.app_context():
        assert db.session.get(Booking, booking_id).status == BookingStatus.CANCELLED_BY_CUSTOMER


def test_dashboard_cancellation_links_badges_and_sort_order(
    client, app, google_customer_login
):
    customer_id = google_customer_login()
    confirmed_later = _create_customer_booking(
        app, customer_id, "FP-DASH-CONFIRMED-LATER",
        date.today() + timedelta(days=5),
    )
    confirmed_earlier = _create_customer_booking(
        app, customer_id, "FP-DASH-CONFIRMED-EARLIER",
        date.today() + timedelta(days=2),
    )
    cancelled_admin_old = _create_customer_booking(
        app, customer_id, "FP-DASH-ADMIN-OLD",
        date.today() + timedelta(days=3),
    )
    cancelled_customer_new = _create_customer_booking(
        app, customer_id, "FP-DASH-CUSTOMER-NEW",
        date.today() + timedelta(days=4),
    )

    with app.app_context():
        admin_booking = db.session.get(Booking, cancelled_admin_old)
        admin_booking.status = BookingStatus.CANCELLED_BY_ADMIN
        admin_booking.cancelled_at = datetime(2026, 10, 13, 12)
        admin_booking.cancellation_reason = "Park maintenance"
        customer_booking = db.session.get(Booking, cancelled_customer_new)
        customer_booking.status = BookingStatus.CANCELLED_BY_CUSTOMER
        customer_booking.cancelled_at = datetime(2026, 10, 14, 12)
        db.session.commit()

    response = client.get("/my/dashboard")
    assert response.status_code == 200
    page = response.data.decode()
    assert page.index("FP-DASH-CONFIRMED-EARLIER") < page.index("FP-DASH-CONFIRMED-LATER")
    assert page.index("FP-DASH-CUSTOMER-NEW") < page.index("FP-DASH-ADMIN-OLD")
    assert "Cancelled by you" in page
    assert "Cancelled by park" in page
    assert "Park maintenance" in page
    assert f'href="/my/bookings/{confirmed_earlier}/cancel"' in page
