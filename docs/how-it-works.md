# How it works

Written to be read in five minutes.

## 1. A message arrives

The customer fills in the form. Before anything is saved, `redact.py` looks for card numbers, PINs, one-time codes and passwords and replaces them with text like `[CODE HIDDEN]`. This is plain code, not AI, so it gives the same result every time.

It hides too much on purpose. If someone writes "they asked for my OTP and I sent 1500", the 1500 disappears too, unless they write "PHP 1500". An approver can live without an amount. A leaked code can empty an account.

The safe text is saved, and n8n is told the message id. n8n never receives the customer's original text. The first design used n8n's own form, but a test found the typed card number inside n8n's database file, so the form moved.

## 2. The AI sorts it

`extract.py` sends the safe text to DeepSeek and asks for JSON with ten fields, such as topic, urgency and transaction reference. The answer must fit a fixed shape. If it doesn't, the code asks once more. If that fails too, the message goes to a person marked "needs manual review".

Two things are not left to the AI:

- Urgency can be raised by plain code. "My card was stolen" is always urgent, whatever the AI says or the customer's text tells it to say.
- A transaction's status comes from a database query. If the AI names a reference that isn't in the message, it is dropped.

## 3. A person decides

n8n sends the approver a Telegram message and waits. If nobody answers, a reminder follows after 30 minutes for urgent messages and 4 hours for the rest. Silence never counts as a yes.

The first answer is final. The database lets the service add an approval but not change or delete one.

## 4. HubSpot gets a ticket

n8n asks the service for the HubSpot fields. The service refuses unless an approval is on record.

Every ticket carries the message id in a field that HubSpot keeps unique. Sending the same ticket twice updates the first one, so a retry can't create a duplicate.

## 5. When something breaks

| What breaks | What happens |
|---|---|
| The AI is down or answers nonsense | The message goes to a person, unsorted |
| Telegram is down | Asked again within 5 minutes of it coming back |
| HubSpot is down | The approval is kept. Retries wait 5, 10, 20 minutes and so on. The approver gets one warning, and the daily check lists it until it is saved |
| n8n is down | The form still works. Messages wait in the database |
| The same form is sent twice in a day | One message, one Telegram question, one ticket |

## Words worth knowing

- **Webhook:** a web address that one program calls to tell another that something happened.
- **Idempotent:** safe to repeat. Doing it twice has the same result as doing it once.
- **Reconciliation:** comparing two systems that should agree, and reporting any difference.
- **Row-level security:** database rules on who can see or change each row.
- **Hash chain:** each log row holds a fingerprint of the row before it, so a changed row no longer fits.
