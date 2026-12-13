Document type: certificate of insurance. Layouts vary: some are grids, some are lists.

- insured_name: the insured company's name only, without the address.
- certificate_holder_name: the certificate holder's company name only, without the address.
- gl__*: the general liability policy. each_occurrence and general_aggregate are its limits; eff and exp are its
  start and end dates ("Term: A to B" means eff = A and exp = B).
- gl__addl_insd: the ADDL INSD column on the general liability row: Y is true, N is false. If the document has no
  such column at all, return null with confidence 1.0 and source_text "no ADDL INSD column". If the column exists
  but you cannot read it, return null with low confidence.
- auto__combined_single_limit, auto__exp: the automobile liability policy.
- wc__statutory: true if workers compensation is shown at statutory limits ("PER STATUTE" ticked, or
  "statutory" stated); false if workers compensation is absent or the box is not ticked.
- wc__el_each_accident: employers' liability limit for each accident. wc__exp: the workers compensation expiry date.
- description_names_contractor_as_additional_insured: true only if the description or special provisions text says
  that Harborline Construction Group, Inc. is an additional insured. False if the text says otherwise or does
  not mention it.
- Do not take any value from the umbrella policy.
