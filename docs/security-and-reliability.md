# Security and reliability

What banks are asked to do, what this project does about it, and the test that proves it.

This is a portfolio project. It follows the ideas in these sources. It has not been audited and doesn't claim to meet any rule.

## Controls

| Idea | Where it comes from | What this project does | Proof |
|---|---|---|---|
| Show as little of a card number as possible | PCI DSS 3.4.1 allows at most the first digits (BIN) and last four on screen | Hides the whole number, plus PINs, codes and passwords, before saving, sending or logging | `test_redact.py`, `test_secrets_never_reach_the_ai_or_the_database`, and a search of n8n's files in the full test |
| A person stays responsible for what AI suggests | BSP AI principles [1] | Nothing reaches HubSpot without an approval. The database itself refuses the row | `test_nothing_goes_to_hubspot_without_an_approval` |
| Have a way back when AI misbehaves | BSP AI principles [1] | Bad answers go to a person. `AI_ENABLED=false` turns the AI off and everything else keeps working | `test_bad_ai_answer_goes_to_a_person`, `test_ai_off_switch` |
| Keep records that can be audited | BSP AI principles [1] | Every step is logged with time, tokens, cost and error. Each row is chained to the one before, and the daily check looks for changed or missing rows | `test_changed_audit_log_is_noticed`, `test_deleting_the_newest_log_rows_is_noticed` |
| Plan for severe but plausible failures, including a provider going down | BSP Circular 1203 on operational resilience [2] | The full test switches off HubSpot, the AI, Telegram and n8n one at a time, and checks that no message is lost | `e2e/test_flow.py` |
| Customer text may try to control the AI | OWASP LLM01, prompt injection [3] | The AI has no tools. It can only fill in a fixed form, and plain code can raise the urgency it gives | `test_stolen_card_is_urgent_even_when_the_ai_fails_or_is_tricked` |
| A customer may try to fool the approver | Found by our own review | Text typed by a customer can't add lines or formatting to the Telegram message | `test_customer_cannot_add_lines_to_the_card` |
| Limit what an AI system may do | OWASP LLM06, excessive agency [3] | The AI can't send, save or look up anything | `service/app/ai.py` is the only code that talks to it |
| Limit what an AI system may spend | OWASP LLM10, unbounded consumption [3] | At most 60 new messages an hour, 4,000 characters of each to the AI, one retry | `test_message_limit` |
| Two systems that should agree are compared | Reconciliation, a common bank control | Every morning the last 7 days of HubSpot tickets are matched with approvals, both ways. The result goes to Telegram | `test_daily_check_finds_each_problem` |
| Repeating a request is safe | Common in payment systems | One message per form, one question, one ticket, even when copies arrive at the same moment | `test_same_form_at_the_same_moment`, `test_sending_twice_makes_one_ticket` |
| Each part gets only the access it needs | Least privilege, a common bank control | See the next table | `test_the_app_cannot_change_or_delete_an_approval` |

Fraud rules such as BSP Circular 1213 cover things this project doesn't do, for example watching transactions and blocking suspicious ones. It only marks such messages urgent for a person.

## Who holds what

| Part | Can reach | Can't reach |
|---|---|---|
| Customer form | Saves a message | Everything else |
| Python service | Database (add rows, change a message's status), AI key | HubSpot key, Telegram key. Can't edit or delete approvals, log rows or message text |
| n8n | HubSpot key, Telegram key, message ids, text with secrets hidden | Database, AI key, the customer's original text |
| AI provider | The message text with secrets hidden | The name and email typed in the form, transaction lookups |

Everything listens on `127.0.0.1`, so other computers can't reach it.

## The audit log

Each row's fingerprint is made from its own contents and the previous row's fingerprint. Change or delete a row and the next one no longer fits.

Deleting the newest rows leaves nothing after them to compare with. So each daily check writes down the last row it saw, and every later check looks for all of those rows. The alarm stays on each day until the database owner has looked into it and removed that mark from `audit_marks`. It also looks for messages and approvals that have no log row.

Someone who controls the whole database could still rewrite all of it. That is why the morning report sends the number of entries and the latest fingerprint to Telegram, where the database owner can't edit them. Comparing them is done by eye for now.

## What is missing

- Hiding secrets works on patterns. A code written in an unusual way can slip through. Names, phone numbers and account numbers stay in the text on purpose, because the approver needs them.
- The approval link doesn't prove who tapped it. Anyone who can open the Telegram chat on this PC can approve.
- One person approves. Banks often ask for two on risky actions.
- Messages are kept until someone deletes them. There is no automatic clean-up.
- There is no backup of the local database, and no restore has been tried.
- If the whole PC is off, no alert is sent. A missing 8 AM report is the only sign.
- The data on disk is not encrypted by this project.

## Sources

1. BSP Memorandum M-2026-031, "Governance Principles for Artificial Intelligence (AI) in Financial Services", June 2026. Its principles are voluntary. [Text of the guidance paper](https://newsbytes.ph/wp-content/uploads/2026/07/AI-BSP.pdf)
2. [BSP Circular 1203, Guidelines on Operational Resilience, 2024](https://grantthornton.com.ph/globalassets/_markets_/phl/media/revamp/technical-alerts/pdf-files/bsp-circular-no.-1203.pdf)
3. [OWASP Top 10 for LLM applications, 2025 (summary)](https://www.hackerone.com/blog/owasp-top-10-llms-2025-how-genai-risks-are-evolving)
4. [PCI DSS 4.0.1](https://www.middlebury.edu/sites/default/files/2025-01/PCI-DSS-v4_0_1.pdf)
5. [About BSP Circular 1213](https://ndvlaw.com/how-does-bsp-circular-no-1213-protect-financial-accounts/)
