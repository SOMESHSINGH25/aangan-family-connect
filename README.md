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

    subgraph Backend["Backend Modules"]
        AUTH["Authentication & User Profiles"]
        FAMILY["Family & Membership"]
        VOICE["Voice Bridge"]
        CATCH["Family Catch-up"]
        COMP["Conversation Companion"]
        REM["Connection Reminders"]
    end

    DB[("PostgreSQL / SQLite")]
    STORAGE[("Private Audio Storage")]
    SARVAM["Sarvam AI Services"]

    U --> FE
    FE --> API
    API --> AUTH
    API --> FAMILY
    API --> VOICE
    API --> CATCH
    API --> COMP
    API --> REM

    AUTH --> DB
    FAMILY --> DB
    VOICE --> DB
    VOICE --> STORAGE
    CATCH --> DB
    COMP --> DB
    REM --> DB

    VOICE <--> SARVAM
    CATCH <--> SARVAM
    COMP <--> SARVAM
```

### Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite |
| Backend | Python, FastAPI |
| Database | PostgreSQL, SQLite for local development |
| ORM | SQLAlchemy 2.x |
| Migrations | Alembic |
| Authentication | JWT, Argon2id password hashing |
| Speech Recognition | Sarvam Saaras |
| Translation | Sarvam Mayura |
| Text-to-Speech | Sarvam Bulbul |
| AI Language Model | Sarvam 105B (planned for selected AI features) |

---

## Voice Bridge — How It Works

The primary feature of Aangan is multilingual voice communication.

A sender records a voice message in their preferred language. Aangan processes the recording and prepares a translated text and audio version for the recipient.

```mermaid
flowchart TD
    A["Sender records voice message"]
    B["Upload audio to Aangan"]
    C["Store original audio"]
    D["Sarvam Saaras<br/>Speech Recognition"]
    E["Original transcript"]
    F{"Same source and<br/>target language?"}
    G["Sarvam Mayura<br/>Translation"]
    H["Translated text"]
    I["Sarvam Bulbul<br/>Speech Synthesis"]
    J["Translated audio"]
    K["Deliver message to recipient"]
    L["Recipient listens and reads"]

    A --> B --> C --> D --> E --> F
    F -->|Yes| H
    F -->|No| G --> H
    H --> I --> J --> K
    J --> L
```

Aangan is designed to preserve the original recording and transcript even when a later processing stage fails. This allows processing to be retried without requiring the sender to record the message again.

---

## Project Structure

```text
aangan-family-connect/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── db/
│   │   ├── models/
│   │   ├── schemas/
│   │   └── services/
│   │
│   ├── alembic/
│   ├── tests/
│   ├── requirements.txt
│   └── README.md
│
├── frontend/                 # Planned
│
├── .gitignore
└── README.md
```

The backend is being developed as independently testable modules. The frontend will integrate with the backend through REST APIs.

---

## Current Development Status

Aangan is under active development.

| Component | Status |
|---|---|
| Sarvam Saaras speech recognition | Implemented and API-tested |
| Sarvam Mayura translation | Implemented and API-tested |
| Sarvam Bulbul text-to-speech | Implemented and API-tested |
| User registration and login | Implemented |
| JWT authentication | Implemented |
| User profile management | Implemented |
| Family and membership database models | Implemented; Phase 2A audit pending |
| Family management APIs | Planned |
| Role-based family authorization | Planned |
| Family invitations | Planned |
| End-to-end voice messaging | Planned |
| Family Catch-up | Planned |
| Conversation Companion | Planned |
| Connection Reminders | Planned |
| React frontend | Planned |

---

## Getting Started

### Backend Setup

Prerequisites:
- Python 3.12+
- Git

Clone the repository:

```bash
git clone https://github.com/SOMESHSINGH25/aangan-family-connect.git
cd aangan-family-connect
```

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

Configure environment variables using the backend `.env.example` as a reference. Add the required database and Sarvam API configuration locally. Never commit your `.env` file or API keys.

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

Run tests:

```bash
python -m pytest tests -q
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

