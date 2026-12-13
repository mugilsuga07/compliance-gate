"""
make_data.py - builds the synthetic test set for the Subcontractor Compliance Gate.

Everything produced here is FICTIONAL: invented companies, people, insurers,
policy numbers and tax IDs (EINs start with "00-", a prefix the IRS never issues).
Every document carries a red "FICTIONAL SAMPLE" banner.

Outputs (in ../data):
  subcontractors.csv        vendor master (what the contractor's systems would hold)
  pay_apps_nov2026.csv      Forma-style pay application export for Nov 2026
  pay_apps/<sub>.json       same pay apps, one JSON each
  documents/<sub>/coi.pdf, w9.pdf, lien_waiver.pdf
  answer_key.json           correct field values + correct decision for every case
"""

import csv, json, math, random, shutil
from datetime import date, timedelta
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

random.seed(42)
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data"
DOCS = OUT / "documents"

RUN_DATE = date(2026, 12, 15)            # day the gate runs (payment run)
PERIOD_START = date(2026, 11, 1)
PERIOD_END = date(2026, 11, 30)
RETAINAGE_PCT = 10.0

GC = {
    "name": "Harborline Construction Group, Inc.",
    "address": "1200 Commerce Blvd, Maplewood, TN 37999",
}
PROJECT = {
    "project_id": "HCG-2611",
    "name": "Maplewood Middle School Gymnasium Addition",
    "location": "410 Schoolhouse Ln, Maplewood, TN 37999",
    "owner": "Maplewood County Board of Education",
}

# ---------------------------------------------------------------- cases
# case codes: C = clean, W = warning, P = problem, H = hard-to-read document
SUBS = [
    # id,  legal name,                               trade,                       csi,      case
    ("S01", "Cardinal Concrete Works, LLC",          "Concrete",                  "030000", "C1"),
    ("S02", "Ridgeline Masonry, Inc.",               "Masonry",                   "040000", "C2"),
    ("S03", "Tellico Steel Erectors, LLC",           "Structural Steel",          "051223", "H1"),
    ("S04", "Foothills Framing & Carpentry, LLC",    "Rough Carpentry",           "061000", "C3"),
    ("S05", "Clearwater Roofing & Waterproofing, Inc.", "Roofing",                "075100", "H2"),
    ("S06", "Summit Door & Hardware, LLC",           "Doors & Hardware",          "081000", "C4"),
    ("S07", "Bluebird Drywall & Acoustics, Inc.",    "Drywall & Ceilings",        "092900", "C5"),
    ("S08", "Laurel Fire Protection, LLC",           "Fire Sprinklers",           "211300", "H3"),
    ("S09", "Smoky Ridge Plumbing, LLC",             "Plumbing",                  "220000", "W1"),
    ("S10", "Pinecrest Mechanical, Inc.",            "HVAC",                      "230000", "W2"),
    ("S11", "Volunteer State Electric, LLC",         "Electrical",                "260000", "W3"),
    ("S12", "Hollow Creek Painting, LLC",            "Painting",                  "099100", "P1"),
    ("S13", "Riverbend Flooring, Inc.",              "Flooring",                  "096500", "P2"),
    ("S14", "Iron Gap Site Utilities, LLC",          "Site Utilities",            "330000", "P3"),
    ("S15", "Highland Glass & Glazing, LLC",         "Glazing",                   "088000", "P4"),
    ("S16", "Tri-County Earthwork, Inc.",            "Earthwork",                 "312000", "P5"),
    ("S17", "Northshore Insulation, LLC",            "Insulation",                "072100", "P6"),
    ("S18", "Keystone Specialties, Inc.",            "Specialties",               "100000", "P7"),
    ("S19", "Parkway Paving & Striping, LLC",        "Paving",                    "321216", "P8"),
    ("S20", "Elm Street Casework, LLC",              "Casework",                  "123200", "P9"),
]

CASE_INFO = {
    "C1": ("Clean", "READY", []), "C2": ("Clean", "READY", []),
    "C3": ("Clean", "READY", []), "C4": ("Clean", "READY", []),
    "C5": ("Clean", "READY", []),
    "H1": ("Clean but certificate is a crooked, noisy scan (no text layer)", "READY", []),
    "H2": ("Clean but certificate uses a different layout and date format", "READY", []),
    "H3": ("Certificate scan has an ink smudge over the general liability expiry date",
           "HOLD", ["LOW_CONFIDENCE_FIELD"]),
    "W1": ("Insurance expires in 20 days", "WARN", ["COI_EXPIRING_SOON"]),
    "W2": ("Insurance expires in 5 days", "WARN", ["COI_EXPIRING_URGENT"]),
    "W3": ("W-9 legal name written slightly differently from vendor record", "WARN",
           ["W9_NAME_MISMATCH"]),
    "P1": ("Insurance already expired", "HOLD", ["COI_EXPIRED"]),
    "P2": ("General liability limit too low ($500K)", "HOLD", ["GL_LIMIT_LOW"]),
    "P3": ("Contractor not named as additional insured", "HOLD", ["ADDL_INSURED_MISSING"]),
    "P4": ("W-9 missing", "HOLD", ["W9_MISSING"]),
    "P5": ("W-9 not signed", "HOLD", ["W9_UNSIGNED"]),
    "P6": ("Lien waiver amount does not match payment due", "HOLD", ["WAIVER_AMOUNT_MISMATCH"]),
    "P7": ("Lien waiver covers the wrong billing period", "HOLD", ["WAIVER_PERIOD_MISMATCH"]),
    "P8": ("Unconditional waiver signed before payment", "HOLD", ["WAIVER_WRONG_TYPE"]),
    "P9": ("Insurance expired AND lien waiver missing", "HOLD", ["COI_EXPIRED", "WAIVER_MISSING"]),
}

