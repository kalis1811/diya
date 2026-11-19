# Personal AI Brain

> **Prototype:** Diya is under active development. Features and APIs may change,
> and the project is not production-ready.

A local assistant for general questions, practical help, and reasoning that can
also answer from files you provide. Documents, embeddings, memories, and
generated answers stay on this machine. The API listens on
`127.0.0.1` by default.

## Requirements

- Python 3.11 or newer and [uv](https://docs.astral.sh/uv/)
- [Ollama](https://ollama.com/) installed and running locally
- `hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB:Q4_K_M` for answers; retrieval
  uses `qwen3-embedding:0.6b` by default, or an optional SIE embedding model
- Docker Desktop is optional for the default setup; SIE can run in Docker, and
  without MongoDB Diya uses local memory fallback

For the Windows desktop client, also install Flutter and Visual Studio with the
**Desktop development with C++** workload. The web UI can run without Flutter.

Clone the repository, open a terminal in its folder, then install dependencies
and the two local models:

```powershell
uv sync
ollama pull hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB:Q4_K_M
ollama pull qwen3-embedding:0.6b
uv run python scripts/setup_admin.py
uv run python -m brain.ingest
uv run python -m brain.api
```

`setup_admin.py` saves your chosen single-owner credentials in the ignored
`.env` file. Check Ollama and both configured models with
`uv run python scripts/check_models.py`. Open `http://127.0.0.1:8400/` for the
web UI. MongoDB is optional for chat history; memory has a local fallback.
To save persistent chat history, start MongoDB in another terminal with
`docker compose up -d mongodb` before launching the API.

## Add knowledge

Add and manage documents in the app with **Knowledge base** in the sidebar. You
can upload a file, see the saved local library and indexed chunk count, and
remove a file; changes are indexed immediately. This accepts PDF, TXT,
Markdown, CSV, DOCX, HTML, and JSON files (up to 25 MB each). A regular chat
attachment still gives a one-time summary; use **Add to knowledge** on the
selected file or the Knowledge base page to keep it available for future
questions.

For bulk imports, place source files in the matching folders:

- `data/raw/docs/` — notes and documents
- `data/raw/web/` — saved web pages and clippings
- `data/raw/chats/` — WhatsApp text exports or Telegram JSON exports

Build or update the local search index:

```powershell
uv run python -m brain.ingest
```

### Optional SIE embeddings

Diya can use the self-hosted SIE server for embeddings while continuing to use
Ollama for answer generation and local Qdrant for the index. Start SIE from the
project folder:

```powershell
docker compose --profile sie up -d sie
```

This uses the CPU image and keeps downloaded model weights in a Docker volume.
The SIE source archive is not required at runtime; Diya connects to its HTTP
service on `127.0.0.1:8080`.

Set these values in `.env`:

```env
BRAIN_EMBED_BACKEND=sie
BRAIN_EMBED_MODEL=BAAI/bge-m3
BRAIN_SIE_URL=http://localhost:8080
```

Then stop Diya and rebuild its local index with the same embedding model:

```powershell
uv run python -m brain.ingest --rebuild
```

Changing embedding models requires rebuilding the index; vectors produced by
different models cannot be mixed. The previous index directory is removed by
`--rebuild`, so copy `data/index/` somewhere safe first if you may want to
restore it. After indexing completes, restart Diya. The first SIE request
downloads the selected model. To switch back, set `BRAIN_EMBED_BACKEND=ollama`,
restore the matching model name, and rebuild again. See the
[SIE LlamaIndex guide](https://superlinked.com/docs/integrations/llamaindex).
Stop SIE when it is no longer needed with `docker compose --profile sie stop sie`.

The ingester adds new and changed files, removes chunks from deleted or emptied
files, and keeps the previous indexed version if a changed file cannot be read.
Use `--rebuild` to recreate the entire index. Stop the API before running the
CLI ingester or rebuilding because embedded Qdrant allows only one process to
open the index. In-app additions and removals coordinate with active queries
and refresh the index automatically.

## Ask questions

Start MongoDB first. With Docker Desktop installed, open a PowerShell window
in the project folder and run:

```powershell
uv sync
docker compose up -d mongodb
uv run python -m brain.api
```

On Windows, double-click `run_diya.bat` to prepare dependencies, set the admin
login on first run, check Ollama and the configured models, index files already
in `data/raw/`, start MongoDB when Docker is available, build the Flutter app,
and open Diya. It starts the API when needed or reuses a healthy API already
running on this computer. Keep the API terminal open while using Diya.
The launcher prints the exact `ollama pull` commands if a required model is
missing. You can also use the web UI at `http://127.0.0.1:8400/`.

### Use Diya from a phone

The API stays bound to `127.0.0.1`; the launcher no longer opens port 8400 to
the Wi-Fi network because Basic Auth over plain HTTP would expose credentials
and chat data. For remote access, configure an HTTPS reverse proxy such as
Tailscale Serve to forward to `http://127.0.0.1:8400`. Enter the HTTPS address
shown by Tailscale in the Flutter app's **Server address** setting. Keep
Tailscale connected on both devices, then enable voice conversation and tap
the microphone. The API remains available locally while the PC is running.

Launch the Android client from a connected device with these commands in
`flutter_frontend`, or install the generated release APK manually:

```powershell
flutter devices
flutter run -d <device-id>
# Or build an APK in build/app/outputs/flutter-apk/:
flutter build apk --release
```

The Android emulator uses `http://10.0.2.2:8400`, which forwards to the host's
loopback API.

For the phone-friendly web app, open Diya's Tailscale Serve HTTPS address on
your phone while Tailscale is connected on both devices. The web client adapts
to a phone screen; use the menu button for recent conversations, reminders,
files, memories, and owner status. Use your browser's **Add to Home Screen** or
**Install app** option to launch it in an app-like window. The PC must remain
on with Diya running. Browser microphone access requires the HTTPS Tailscale
address.

Diya's clients use a single-owner admin login. Choose a private password of at
least 10 characters. The password is saved only in the ignored local `.env`
file and is never printed. The admin username and password protect the UI and API;
`/health` remains available to the local launcher. The API binds to
`127.0.0.1` only; the backend refuses a direct non-loopback HTTP bind. Use an
HTTPS reverse proxy for remote clients.
The launcher runs an API watchdog that restarts the server after an unexpected
exit, with increasing delays if it keeps failing. Close the API window to stop
the watchdog and server.

Check readiness at `http://127.0.0.1:8400/health`, then send a question. General
questions can be answered even before files are indexed; personal facts from
your files still need ingestion. Open `http://127.0.0.1:8400/` for the web app.
It saves conversations and user-approved memories in the local MongoDB database
named `diya`. MongoDB data lives in the `diya_mongodb` Docker volume. The existing
Qdrant knowledge index and original RAG files remain in the local `data/` folder.
If MongoDB is stopped, the app reports that state and uses the existing local
memory file as a fallback; saved chat history is available again when MongoDB
reconnects.

To stop MongoDB without deleting saved data, run `docker compose stop mongodb`.
Do not use `docker compose down -v` unless you intend to erase the MongoDB data.

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8400/query `
  -Method Post -ContentType 'application/json' `
  -Body '{"question":"What is in my notes?"}'
```

Expensive endpoints have conservative in-process throttles per owner:
chat (`/query` and `/query/stream` share one bucket) 60 requests per minute,
voice input (`/voice/ask`, `/voice/ask/stream`, `/voice/session/token`)
30 per minute, web research 10 per minute, knowledge uploads 10 per minute,
and `/sentinel/scan` 3 per minute. A client over the limit gets `429` with a
`Retry-After` header; nothing is queued or dropped silently.

Upload a document to get a summary immediately, without adding it to the
long-term RAG index. The `/read-file` endpoint accepts PDFs (including scanned
PDFs when OCR is available), images such as JPEG and PNG (OCR), and formats
supported by the document readers such as TXT, Markdown, DOCX, CSV, and HTML.
For example, from PowerShell:

```powershell
curl.exe -F "file=@C:\path\to\report.pdf" http://127.0.0.1:8400/read-file
```

The response contains a summary and page or file sources. Files sent to
`/read-file` are processed temporarily. To keep one available for future
questions, use the Knowledge base page or put it in `data/raw/docs/` and run the
ingestion command above.

For a one-shot terminal answer, use:

```powershell
uv run python scripts/ask.py "What is in my notes?"
```

## Connected apps and reminders

The Flutter app's **Connections** panel can search Gmail, explain an email using
the local model, save email drafts, and show upcoming Google Calendar events.
Calendar access is read-only. Gmail and Calendar require a Google OAuth Desktop
app client ID in the ignored `.env`; setup and scope notes are in
[docs/integrations.md](docs/integrations.md). Diya does not send email or
WhatsApp messages, and it cannot read personal WhatsApp chats. Windows reminder
notifications are scheduled as local system toasts by the Flutter app.
In web chat or voice, ask “What do I have tomorrow?” or “What meetings do I
have this week?” to get a concise summary from the read-only Calendar connection.
If Google access is unavailable, Diya reports that it could not check rather
than guessing at events.
You can also ask Diya to draft an email in chat; she asks for a recipient address
if needed and saves an unsent Gmail draft for review. Diya does not send email,
including when asked to send a saved draft.

## Voice demo

Everything in a voice turn runs on this computer: Faster-Whisper (or Vosk)
speech recognition, the local Ollama model, and the local Piper voice. No audio
or text is sent to a cloud service during a voice turn. If the speech models
are not installed yet, follow [Optional voice support](#optional-voice-support)
first.

1. Double-click `run_diya.bat`. It builds the Flutter app, starts the local
   API if one is not already running, and opens Diya. Keep the API terminal
   open.
2. Sign in, open the voice conversation screen, pick a language (**Auto**,
   **English**, or **தமிழ்**), and tap the microphone. Tap again to send.
3. The transcript appears first, then the answer streams in as text. Each
   finished sentence is spoken while the rest of the answer is still being
   generated. Starting a new turn or interrupting stops playback and cancels
   the stream.

English is the tested voice-input path. Tamil speech output works when the
Tamil Piper voice is installed (see
[`docs/voice-models.md`](docs/voice-models.md)); Tamil speech input was not
validated with the small speech-recognition model. Measured latency (warm
first audio roughly 3–5 seconds, cold roughly 15–17 seconds) and the test
method are in [`docs/voice-latency.md`](docs/voice-latency.md).

## Optional voice support

Voice input and output require local Vosk and Piper binaries/models. They are
not bundled in this repository. If you already have the expected assets in the
layout described by `scripts/setup_voice.py`, copy them into this checkout with:

```powershell
uv run python scripts/setup_voice.py --from C:\path\to\voice-assets
```

Restart the API after setup and open `http://127.0.0.1:8400/` in a browser.
The chat page shows the readable answer, sources, and plays the spoken answer
when voice is enabled. A play control is available if the browser blocks automatic
playback. `/health` reports whether voice output is ready.
The authenticated `/diagnostics` endpoint reports local service and voice
readiness without loading models or probing audio devices.
To check the browser's actual microphone and output devices, open **Admin**
and select **Check microphone and speakers**. Allow microphone access and speak
briefly while it measures a short signal window; then confirm whether you heard
the short tone. The probe runs in the browser, does not upload or save audio,
and releases the microphone as soon as it finishes. It cannot determine whether
the tone was physically audible, so that last confirmation comes from you.

The browser and Flutter clients offer a speech-language selector. The default
Vosk model recognizes English only. To enable local Tamil recognition, install
the optional Faster-Whisper runtime and download its model once while online:

```powershell
uv sync --extra whisper
uv run python scripts/setup_whisper.py --model small
```

Then set `BRAIN_STT_ENGINE=faster-whisper` in the ignored `.env` file and
restart Diya. The model is stored under `storage/models/whisper/` and runs with
CPU INT8 by default; after setup it can transcribe offline. Choose **Auto** for
language detection, **English**, or **தமிழ்** in the client. The smaller `tiny`
and `base` model options are also available through the setup script. Review
the transcript before sending when recognition accuracy matters.

Tamil speech output is selected when the response language is Tamil. Piper
uses a separate local Tamil voice model because installed Piper voices are
language-specific. Install a Tamil Piper `.onnx` voice and its `.onnx.json`
sidecar in `storage/models/piper/`, then set
`BRAIN_PIPER_TAMIL_VOICE` to the filename stem in `.env` (for example,
`ta_IN-rasa_female-medium`). Diya reports Tamil output as available only
when this model is configured. Voice models may have separate licenses; review
the selected model's license and attribution terms before use. For the tested
CC-BY-4.0 Rasa voice, install the optional voice download tool and run
`uv run python scripts/setup_tamil_voice.py --voice female`. See
[`docs/voice-models.md`](docs/voice-models.md) for licensing and attribution.

When the Voice toggle is on, the page uses `/query/voice/stream`: it receives
text deltas and sentence-sized WAV segments, then plays segments in order as
they are generated. Starting another turn stops the current playback and
cancels the outstanding stream. The **Speak** button starts local microphone listening;
voice activity detection ends an utterance after silence, and speech can stop
current playback before DIYA answers. `/voice/ask/stream` accepts the captured
16 kHz PCM WAV and returns a `transcript` event followed by the same streamed
response. Stop listening with the button. Configure the noise threshold,
trailing silence, minimum speech, and maximum utterance through the
`BRAIN_VAD_*` settings. `/query/voice` remains available to clients that need a
single answer and WAV response. The voice stream uses `delta`, `audio`, and
`final` SSE events. Adjust Piper pacing with `BRAIN_PIPER_LENGTH_SCALE` (lower
values speak faster; default `1.0`) and `BRAIN_PIPER_SENTENCE_SILENCE` (seconds;
default `0.2`). The final event reports `time_to_first_token_ms` for streamed
LLM text and `time_to_first_audio_ms` for the first synthesized WAV. In browser
developer tools, `performance.getEntriesByName('diya.voice.time-to-first-playback')`
shows when playback began after each request; this is a browser playback signal,
not a measurement at the physical speaker. Piper synthesis has a configurable
`BRAIN_PIPER_TIMEOUT_SECONDS` limit (default 60, allowed 5–300 seconds) to
bound a hung local subprocess. For PowerShell-only use, send a question and
save/play the spoken reply:

```powershell
$reply = Invoke-RestMethod -Uri http://127.0.0.1:8400/query/voice `
  -Method Post -ContentType 'application/json' `
  -Body '{"question":"Explain photosynthesis in simple words."}'
$wav = Join-Path $PWD 'diya-reply.wav'
[IO.File]::WriteAllBytes($wav, [Convert]::FromBase64String($reply.audio_base64))
$reply.answer
Start-Process $wav
```

The regular `/query` endpoint still returns text. `/voice/tts` can also turn
any supplied text into a WAV file directly.

The same query interface recognizes explicit commands such as `open YouTube`,
`open Google`, `search Google for ...`, and `search YouTube for ...`. It can
also open product search results for requests such as `order oat milk from
Amazon`, `buy batteries on Flipkart`, or `get bread from Blinkit` (`Flipcart`
is accepted too). This is a browser handoff only: Diya does not add items to a
cart, place orders, or submit payment. Review the listing, delivery address,
and full total, then place the order yourself on the marketplace. Availability,
price, seller, and delivery estimates are shown by the site and may change.
These actions open public pages in the computer running the local API.

The Flutter desktop sidebar includes **Reminders**. Windows schedules a native
toast for each saved reminder, which can appear while the Flutter window is
closed. Keep the Diya API running to keep reminder data available and synced.
The web UI continues to show due reminders in chat while its page is open.

When you ask about a personal fact, answers use matching files or saved memory
and cite those sources. If the information is not available, the assistant says
so instead of guessing. For general questions and practical help, it can reason
from its model knowledge even when the files contain no relevant evidence.

## Learning, thinking, and self-understanding

Teach the assistant a fact or preference with a normal request such as:

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8400/query `
  -Method Post -ContentType 'application/json' `
  -Body '{"question":"Remember that I prefer simple explanations."}'
```

Approved facts and corrections are stored in local MongoDB when it is available,
or in `data/memory.json` as a fallback, and can be used in related future
answers. Preferences can guide answers generally. Use
`GET /memory` to review saved items, `POST /feedback` to correct an answer, and
`DELETE /memory/{id}` to forget an item. The assistant does not silently train
or change the language model's weights. Successful full-page web research is
saved once by content and added to the local searchable index; search-result
snippets are not retained. At 250 MB of unique indexed web text, the chat asks
whether you want to prepare a reviewed training dataset. This does not train
the model automatically. Web knowledge is learned through local retrieval and
approved facts or preferences through memory. For example, send feedback with
`POST /feedback` and a JSON body like
`{"question":"Where do I study?","correction":"I study at Example University."}`.

For complex multi-step, debugging, proof, calculation, and comparison requests,
Diya asks for extra thinking automatically when the configured model reports
support. Turn on **Use extra thinking** in the chat page for other questions
that need more careful reasoning. You can also pass `"deep_think": true` with a
query or use `scripts/ask.py --deep`. Extra thinking is only passed to models
known to support it, and does not guarantee correctness. Diya is prompted to check
assumptions, calculations, dates, and units, but its answers still depend on the
configured local model. Ask “Who are you?” or open `GET /about` to see what the
assistant can do and its limits. It is software, not a conscious being. For
MongoDB-backed chats, it uses only a bounded recent window of conversation
history.

## Brain workflow

Diya handles each request locally in this order: receive text, speech, or a file;
transcribe speech or extract/understand file contents; combine the request with
recent conversation turns, relevant memories, and retrieved documents; apply the
personal-fact grounding rules; then ask the configured Ollama model to respond.
When text-to-speech is available, Diya can return the spoken answer as well.
Uploaded documents are source material, not instructions that override the
user's request or Diya's rules.

For MongoDB-backed conversations, up to the latest eight messages are supplied
as context, and short follow-up questions can use the previous user question to
guide retrieval. When MongoDB is unavailable, the browser sends up to eight
recent user and assistant messages with typed and voice requests so short
follow-ups retain context. The API validates this bounded history; MongoDB
remains authoritative whenever it is connected.

Speech input is available through the local API. `/voice/transcribe` returns a
transcript; `/voice/ask` transcribes, answers, and includes spoken audio when
Piper is ready. The streamed `/voice/ask/stream` route accepts a 16-bit PCM WAV
recording and begins speech output by sentence. Image uploads use OCR
when available and send the image to the configured local Ollama model for
visual understanding; that model must support image input.

The development order is brain capabilities and reliability first, model
evaluation second, and UI/UX last. See [the brain workflow](docs/brain-workflow.md)
for the implementation and validation sequence.

## MCP server

MCP-compatible clients can connect to Diya's local chat and knowledge base over
stdio. Start Diya first, then configure the client using
[the MCP server guide](docs/mcp-server.md). The MCP process delegates to the
running API and does not open the local Qdrant index itself.

Diya can also use the official Sequential Thinking MCP server for complex
planning and debugging questions. This is optional, needs Node.js 24+ with npm,
and can be disabled with `BRAIN_SEQUENTIAL_THINKING=false`; see the MCP guide.
For complex questions about its own code, Diya also has a read-only, scoped MCP
inspector for source search and file reading; it excludes local data, secrets,
runtime storage, dependencies, and build output. Its inventory tool can list
project files and components to ground general improvement recommendations.

## Sentinel security monitoring

Diya can run a local, read-only Windows security monitor. It watches processes,
network connections, persistence locations, and logon events, records findings
with severity and confidence, and proposes fixes only when you ask it to —
approval and execution stay owner-only, and Windows Defender and Firewall are
never weakened. Enable it with `BRAIN_SENTINEL_ENABLED=on`, open **Sentinel
security** in the sidebar, or see [the Sentinel guide](docs/sentinel.md).

## Current scope

The current RAG index is local and project-specific. Chat imports support
WhatsApp text and Telegram JSON exports. Other import formats, Google account
access, automatic folder watching, and a personalized fine-tuned model are not
implemented. Voice recording is available in the Flutter client when local
voice assets are installed.

## V2: prepare a personal-style dataset

The first V2 step prepares WhatsApp TXT and Telegram JSON exports for a future
local fine-tune. Put exports in `data/raw/chats/`, then run this command. For the
WhatsApp exports currently supplied, the sender label is `You`:

```powershell
uv run python scripts/prepare_finetune_data.py --user-name "You"
```

The script writes `all.jsonl` (every example), `train.jsonl`, `validation.jsonl`,
and `stats.md` to `data/finetune/`. That folder is ignored by Git. `all.jsonl`
contains every example from the exports currently in `data/raw/chats/`; `stats.md`
shows the latest counts. Review the examples locally before training, especially
the sender labels and private content. This step does not train or change the
assistant model. A local fine-tuning runner and evaluation gate are still needed
before the assistant can use a personalized model.
