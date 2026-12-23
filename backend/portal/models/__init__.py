"""Importing this package registers every table on portal.database.Base.metadata."""

from .users import Users, UserStatus                          # noqa: F401
from .user_sessions import UserSessions, SessionStatus        # noqa: F401
from .otp_verifications import OTPVerifications               # noqa: F401
from .email_verifications import EmailVerifications           # noqa: F401
from .login_challenges import LoginChallenges                 # noqa: F401
from .trusted_devices import TrustedDevices                 # noqa: F401
from .webauthn_credentials import WebAuthnCredentials         # noqa: F401
from .audit_logs import AuditLogs                             # noqa: F401
from .card_providers import CardProviders                     # noqa: F401
from .linked_cards import LinkedCards                         # noqa: F401
from .card_link_attempts import CardLinkAttempts              # noqa: F401
from .qr_payments import QrPayments                           # noqa: F401
from .card_transfers import BankAccounts, CardTransfers         # noqa: F401
from .password_resets import PasswordResets                    # noqa: F401
from .bill_pay import BillCategories, Billers, SavedBillers, BillPayments   # noqa: F401
from .card_bills import CardBills                                  # noqa: F401
from .reminders import ReminderLogs                                # noqa: F401
from .support import (SupportTickets, TicketMessages, TicketAttachments, TicketEvents, TicketEscalations,   # noqa: F401
                      SlaRules, StaffProfiles, StaffNotifications, PaymentCases, PaymentCaseNotes)
from .tracked_loans import TrackedLoans, TrackedLoanPayments        # noqa: F401
from .platform import (PlatformSettings, FeeRules, FeeBenchmarks, LedgerEntries, Refunds, WebhookEvents,   # noqa: F401
                       ReconciliationRuns, RewardLedger, Offers, OfferRedemptions, ReferralCodes, Referrals,
                       CreditScores, AppNotifications, Broadcasts)
from .autopay import AutopayRules, AutopayRuns                     # noqa: F401
from .scratch import ScratchCampaigns, ScratchCards
from .coin_store import CoinRedemptions                           # noqa: F401
from .upi_favourites import UpiFavourites                       # noqa: F401