FIRST = ["Dana", "Marcus", "Priya", "Luis", "Hannah", "Tyrell", "Grace", "Owen", "Mei", "Caleb",
         "Rosa", "Andre", "Leah", "Victor", "Nina", "Jared", "Asha", "Wes", "Carmen", "Eli"]
LAST = ["Whitaker", "Okafor", "Raman", "Delgado", "Brooks", "Jenkins", "Kim", "Mercer", "Lin",
        "Hollis", "Vargas", "Pruitt", "Sato", "Morales", "Ivers", "Bennett", "Nair", "Cole",
        "Duarte", "Fenwick"]
STREETS = ["Industrial Pkwy", "Kingston Pike", "Old Maryville Rd", "Clinton Hwy", "Rutledge Pike",
           "Alcoa Hwy", "Chapman Hwy", "Lovell Rd", "Middlebrook Pike", "Asheville Hwy"]
TOWNS = [("Knoxville", "37919"), ("Maryville", "37801"), ("Oak Ridge", "37830"),
         ("Lenoir City", "37771"), ("Sevierville", "37862"), ("Morristown", "37813")]
AGENCIES = ["Blue Ridge Risk Partners", "Tennessee Valley Insurance Group",
            "Cumberland Commercial Insurance", "Appalachian Surety & Risk"]
INSURERS = [("Granite Peak Mutual Insurance Co.", "99101"),
            ("Harbor Light Casualty Company", "99214"),
            ("Old Mill Indemnity Corp.", "99327"),
            ("Bridgewater Workers Comp Mutual", "99438"),
            ("Lantern Specialty Insurance Co.", "99542")]

RED = HexColor("#C0392B")
GREY = HexColor("#555555")
LIGHT = HexColor("#F2F2F2")


def money(x):
    return f"${x:,.0f}" if float(x).is_integer() else f"${x:,.2f}"


def mdy(d):
    return d.strftime("%m/%d/%Y")


def slug(s):
    import re
    return re.sub(r"-+", "-", "".join(c.lower() if c.isalnum() else "-" for c in s)).strip("-")


# ---------------------------------------------------------------- build records
def build_records():
    subs = []
    for i, (sid, legal, trade, csi, case) in enumerate(SUBS):
        contact = f"{FIRST[i]} {LAST[i]}"
        town, zipc = TOWNS[i % len(TOWNS)]
        addr = f"{random.randint(100, 9800)} {STREETS[i % len(STREETS)]}, {town}, TN {zipc}"
        short = legal.split(",")[0]
        vendor_name = short                    # how the contractor's vendor list spells it
        if case == "W3":
            vendor_name = "Volunteer State Electric"
        contract_sum = random.choice([185000, 240000, 312000, 368500, 425000, 512000, 640000, 780000])
        prev_pct = random.choice([0.10, 0.20, 0.25, 0.30, 0.40])
        this_pct = random.choice([0.08, 0.10, 0.12, 0.15])
        work_prev = round(contract_sum * prev_pct, 2)
        work_this = round(contract_sum * this_pct / 50) * 50.0      # round to $50
        retain_this = round(work_this * RETAINAGE_PCT / 100, 2)
        due = round(work_this - retain_this, 2)
        agency = AGENCIES[i % len(AGENCIES)]
        subs.append(dict(
            sub_id=sid, legal_name=legal, vendor_name=vendor_name, trade=trade, csi=csi, case=case,
            contact=contact, email=f"{FIRST[i].lower()}@{slug(short)}.example.com",
            phone=f"865-555-01{i:02d}", address=addr,
            ein=f"00-{random.randint(1000000, 9999999)}",
            contract_sum=float(contract_sum), work_prev=work_prev, work_this=work_this,
            retain_this=retain_this, due=due,
            agency=agency, agency_contact=f"{random.choice(FIRST)} {random.choice(LAST)}",
            agency_email=f"certs@{slug(agency)}.example.com",
            agency_phone=f"865-555-02{i:02d}",
        ))
    return subs


