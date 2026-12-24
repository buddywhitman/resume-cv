# Updating the tracker from a job seeker's email: feasibility

Status, 2026-12-24: the owner chose option C (Gmail API) and it is built (`scraper/gmail_tracker.py`), off until a
Google OAuth client is configured; see "What is built" below. The comparison is the 2026-12-23 proposal. The goal is that when an employer writes "we've
received your application", "please take this assessment" or "we won't be moving forward", the
matching row in the person's tracker moves to that stage without them typing it.

## Verdict

Feasible. Start with a **private forwarding address**, not Gmail access. It needs no Google
review, works with any mail provider, and only ever sees the messages the person chose to send.
Consider the Gmail API later, if people set up forwarding and ask for one click.

## The three ways in

| | A. Forwarding address | B. Gmail add-on | C. Gmail API |
|---|---|---|---|
| How it works | The person adds a Gmail filter that forwards recruiting mail to `<token>@in.guaqai.me` | A side panel; they press "Add to tracker" on an open email | They connect Google; we read matching mail |
| Automatic | Yes, after setup | No, one press per email | Yes |
| Google review | None | Sensitive-scope verification (`gmail.addons.current.message.readonly`) | Restricted-scope verification **and** a yearly security assessment (`gmail.readonly`) |
| Cost | Inbound mail routing (Cloudflare Email Routing is free) | None | Assessment from about US$675 to US$900 a year at the lowest level, list prices of one lab |
| Time to approval | None | About 10 business days (Google's estimate) | About 6 weeks (Google's estimate) plus the assessment |
| What we could see | Only forwarded mail | Only the open email | The whole mailbox |
| Other providers | Outlook, Yahoo, university mail | Gmail only | Gmail only |

Facts behind C:

- Every Gmail scope that reads bodies **or even headers** is restricted, `gmail.metadata` included
  ([Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes),
  [restricted scope list](https://support.google.com/cloud/answer/13464325)).
- Restricted data handled on a server requires an annual CASA assessment by an approved lab
  ([restricted scope verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification)).
- Google's estimates: brand 2 to 3 business days, sensitive 10 business days, restricted 6 weeks
  ([verification FAQ](https://support.google.com/cloud/answer/13463817)).
- Lab prices: [TAC Security](https://tacsecurity.com/google-casa-cloud-application-security-assessment)
  lists US$675 and US$855 for the lower level and US$5,400 for the higher. Google says which level
  applies, so the US$675 figure is a floor, not a quote.
- The [Limited Use rules](https://developers.google.com/terms/api-services-user-data-policy) also
  bind what we could do with the mail: no advertising use, no selling, tight limits on people reading it.

## Recommended design (A)

1. **Address.** Settings, then "Track replies automatically", shows a per-person address with a
   random token. It can be turned off and regenerated.
2. **Setup.** We show the Gmail filter to paste (sender domains of the common applicant-tracking
   systems, and words like "application", "assessment", "interview"). Gmail first sends a
   confirmation code to the new address
   ([forwarding help](https://support.google.com/mail/answer/10957)); we show that code in the app.
3. **Receive.** Cloudflare Email Routing to a Worker, which posts to a signed webhook. Unknown
   tokens are dropped.
4. **Classify**, with rules, no model: sender domain (Greenhouse, Lever, Workday, Ashby,
   SmartRecruiters, iCIMS, SuccessFactors) plus subject and body phrases, giving one of the
   tracker's existing stages (`applied`, `oa`, `phone_screen`, `technical_interview`,
   `behavioral_interview`, `onsite`, `offer`, `rejected`).
5. **Match** to a tracked role by employer, then title. No match means a suggestion to add it.
6. **Apply carefully.** A clear match and a clear phrase move the stage, with an undo. Anything
   less asks "Did Acme invite you to an assessment?" with Yes and No. A stage never moves
   backwards on its own.
7. **Keep little.** Store sender, subject, date and the stage inferred. Discard the body and
   attachments after classifying.

## Before building

- Privacy policy and the DPDP notice must name this processing and Cloudflare's part in it, and
  the person must opt in; forwarded mail holds names and contact details of recruiters.
- Test the classifier on real messages the owner forwards, with the pass mark set before looking:
  a wrong "rejected" is far worse than a missed one.
- Phishing: never make links from forwarded mail clickable in the app.

## When to revisit C

If many people finish forwarding setup, or drop out at the Gmail filter step, one-click Google
connection is worth its yearly assessment. There is little room for a soft launch: in testing
status only listed test users (at most 100) can connect and their access expires after seven days
([audience rules](https://support.google.com/cloud/answer/15549945)), and an unverified published app
is capped at 100 users who see a warning screen
([app states](https://developers.google.com/identity/protocols/oauth2/production-readiness/overview)).

## What is built (2026-12-24)

`gmail_tracker.py`, the card on the tracker screen and the privacy policy section. It uses the existing verified
Google OAuth client through Clerk: connecting asks for one extra permission (`gmail.readonly`) on the person's
Google sign-in, so there is no second client, redirect URI or stored token. It searches only the sender domains of
application systems, reads sender, subject and preview, stores employer, stage and date, applies a stage only when
exactly one tracked role matches and the move is forward, and offers undo. Sync runs when the tracker is opened (at
most every six hours) or on "Check now".

To switch it on (owner):

1. In Google Cloud (the project of the Clerk Google client), enable the Gmail API and add the
   `.../auth/gmail.readonly` scope on the OAuth consent screen.
2. Set `GMAIL_TRACKER=1` on the server.
3. `gmail.readonly` is a restricted scope (not a "sensitive" one): the existing verification does not cover it.
   Until Google verifies it, people see an "unverified app" warning and at most 100 can grant it; public use needs
   restricted-scope verification and the yearly security assessment above.

