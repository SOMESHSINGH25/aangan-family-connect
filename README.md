# Aangan (आँगन)

### A little home, wherever you are.

Aangan is a multilingual, voice-first family communication platform designed to bring families closer despite geographical distances and language barriers.

Family members can communicate in their preferred languages through voice messages. Aangan aims to make these conversations accessible through automatic speech recognition, translation, and natural-sounding speech synthesis.

Beyond messaging, the platform aims to help families stay connected through shared moments, AI-generated catch-up summaries, and thoughtful conversation suggestions.

**Built with Sarvam AI | Sarvam Year-End Hackathon 2026**

---

## The Problem

Families often live across different cities, states, and countries. Distance makes everyday communication difficult, while language differences can make conversations between family members less natural.

Existing messaging platforms help people exchange messages, but they do not necessarily solve the language barrier or help family members stay meaningfully involved in each other's everyday lives.

## Our Solution

Aangan aims to recreate the warmth of everyday family interactions through:

- **Voice Bridge:** Send voice messages in your preferred language and let recipients listen in theirs.
- **Family Catch-up:** Get summaries of family conversations and updates you may have missed.
- **Conversation Companion:** Receive thoughtful conversation suggestions to make staying in touch easier.
- **Connection Reminders:** Gentle reminders to reconnect with family members.

The goal is not simply to translate messages, but to make communication across languages feel natural.

---

## Architecture

Aangan follows a modular monolith architecture, with a React frontend, a FastAPI backend, and a relational database.

```mermaid
flowchart TB
    U["Family Members"]
    FE["React + TypeScript Frontend"]
    API["FastAPI Backend"]

    subgraph Frontend["Frontend Application"]
        AUTH_UI["Authentication"]
        FAMILY_UI["Family Management"]
        INVITE_UI["Invitations"]
        CHAT_UI["Conversation Interface"]
        SETTINGS["Settings & Language Preferences"]
    end

    subgraph Backend["Backend Modules"]
        AUTH["Authentication & User Profiles"]
        FAMILY["Families & Memberships"]
        INVITE["Family Invitations"]
        CONVERSATIONS["Conversations & Messages"]
        VOICE["Voice Message Processing"]
        SARVAM["Sarvam Integration Services"]
    end

    DB[("SQLite / PostgreSQL")]
    STORAGE[("Private Audio Storage")]
    AI["Sarvam AI Services"]

    U --> FE
    FE --> Frontend
    FE --> API

    API --> AUTH
    API --> FAMILY
    API --> INVITE
    API --> CONVERSATIONS
    API --> VOICE

    AUTH --> DB
    FAMILY --> DB
    INVITE --> DB
    CONVERSATIONS --> DB
    VOICE --> DB
    VOICE --> STORAGE
    VOICE --> SARVAM
    SARVAM <--> AI

    style CHAT_UI stroke-dasharray: 5 5
```

The conversation interface uses authenticated backend conversations for persistent text and voice messages. Family group conversations and personal one-to-one conversations are supported, with message history maintained in the database.

Voice processing remains an explicit user action and uses the private voice-message APIs.

### Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite |
| UI & Icons | CSS, Lucide React |
| Backend | Python 3.12+, FastAPI |
| Database | SQLite for local development and testing; PostgreSQL planned for production |
| ORM | SQLAlchemy 2.x |
| Migrations | Alembic |
| Authentication | JWT, Argon2id password hashing |
| Speech Recognition | Sarvam Saaras v4 |
| Translation | Sarvam Mayura v1 |
| Text-to-Speech | Sarvam Bulbul v4 Flash |
| API Communication | REST APIs, Fetch API |

---

## Voice Bridge — How It Works

The primary feature of Aangan is multilingual voice communication.

A sender uploads a voice recording in their preferred language. The backend provides processing stages to transcribe the recording, translate its transcript, and generate translated speech for playback.