def coi_values(s):
    """Correct (ground-truth) insurance values for a subcontractor."""
    case = s["case"]
    eff = date(2026, random.randint(3, 9), random.randint(1, 28))
    exp = date(eff.year + 1, eff.month, eff.day)
    if case == "W1":
        exp = RUN_DATE + timedelta(days=20); eff = date(exp.year - 1, exp.month, exp.day)
    if case == "W2":
        exp = RUN_DATE + timedelta(days=5); eff = date(exp.year - 1, exp.month, exp.day)
    if case in ("P1", "P9"):
        exp = date(2026, 12, 1); eff = date(2025, 12, 1)
    wc_ins = INSURERS[3]                                   # the workers-comp specialist
    others = random.sample([x for x in INSURERS if x != wc_ins], 2)
    letter_ = {"A": others[0], "B": others[1], "C": wc_ins}
    pn = lambda p: f"{p}-{random.randint(100000, 999999)}"
    gl_occ = 500000 if case == "P2" else random.choice([1000000, 1000000, 2000000])
    gl_agg = 1000000 if case == "P2" else (2000000 if gl_occ == 1000000 else 4000000)
    addl = case != "P3"
    desc = (f"Re: {PROJECT['name']}, Project {PROJECT['project_id']}. "
            + (f"{GC['name']} and the Owner are included as additional insureds on a primary "
               f"and non-contributory basis with respect to general liability as required by "
               f"written contract." if addl else
               "Coverage applies to operations of the named insured. No additional insured status granted."))
    return dict(
        date_issued=mdy(RUN_DATE - timedelta(days=random.randint(20, 60))),
        certificate_number=f"CERT-{random.randint(10000, 99999)}",
        producer=s["agency"], producer_contact=s["agency_contact"],
        producer_phone=s["agency_phone"], producer_email=s["agency_email"],
        insured_name=s["legal_name"], insured_address=s["address"],
        insurers={k: {"name": v[0], "naic": v[1]} for k, v in letter_.items()},
        gl=dict(ltr="A", addl_insd=addl, subr_wvd=True, policy=pn("CGL"), eff=mdy(eff), exp=mdy(exp),
                each_occurrence=gl_occ, damage_rented=100000, med_exp=5000,
                personal_adv=gl_occ, general_aggregate=gl_agg, products_agg=gl_agg),
        auto=dict(ltr="B", addl_insd=addl, subr_wvd=True, policy=pn("BAP"), eff=mdy(eff), exp=mdy(exp),
                  combined_single_limit=1000000),
        umbrella=dict(ltr="A", policy=pn("UMB"), eff=mdy(eff), exp=mdy(exp),
                      each_occurrence=random.choice([2000000, 5000000])),
        wc=dict(ltr="C", subr_wvd=True, policy=pn("WC"), eff=mdy(eff), exp=mdy(exp), statutory=True,
                el_each_accident=1000000, el_disease_employee=1000000, el_disease_policy=1000000),
        description=desc,
        certificate_holder=f"{GC['name']}, {GC['address']}",
    )


def w9_values(s):
    name = s["legal_name"]
    if s["case"] == "W3":
        name = "Volunteer St. Electric, LLC"
    return dict(
        legal_name=name,
        business_name="",
        tax_classification="LLC - S corporation" if "LLC" in name else "C corporation",
        address=s["address"],
        tin_type="EIN", tin=s["ein"],
        signed=s["case"] != "P5",
        signer=s["contact"] if s["case"] != "P5" else "",
        signed_date=mdy(date(2026, random.randint(5, 9), random.randint(1, 28))) if s["case"] != "P5" else "",
    )


def waiver_values(s):
    case = s["case"]
    wtype = "unconditional_progress" if case == "P8" else "conditional_progress"
    through = date(2026, 10, 31) if case == "P7" else PERIOD_END
    amount = s["due"]
    if case == "P6":
        amount = round(s["due"] - 4750, 2)
    return dict(
        waiver_type=wtype, claimant=s["legal_name"], customer=GC["name"], owner=PROJECT["owner"],
        project_name=PROJECT["name"], job_location=PROJECT["location"],
        through_date=mdy(through), amount=amount, exceptions="None",
        signed=True, signer=s["contact"], signer_title="Owner",
        signed_date=mdy(date(2026, 12, random.randint(2, 9))),
    )


# ---------------------------------------------------------------- PDF drawing helpers
def banner(c, w, h):
    c.setFillColor(RED)
    c.rect(0, h - 22, w, 22, fill=1, stroke=0)
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 9)
    c.drawCentredString(w / 2, h - 15, "FICTIONAL SAMPLE  -  FOR SOFTWARE TESTING ONLY  -  NOT A REAL DOCUMENT")
    c.setFillColor(black)


