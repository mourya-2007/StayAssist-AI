# StayAssist 5.1 • Incoming calls

## Try it without a number

Stop your old server. Follow START-HERE.txt and run `python3 app.py --hotel-demo`.
Open the Admin link printed in Terminal. Choose **Calls → Start test call**.
This simulator uses typed speech and keypad input. It does not contact Twilio.
Use Front desk → Receptionist for the microphone demo.

1. Press **1** for English (India) or **2** for Hindi.
2. Type “Deluxe tomorrow for two nights for two people” or “कल डीलक्स कमरा दो रात के लिए दो लोग”.
3. Try “Actually three nights” or “तीन रात”. The sample hotel quotes ₹12,000.
4. Press **0** to request a callback. Press **9** on the next turn to save it, or **1** or **2** to decline. Check **Staff** for a SIMULATED ticket. Never dial a simulator number.

The price is a quote. Only the hotel confirms bookings. Web chat can show
the demo link. Telephone callers get a callback option because they have
no chat window. No text messages, outbound calls, transfers or payments.
The phone route uses hotel rules and read-only availability. It skips Ollama,
private guest records and reservation edits. Browser voice settings and
speech interruption detection do not control calls.

## Connect a test number

You need a Twilio account, a dedicated inbound voice number, the owning
account SID and matching Auth Token, and a public HTTPS address. The example
uses ngrok. Check account eligibility, the number's inbound country coverage
and international charges before dialing from India. No Indian number is
included. Use test data and controlled test calls only.

### Terminal 1 • HTTPS

Install and authenticate ngrok following https://ngrok.com/docs/getting-started
and run

```sh
ngrok http 8765
```

Copy the HTTPS origin. Keep this terminal open. Only forward port **8765**.
Never expose the Admin server on 8000 or any of its fallback ports, the
model service or the sample inventory server. Tunneling services may log
requests including transcripts and caller IDs. Disable traffic inspection
and retention where possible. Do not paste tokens into chat or source files.

### Terminal 2 • Local listener

Stop the previous StayAssist process first. Use macOS zsh. Replace the sample
origin, account SID and number with your own. The hidden prompt reads the
Auth Token without including it in your command history.

```zsh
cd ~/Downloads/StayAssist-Phase5.1
export STAYASSIST_PHONE_ORIGIN='https://YOUR-HOST.ngrok-free.app'
export TWILIO_ACCOUNT_SID='AC_REPLACE_WITH_YOUR_ACCOUNT_SID'
export STAYASSIST_PHONE_NUMBER='+REPLACE_WITH_COUNTRY_CODE_AND_DIGITS'
read -rs 'TWILIO_AUTH_TOKEN?Twilio Auth Token: '; echo
export TWILIO_AUTH_TOKEN
python3 app.py --hotel-demo --phone
unset TWILIO_AUTH_TOKEN
```

The displayed phone status means the local port is listening. It cannot
verify your provider settings. Keep the Mac awake. If you change the tunnel
hostname, restart with the new origin and update the number configuration.

### Twilio console

Open Phone Numbers → Manage → Active Numbers and select your test number.
Set **A call comes in** to Webhook, **HTTP POST**, and save the exact URL

```text
https://YOUR-HOST.ngrok-free.app/incoming
```

Use no trailing slash, query parameters, redirects or path prefix. The tunnel
must also forward POST requests to /turn/1, /turn/2 and subsequent turns.
Call the number. Wait for the language prompt, choose 1 or 2 and ask for
room rates. For a confirmed callback request, check Admin → Staff.
Caller ID is unverified. Verify identity independently before disclosing
reservation details. A callback ticket never automatically calls anyone.

To stop, remove the webhook or restore the previous routing, stop both
processes with Control+C and unset any credentials left in your shell.

### Testing with a hotel endpoint

Only for authorized test data, configure STAYASSIST_PMS_URL as documented
in START-HERE.txt and omit --hotel-demo. Launch `python3 app.py --phone`.
Check the local hotel's policies and room names first. The phone service
reads availability and pricing only. It cannot sync bookings or authorize
changes. Do not route production guests to this prototype.

## Privacy, limitations and costs

Twilio and its speech providers process live call audio and text. StayAssist
does not record calls or save full telephone transcripts to chat history.
It keeps call state, including caller ID during active calls, in process
memory. Entries expire after 15 minutes of inactivity and are pruned on
the next request or process exit. Calls stop after three silent responses or
24 turns. Confirmed callback tickets store the unverified number and brief
stay details locally in hotel.db. Restricted caller IDs cannot request a
callback. The demo uses the same staff queue as the local desk.

This is a single-process prototype. Before any public rollout, arrange
provider access controls, traffic limits, reliable hosting, monitoring,
guest notice and consent, retention rules, a staffed fallback and real
end-to-end tests. The emergency message directs guests to seek help.
StayAssist cannot dispatch help. The simulation and browser audio do not
test carrier audio quality or speech recognition over telephone lines.

Local simulator charges from Twilio are zero. The India pricing page lists
international numbers starting at USD 1.15 per month and default Gather
speech recognition at USD 0.02 per use. Five billed recognition uses would
cost USD 0.10 for recognition alone. Add inbound minutes for your actual
number, synthesized speech, tunnel or hosting, taxes and any caller charges.
Check current prices with your provider. No paid services are activated by
extracting this project.

## Troubleshooting

- 403 responses usually mean mismatched origin, token, account SID or called number.
- 400 responses after restarting the app can indicate an expired call. Redial.
- For silent calls check Twilio's request debugger, HTTPS reachability and voice support. Do not share logs containing credentials or customer data.
- For local checks run `python3 -m unittest` and optionally `node test_handsfree.js`.

## Provider references

- https://www.twilio.com/docs/voice/twiml/gather
- https://www.twilio.com/docs/voice/twiml/say/text-speech
- https://www.twilio.com/docs/usage/security
- https://www.twilio.com/en-us/voice/pricing/in
