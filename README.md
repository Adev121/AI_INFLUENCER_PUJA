# AI Influencer Studio Pro

A local web application built with HTML, CSS, JavaScript, FastAPI and SQLite.

## Features
- Save multiple influencer profiles in SQLite.
- Load a saved profile from the dropdown and repopulate all form fields.
- Update an existing profile, save as a new profile, list all saved profiles, and delete profiles.
- Store each character's reusable identity base prompt and optional reference image in a separate local folder.
- Download each saved character's `base_prompt.json` from the profile controls.
- Clothing library includes everyday fashion, opaque nightwear, full-coverage bra-inspired lounge sets and non-explicit apparel catalogue options.
- Primary and trim colour pickers.
- Select requested image count (1, 2, 3, 4, 5, 6, 8 or 10).
- Generate structured JSON and a plain-language image prompt.
- Optional local reference image storage. Attach the saved image separately in ChatGPT when generating.
- SQLite database is created automatically as `influencers.db` on first run.

## Requirements
- Python 3.10+
- A modern browser

## Run on Windows
1. Extract the ZIP file.
2. Open Command Prompt or PowerShell in the extracted folder.
3. Create a virtual environment (recommended):

   ```powershell
   py -m venv .venv
   .venv\Scripts\activate
   ```

4. Install packages:

   ```powershell
   pip install -r requirements.txt
   ```

5. Start the application:

   ```powershell
   uvicorn app:app --reload
   ```

6. Open this address in Chrome:

   http://127.0.0.1:8000

The API health endpoint is http://127.0.0.1:8000/api/health

## Database
The app creates `influencers.db` in this project folder. Each character record stores:
- Character name
- All form fields and selected values
- Identity-lock and reference-image preferences
- Outfit colours (including HEX values)
- Image quantity and variation preferences

Each saved character also has a folder under `character_profiles/<character-id>/` containing:
- `base_prompt.json` with the stable identity description used to preserve character consistency.
- An optional `reference.png`, `reference.jpg`, or `reference.webp` image.

Reference images are limited to PNG, JPEG, or WebP files up to 10 MB. They are sent only to this local FastAPI app and remain in the project folder. Deleting a character removes its folder as well as its SQLite record.

The data is local to this machine. After stopping the server, back up `influencers.db` and the complete `character_profiles/` folder together so character records stay paired with their prompts and images.

## Important notes
- This is a local development app. The API currently allows permissive CORS for local testing. Before hosting publicly, restrict CORS, add authentication, validation/rate limits and secure deployment settings.
- A saved reference image is stored locally beside its character's base-prompt file. It is not embedded in generated JSON; attach it separately in ChatGPT when generating.
- The selected number of images is included in the generated prompt. Actual output count depends on the image-generation interface and may need to be requested explicitly in ChatGPT.
- Sleepwear / innerwear-inspired styling is restricted in the prompt to adult, opaque, fully covered, non-explicit catalogue or lounge presentation. It does not request nudity, sheer garments or sexualized poses.
