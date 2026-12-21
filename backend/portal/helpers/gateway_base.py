"""What every payment gateway client shares: the error type, and the words for the state of one payment attempt."""

SUCCESS, PENDING, FAILED = 'SUCCESS', 'PENDING', 'FAILED'
NOT_ATTEMPTED, USER_DROPPED, CANCELLED, VOID = 'NOT_ATTEMPTED', 'USER_DROPPED', 'CANCELLED', 'VOID'
NO_MONEY_TAKEN = (NOT_ATTEMPTED, USER_DROPPED, CANCELLED, VOID)


class GatewayError(Exception):
    """Gateway unreachable or request refused. The message is safe to show to the user."""
