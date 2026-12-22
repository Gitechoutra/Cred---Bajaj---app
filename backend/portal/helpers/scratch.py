"""Scratch cards: earning one on a paid bill, scratching it, expiry and refunds.

The points on a card are drawn here, on the server, when the card is made (with `secrets`), and are
kept from the app until the customer scratches. The points are credited to the reward ledger once,
under `SCRATCH:<transaction>`, so they expire and are taken back on a refund like any other points.
They only ever reduce Kredo's own fee; they are not cash.
"""

import secrets
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from portal import db
from portal.helpers import rewards
from portal.helpers.fees import ALL, fee_category
from portal.models.base import iso, utcnow
from portal.models.scratch import ScratchCampaigns, ScratchCards, ScratchCardStatus as C

PATH = '/dashboard/rewards?tab=cards'


class ScratchError(Exception):
    """Safe to show to the customer."""


def is_live(c, now=None):
    now = now or utcnow()
    return bool(c.is_active and c.starts_at <= now and (c.ends_at is None or c.ends_at > now))


def budget_used(campaign_id):
    return int(db.session.query(func.coalesce(func.sum(ScratchCards.points), 0))
               .filter(ScratchCards.campaign_id == campaign_id, ScratchCards.status.in_(C.HOLDING)).scalar() or 0)


def _draw(c):
    """Points for a new card from campaign `c` (locked), or None when the campaign cannot give a card now."""
    room = None if c.points_budget is None else c.points_budget - budget_used(c.campaign_id)
    if room is not None and room < c.min_points:
        return None                                   # budget spent: no more cards
    if secrets.randbelow(100) >= int(c.win_percent):
        return 0
    top = c.max_points if room is None else min(c.max_points, room)
    return c.min_points + secrets.randbelow(top - c.min_points + 1)


def issue(user_id, txn_ref, amount, bill_code):
    """A paid and delivered bill earns at most one card, from the first campaign it qualifies for.
    Safe to call repeatedly. Returns the new card or None. The caller commits."""
    if not rewards.settings()['enabled'] or ScratchCards.query.filter_by(txn_ref=txn_ref).first():
        return None
    now, amount = utcnow(), Decimal(amount)
    found = (ScratchCampaigns.query
             .filter(ScratchCampaigns.is_active.is_(True), ScratchCampaigns.starts_at <= now,
                     or_(ScratchCampaigns.ends_at.is_(None), ScratchCampaigns.ends_at > now),
                     ScratchCampaigns.fee_category.in_((ALL, fee_category(bill_code))),
                     or_(ScratchCampaigns.min_amount.is_(None), ScratchCampaigns.min_amount <= amount))
             .order_by(ScratchCampaigns.campaign_id).all())
    for c in found:
        c = ScratchCampaigns.query.filter_by(campaign_id=c.campaign_id).with_for_update().one()   # budget and limits, one at a time
        if c.per_user_limit is not None and ScratchCards.query.filter(
                ScratchCards.campaign_id == c.campaign_id, ScratchCards.user_id == user_id,
                ScratchCards.status != C.VOID).count() >= c.per_user_limit:
            continue
        points = _draw(c)
        if points is None:
            continue
        try:
            with db.session.begin_nested():
                card = ScratchCards(campaign_id=c.campaign_id, user_id=user_id, txn_ref=txn_ref, points=points,
                                    expires_at=now + timedelta(days=int(c.card_valid_days)))
                db.session.add(card)
        except IntegrityError:
            return None                               # another call made it first
        from portal.helpers.settlement import notify
        notify(user_id, 'REWARD', f'SCRATCH:{txn_ref}', 'You got a scratch card',
               f'Scratch it by {card.expires_at:%d %b %Y} to see what you won.', PATH)
        return card
    return None


def expire(user_id):
    """Cards not scratched in time. The caller commits."""
    return ScratchCards.query.filter(ScratchCards.user_id == user_id, ScratchCards.status == C.NEW,
                                     ScratchCards.expires_at <= utcnow()).update({'status': C.EXPIRED}, synchronize_session=False)


def scratch(user_id, card_id):
    """Reveal a card and credit its points. Scratching again returns the same result. Raises ScratchError. The caller commits."""
    card = (ScratchCards.query.filter_by(public_id=str(card_id)[:32], user_id=user_id).with_for_update().first())
    if card is None:
        raise ScratchError('Scratch card not found.')
    if card.status == C.SCRATCHED:
        return card
    if card.status == C.NEW and card.expires_at <= utcnow():
        card.status = C.EXPIRED
    if card.status == C.EXPIRED:
        raise ScratchError('This scratch card has expired.')
    if card.status != C.NEW:
        raise ScratchError('This scratch card is no longer valid because the payment was refunded.')
    card.status, card.scratched_at = C.SCRATCHED, utcnow()
    if card.points > 0:
        rewards.post(user_id, 'SCRATCH', card.points, f'SCRATCH:{card.txn_ref}', f'Scratch card: {card.campaign.title}',
                     card.txn_ref, rewards._expiry())
    return card


def refunded(txn_ref):
    """The payment was refunded in full: a card not yet scratched is void. (Points already credited are taken
    back by rewards.refunded.) The caller commits."""
    card = ScratchCards.query.filter_by(txn_ref=txn_ref, status=C.NEW).first()
    if card:
        card.status = C.VOID


def serialize(card):
    shown = card.status == C.SCRATCHED
    return {'id': card.public_id, 'title': card.campaign.title, 'description': card.campaign.description, 'status': card.status,
            'points': card.points if shown else None, 'won': card.points > 0 if shown else None,
            'transaction_id': card.txn_ref, 'expires_at': iso(card.expires_at), 'scratched_at': iso(card.scratched_at),
            'created_at': iso(card.created_at)}
