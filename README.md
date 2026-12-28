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
        VOICE["Voice Message Processing"]
        SARVAM["Sarvam Integration Services"]
    end

    DB[("PostgreSQL / SQLite")]
    STORAGE[("Private Audio Storage")]
    AI["Sarvam AI Services"]

    U --> FE
    FE --> Frontend
    FE --> API

    API --> AUTH
    API --> FAMILY
    API --> INVITE
    API --> VOICE

    AUTH --> DB
    FAMILY --> DB
    INVITE --> DB
    VOICE --> DB
    VOICE --> STORAGE
    VOICE --> SARVAM
    SARVAM <--> AI

    style CHAT_UI stroke-dasharray: 5 5
```

The conversation interface is currently a frontend demonstration and is not yet connected to the backend voice-message APIs for real message delivery.

### Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite |
| UI & Icons | CSS, Lucide React |
| Backend | Python 3.12+, FastAPI |
| Database | PostgreSQL, SQLite for local development and testing |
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

**Current implementation note:** The backend voice-message processing APIs are implemented. Connecting these APIs to the frontend conversation interface and completing real-time recipient/group messaging remain future development work.

---

## Project Structure

```text
aangan-family-connect/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── auth.py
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
│   │   ├── schemas/
│   │   └── services/
│   │       └── sarvam/
│   │
│   ├── alembic/
│   │   └── versions/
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
| React frontend application | Implemented |
| Authentication frontend integration | Implemented |
| Family management frontend integration | Implemented |
| Invitation frontend integration | Implemented |
| Settings and language preferences interface | Implemented |
| Multilingual interface | 11 Indian language locales included |
| Conversation interface | Frontend demonstration |
| Real recipient-to-recipient messaging | Pending |
| Family group chat | Pending |
| Frontend integration with voice-message APIs | Pending |
| Family Catch-up | Planned |
| Conversation Companion | Planned |
| Connection Reminders | Planned |

---

## Getting Started

### Prerequisites

- Python 3.12+
- Node.js and npm
- Git
- Sarvam AI API key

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

---

## Design Principles

- **Privacy first:** Family conversations and audio should remain private to authorized family members.
- **Language inclusivity:** Members should communicate in the language they are most comfortable with.
- **Preserve original communication:** Original recordings and transcripts should remain accessible.
- **Resilient processing:** A failure in translation or speech synthesis should not destroy the original message.
- **Modular development:** Features should remain independently testable and maintainable.
- **Meaningful connection:** Technology should help families communicate more naturally, not add unnecessary complexity.

---

## Vision

Aangan is built around a simple belief:

**No matter how far family members move, their Aangan stays connected.**