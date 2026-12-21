<p align="center">
  <img src="docs/night-shift.svg" width="100%" alt="StayAssist AI — a night at the Palm Hotel">
</p>

<p align="center">
  <a href="https://stayassist-ai-production.up.railway.app/"><img src="docs/live.svg" width="90%" alt="Open StayAssist AI live"></a><br>
  <a href="https://stayassist-ai-production.up.railway.app/"><strong>https://stayassist-ai-production.up.railway.app/</strong></a>
</p>

<p align="center">
  <a href="https://stayassist-ai-production.up.railway.app/sandbox"><strong>Staff dashboard demo · Testing only</strong></a><br>
  Username <code>demo</code> &nbsp; · &nbsp; Password <code>StayAssistDemo</code><br>
  <sub>These credentials work only in the sample dashboard. Refresh to reset the fictional records.</sub><br>
  <a href="https://stayassist-ai-production.up.railway.app/demo">Try the guest receptionist without signing in</a>
</p>

<h3 align="center">One night at the Palm Hotel</h3>
<p align="center">
  A guest adds a night. Room 204 calls about the AC. Who picks up?<br>
  <strong>StayAssist</strong> is a hotel receptionist for voice, chat and staff requests.
</p>

<p align="center">
  <a href="#quick-start"><img src="docs/key-0.svg" width="23%" alt="Quick start"></a>
  <a href="#guest-demo"><img src="docs/key-1.svg" width="23%" alt="Guest demo"></a>
  <a href="#staff-desk"><img src="docs/key-2.svg" width="23%" alt="Staff desk"></a>
  <a href="#architecture"><img src="docs/key-3.svg" width="23%" alt="Architecture"></a>
</p>

<p align="center">
  <a href="https://raw.githubusercontent.com/mourya-2007/StayAssist-AI/main/static/promo.mp4"><strong>▶ Watch the full shift · 1:10</strong></a>
  &nbsp; · &nbsp; <a href="static/promo.vtt">English captions</a>
  &nbsp; · &nbsp; <a href="#developer-guide">Developer guide</a>
</p>

## Quick start

Run the sample hotel with **Python 3.11+**. The basic demo uses the standard library and runs without paid APIs or a model download.

```sh
git clone https://github.com/mourya-2007/StayAssist-AI.git
cd StayAssist-AI
python3 app.py --hotel-demo
```

1. **Sign in.** Open the private Admin link printed in Terminal. On first launch, create a username and a password of at least 12 characters. Keep the setup link private.
2. **Connect the hotel.** In Admin, choose **Integration → Test connection**.
3. **Start the shift.** Open **Front desk → Receptionist → New guest**. Try the conversation below.

<details>
<summary>Which page should I open?</summary>

Use the server address printed in Terminal. The port can change if another app is already running.

| Page | What you can do |
| --- | --- |
| Home · <code>/</code> | Watch the walkthrough and explore the hotel windows. |
| Receptionist · <code>/demo</code> | Sign in for the full conversation. Signed-out visitors see a sample FAQ. |
| Admin · <code>/admin</code> | Check the hotel connection, assign work and review requests. |
| Hotel preview · <code>/hotel-demo</code> | See where the booking link takes a guest. The preview accepts no payments and creates no reservations. |

</details>

## Guest demo

<sub>20:15 &nbsp; / &nbsp; RESERVATIONS &nbsp; / &nbsp; ENGLISH + HINDI</sub>

### “Actually, add one more night.”

<p align="center">
  <a href="https://raw.githubusercontent.com/mourya-2007/StayAssist-AI/main/static/promo.mp4"><img src="docs/quote.gif" width="800" alt="StayAssist updates the Deluxe quote from ₹12,000 to ₹16,000 after a guest adds a night"></a>
</p>

Try switching from Hinglish to English halfway through. Send each line separately.

| You say | Watch for |
| --- | --- |
| Kal do logon ke liye teen raat Deluxe room chahiye | Tomorrow · 2 guests · 3 nights · **₹12,000** |
| Add one night | Same guests, same room · 4 nights · **₹16,000** |
| What time is check-in and is breakfast included? | Check-in at 2 PM. Breakfast is included. |
| Make that three | StayAssist asks whether you mean guests or nights. |
| Nights | The quote returns to **₹12,000**. |

**Ready to book?** Choose **Send booking link** when offered. The hotel handles the reservation. A quote leaves inventory unchanged.

<details>
<summary><strong>🎙 Try interrupting a spoken reply</strong></summary>

Use headphones. Select **English (India)** or **Hindi**, then **Voice settings → Test voice**. If speech input needs a language pack or Whisper model, see the [voice setup notes](START-HERE.txt).

Enable **Speak over replies** before starting voice mode. Ask for a Deluxe room for two nights. While the reply is playing, say “Actually, make that three nights.” If your device cannot listen during playback, use **Interrupt & speak**.