def box(c, x, y, w, h, label=None, fill=None):
    if fill:
        c.setFillColor(fill); c.rect(x, y, w, h, fill=1, stroke=0); c.setFillColor(black)
    c.setLineWidth(0.6); c.rect(x, y, w, h)
    if label:
        c.setFont("Helvetica-Bold", 6); c.drawString(x + 3, y + h - 8, label)


def text_lines(c, x, y, lines, size=7.5, lead=9.5, font="Helvetica"):
    c.setFont(font, size)
    for i, ln in enumerate(lines):
        c.drawString(x, y - i * lead, ln)


def wrap(txt, width_chars):
    words, out, cur = txt.split(), [], ""
    for wd in words:
        if len(cur) + len(wd) + 1 > width_chars:
            out.append(cur); cur = wd
        else:
            cur = (cur + " " + wd).strip()
    if cur:
        out.append(cur)
    return out


def signature(c, x, y, seed):
    rnd = random.Random(seed)
    c.setLineWidth(1.1); c.setStrokeColor(HexColor("#1F3A93"))
    p = c.beginPath(); p.moveTo(x, y)
    cx = x
    for _ in range(7):
        nx = cx + rnd.randint(10, 18)
        p.curveTo(cx + 4, y + rnd.randint(6, 14), nx - 4, y - rnd.randint(4, 10), nx, y + rnd.randint(-2, 3))
        cx = nx
    c.drawPath(p, stroke=1, fill=0)
    c.setStrokeColor(black)


# ---------------------------------------------------------------- certificate: layout A (grid)
def draw_coi_a(path, s, v):
    W, H = letter
    c = canvas.Canvas(str(path), pagesize=letter, invariant=1)   # no timestamps: same input -> same bytes
    banner(c, W, H)
    c.setFont("Helvetica-Bold", 15); c.drawString(36, H - 50, "CERTIFICATE OF LIABILITY INSURANCE")
    box(c, 470, H - 62, 106, 26, "DATE ISSUED (MM/DD/YYYY)")
    c.setFont("Helvetica", 9); c.drawString(476, H - 57, v["date_issued"])
    c.setFont("Helvetica", 6.2)
    for i, ln in enumerate(wrap("THIS CERTIFICATE IS ISSUED AS A MATTER OF INFORMATION ONLY AND CONFERS NO RIGHTS "
                                 "UPON THE CERTIFICATE HOLDER. IF THE CERTIFICATE HOLDER IS AN ADDITIONAL INSURED, "
                                 "THE POLICY(IES) MUST BE ENDORSED.", 150)):
        c.drawString(36, H - 72 - i * 8, ln)

    top = H - 96
    box(c, 36, top - 70, 270, 70, "PRODUCER")
    text_lines(c, 42, top - 18, [v["producer"], f"Contact: {v['producer_contact']}",
                                 f"Phone: {v['producer_phone']}", f"E-mail: {v['producer_email']}"])
    box(c, 306, top - 70, 270, 70, "INSURER(S) AFFORDING COVERAGE                                   NAIC #")
    for i, k in enumerate("ABC"):
        c.setFont("Helvetica", 7.5)
        c.drawString(312, top - 20 - i * 12, f"INSURER {k}: {v['insurers'][k]['name']}")
        c.drawString(540, top - 20 - i * 12, v["insurers"][k]["naic"])
    box(c, 36, top - 120, 540, 50, "INSURED")
    text_lines(c, 42, top - 88, [v["insured_name"], v["insured_address"]], size=8.5)

    # coverage grid
    gy = top - 140
    cols = [36, 58, 172, 198, 222, 300, 352, 404, 576]
    heads = ["INSR\nLTR", "TYPE OF INSURANCE", "ADDL\nINSD", "SUBR\nWVD", "POLICY NUMBER",
             "POLICY EFF\n(MM/DD/YYYY)", "POLICY EXP\n(MM/DD/YYYY)", "LIMITS"]
    box(c, 36, gy, 540, 20, None, fill=LIGHT)
    c.setFont("Helvetica-Bold", 5.8)
    for i, hd in enumerate(heads):
        for j, part in enumerate(hd.split("\n")):
            c.drawString(cols[i] + 2, gy + 13 - j * 7, part)
    rows = [
        ("gl", "COMMERCIAL GENERAL LIABILITY\n[X] OCCUR   [ ] CLAIMS-MADE", 72,
         [("EACH OCCURRENCE", "each_occurrence"), ("DAMAGE TO RENTED PREMISES", "damage_rented"),
          ("MED EXP (Any one person)", "med_exp"), ("PERSONAL & ADV INJURY", "personal_adv"),
          ("GENERAL AGGREGATE", "general_aggregate"), ("PRODUCTS - COMP/OP AGG", "products_agg")]),
        ("auto", "AUTOMOBILE LIABILITY\n[X] ANY AUTO", 30, [("COMBINED SINGLE LIMIT (Ea accident)", "combined_single_limit")]),
        ("umbrella", "UMBRELLA LIAB  [X] OCCUR", 24, [("EACH OCCURRENCE", "each_occurrence")]),
        ("wc", "WORKERS COMPENSATION AND\nEMPLOYERS' LIABILITY", 44,
         [("[X] PER STATUTE", None), ("E.L. EACH ACCIDENT", "el_each_accident"),
          ("E.L. DISEASE - EA EMPLOYEE", "el_disease_employee"), ("E.L. DISEASE - POLICY LIMIT", "el_disease_policy")]),
    ]
    y = gy
    positions = {}
    for key, label, hgt, limits in rows:
        y -= hgt
        box(c, 36, y, 540, hgt)
        for xcol in cols[1:-1]:
            c.line(xcol, y, xcol, y + hgt)
        r = v[key]
        c.setFont("Helvetica-Bold", 8); c.drawString(cols[0] + 8, y + hgt - 12, r["ltr"])
        c.setFont("Helvetica", 6.4)
        for j, part in enumerate(label.split("\n")):
            c.drawString(cols[1] + 2, y + hgt - 10 - j * 8, part)
        c.setFont("Helvetica", 7.5)
        if "addl_insd" in r:
            c.drawString(cols[2] + 10, y + hgt - 12, "Y" if r["addl_insd"] else "N")
        if r.get("subr_wvd"):
            c.drawString(cols[3] + 10, y + hgt - 12, "Y")
        c.drawString(cols[4] + 3, y + hgt - 12, r["policy"])
        c.drawString(cols[5] + 3, y + hgt - 12, r["eff"])
        c.drawString(cols[6] + 3, y + hgt - 12, r["exp"])
        positions[key + "_exp"] = (cols[6] + 3, y + hgt - 12)
        for j, (lab, fld) in enumerate(limits):
            c.setFont("Helvetica", 5.8); c.drawString(cols[7] + 2, y + hgt - 10 - j * 10.5, lab)
            if fld:
                c.setFont("Helvetica-Bold", 7); c.drawRightString(cols[8] - 3, y + hgt - 10 - j * 10.5, money(r[fld]))
    y -= 62
    box(c, 36, y, 540, 62, "DESCRIPTION OF OPERATIONS / LOCATIONS / VEHICLES")
    text_lines(c, 42, y + 44, wrap(v["description"], 125), size=7)
    y -= 70
    box(c, 36, y, 300, 70, "CERTIFICATE HOLDER")
    text_lines(c, 42, y + 50, [GC["name"], GC["address"]], size=8.5)
    box(c, 336, y, 240, 70, "AUTHORIZED REPRESENTATIVE")
    signature(c, 350, y + 25, s["sub_id"] + "coi")
    c.setFont("Helvetica", 6.4)
    c.drawString(36, y - 12, f"Certificate No.: {v['certificate_number']}")
    for i, ln in enumerate(wrap("SHOULD ANY OF THE ABOVE DESCRIBED POLICIES BE CANCELLED BEFORE THE EXPIRATION DATE "
                                 "THEREOF, NOTICE WILL BE DELIVERED IN ACCORDANCE WITH THE POLICY PROVISIONS.", 140)):
        c.drawString(36, y - 22 - i * 8, ln)
    c.save()
    return positions