```mermaid
flowchart TD
    A["Sender uploads voice recording"]
    B["Backend receives audio"]
    C["Store original audio privately"]
    D["Sarvam Saaras v4<br/>Speech Recognition"]
    E["Original transcript"]
    F{"Same source and<br/>target language?"}
    G["Sarvam Mayura v1<br/>Translation"]
    H["Translated text"]
    I["Sarvam Bulbul v4 Flash<br/>Speech Synthesis"]
    J["Translated audio"]
    K["Store generated audio"]
    L["Authorized audio playback"]

    A --> B --> C --> D --> E --> F
    F -->|Yes| H
    F -->|No| G --> H
    H --> I --> J --> K --> L
```

The backend separates voice-message upload, transcription, translation, and audio generation into independent processing stages.

Original audio is stored privately, and processing state is maintained so that failures in later stages do not require the sender to upload the original recording again.

**Current implementation note:** The frontend conversation interface is connected to authenticated family and direct conversations. Voice-message uploads, transcription, recipient-scoped translations, original-audio playback, and translated-audio playback use the backend APIs.

Voice recordings are limited to 30 seconds per message to stay within the synchronous Saaras v4 transcription API limit. The backend validates recording duration and file size before processing.

Production voice audio can use the private Filebase S3-compatible backend by
setting `VOICE_STORAGE_BACKEND=filebase` and supplying the Filebase environment
variables documented in [backend/README.md](backend/README.md). Local
filesystem storage remains the default for development and tests. Existing
database records referencing local files are not automatically migrated to
Filebase.

---

## Project Structure

```text
aangan-family-connect/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── auth.py
│   │   │   ├── conversations.py
│   │   │   ├── families.py
│   │   │   ├── health.py
│   │   │   ├── invitations.py
│   │   │   ├── users.py
│   │   │   ├── voice.py
│   │   │   └── voice_messages.py
│   │   │
│   │   ├── core/
│   │   ├── db/
│   │   ├── middleware/
│   │   ├── models/
│   │   │   └── conversation.py
│   │   ├── schemas/
│   │   │   └── conversation.py
│   │   └── services/
│   │       ├── conversations.py
│   │       └── sarvam/
│   │
│   ├── alembic/
│   │   └── versions/
│   │       └── 0008_create_conversations_and_messages.py
│   ├── tests/
│   ├── requirements.txt
│   ├── alembic.ini
│   └── README.md
│
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── assets/
│   │   ├── components/
│   │   ├── hooks/
│   │   ├── i18n/
│   │   │   └── locales/
│   │   ├── pages/
│   │   ├── services/
│   │   │   ├── conversationService.ts
│   │   │   └── recordingLimits.ts
│   │   ├── App.tsx
│   │   ├── App.css
│   │   ├── index.css
│   │   └── types.ts
│   │
│   ├── tests/
│   ├── package.json
│   └── vite.config.ts
│
├── .gitignore
└── README.md
```

The backend and frontend are maintained as separate application layers. The backend exposes REST APIs, while the frontend handles authentication, family management, invitations, settings, and the conversation interface.

---

## Current Development Status

Aangan is under active development.

| Component | Status |
|---|---|
| Sarvam Saaras speech recognition | Implemented and API-tested |
| Sarvam Mayura translation | Implemented and API-tested |
| Sarvam Bulbul text-to-speech | Implemented and API-tested |
| Backend authentication and registration | Implemented |
| JWT authentication | Implemented |
| User profile management | Implemented |
| Family and membership models | Implemented |
| Family management APIs | Implemented |
| Family member listing and management | Implemented |
| Family invitations | Implemented |
| Invitation inbox, acceptance and decline | Implemented |
| Private voice-message storage | Implemented |
| Voice-message upload APIs | Implemented |
| Voice transcription APIs | Implemented |
| Voice translation APIs | Implemented |
| Translated audio generation and playback APIs | Implemented |
| Original voice recording playback API | Implemented |
| React frontend application | Implemented |
| Authentication frontend integration | Implemented |
| Family management frontend integration | Implemented |
| Invitation frontend integration | Implemented |
| Settings and language preferences interface | Implemented |
| Multilingual interface | 11 Indian language locales included |
| Conversation interface | Backend-connected |
| Persistent text messaging | Implemented |
| Conversation history and message pagination | Implemented |
| Family group chat | Implemented |
| Personal one-to-one chat | Implemented |
| Frontend integration with voice-message APIs | Implemented |
| Original and translated audio playback | Implemented |
| Voice recording duration and file-size validation | Implemented |
| Family Catch-up | Planned |
| Conversation Companion | Planned |
| Connection Reminders | Planned |

