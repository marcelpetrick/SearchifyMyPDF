# Monetization options (#8)

Options note, 2026-12-24. No decision is needed now and nothing is implemented:
[`VISION.md`](../VISION.md) rules out accounts, subscriptions, activation and payment
systems for the MVP. This is not legal or tax advice.

**Recommendation: do nothing until the evidence below exists. If it does, start with
voluntary donations, outside the application.**

## Limits that apply to every option

- The code is GPL-3.0-or-later. Selling copies is allowed, but every buyer may pass the
  program and its source on. A licence key or a closed "pro" part does not fit.
- Documents stay local and there is no telemetry. An option that needs either is out.
- OCRmyPDF, Tesseract, Qt and others keep their own licences ([compliance](compliance.md)).
- Money can change the signing options: SignPath Foundation requires a project without
  commercial dual-licensing, and a Microsoft Store *individual* account is for people who
  publish outside their business ([owner decisions](owner-decisions.md)).

## Options

| Option | For | Against | Fit |
| --- | --- | --- | --- |
| Donations (link in README and release notes) | Little work, no change to the program | Small, unpredictable | Good first step |
| Paid download in a store, source stays free | Convenience and automatic updates are worth something | Store fees and rules, support duties, a business account | Later, if store demand shows |
| Paid support or setup for offices | Matches people who process many scans | Costs the maintainer's time, liability | Only on a concrete request |
| Sponsored features (result stays GPL) | Keeps everything open | Needs somebody who asks and pays | Only on a concrete request |
| Closed "pro" edition, licence keys, hosted service, ads | — | Contradicts the GPL bundle, the VISION or the privacy promise | Rejected |

## Evidence that should trigger a decision

Look again when **one** of these is true, using only public or volunteered information:

1. Costs: a yearly bill is due for signing (about 99 USD for Apple, see
   [owner decisions](owner-decisions.md)) and the owner does not want to pay it alone.
2. Demand: ten different people outside the project have filed a test report or an issue,
   **and** a release was downloaded more than 1 000 times (counter on GitHub).
3. A concrete offer: an organisation asks in writing for support, a feature or an invoice.
4. Effort: support takes more than about four hours a month for three months in a row.

The numbers are proposals, not measurements. Before any money is accepted, the owner needs
an answer on tax and trade registration from somebody qualified.
