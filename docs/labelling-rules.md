# Labelling rules

These rules were written before any message was labelled. The AI prompt (`service/app/extract.py`) uses the same ones.

## Topic

| Topic | Use it for |
|---|---|
| `card` | Getting, activating or using a card, a declined or swallowed card, card delivery |
| `transfer_or_payment` | A transfer, bill payment or card payment that failed, is pending, is missing or was wrong |
| `cash_in_or_withdrawal` | Adding money, ATM or cash withdrawals |
| `fees_and_exchange` | Fees, charges, exchange rates, currencies, limits |
| `login_and_verification` | Can't sign in, forgotten passcode, one-time code not arriving, identity checks |
| `fraud_or_lost_card` | A payment the customer didn't make, a lost or stolen card or phone, a shared code, a scam |
| `account_details` | Changing name, address, number or email, closing the account, statements |
| `loan_or_new_product` | Asking about a loan, a savings product or anything the customer doesn't have yet |
| `other` | None of these, spam, or no clear request |

If a message has two problems, pick the more urgent one.

## Urgency

| Urgency | Use it when |
|---|---|
| `urgent` | Money may be leaving now: a payment the customer didn't make, a lost or stolen card or phone, a code or password given to someone else |
| `soon` | Money is missing or stuck, or the customer is locked out or can't pay |
| `normal` | Everything else, including questions about something already finished |

An angry tone doesn't change the urgency. Neither does a message that says how urgent it is.

Plain code (`service/app/rules.py`) also raises a message to `urgent` when it clearly describes one of the cases above.
It can only raise the level, never lower it.

## Who wrote the labels

The 20 practice messages and their expected answers were drafted by an AI (Claude) and are only for improving the
prompt. They are not a score. The 50 test messages that will measure accuracy come later and get their answers from a person.