| Action | English | Hindi |
| --- | --- | --- |
| Hear the last answer | Repeat | दोहराओ |
| Stop listening | End voice | कॉल बंद करो |

</details>

<details>
<summary><strong>🛎 Check the Palm Hotel rate card</strong></summary>

| Room | Guests per room | Sample nightly rate |
| --- | ---: | ---: |
| Standard | 2 | ₹2,500 |
| Deluxe | 3 | ₹4,000 |
| Suite | 4 | ₹6,500 |

Check-in is at 2 PM and checkout is at 11 AM. The [sample hotel](hotel.json) includes breakfast, Wi-Fi, parking and pool access.

</details>

## Staff desk

<sub>23:40 &nbsp; / &nbsp; ROOM 204 &nbsp; / &nbsp; MAINTENANCE</sub>

### “My AC isn’t working and I’ve complained twice.”

Start a **New guest** and send that message. When StayAssist asks for the room number, answer **“two oh four.”** Here’s the first ticket in an empty demo queue.

<img src="docs/ticket.svg" width="100%" alt="Sample ticket 01 for room 204. Repeat AC complaint. High priority, Maintenance, pending with no ETA.">

**Now ask “When will someone come?”** StayAssist says that staff haven’t provided an arrival time yet. Try the other side of the exchange.

1. In **Admin → Staff**, open the maintenance request and assign a team member.
2. Set the status to **In progress**, enter an ETA and save a short update.
3. Return to the guest conversation and ask **“Any update?”** The reply should reflect what the team entered.

[See the automated test for this conversation →](test_services.py)

<details>
<summary><strong>☎ Run a simulated call without dialling a number</strong></summary>

Open **Admin → Calls → Start test call**. Press **1**, type “Deluxe tomorrow for two nights for two people”, then “Actually three nights”. Press **0** followed by **9** to add a simulated callback to the staff queue.

This test uses text and keypad input. Live phone calls require [separate setup](PHONE-SETUP.md) and can incur provider charges.

</details>

## Architecture

<sub>00:05 &nbsp; / &nbsp; BEHIND THE DESK</sub>

<img src="docs/routing.svg" width="100%" alt="Text and voice reach the receptionist. Rules and optional Ollama extraction help the app query the hotel connector, route staff requests and store records in SQLite.">

The receptionist keeps track of the current enquiry between turns. Optional Ollama processing helps extract details from natural speech or text. The hotel connector supplies availability and prices. Staff enter service updates themselves.

| Follow a request | Read the source |
| --- | --- |
| Capture speech and play a reply | [Voice input](voice.py) · [Playback](playback.py) |
| Interpret a correction | [Conversation](conversation.py) · [Dialogue](dialogue.py) |
| Check availability and offer a link | [Hotel connector](connector.py) · [Demo configuration](hotel.json) |
| Route a problem and track its status | [Service rules](services.py) · [Admin workspace](static/admin.html) |
| Trace a request through the server | [Python entry point](app.py) · [Admin sessions](management.py) |

## Developer guide

<details>
<summary><strong>01 &nbsp; / &nbsp; Enable local AI</strong></summary>

With Ollama installed and running, stop the server with Ctrl+C and run these commands from the repository folder.

```sh
ollama pull qwen2.5:3b
STAYASSIST_AI=1 python3 app.py --hotel-demo
```

The phone listener uses the local rules independently of Ollama. Review the extracted details before relying on a quote.

</details>

<details>
<summary><strong>02 &nbsp; / &nbsp; Run the checks</strong></summary>

Run the full Python suite, or focus on the room 204 conversation.

```sh
python3 -m unittest
python3 -m unittest test_services.Services.test_ac
```

With Node.js installed, you can also simulate hands-free voice interactions.

```sh
node test_handsfree.js
```

</details>

<details>
<summary><strong>03 &nbsp; / &nbsp; Move from a previous release</strong></summary>

Stop both servers. Back up the original folder before copying your existing hotel.db into a fresh clone. Avoid overwriting a database that already contains records. Bring across any local speech model and review your customized hotel settings. See the [migration notes](START-HERE.txt) for details.

</details>

> [!IMPORTANT]
> Use fictional guest details. The local database stores guest records in plain text. Keep Admin on localhost, keep backups private and check changes to the tracked hotel.json before committing. The staff queue requires human follow-up and cannot dispatch emergency help.

<img src="docs/sunrise.svg" width="100%" alt="Sunrise over the Palm Hotel">

<p align="center">
  <strong>End of shift.</strong> &nbsp; <a href="#quick-start">Start another →</a><br>
  <sub>StayAssist AI &nbsp; · &nbsp; v5.3.2 &nbsp; · &nbsp; Built by <a href="https://github.com/mourya-2007">@mourya-2007</a></sub>
</p>
