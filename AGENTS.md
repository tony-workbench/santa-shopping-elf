# Santa's Shopping Elf: house rules

- Secrets live in the 1Password Environment `santa-elf`. Never ask for, write, print, or log secret values.
- Read secrets from environment variables only: `XAI_API_KEY` (or `FAL_KEY`), `FAKESTORE_USERNAME`, `FAKESTORE_PASSWORD`, `CARD_NUMBER`, `CARD_EXPIRY`, `CARD_CVV`, `SHIP_NAME`, `SHIP_ADDRESS`.
- Never create `.env` files or hardcode test values. Tests use made-up stand-ins.
- Never send secrets to the model. Tool results may include only the last 4 card digits and `SHIP_NAME`.
- Run the app with: `op run --environment <environmentID> -- python elf_agent.py "<wish>"`
- Before finishing, run `python -m unittest discover -s tests` and `sh scripts/check_no_secrets.sh`.