# ---------------------------------------------------------------- certificate: layout B (list, long dates)
def long_date(s_mdy):
    m, d, y = map(int, s_mdy.split("/"))
    return date(y, m, d).strftime("%B %-d, %Y")


def draw_coi_b(path, s, v):
    W, H = letter
    c = canvas.Canvas(str(path), pagesize=letter, invariant=1)   # no timestamps: same input -> same bytes
    banner(c, W, H)
    c.setFont("Times-Bold", 17); c.drawCentredString(W / 2, H - 55, "Evidence of Liability Coverage")
    c.setFont("Times-Italic", 9); c.drawCentredString(W / 2, H - 68, f"Issued {long_date(v['date_issued'])}  |  Ref. {v['certificate_number']}")
    y = H - 100
    c.setFont("Times-Bold", 11); c.drawString(50, y, "Named Insured"); y -= 14
    text_lines(c, 60, y, [v["insured_name"], v["insured_address"]], size=10, lead=12, font="Times-Roman"); y -= 34
    c.setFont("Times-Bold", 11); c.drawString(50, y, "Issuing Agency"); y -= 14
    text_lines(c, 60, y, [f"{v['producer']}  -  {v['producer_contact']}",
                          f"{v['producer_phone']}  /  {v['producer_email']}"], size=10, lead=12, font="Times-Roman"); y -= 34
    c.setFont("Times-Bold", 11); c.drawString(50, y, "Policies in Force"); y -= 6
    blocks = [
        ("General Liability (occurrence form)", "gl",
         [("Each Occurrence", "each_occurrence"), ("General Aggregate", "general_aggregate"),
          ("Products/Completed Ops Aggregate", "products_agg"), ("Personal & Advertising Injury", "personal_adv")]),
        ("Business Auto Liability", "auto", [("Combined Single Limit", "combined_single_limit")]),
        ("Umbrella Liability", "umbrella", [("Each Occurrence", "each_occurrence")]),
        ("Workers Compensation (statutory) & Employers Liability", "wc",
         [("Employers Liability - Each Accident", "el_each_accident"),
          ("Employers Liability - Disease, Each Employee", "el_disease_employee")]),
    ]
    for title, key, limits in blocks:
        r = v[key]
        ins = v["insurers"][r["ltr"]]
        hgt = 46 + 12 * len(limits)
        y -= hgt + 6
        box(c, 50, y, 512, hgt)
        c.setFont("Times-Bold", 10); c.drawString(58, y + hgt - 14, title)
        c.setFont("Times-Roman", 9.5)
        c.drawString(58, y + hgt - 28, f"Carrier: {ins['name']} (NAIC {ins['naic']})    Policy No. {r['policy']}")
        c.drawString(58, y + hgt - 40, f"Term: {long_date(r['eff'])} to {long_date(r['exp'])}")
        for j, (lab, fld) in enumerate(limits):
            c.drawString(70, y + hgt - 54 - j * 12, f"{lab}:")
            c.drawRightString(540, y + hgt - 54 - j * 12, money(r[fld]))
    y -= 20
    c.setFont("Times-Bold", 11); c.drawString(50, y, "Additional Insured / Special Provisions"); y -= 14
    text_lines(c, 60, y, wrap(v["description"], 105), size=9.5, lead=11.5, font="Times-Roman"); y -= 52
    c.setFont("Times-Bold", 11); c.drawString(50, y, "Certificate Holder"); y -= 14
    text_lines(c, 60, y, [GC["name"], GC["address"]], size=10, lead=12, font="Times-Roman")
    signature(c, 400, y - 6, s["sub_id"] + "coiB")
    c.setFont("Times-Italic", 8); c.drawString(400, y - 18, "Authorized Representative")
    c.save()


