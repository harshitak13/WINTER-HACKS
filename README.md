# Shaadi Sorted 🪔

**400 guests. Zero drama.** A seating planner for big Indian winter weddings that keeps working during the wedding.

Built by **Team CTRL_SHE** for WeMakeDevs Winter Hacks 2026 (Dec 17–20), on AWS.

## The problem

A winter wedding on an open lawn in Jaipur seats about 400 people, and the seating chart is made on paper the night before. Then:

- Dadi gets the table by the open gate, where it is 6°C at 10 PM.
- Someone with asthma sits downwind of the angithi.
- Two uncles who don't speak end up face to face.
- The groom's college friend knows nobody at his table.
- Sharma ji's family is late, and nobody knows whether to hold four warm seats.

## What it does

**Before the wedding**

- Draw the venue: gates, open sides, heaters, angithis, stage, DJ, washrooms.
- See the warmth, noise and smoke at every table, hour by hour, from tonight's weather forecast.
- Paste the WhatsApp guest list as it is. AI turns it into clean rows to check.
- Write the rules in Hinglish: "Bunty mama aur Pappu chacha alag, Dadi ko stage ke paas."
- Solve. Families sit together, elders sit warm, feuding relatives can't see each other, and nobody sits alone.
- Every seat comes with a one-line reason.

**During the wedding**

- Late guests are asked whether they are coming. Their seat is kept, or offered to someone waiting.
- A QR code on each table reports "too cold", "too loud" or "need a chair", and the coordinator gets the smallest fix first.
- A late RSVP re-plans the seating and moves as few people as possible.
- Guests share rides home by direction and leaving time, with fog advice.
- **Dadi's voice kiosk:** she taps one button and asks "Mera table kahan hai?" It answers aloud in Hindi. If she says she is cold, it reports her table.

## Where AWS is used

| Service | What it does here |
|---|---|
| Amazon Bedrock | Cleans guest lists, turns Hinglish into seating rules, writes the "why this seat" lines, understands kiosk questions |
| Amazon Transcribe | Hindi speech to text for the kiosk |
| Amazon Polly | The kiosk's Hindi voice (Kajal, neural) |
| AWS Lambda + API Gateway | The whole backend |
| AWS Step Functions | Planning, re-planning, and holding a late guest's seat |
| Amazon DynamoDB | All data in one table; its stream triggers comfort alerts |
| Amazon S3 | Kiosk recordings and answers, deleted after 3 days |
| Amazon EventBridge | "Plan ready" events and a timer for each late guest |
| Amazon Cognito | Coordinator sign-in |
| Amazon Location Service | Finds home areas for ride sharing |
| Amazon SES | Messages to guests |
| AWS Amplify Hosting | The website |

Seating is solved with Google OR-Tools (CP-SAT). Weather comes from [Open-Meteo](https://open-meteo.com/).

## Run it

**Website with sample data, no AWS account needed**

```
cd frontend
npm install
npm run dev
```

Set `VITE_USE_MOCKS=true` in `frontend/.env` (see `frontend/.env.example`).

**Backend tests** (Python 3.12)

```
cd backend
pip install -r requirements-dev.txt -r functions/voice/requirements.txt
python -m pytest -q
```

**Your own AWS copy** (needs the AWS SAM CLI, Docker and a Bedrock model ID)

```
cd backend
sam build --use-container
sam deploy --stack-name kb-<name> --parameter-overrides BedrockModelId=<model id> SesFrom=<verified email>
```

**Sample wedding**

`data/sample_event.json` is a made-up wedding with 400 guests, used by the tests, the mocks and the "Load sample wedding" button. To rebuild it:

```
python data/generate_guests.py
python scripts/sync_ai_assets.py
```

Run `scripts/sync_ai_assets.py` after editing anything in `backend/prompts/` too.

## More

- [API](docs/api.md)
- [Shared contract: data shapes and conventions](docs/handoff/00_SHARED_CONTRACT.md)
- [Submission writeup](docs/writeup.md)

## Team

Rakshitha Badugu · Viksa Mote · Harshita Karnam · Parinitha D

**AI tools used:** Claude Code

**License:** MIT
