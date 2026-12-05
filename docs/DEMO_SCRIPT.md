# Ellanga demo: 3-minute video script

Record at 1440×900 in Chrome, light mode, English UI, on the live Cloud Run URL. Open each page once beforehand so
Gemini answers are cached and instant. The numbers below come from `evals/report.json`; if the data changes, re-read
them from the app.

| Time | Screen | What to do | Say |
|---|---|---|---|
| 0:00–0:15 | Map | Page open, cyclone scenario | "Sri Lanka's dry zone runs on thousands of village tanks linked into cascades. When Cyclone Ditwah hit in November 2025, each tank filled and spilled on its own. Ellanga puts the whole basin around Anuradhapura on one screen." |
| 0:15–0:30 | Map | Click **Guided tour**, step 1 | "These are 249 real tanks from OpenStreetMap on Google satellite imagery, linked into cascades." |
| 0:30–0:50 | Map | Tour steps 2–3 (rain, forecast warning) | "We replay the real hourly rainfall. The archived two-day forecast showed heavy rain 23 hours before it began, so that is when the plan starts. No hindsight." |
| 0:50–1:10 | Map | Steps 4–5, toggle *without* / *with plan* | "Without coordination, 43 tanks come close to their bund top. With the plan, 23 gated tanks open early, and small tanks warn the villages below them, because their sluices can't drain a cyclone. Median warning: 60 hours." |
| 1:10–1:35 | Tank drawer | Step 6: tank opens; **Send a warning**, Sinhala, **Listen** | "Gemini writes the warning in Sinhala, Tamil or English, checked for Sri Lankan vocabulary, and reads it aloud." (let 3–4 s of audio play) |
| 1:35–1:55 | Plan & approve | Biggest cascade, **Explain this plan**, type a name, **Approve** | "Each cascade's plan comes from OR-Tools CP-SAT within every tank's physical limits. Gemini explains it from the model's own numbers, and an engineer approves it. Ellanga never operates a gate." |
| 1:55–2:15 | Plan, drought | Switch to Yala drought | "In the 2026 drought, the same tool shares water: with about the same water, a Bethma plan grows 5,200 hectares instead of 1,173 of paddy. Planting with no plan would lose almost everything." |
| 2:15–2:35 | Field app (phone frame or 390 px window) | Pick a tank, example 1, **Send report** | "Farmers report problems from the bund, even with no signal. Gemini looks at the photo and text and says how urgent it is." |
| 2:35–2:50 | Ask Ellanga | Ask "Is heavy rain forecast for the next three days?" in Sinhala | "The assistant is a Google ADK agent with tools over the model and the live Weather API forecast. It's also published over A2A and MCP for other agents." |
| 2:50–3:00 | How it works | Scroll to the checks | "Every number is checked: 22 of 22 evaluations pass, including Gemini quoting only the model's numbers. Ellanga: early warnings and fair water for Sri Lanka's tank cascades." |

Tips: hide the bookmarks bar; zoom the browser to 100 %; record the voice separately if the room is noisy; keep the
mouse still while speaking.
