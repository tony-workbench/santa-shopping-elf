# Santa's Shopping Elf

An AI shopping elf for [Santa's Agenthon](https://docs.google.com/document/d/e/2PACX-1vSZ033TXrCBtTSlr8IgLDaoJTUE_FCMiTqwExvAOpUzChT69avLn3xDOuyMB84Huzml2mfPhhiqcsUw/pub), the 1Password and Grok developer hackathon. It hears one Christmas wish, finds a present in the [Fake Store API](https://fakestoreapi.com), and places a test order. Neither the coding agent nor the elf's model ever sees a password, card number or address.

```bash
op run --environment <environmentID> -- python elf_agent.py "A cozy jacket for my brother, under $60"
```

```text
🔐 Secrets loaded from 1Password...
🔎 Searching the workshop for 'jacket'...
🛒 Buying product 3 with details from 1Password...
🎁 Ho ho ho! Order 11: Mens Cotton Jacket, $55.99, paid with the test card's last 4 digits,
   shipping to the name saved in 1Password. Test order. No charge, nothing ships.
🔒 Secret values sent to Grok: 0
```

Grok's wording and pick vary from run to run. Fake Store returns order 11 for every cart.

## How it works

1. The API key, store login, test card and address live in a 1Password Environment called `santa-elf`.
2. `op run` hands them to the elf as environment variables for that one run. Nothing is written to disk.
3. Grok (`grok-4.7`, through the xAI API or fal.ai) gets two tools: `search_gifts` and `buy_present`. It picks the present.
4. `buy_present` logs in to the store and places the order inside Python. Only a masked result goes back to Grok.

| Secret | Variable | Does any AI see it? |
|---|---|---|
| xAI API key, or a fal.ai key | `XAI_API_KEY` or `FAL_KEY` | No |
| Fake Store login | `FAKESTORE_USERNAME`, `FAKESTORE_PASSWORD` | No |
| Test credit card | `CARD_NUMBER`, `CARD_EXPIRY`, `CARD_CVV` | Only the last 4 digits |
| Shipping details | `SHIP_NAME`, `SHIP_ADDRESS` | Only the name |

The elf buys at most one present per wish. Odd tool arguments, a wrong store login, a store outage or an xAI error come back as a plain message instead of a crash, and an order the store did not confirm is never sent again. At the end it counts how many secret values of 5 or more characters appear in the whole conversation with Grok, and the ledger row carries the same count.

## Set up

You need a 1Password account with the app, 1Password CLI 2.41.0 or later (Settings > Developer > Integrate with 1Password CLI turned on), Python 3.10 or later, and an xAI API key with credits. New xAI accounts start with no API credits; if you have fal.ai credits instead, store a `FAL_KEY` and the elf reaches the same `x-ai/grok-4.7` model through fal's OpenAI-compatible OpenRouter route. When both keys are set, the xAI key is used.

1. In the 1Password app, go to Developer > View Environments > New environment and name it `santa-elf`.
2. Add the variables from the table above. Use the test values from the [starter doc](https://docs.google.com/document/d/e/2PACX-1vSZ033TXrCBtTSlr8IgLDaoJTUE_FCMiTqwExvAOpUzChT69avLn3xDOuyMB84Huzml2mfPhhiqcsUw/pub): Fake Store's public sample shopper, a published test card and a made-up address. Paste your real xAI (or fal) key straight into 1Password.
3. Select Manage environment > Copy environment ID.
4. Install and run:

```bash
git clone https://github.com/tony-workbench/santa-shopping-elf && cd santa-shopping-elf
pip install -r requirements.txt
op run --environment <environmentID> -- python elf_agent.py "Something sparkly for my mom, under $20"
```

Set `ELF_MODEL` to try another model on the same route. `python elf_agent.py --help` prints the command.

### Optional: update Santa's Gift Ledger

Add `ENGINEER_NAME` (spelled as on your ledger row), optionally `ELF_NAME` (otherwise Grok makes one up), and `LEDGER_URL` (shared by the event team through 1Password) to the Environment. The elf then sets your row to Building when it starts, and to Completed with the gift, price, Grok's reason and the leak count after the order goes through.

## Check that nobody saw the secrets

```bash
python -m unittest discover -s tests   # offline: scripted Grok, stubbed store
sh scripts/check_no_secrets.sh          # no event test card, store password or xAI key in the repo
python elf_agent.py "test"              # without op run the elf stops and asks for it
```

The tests play a full wish through a scripted stand-in for Grok and check every message sent to the model, the printed output and the ledger rows for secret values. They also cover odd tool arguments, a store outage, an xAI error and the choice between the xAI and fal routes. GitHub Actions runs all three checks on Python 3.10 and 3.13.

`AGENTS.md` holds the house rules for Grok Build or Cursor, so a coding agent working in this folder keeps secrets out of the code.

## License

[MIT](LICENSE)
