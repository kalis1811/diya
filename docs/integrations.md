# Gmail and WhatsApp connections

The Flutter client includes a Connections panel. Gmail uses Google's Gmail API
for mailbox search, short local-model email explanations, and draft creation.
Google Calendar can show the next seven days of events in read-only mode.
Personal WhatsApp uses WhatsApp's
click-to-chat link: Diya prepares the text and opens the chat so the owner can
review and send it. Diya cannot read personal WhatsApp chats or send a message
automatically through this personal-account flow.

An optional `BRAIN_WHATSAPP_DEFAULT_PHONE` in the ignored `.env` prefills the
recipient field. Use the full international number, including country code.

## Configure Gmail

1. In Google Cloud Console, create/select a project and enable both the Gmail API
   and Google Calendar API.
2. Configure the OAuth consent screen and add the Google account that will
   connect as a test user while the app is in Testing.
3. Create an OAuth client ID with application type **Desktop app**.
4. Add the client ID to the local, ignored `.env` file:

   ```dotenv
   BRAIN_GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
   ```

5. Keep the default redirect URI `http://127.0.0.1:8400/`, or set
   `BRAIN_GOOGLE_OAUTH_REDIRECT` to the loopback URI matching a custom API port.
   Restart Diya, open **Connections**, and choose **Connect Gmail**. If Gmail
   is already connected, choose **Enable Calendar access** and approve the
   additional read-only scope in Google's consent screen.

Diya requests `gmail.readonly` to search and read messages, `gmail.compose` to
save drafts, and `calendar.readonly` to list upcoming events. Email explanations
are generated locally by the configured Ollama model; email bodies are not
stored in Diya's knowledge base. Google classifies the Gmail scopes as restricted
scopes. Google may show an unverified-app warning until the OAuth project is
verified. A project left in Testing has expiring user authorization (Google
currently states seven days for scopes beyond basic profile), so reconnecting
may be needed during development. These policies are controlled by Google.

OAuth tokens are stored using the operating system credential store, not in the
project's `.env` or `data/` files. Gmail draft creation is the only write action
implemented. Although Google's `gmail.compose` scope also technically permits
sending mail, Diya exposes no send endpoint or send button. Disconnect removes
the saved token from the OS credential store.

## API

All endpoints below require Diya's existing owner authentication except the
Google OAuth redirect to `/`, which is accepted only with a one-time state
created by the local authorization flow.

| Endpoint | Purpose |
| --- | --- |
| `GET /integrations` | Report Gmail, Calendar scope, and WhatsApp handoff state |
| `GET /integrations/gmail/authorize` | Start a PKCE-based Google OAuth flow |
| `GET /integrations/gmail/search?q=...` | Search mail and return sender, subject, date, and snippet |
| `GET /integrations/gmail/messages/{id}/explain` | Read one email and explain it briefly using the local model |
| `POST /integrations/gmail/drafts` | Save a plain-text draft in Gmail |
| `GET /integrations/calendar/events` | List upcoming primary-calendar events (read-only) |
| `DELETE /integrations/gmail` | Remove the saved Gmail token |
| `POST /integrations/whatsapp/link` | Create an official `wa.me` link with prefilled text |
# Current news

Diya can fetch current top headlines from NewsAPI.org. Create a key at
https://newsapi.org/register and put it in the local `.env` file:

```env
BRAIN_NEWS_API_KEY=your_newsapi_key
BRAIN_NEWS_COUNTRY=in
```

The key is sent in the `X-Api-Key` request header and is not committed. Restart
Diya after setting it. Requests such as “What is today's news?” return up to
five live headlines with source, publication time, and article links. If a
country's top-headlines feed has no results, Diya searches the latest articles
about that country. Without a key, Diya asks you to configure one instead of
generating potentially stale headlines.

