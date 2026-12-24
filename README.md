# Margaret voice role-play

A care student practises a sensitive conversation, by voice, with Margaret: a
fictional 82-year-old resident with mild memory loss who does not want a shower.
Her trust and mood respond to how the student speaks to her. The session ends
with feedback on communication, consent and dignity. If her trust fell along the
way, the student can go back to the hardest moment and try it again.

Margaret is fictional and AI-voiced. This is a prototype. It is not clinically
validated and has not been reviewed by aged care trainers. See the
[design note](docs/note.md).

## Run it

You need Python 3.11 or later.

Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

macOS or Linux:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Add your Deepgram and Gemini keys to `.env`, and a Groq key if you use it. Then,
on any system:

```sh
uvicorn server.main:app
```

Open <http://localhost:8000>.

For faster replies, set `GROQ_API_KEY` and `FIRST_MODEL_PROVIDER=groq`. Groq then
answers first and Gemini becomes the backup. Groq's free tier allows only 100
requests a day, or about 50 turns.

To run without keys, network calls or cost, set `MOCK=1` in `.env`. Never commit
`.env`.

A key listed in `.env` wins over one set in your system, even if it is left blank
there. Without a `.env` file, the system settings are used. At startup the server
logs which providers are on, but never the keys.

### Limits and access

These protect your provider credit. Set a limit to `0` to turn it off.
`.env.example` explains every setting.

| Setting | Default | What it does |
| --- | --- | --- |
| `SESSIONS_PER_IP_PER_HOUR` | 40 | New sessions from one address. Wrong access codes count too |
| `TURNS_PER_IP_PER_MINUTE` | 60 | Turns from one address |
| `TURNS_PER_SESSION` | 60 | Turns in one session. Feedback still works afterwards |
| `ACCESS_CODE` | blank (off) | Students must enter this to start. Plain letters and numbers |
| `PROXY_HOPS` | 0 | How many of your host's proxies sit in front of the server |

A class on one network usually shares an address, so raise the first two for a
class.

### Compare a patient and a forceful student

This plays the same scenario both ways in the terminal, and prints how Margaret's
trust changes, the time each turn takes and the cost. It uses the real providers
unless `MOCK=1` is set.

```sh
python -m server.demo patient
python -m server.demo forceful
```

### The page on its own

The page has a scripted fake API, so it can be developed without the server:

```sh
python -m http.server 5173 --directory web
```

Open <http://localhost:5173/?fake=1>. You can add these to the address:

| Option | Effect |
| --- | --- |
| `&delay=8000` | Wait this many milliseconds before each reply |
| `&audio=tone` | Send a short hum as `audio_b64`, instead of using browser speech |
| `&audio=broken` | Send audio that cannot be played |
| `&code=tea` | Ask for this access code before starting |
| `&turns=5` | Allow this many turns in a session, retries included |
| `&busy=1` | Refuse new sessions, as if too many had been started |
| `&down=1` | Behave as if the server were offline |

Typing one of these as a message forces that outcome: `!distress`, `!slow`, `!stall`,
`!network`, `!ended`, `!endfail`, `!no_speech`, `!bad_audio`, `!provider_error`,
`!session_paused`, `!session_ended`, `!session_not_found`, `!rate_limited`,
`!turn_limit`, `!expire`. With `!expire`, the session is gone once its feedback has
been sent, so trying a moment again fails.

### Tests

Server tests, in Windows PowerShell. The setting lasts until you close the window
or run `Remove-Item Env:MOCK`:

```powershell
$env:MOCK=1
python -m pytest
```

Server tests, on macOS or Linux:

```sh
MOCK=1 python -m pytest
```

Page tests, on any system with Node 22 or later:

```sh
node --test "web/tests/*.test.mjs"
```

## How it fits together

```mermaid
flowchart LR
  subgraph Browser["Browser (web/)"]
    View["view.js<br/>page and input"] <--> Conv["conversation.js<br/>state machine"]
    Conv --> Rec["recorder.js"]
    Conv --> Play["player.js"]
    Conv <--> Api["api.js"]
  end
  Api <-->|"/api over HTTPS"| Server["FastAPI (server/)<br/>rules, distress check,<br/>sessions in memory"]
  Server <-->|"speech to text,<br/>text to speech"| Deepgram
  Server <-->|"tone, replies,<br/>feedback"| Gemini
  Server <-.->|"backup if<br/>Gemini fails"| Groq
```

