SMART ENERGY TRACKER — PWA UPDATE

This update makes the existing Flask web app installable as a Progressive Web App (PWA) on supported browsers. It does not turn it into a native APK and it does not change the dashboard layout into the standalone preview mockup.

INSTALL UPDATE
1. Stop the Flask server with Ctrl+C.
2. Back up your project folder.
3. Copy the included app.py and templates/base.html into the matching locations in your existing project, overwriting those two files only.
4. Copy static/manifest.json, static/service-worker.js, and static/pwa/icon-192.png and icon-512.png into the matching static folders. Keep your existing static/css and static/js files.
5. Restart from your project folder:
   .\.venv\Scripts\python.exe app.py
6. Open http://127.0.0.1:5000 and refresh with Ctrl+F5.

INSTALL ON WINDOWS/ANDROID
- On desktop Chrome/Edge, open the local app and look for the Install app icon/menu option in the browser toolbar/menu.
- On Android Chrome, open the app using the computer/server's reachable network address (not 127.0.0.1 on the phone), then use browser menu > Install app / Add to Home screen.
- 127.0.0.1 on a phone means the phone itself. For phone testing, computer and phone must be on the same Wi-Fi, and use the computer's LAN IP. For public use, deploy with HTTPS.

NOTES
- The PWA is still backed by the Flask server. Localhost works for development; phone access requires network configuration.
- Only static assets are cached. Authenticated pages, API responses and user data are not cached for privacy.
- This update does not connect real hardware. Meter readings remain simulated/manual until a real device sends telemetry.
- Do not overwrite .env or instance/energy.db.
