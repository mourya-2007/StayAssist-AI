# StayAssist-AI

A local hotel receptionist for guest enquiries, room quotes and staff requests. The included Palm Hotel demo runs on your computer and uses sample room rates in INR.

## Quick start

Use Python 3.11 or newer. The basic demo uses the Python standard library.

```sh
git clone https://github.com/mourya-2007/StayAssist-AI.git
cd StayAssist-AI
python3 app.py --hotel-demo
```

Open the private admin link printed in Terminal. On first launch, choose a username and a password of at least 12 characters. Keep the setup link private. The homepage uses the same address with the path set to `/`.

1. Choose **Integration → Test connection** in Admin.
2. Open **Front desk → Receptionist** and ask “What room would you recommend for four people for three nights starting tomorrow?”
3. Ask for help from staff and check the queue under **Staff**.

The demo hands booking enquiries to a hotel link. Quotes do not reserve inventory. Staff must follow up on queued requests.

## Optional features

- With Ollama running and a local model installed, start with `STAYASSIST_AI=1 python3 app.py --hotel-demo`.
- See [setup notes](START-HERE.txt) for voice options and migration from a previous release. When using a Git clone, run commands from this repository folder.
- See [phone setup](PHONE-SETUP.md) for the optional phone integration. Live calls can incur provider charges.

## Local data and testing

Keep the admin server on localhost. The app stores account information and hotel records in `hotel.db`. Guest records are stored in plain text. Use fictional data for testing and keep database backups private. The tracked `hotel.json` contains sample configuration only.

Run `python3 -m unittest` for the Python suite and `node test_handsfree.js` for the voice simulation.
