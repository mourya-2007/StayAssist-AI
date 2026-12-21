# StayAssist hosted demo

Deploy this repository as one Railway container service on the Free plan only.
Use a separate workspace with no paid plan. If free service is unavailable, stop.
Use fictitious data. The sample hotel connector never books or takes payment.

1. Create a service from this repository. Railway uses the Dockerfile and railway.toml. Attach a persistent volume at `/data` before starting the service. If the first deployment starts early, it fails closed until configured.
2. Set `ADMIN_SETUP_KEY` in the private service variables. Use a unique random value of at least 32 characters, e.g. generated locally with `openssl rand -hex 32`. Never send this value in chat or commit it.
3. Generate a Railway domain under Networking. Use the service PORT. Redeploy after the domain and volume are linked. The app reads RAILWAY_PUBLIC_DOMAIN and RAILWAY_VOLUME_MOUNT_PATH automatically. If the host differs, set STAYASSIST_HOST to the exact public hostname without scheme or slash.
4. Open /admin over HTTPS. Enter the setup key with your chosen username and a new password of at least 12 characters. This creates the single administrator. Once sign-in works, remove ADMIN_SETUP_KEY and redeploy. If the database goes missing, setup stays locked.
5. Open /demo in a private window. Try “Room rates”, “Deluxe tomorrow for two people three nights”, “Add one night”, “Yes” and “Room 204 needs towels”. Check the Staff queue in /admin. The authenticated staff workstation is at /desk.

## Runtime boundaries

The public endpoint uses a small in-process nearest-neighbour intent model with word and character features, bilingual dialogue rules and the sample inventory API. It does not run a generative model or call paid APIs. Speech depends on the visitor's browser, installed voices and microphone permission. Browser recognition may send audio to the browser vendor. Phone calls and Mac-only speech tools are disabled in hosting.

One process keeps short-lived guest drafts and staff sessions in RAM. Restarts clear these sessions. The attached SQLite volume persists chat messages, staff requests and admin credentials. Guest text is stored in plain text. Do not use this demonstration for real guest information, emergencies or live operations. Rate limits are process-local. Monitor volume and free usage. The instance may sleep or pause when credits run out.

For development, install requirements-hosted.txt in a virtual environment and run python3 check_hosted.py. Local app.py usage is unchanged.
