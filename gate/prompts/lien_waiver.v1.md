Document type: construction lien waiver.

- waiver_type: decide from both the title and the body.
  "conditional" releases rights only once payment is received; "unconditional" is effective immediately.
  "progress" covers a progress payment; "final" covers the final payment.
  If the title and body disagree, return null with low confidence.
- claimant: the subcontractor giving the waiver. customer: the party that pays them.
- project_name: the project as printed, including any project number in brackets.
- through_date: the date the waiver covers work through, not the date it was signed.
- amount: the payment amount as printed.
- signed: true only if there is a visible handwritten or electronic signature mark in the signature area. A typed
  name on its own is not a signature. If the area is clearly empty, return false with high confidence.