- **One state machine** (`web/js/machine.js`) lists every allowed step. Anything
  else is refused, which is what stops double clicks, talking over Margaret and
  late replies.
- **One place for the API** (`web/js/api.js`). The fake API replaces only the
  network call underneath, so both modes run the same code.
- **Words before sound.** Replies and safety messages appear as text at once.
  Audio follows, from the server or, if it sent none, from the browser's voice.
- **Three outside services.** Deepgram turns speech into text and text into
  speech. Gemini reads the student's tone and writes replies and feedback. Groq
  is optional and by default does Gemini's job only when Gemini fails. What
  students say is sent to them, so no real personal details should be used.
- **Provider keys stay on the server.** The browser never sees them.
- **No build step** and no third-party code in the page.

## Try that moment again

The feedback shows one key moment: the turn where Margaret's trust fell the most,
with what was said and the trust before and after. The student can go back to just
before it and take one new turn, by voice or typing. Both attempts are then shown
together, with one sentence comparing them. They can try again or finish.

- The comparison looks at the approach, not at whether Margaret agreed to a wash.
- If her trust never fell, no key moment is shown.
- It is never offered if the session was paused for distress. Distress during a
  retry pauses the role-play in the usual way, and ends the offer.
- Each retry counts towards the turn limits and the session cost.

## What is kept

Nothing is written to disk. A live session is held in the server's memory. When it
ends, its transcript is cleared, except for the key moment and the lines before it,
which a retry needs. If there is no key moment, only the feedback is kept, which may
quote a few of the student's words. The latest retry is also held, until the student
finishes or tries again.

All of this is kept for at most 10 minutes after it was last used, or until the
server restarts. While a retry is open, the usual session time applies.

This covers this server only. The outside services have their own rules for what
they keep.

## Host it

Browsers allow the microphone only over HTTPS or on `localhost`, so a hosted copy
needs HTTPS. Any container host that provides it will do.

1. Create a web service from this repository, using the `Dockerfile`.
2. Set `DEEPGRAM_API_KEY`, `GEMINI_API_KEY` and, if used, `GROQ_API_KEY` as
   secrets in the host's settings, not in the repository or the image.
3. Leave `PORT` to the host. The container listens on it, or on 8000 if unset.
4. Set the number of instances to **exactly one**, with no autoscaling. Sessions
   are in memory, so a second instance would not recognise them.
5. Set the health check path to `/api/health`.
6. Allow requests of at least 75 seconds, for slow provider replies.
7. Set `PROXY_HOPS` to the number of proxies your host puts in front, usually 1.
   At 0, everyone behind the proxy shares one set of limits. Leave it at 0 only if
   there is no proxy, because visitors could otherwise fake their address.
8. Set `ACCESS_CODE`, and give the code only to your students.
9. Open the HTTPS address, allow the microphone and complete one session.

There are no user accounts. Without an access code, anyone with the address can use
your provider credit up to the limits above, so set spending limits with every
provider too.

To try the container locally:

```sh
docker build -t margaret .
docker run --rm -p 8000:8000 --env-file .env margaret
```

## Scaling this up

This is a prototype for one server. In order, the next steps would be:

1. **Trainer review** of the scenario, distress wording and feedback, then a small
   supervised pilot.
2. **Faster replies:** stream Margaret's voice as it is made, and transcribe while the
   student is still speaking. The distress check and the check on her words would
   still finish before she speaks.
3. **More than one server:** move sessions from memory to a shared store with
   automatic expiry, so a restart does not end a session.
4. **Accounts and privacy:** sign-in, consent, retention rules and a privacy review
   before any transcript is stored.
5. **More scenarios,** kept as reviewed data files rather than code.
6. **Automatic quality checks:** a fixed set of conversations scoring distress,
   consent, invented promises, speed and cost before each release.
7. **Monitoring** of failures, slow turns and spending, with no student words in logs.

## Limitations

- Sessions are lost when the server restarts or the page is reloaded. The browser
  asks before leaving a live session, except on the distress screen.
- One recording can last up to a minute. It counts down, then sends by itself.
- One server process only, which suits a demo and not a whole class.
- Distress detection can be wrong either way. If the language model is down, a
  word check stands in for it, and that misses a lot. Keep a trainer within reach.
- Without server audio, the voice depends on what the browser has installed.
- Transcription may struggle with strong accents, quiet speech or noise.
- One scenario, in English.