# ---------------------------------------------------------------- W-9 style form
def draw_w9(path, s, v):
    W, H = letter
    c = canvas.Canvas(str(path), pagesize=letter, invariant=1)   # no timestamps: same input -> same bytes
    banner(c, W, H)
    c.setFont("Helvetica-Bold", 13); c.drawString(36, H - 50, "Request for Taxpayer Identification Number and Certification")
    c.setFont("Helvetica", 8); c.drawString(36, H - 62, "(Form W-9 style - simplified fictional sample for software testing)")
    y = H - 80
    fields = [("1  Name of entity/individual (as shown on income tax return)", v["legal_name"]),
              ("2  Business name/disregarded entity name, if different from above", v["business_name"] or ""),
              ("3  Federal tax classification", v["tax_classification"]),
              ("5  Address (number, street, and apt. or suite no.), city, state, ZIP code", v["address"])]
    for lab, val in fields:
        box(c, 36, y - 30, 540, 30, lab)
        c.setFont("Helvetica", 10); c.drawString(44, y - 24, val)
        y -= 30
    y -= 16
    c.setFont("Helvetica-Bold", 10); c.drawString(36, y, "Part I   Taxpayer Identification Number (TIN)"); y -= 10
    box(c, 36, y - 40, 260, 40, "Social security number")
    c.setFont("Helvetica", 11); c.drawString(44, y - 28, "___ - __ - ____")
    box(c, 316, y - 40, 260, 40, "Employer identification number")
    c.setFont("Helvetica", 12); c.drawString(324, y - 28, v["tin"])
    y -= 66
    c.setFont("Helvetica-Bold", 10); c.drawString(36, y, "Part II   Certification"); y -= 14
    text_lines(c, 36, y, wrap("Under penalties of perjury, I certify that the number shown on this form is my correct "
                              "taxpayer identification number, that I am not subject to backup withholding, and that "
                              "I am a U.S. person. (Fictional wording for a test document.)", 115), size=8.5, lead=11)
    y -= 56
    box(c, 36, y - 44, 540, 44, None)
    c.setFont("Helvetica-Bold", 9); c.drawString(44, y - 14, "Sign Here")
    c.setFont("Helvetica", 8); c.drawString(110, y - 14, "Signature of U.S. person:")
    c.line(215, y - 30, 420, y - 30); c.drawString(430, y - 14, "Date:"); c.line(458, y - 30, 568, y - 30)
    if v["signed"]:
        signature(c, 225, y - 28, s["sub_id"] + "w9")
        c.setFont("Helvetica", 10); c.drawString(462, y - 27, v["signed_date"])
        c.setFont("Helvetica", 7); c.drawString(225, y - 40, f"({v['signer']})")
    c.save()


