# Diya Flutter frontend

This Flutter client connects to the Diya API. It includes owner sign-in, chat,
saved conversations, temporary document reading, a persistent knowledge library,
memory management, and the admin status panel.

## Run on Windows

From the repository root, start the API and Flutter desktop app with
`run_diya.bat`. To run the Flutter client in development, open a terminal in
this folder and run:

```powershell
flutter pub get
flutter run -d windows
```

The backend address defaults to `http://127.0.0.1:8400`. Sign in with the
owner username and password saved in the repository root `.env` file.

## Run on an Android emulator

Keep the backend running on the Windows host, start an Android emulator, then list devices and run the app:

```powershell
flutter devices
flutter run -d <device-id>
```

The Android emulator address defaults to `http://10.0.2.2:8400`, which routes to the Windows host's local backend. For a physical phone live test, start `run_diya.bat` on the laptop and answer **Y** to enable private Wi-Fi access. Enter the printed `http://<laptop-ip>:8400` address in the app's **Server address** field. Keep both devices on the same private Wi-Fi; if Windows Firewall blocks the connection, allow Python on private networks.

The username and password stay in memory for the current app session and are cleared when the app closes or disconnects.

### Voice conversation

In chat, tap the voice conversation icon beside the microphone to enable
hands-free replies. Tap the microphone to record a question; tap it again to
finish. Diya transcribes the recording, sends it automatically, and reads the
answer aloud. Tap the voice conversation icon again to turn this mode off.
Voice input and output must both be ready on the backend. Voice input alone is
also available through the microphone button and inserts the transcript into
the composer for review before sending. Recordings are sent to the configured
Diya backend for transcription; the microphone is not continuously active.

