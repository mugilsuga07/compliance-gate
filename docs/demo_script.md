# Three-minute demo script

Before recording: run `make demo`, then `make app`. For the "real AI" version, set `LLM_PROVIDER=openai` first.

| Time | Show | Say |
|---|---|---|
| 0:00 | A certificate and a lien waiver PDF | "Before a contractor pays a subcontractor, someone has to check insurance, a W-9 and a lien waiver. Miss one date and you may have paid someone who isn't covered." |
| 0:25 | Terminal: `make demo` | "One command reads 58 documents for 20 bills. The AI only reads. Fixed rules decide." |
| 0:50 | Dashboard | "Here's what's OK to pay, what needs a follow-up and what's on hold, with the dollar amounts." |
| 1:15 | Bill details: Elm Street Casework (S20) | "This one has two problems, and it reports both: expired insurance and no lien waiver. Every value is shown next to the page it came from." |
| 1:45 | Bill details: Laurel Fire Protection (S08) | "There's an ink smudge over this expiry date. The other policies' dates are right there, but the agent doesn't copy them. It holds the bill and asks a person." |
| 2:10 | Email drafts: approve one | "It has drafted a friendly email listing everything at once. I approve it here. Nothing is sent automatically." |
| 2:30 | `outputs/eval_report.md` | Read out the headline. "The number I care about most is false READY: bills it would have let through by mistake." |
| 2:50 | README, real vs simulated table | "Next, I'd test it on real documents, confirm the rules with finance and connect a QuickBooks sandbox." |

**Be accurate on camera:** in mock mode, say that the score tests the rules, not the AI's reading. Only quote reading
accuracy from a run with a real model.