# ---------------------------------------------------------------- lien waiver
def draw_waiver(path, s, v):
    W, H = letter
    c = canvas.Canvas(str(path), pagesize=letter, invariant=1)   # no timestamps: same input -> same bytes
    banner(c, W, H)
    title = {"conditional_progress": "CONDITIONAL WAIVER AND RELEASE ON PROGRESS PAYMENT",
             "unconditional_progress": "UNCONDITIONAL WAIVER AND RELEASE ON PROGRESS PAYMENT"}[v["waiver_type"]]
    c.setFont("Helvetica-Bold", 13); c.drawCentredString(W / 2, H - 55, title)
    y = H - 85
    rows = [("Project", f"{v['project_name']} (Project {PROJECT['project_id']})"),
            ("Job Location", v["job_location"]), ("Owner", v["owner"]),
            ("Customer (paying party)", v["customer"]), ("Claimant (subcontractor)", v["claimant"]),
            ("Work performed through", v["through_date"]),
            ("Payment amount", money(v["amount"])), ("Exceptions", v["exceptions"])]
    for lab, val in rows:
        box(c, 36, y - 26, 540, 26, lab.upper())
        c.setFont("Helvetica", 10.5); c.drawString(190, y - 18, val)
        y -= 26
    y -= 20
    if v["waiver_type"].startswith("conditional"):
        body = ("This document waives and releases lien, stop payment notice, and payment bond rights the "
                "claimant has for labor and service provided, and equipment and material delivered, to the "
                "customer on this job through the date above. This release is CONDITIONED UPON the claimant "
                "actually receiving payment of the amount stated above. If payment is not received, this "
                "document is void.")
    else:
        body = ("The claimant HAS BEEN PAID IN FULL the amount stated above and unconditionally waives and "
                "releases all lien, stop payment notice, and payment bond rights for labor and service "
                "provided, and equipment and material delivered, to the customer on this job through the "
                "date above. This release is effective immediately upon signing.")
    text_lines(c, 36, y, wrap(body + " (Fictional wording for a test document; not legal language.)", 112),
               size=9, lead=12)
    y -= 110
    box(c, 36, y - 60, 540, 60, "CLAIMANT'S SIGNATURE")
    if v["signed"]:
        signature(c, 50, y - 34, s["sub_id"] + "lw")
        c.setFont("Helvetica", 9)
        c.drawString(300, y - 24, f"Name: {v['signer']}")
        c.drawString(300, y - 38, f"Title: {v['signer_title']}")
        c.drawString(300, y - 52, f"Date: {v['signed_date']}")
    c.save()


# ---------------------------------------------------------------- scan effects
def rasterize_as_scan(pdf_path, smudge_at=None, dpi=150):
    """Turn a clean PDF into an image-only 'scan': tilt, noise, blur, grey, JPEG. No text layer."""
    doc = pymupdf.open(pdf_path)
    page = doc[0]
    zoom = dpi / 72
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w, pix.n)[:, :, :3].copy()
    doc.close()
    img = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    if smudge_at:                                   # ink blot over a field (PDF points -> pixels)
        x_pt, y_pt = smudge_at
        cx, cy = int((x_pt + 22) * zoom), int((792 - y_pt - 2) * zoom)
        blot = np.zeros_like(img)
        cv2.ellipse(blot, (cx, cy), (int(34 * zoom), int(9 * zoom)), 8, 0, 360, 255, -1)
        cv2.ellipse(blot, (cx - int(10 * zoom), cy + int(3 * zoom)), (int(16 * zoom), int(7 * zoom)), -15, 0, 360, 255, -1)
        blot = cv2.GaussianBlur(blot, (0, 0), 3)
        img = np.minimum(img, 255 - (blot.astype(np.float32) * 0.82).astype(np.uint8))
    h, w = img.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), 1.3, 1.0)
    img = cv2.warpAffine(img, m, (w, h), borderValue=255)
    img = cv2.GaussianBlur(img, (3, 3), 0.8)
    noise = np.random.normal(0, 9, img.shape).astype(np.int16)
    img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    img = cv2.addWeighted(img, 0.92, np.full_like(img, 235), 0.08, 0)     # greyish paper
    ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
    out = pymupdf.open()
    pg = out.new_page(width=612, height=792)
    pg.insert_image(pg.rect, stream=jpg.tobytes())
    tmp = pdf_path.with_suffix(".scan.pdf")
    out.set_metadata({})                       # no creation date in the file
    out.save(tmp, no_new_id=True); out.close()   # no random file ID -> same input, same bytes
    tmp.replace(pdf_path)


