# Shaadi Sorted: submission writeup

**400 guests. Zero drama.**

## The problem

North Indian weddings happen in December and January, outdoors, at night. A coordinator seats about 400 people by hand. Paper charts don't know that the table by the gate is 6°C at 10 PM, that smoke from the angithi drifts towards a guest with asthma, or that two uncles haven't spoken in years. And the chart stops being true the moment a family arrives late.

## Who it's for

Wedding coordinators and the families who do this job themselves. It also has to work for guests who will never install an app, so guests use a link, a QR code on the table, or a kiosk they can talk to in Hindi.

## What we built

1. **A venue that knows the weather.** Tonight's forecast becomes a warmth, noise and smoke score for every table and hour.
2. **Guest lists and rules in the family's own words.** Paste a WhatsApp list. Type "Bunty mama aur Pappu chacha alag, ek dusre ko dikhne bhi na de." The AI proposes rows and rules, and a person confirms them before anything is saved.
3. **A real solver.** OR-Tools places families together, elders where it's warm, and feuding relatives out of each other's sight. It also makes sure nobody sits among strangers. Each seat has a short reason.
4. **A plan that survives the night.** Late guests are asked if they're coming, empty warm seats go to those who need them, and table QR reports turn into the smallest useful fix.
5. **Dadi's kiosk.** One big button. She says "Main Kamla, mera table kahan hai?" and hears "कमला जी, आपका टेबल सात है, डांस फ्लोर के पास." If she adds "bahut thand lag rahi hai", her table is reported as cold.

## Where AWS fits

- **Amazon Bedrock** reads messy Hinglish in four places: guest lists, rules, seat reasons and kiosk questions. Every answer must fit a fixed shape, and our code drops any guest or table that doesn't exist.
- **Amazon Transcribe** and **Amazon Polly** let a guest who doesn't type or read English use the app.
- **AWS Step Functions** runs planning, and waits for a late guest's reply before releasing a seat.
- **DynamoDB** holds everything in one table, and its stream raises comfort alerts.
- **EventBridge Scheduler** sets a timer for each guest's arrival.
- **Lambda, API Gateway, S3, Cognito, Location Service, SES and Amplify** do the rest. There are no servers to manage.

## What's next

- WhatsApp and SMS messages instead of email.
- A phone number Dadi can call, using Amazon Connect.
- A photo of the lawn that becomes the venue plan.
