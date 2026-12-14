# Tejo Desk

**AI drafts, a person approves, every number has a source.**

Live site: https://hack.chitswa.com

Tejo Desk helps Tejo Capital, a small investment manager in Lisbon, to answer its clients and check its own work. We built it at Nova AI Night on 14 December 2026. The firm, its people and its clients are invented. The companies its funds hold are real.

## The problem

About 180 private clients share two advisers, and a reply takes about two days. Analysts spend three hours on each earnings note and two hours on every morning briefing. Fund limits and staff trades are checked in Excel, once a month.

## What each person can do

| Role | In Tejo Desk |
|---|---|
| **Client** | Ask about their own portfolio in Portuguese or English, or pass a question to their adviser |
| **Adviser** | See their own clients' messages, most urgent first, then edit and approve a drafted reply |
| **Partner** | The same, for the clients of both advisers |
| **Analyst** | Draft and approve earnings notes, and read the morning briefing |
| **CIO** | The same as the analyst, and check the fund limits |
| **Compliance** | Check fund limits, staff trades, client fees and the security log |

The AI assistant answers simple portfolio questions straight away. It tells the client that it is an AI.

## How it stays safe

- **Logins:** passwords are stored only as salted hashes, and the sign-in cookie cannot be read by scripts.
- **Role checks on the server:** every private request is checked there. Hiding a page in the menu is only for looks.
- **A person approves:** no adviser reply reaches a client until the adviser or partner approves it.
- **Refused tools:** the assistant cannot place orders, show planned trades, or send a report about another client or to an outside email address. Code refuses these, not the AI.
- **Linked security log:** each entry contains a hash of the one before it, so a later change can be found. Compliance can check the whole chain with one button.

## Where the data comes from

- **The case files** in [packs/tejo](packs/tejo): clients, messages, fund holdings and company rules, as of 30 November 2026.
- **[Data by Equibles](https://equibles.com):** share prices, exchange rates, US indexes and earnings calls.

Figures name their file or Equibles source, with a date where there is one. If Equibles has no price, the fund limits page says so and uses the 30 November price.

## Run it

You need Python 3.12. In Git Bash, macOS or Linux:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: source .venv/Scripts/activate
pip install -r requirements.txt
cp .env.example .env
```

Then edit `.env`. It is never committed.

- Choose a password for each account you want to use: `AUTH_PASS_PC001`, `AUTH_PASS_NUNO`, `AUTH_PASS_LUISA`, `AUTH_PASS_MARTA`, `AUTH_PASS_HENRIQUE` or `AUTH_PASS_ANARITA`. An account without one cannot sign in.
- Add `EQUIBLES_API_KEY` for live market data. Without it, the app uses the case files.
- `DEMO_MODE=offline` runs the app without an AI model, using fixed answers and standard drafts.

```bash
python -m uvicorn tejo_desk.server:app --port 8000
```

Open http://localhost:8000. The website is already built. To change it, work in `web/`, then run `npm ci` and `npm run build` there.

## Run the tests

```bash
python -m pytest -q tejo_desk
```

One test, `test_dotenv_real_flags_loaded_and_scrubbed`, needs private values from our own `.env`, so it fails without them.

## Credits

The voice ball in the chat is [codex-voice-orb-study](https://github.com/Aimer779/codex-voice-orb-study) by Aimer779, under the [MIT licence](web/src/vendor/voice-orb/LICENSE).

## Honest limits

- Chats, approvals and the security log are kept in memory. A restart clears them.
- Live fund and portfolio values assume no trades since 30 November 2026.
- The AI can make mistakes. Fixed code calculates the fund limits and compliance checks.
- Nothing here is investment advice, and Tejo Desk cannot place an order.