# ---------------------------------------------------------------- main
def main():
    if OUT.exists():
        for p in ["documents", "pay_apps"]:
            shutil.rmtree(OUT / p, ignore_errors=True)
    DOCS.mkdir(parents=True, exist_ok=True)
    (OUT / "pay_apps").mkdir(parents=True, exist_ok=True)

    subs = build_records()
    answer = {"run_date": RUN_DATE.isoformat(), "billing_period": [PERIOD_START.isoformat(), PERIOD_END.isoformat()],
              "project": PROJECT, "cases": []}
    pay_rows = []

    for s in subs:
        folder = DOCS / f"{s['sub_id']}_{slug(s['legal_name'].split(',')[0])}"
        folder.mkdir(parents=True, exist_ok=True)
        coi, w9, lw = coi_values(s), w9_values(s), waiver_values(s)

        # certificate
        if s["case"] == "H2":
            draw_coi_b(folder / "coi.pdf", s, coi)
        else:
            pos = draw_coi_a(folder / "coi.pdf", s, coi)
            if s["case"] == "H1":
                rasterize_as_scan(folder / "coi.pdf")
            if s["case"] == "H3":
                rasterize_as_scan(folder / "coi.pdf", smudge_at=pos["gl_exp"])
        # W-9 (missing for P4)
        if s["case"] != "P4":
            draw_w9(folder / "w9.pdf", s, w9)
        # lien waiver (missing for P9)
        if s["case"] != "P9":
            draw_waiver(folder / "lien_waiver.pdf", s, lw)

        # Forma-style pay application
        pa = dict(
            payment_app_id=f"PA-{PROJECT['project_id']}-{s['sub_id']}-11",
            application_number=random.randint(2, 6),
            project_id=PROJECT["project_id"], project_name=PROJECT["name"],
            contract_number=f"SC-{PROJECT['project_id']}-{s['csi'][:2]}-{s['sub_id'][1:]}",
            supplier_name=s["vendor_name"], vendor_id=f"V-{s['sub_id']}",
            trade=s["trade"], csi_code=s["csi"],
            billing_period_start=PERIOD_START.isoformat(), billing_period_end=PERIOD_END.isoformat(),
            original_contract_sum=s["contract_sum"], approved_change_orders=0.0,
            contract_sum_to_date=s["contract_sum"],
            work_completed_previous=s["work_prev"], work_completed_this_period=s["work_this"],
            materials_stored=0.0,
            total_completed_to_date=round(s["work_prev"] + s["work_this"], 2),
            retainage_percent=RETAINAGE_PCT, retainage_this_period=s["retain_this"],
            amount_due_this_period=s["due"],
            status="Submitted", submitted_at=f"2026-12-0{random.randint(3, 9)}",
        )
        pay_rows.append(pa)
        (OUT / "pay_apps" / f"{s['sub_id']}.json").write_text(json.dumps(pa, indent=2))

        scenario, decision, reasons = CASE_INFO[s["case"]]
        answer["cases"].append(dict(
            sub_id=s["sub_id"], case=s["case"], scenario=scenario,
            expected_decision=decision, expected_reasons=reasons,
            documents=dict(
                coi=dict(file=f"{folder.name}/coi.pdf",
                         layout="B" if s["case"] == "H2" else "A",
                         scanned=s["case"] in ("H1", "H3"),
                         unreadable_fields=["gl.exp"] if s["case"] == "H3" else [],
                         truth=coi),
                w9=None if s["case"] == "P4" else dict(file=f"{folder.name}/w9.pdf", truth=w9),
                lien_waiver=None if s["case"] == "P9" else dict(file=f"{folder.name}/lien_waiver.pdf", truth=lw),
            ),
            pay_app_id=pa["payment_app_id"], amount_due=s["due"],
        ))

    # vendor master (as the contractor's systems would hold it)
    with open(OUT / "subcontractors.csv", "w", newline="") as f:
        cols = ["vendor_id", "vendor_name", "trade", "csi_code", "contact_name", "contact_email", "contact_phone",
                "address", "contract_sum", "insurance_agent_email", "insurance_agent_phone"]
        wr = csv.writer(f); wr.writerow(cols)
        for s in subs:
            wr.writerow([f"V-{s['sub_id']}", s["vendor_name"], s["trade"], s["csi"], s["contact"], s["email"],
                         s["phone"], s["address"], s["contract_sum"], s["agency_email"], s["agency_phone"]])
    with open(OUT / "pay_apps_nov2026.csv", "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(pay_rows[0].keys())); wr.writeheader(); wr.writerows(pay_rows)
    (OUT / "answer_key.json").write_text(json.dumps(answer, indent=2))

    n_docs = sum(1 for _ in DOCS.rglob("*.pdf"))
    print(f"subcontractors: {len(subs)}  documents: {n_docs}  pay apps: {len(pay_rows)}")
    for c_ in answer["cases"]:
        print(f"  {c_['sub_id']} {c_['case']:3} {c_['expected_decision']:5} {c_['scenario']}")


if __name__ == "__main__":
    main()
