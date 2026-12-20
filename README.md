<p align="center">
  <img src="docs/night-shift.svg" width="100%" alt="StayAssist AI — pixel lettering over a hotel skyline at night">
</p>

<h3 align="center">A warmer welcome. A smarter front desk.</h3>

<p align="center">
  A local voice and chat receptionist for hotels.<br>
  Guests can ask for a room, change dates mid-conversation or request help from staff.
</p>

<p align="center">
  <a href="https://raw.githubusercontent.com/mourya-2007/StayAssist-AI/main/static/promo.mp4"><strong>▶ Watch the demo · 1:10</strong></a> &nbsp; · &nbsp;
  <a href="#quick-start">Quick start</a> &nbsp; · &nbsp;
  <a href="#try-a-conversation">Try a conversation</a> &nbsp; · &nbsp;
  <a href="#under-the-hood">Under the hood</a>
</p>

<p align="center">
  <code>Python 3.11+</code> &nbsp; <code>SQLite</code> &nbsp; <code>Ollama optional</code> &nbsp; <code>English + Hindi</code>
</p>

---

## “Actually, add one more night.”

The guest has already picked a Deluxe room for two. StayAssist keeps the room and guest count, adds a night and updates the quote from **₹12,000 to ₹16,000**.

<p align="center">
  <a href="https://raw.githubusercontent.com/mourya-2007/StayAssist-AI/main/static/promo.mp4"><img src="docs/quote.gif" width="800" alt="Demo animation showing a three-night Deluxe quote changing to four nights"></a>
  <br>
  <sub>From the Palm Hotel walkthrough &nbsp; · &nbsp; <a href="static/promo.vtt">Read the captions</a></sub>
</p>

| When a guest asks… | What happens at the front desk |
| :--- | :--- |
| “What’s included?” | StayAssist checks the hotel’s room rates and complimentary services. |
| “Make that three.” | If the request is ambiguous, it asks whether the guest means people or nights. |
| “Can I book it?” | The guest gets a link to finish booking with the hotel. |
| “Are dogs allowed?” | If the policy is missing, the guest can ask staff. The team sees the request in its local queue. |

## Quick start

The basic demo runs on **Python 3.11+** with the standard library. You can try it without an API key, a phone number or a model download.

```sh
git clone https://github.com/mourya-2007/StayAssist-AI.git
cd StayAssist-AI
python3 app.py --hotel-demo
```

1. Open the private **Admin** link printed in Terminal. On first launch, create a username and a password of at least 12 characters.
2. Choose **Integration → Test connection** to check the sample hotel.
3. Open **Front desk → Receptionist** and select **New guest**.

To see the landing page, open the same server address with the path `/`. The signed-out page offers a sample FAQ. Use the signed-in receptionist for the conversation below.

## Try a conversation

Send these messages one at a time. The sample hotel charges ₹4,000 per night for a Deluxe room.

| Guest | Expected result |
| --- | --- |
| Kal do logon ke liye teen raat Deluxe room chahiye | Tomorrow · 2 guests · 3 nights · **₹12,000** |
| Add one night | 4 nights · **₹16,000** |
| What time is check-in and is breakfast included? | Check-in at 2 PM · breakfast included |
| Ask staff | Check **Admin → Staff** for the follow-up |

For voice input, select **English (India)** or **Hindi** and use **Voice settings → Test voice**. You can also type Hinglish.

> [!NOTE]
> The Palm Hotel is a demo. Quotes do not hold rooms. The hotel handles the reservation, and a staff member must follow up on queued requests.

## Under the hood

The Python app uses rules to track the guest’s request across turns. Optional local Ollama processing helps extract details from free-form messages. The hotel connector supplies availability and rates.

| Explore | Start here |
| --- | --- |
| Conversation context and corrections | [conversation.py](conversation.py) · [dialogue.py](dialogue.py) |
| Sample hotel configuration and data source | [hotel.json](hotel.json) · [connector.py](connector.py) |
| Voice input and playback | [voice.py](voice.py) · [playback.py](playback.py) |
| Staff workspace and guest requests | [Admin interface](static/admin.html) · [services.py](services.py) |

<details>
<summary><strong>Enable local AI with Ollama</strong></summary>

With Ollama installed and running, stop the demo with Ctrl+C and run the following from the project directory.

```sh
ollama pull qwen2.5:3b
STAYASSIST_AI=1 python3 app.py --hotel-demo
```

See [setup notes](START-HERE.txt) for voice options and migration from earlier releases. For a Git clone, use the repository folder in place of the versioned download folder.

</details>

<details>
<summary><strong>Test the app and voice flow</strong></summary>

```sh
python3 -m unittest
node test_handsfree.js
```

The second command uses Node.js to simulate the hands-free voice flow.

</details>

<details>
<summary><strong>Protect guest data and connect a phone line</strong></summary>

Keep Admin on localhost and keep the setup link private. The local database, `hotel.db`, contains account information and plain-text guest records. Use fictional data for testing and keep backups out of Git. The tracked `hotel.json` is for sample settings only.

The local demo makes no phone calls. Follow the [phone setup guide](PHONE-SETUP.md) if you want to connect a separate phone listener. Live calls can incur provider charges.

</details>

---

<p align="center"><sub>StayAssist AI &nbsp; / &nbsp; v5.3.2 &nbsp; · &nbsp; Built by <a href="https://github.com/mourya-2007">@mourya-2007</a></sub></p>
