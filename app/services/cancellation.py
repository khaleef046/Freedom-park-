from datetime import datetime
from decimal import Decimal


def customer_cancel_refund(booking, now=None):
    """Return a 50% refund before the booking date, or zero on/after it."""
    now = now or datetime.now()
    amount = booking.amount or Decimal("0")
    if now.date() < booking.booking_date:
        return amount * Decimal("0.5")
    return Decimal("0")


def admin_cancel_refund(booking):
    """Return a full refund for a park-side cancellation."""
    return booking.amount or Decimal("0")
