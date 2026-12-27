# Aangan backend

## Run locally

From this directory, configure `SARVAM_API_KEY` in `.env`, then run:

```powershell
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Run the complete test suite with:

```powershell
.\venv\Scripts\python.exe -m pytest tests -q
```

## Text translation

`POST /api/voice/translate` accepts JSON and uses Sarvam Mayura v1. The input is
limited to 1,000 characters. Mayura supports `bn-IN`, `en-IN`, `gu-IN`, `hi-IN`,
`kn-IN`, `ml-IN`, `mr-IN`, `od-IN`, `pa-IN`, `ta-IN`, and `te-IN`; use `auto` for
automatic source-language detection.

Example request:

```json
{
  "input": "नमस्ते, आप कैसे हैं?",
  "source_language_code": "hi-IN",
  "target_language_code": "en-IN",
  "mode": "modern-colloquial",
  "output_script": null
}
```

Example response:

```json
{
  "request_id": "20241115_12345678-1234-5678-1234-567812345678",
  "translated_text": "Hello, how are you?",
  "source_language_code": "hi-IN",
  "status": "completed"
}
```