---

## Getting Started

### Prerequisites

- Python 3.12+
- Node.js and npm
- Git
- Sarvam AI API key (optional; required for live voice processing)

### 1. Clone the Repository

```bash
git clone https://github.com/SOMESHSINGH25/aangan-family-connect.git
cd aangan-family-connect
```

### 2. Backend Setup

Navigate to the backend:

```bash
cd backend
```

Create and activate a virtual environment:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Configure environment variables using `.env.example` as a reference. Set the required database configuration, JWT secret, and Sarvam API key locally.

Never commit your `.env` file or API keys.

Run database migrations:

```bash
alembic upgrade head
```

Start the development server:

```bash
uvicorn app.main:app --reload
```

Open the interactive API documentation:

```text
http://127.0.0.1:8000/docs
```

Run backend tests:

```bash
python -m pytest tests -q
```

### 3. Frontend Setup

Open a separate terminal and navigate to the frontend:

```bash
cd frontend
```

Install dependencies:

```bash
npm install
```

Configure the backend API URL if necessary by creating a `.env.local` file:

```env
VITE_API_BASE_URL=http://localhost:8000/api
```

Start the frontend development server:

```bash
npm run dev
```

Run the production build:

```bash
npm run build
```

Run lint checks:

```bash
npm run lint
```

### Local two-account conversation test

These commands use a separate local SQLite database and a temporary JWT key in the backend process environment. They do not overwrite `backend/.env` or production settings. Open each PowerShell terminal at the repository root.

#### Start the backend

```powershell
Set-Location .\backend
if (-not (Test-Path .\venv\Scripts\python.exe)) {
    py -3.12 -m venv .\venv
    .\venv\Scripts\python.exe -m pip install -r .\requirements.txt
}
$env:ENVIRONMENT = 'development'
$env:APPLICATION_NAME = 'Aangan'
$env:DATABASE_URL = 'sqlite:///./aangan-integration-test.db'
$env:CORS_ORIGINS = 'http://localhost:5173'
$env:FRONTEND_BASE_URL = 'http://localhost:5173'
$env:VOICE_MESSAGE_STORAGE_DIR = 'private/voice_messages'
$env:SARVAM_TIMEOUT_SECONDS = '60'
$env:MAX_AUDIO_FILE_SIZE_BYTES = '25000000'
$env:JWT_ACCESS_TOKEN_EXPIRE_MINUTES = '15'
$env:JWT_AUDIENCE = 'aangan-api'
$env:INVITATION_EXPIRATION_DAYS = '7'
$secureSarvamKey = Read-Host 'Development-only Sarvam API key (blank to disable provider calls)' -AsSecureString
if ($secureSarvamKey.Length -gt 0) {
    $keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureSarvamKey)
    try {
        $env:SARVAM_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyPointer)
    }
} else {
    $env:SARVAM_API_KEY = ''
}
$jwtBytes = New-Object byte[] 48
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $rng.GetBytes($jwtBytes) } finally { $rng.Dispose() }
$env:JWT_SECRET_KEY = [Convert]::ToBase64String($jwtBytes)
.\venv\Scripts\python.exe -m alembic upgrade head
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The secure prompt prevents the server from falling back to a key in `backend/.env`. Enter only a development key; leave it blank to disable provider calls. Without a key, account, text, conversation, and upload tests still work, but provider-backed processing will not.

#### Start the frontend

In another PowerShell terminal, configure the API URL for that Vite process and start the app:

```powershell
Set-Location .\frontend
$env:VITE_API_BASE_URL = 'http://localhost:8000/api'
npm run dev -- --host localhost --port 5173
```

#### Create two accounts, a family, and an invitation

In a third PowerShell terminal at the repository root, run the following. Both accounts are registered independently; B's invitation is accepted using B's own bearer token. The invitation API does not send email.

```powershell
$ErrorActionPreference = 'Stop'
$api = 'http://localhost:8000/api'
$runId = [guid]::NewGuid().ToString('N')
$password = "Local-Aangan-$runId!"
$emailA = "aangan-a-$runId@example.com"
$emailB = "aangan-b-$runId@example.com"
$emailC = "aangan-outsider-$runId@example.com"

