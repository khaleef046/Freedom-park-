import json
from datetime import date, timedelta
from decimal import Decimal

from app.extensions import db
from app.models.audit_log import AuditAction, AuditLog
from app.models.booking import Booking, BookingSource, BookingStatus
from app.models.feedback import Complaint, Feedback
from app.models.user import Customer, CustomerIdentity


def _login_owner(client):
    client.post("/auth/staff-login", data={
        "username": "test_owner",
        "password": "pass123",
    })


def test_admin_link_moves_customer_records_without_deleting_rows(
    client, app, google_customer_login
):
    google_customer_id = google_customer_login("legacy-link")
    with app.app_context():
        legacy_customer_id = Customer.query.filter_by(phone="9876543210").one().id
        booking = Booking(
            booking_uid="FP-LINK-BOOKING",
            booking_date=date.today() + timedelta(days=8),
            customer_id=google_customer_id,
            customer_name="Google Test Customer",
            customer_phone="9876543210",
            num_people=2,
            amount=Decimal("2000.00"),
            status=BookingStatus.CONFIRMED,
            source=BookingSource.WEBSITE,
        )
        db.session.add(booking)
        db.session.flush()
        feedback = Feedback(
            customer_id=google_customer_id,
            booking_id=booking.id,
            category="Positive Feedback",
            rating=5,
        )
        complaint = Complaint(
            customer_id=google_customer_id,
            booking_id=booking.id,
            category="Booking Problem",
            message="Test complaint",
        )
        db.session.add_all([feedback, complaint])
        db.session.commit()
        booking_id = booking.id
        feedback_id = feedback.id
        complaint_id = complaint.id
        identity_id = CustomerIdentity.query.filter_by(
            provider_subject="legacy-link"
        ).one().id

    client.get("/auth/logout")
    _login_owner(client)
    response = client.post("/admin/customers/link-google", data={
        "legacy_customer_id": legacy_customer_id,
        "google_customer_id": google_customer_id,
        "manual_verification": "confirmed",
    })

    assert response.status_code == 302
    with app.app_context():
        assert Customer.query.count() == 2
        assert db.session.get(Booking, booking_id).customer_id == legacy_customer_id
        assert db.session.get(Feedback, feedback_id).customer_id == legacy_customer_id
        assert db.session.get(Complaint, complaint_id).customer_id == legacy_customer_id
        identity = db.session.get(CustomerIdentity, identity_id)
        assert identity.customer_id == legacy_customer_id
        source = db.session.get(Customer, google_customer_id)
        assert source is not None
        assert source.is_active is False
        audit = AuditLog.query.filter_by(
            action=AuditAction.CUSTOMER_IDENTITY_LINKED
        ).one()
        details = json.loads(audit.details)
        assert details["legacy_customer_id"] == legacy_customer_id
        assert details["google_customer_id"] == google_customer_id
        assert details["booking_count"] == 1
        assert details["feedback_count"] == 1
        assert details["complaint_count"] == 1

    client.get("/auth/logout")
    google_customer_login("legacy-link")
    with client.session_transaction() as session_state:
        assert session_state["_user_id"] == f"cust_{legacy_customer_id}"


def test_admin_link_requires_manual_confirmation(client, app, google_customer_login):
    google_customer_id = google_customer_login("needs-confirmation")
    with app.app_context():
        legacy_customer_id = Customer.query.filter_by(phone="9876543210").one().id

    client.get("/auth/logout")
    _login_owner(client)
    client.post("/admin/customers/link-google", data={
        "legacy_customer_id": legacy_customer_id,
        "google_customer_id": google_customer_id,
    })

    with app.app_context():
        identity = CustomerIdentity.query.filter_by(
            provider_subject="needs-confirmation"
        ).one()
        assert identity.customer_id == google_customer_id
        assert db.session.get(Customer, google_customer_id).is_active is True
        assert AuditLog.query.filter_by(
            action=AuditAction.CUSTOMER_IDENTITY_LINKED
        ).count() == 0

def test_admin_cannot_link_unverified_google_identity(client, app):
    with app.app_context():
        legacy_customer_id = Customer.query.filter_by(phone="9876543210").one().id
        google_customer = Customer(phone=None, name="Unverified Google Customer")
        google_customer.identities.append(CustomerIdentity(
            provider="google",
            provider_subject="unverified-link",
            email="unverified@example.com",
            email_verified=False,
        ))
        db.session.add(google_customer)
        db.session.commit()
        google_customer_id = google_customer.id

    _login_owner(client)
    response = client.post("/admin/customers/link-google", data={
        "legacy_customer_id": legacy_customer_id,
        "google_customer_id": google_customer_id,
        "manual_verification": "confirmed",
    })

    assert response.status_code == 302
    with app.app_context():
        identity = CustomerIdentity.query.filter_by(
            provider_subject="unverified-link"
        ).one()
        assert identity.customer_id == google_customer_id
        assert db.session.get(Customer, google_customer_id).is_active is True
        assert AuditLog.query.filter_by(
            action=AuditAction.CUSTOMER_IDENTITY_LINKED
        ).count() == 0


def test_non_admin_cannot_link_customer_accounts(client, app, google_customer_login):
    google_customer_id = google_customer_login("forbidden-link")
    with app.app_context():
        legacy_customer_id = Customer.query.filter_by(phone="9876543210").one().id

    client.get("/auth/logout")
    client.post("/auth/staff-login", data={
        "username": "test_partner",
        "password": "pass123",
    })
    response = client.post("/admin/customers/link-google", data={
        "legacy_customer_id": legacy_customer_id,
        "google_customer_id": google_customer_id,
        "manual_verification": "confirmed",
    })

    assert response.status_code == 403
    with app.app_context():
        identity = CustomerIdentity.query.filter_by(
            provider_subject="forbidden-link"
        ).one()
        assert identity.customer_id == google_customer_id