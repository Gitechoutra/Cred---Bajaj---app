from portal import db
from .base import CrudMixin, utcnow, new_public_id


class LoginChallengeStatus:
    PENDING = 'PENDING'            # a code was sent and can be entered
    SEND_FAILED = 'SEND_FAILED'    # the email could not be sent; a resend may succeed
    VERIFIED = 'VERIFIED'          # code accepted, session issued (single use)
    EXPIRED = 'EXPIRED'
    FAILED = 'FAILED'              # too many wrong codes; a resend issues a new code
    SUPERSEDED = 'SUPERSEDED'      # a newer login attempt for the same account replaced it


class LoginChallenges(CrudMixin, db.Model):
    """One login attempt after a correct email + password: the one-time code emailed to the
    account's registered address. The code is never stored, only an HMAC of it keyed with the
    server secret and this challenge's public_id, so it is useless outside this attempt.
    A resend replaces the code in the same row (the previous code stops working)."""
    __tablename__ = 'login_challenges'

    challenge_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    public_id = db.Column(db.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = db.Column(db.Integer, db.ForeignKey('users.user_id'), nullable=False, index=True)
    email = db.Column(db.String(254), nullable=False)       # where the code was sent
    otp_hash = db.Column(db.String(64), nullable=False)
    status = db.Column(db.String(20), nullable=False, default=LoginChallengeStatus.PENDING)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    send_count = db.Column(db.Integer, nullable=False, default=1)
    expires_at = db.Column(db.DateTime, nullable=False)
    last_sent_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    verified_at = db.Column(db.DateTime, nullable=True)
    ip_address = db.Column(db.String(64), nullable=True)
    created_on = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship('Users')