$accountA = Invoke-RestMethod -Method Post -Uri "$api/auth/register" `
    -ContentType 'application/json' `
    -Body (@{
        email = $emailA
        password = $password
        display_name = 'Test Account A'
        preferred_language = 'en-IN'
    } | ConvertTo-Json -Compress)
$accountB = Invoke-RestMethod -Method Post -Uri "$api/auth/register" `
    -ContentType 'application/json' `
    -Body (@{
        email = $emailB
        password = $password
        display_name = 'Test Account B'
        preferred_language = 'hi-IN'
    } | ConvertTo-Json -Compress)
$accountC = Invoke-RestMethod -Method Post -Uri "$api/auth/register" `
    -ContentType 'application/json' `
    -Body (@{
        email = $emailC
        password = $password
        display_name = 'Uninvited Test Account'
        preferred_language = 'en-IN'
    } | ConvertTo-Json -Compress)

$headersA = @{ Authorization = "Bearer $($accountA.access_token)" }
$headersB = @{ Authorization = "Bearer $($accountB.access_token)" }
$family = Invoke-RestMethod -Method Post -Uri "$api/families" `
    -Headers $headersA -ContentType 'application/json' `
    -Body (@{ name = "Aangan Test $runId" } | ConvertTo-Json -Compress)
$invitation = Invoke-RestMethod -Method Post `
    -Uri "$api/families/$($family.id)/invitations" `
    -Headers $headersA -ContentType 'application/json' `
    -Body (@{ email = $emailB; role = 'member' } | ConvertTo-Json -Compress)
$accepted = Invoke-RestMethod -Method Post `
    -Uri "$api/invitations/$($invitation.id)/accept" -Headers $headersB

Write-Host "Account A: $emailA"
Write-Host "Account B: $emailB"
Write-Host "Uninvited account C: $emailC"
Write-Host "Test-only password: $password"
Write-Host "Family: $($family.name) ($($family.id)); B joined: $($accepted.family_id)"
```

The script keeps bearer tokens and the one-time invitation token in PowerShell variables and does not print them. Use the printed test credentials to sign in at `http://localhost:5173` in separate browser profiles (or normal/private windows); separate tabs in the same profile share authentication storage. Keep C out of the family and direct conversation.

#### Conversation test checklist

1. Sign in as A, open **Conversations**, and select the family conversation. Send a text message and record/upload a voice message.
2. Sign in as B in the separate profile, open the same family conversation, and verify both persisted messages. Request transcription, request translation, then generate and play translated audio.
3. In A's session, start a direct conversation with B from the member picker. Send a text message and voice message; verify both in B's direct conversation.
4. As B, request the direct voice message's translation and play its translated audio. Confirm A's direct-message history has no recipient translation. A's direct translation request must be denied (404); sign in as C and confirm C cannot open the direct conversation.

**Playback check:** Use the original-audio control to listen to the uploaded recording, and the translated-audio control to prepare and play the recipient-specific translation. Both controls require an authorized conversation participant.

---

## Design Principles

- **Privacy first:** Family conversations and audio should remain private to authorized family members.
- **Language inclusivity:** Members should communicate in the language they are most comfortable with.
- **Preserve original communication:** Original recordings and transcripts should remain stored privately.
- **Resilient processing:** A failure in translation or speech synthesis should not destroy the original message.
- **Modular development:** Features should remain independently testable and maintainable.
- **Meaningful connection:** Technology should help families communicate more naturally, not add unnecessary complexity.

---

## Vision

Aangan is built around a simple belief:

**No matter how far family members move, their Aangan stays connected.**
