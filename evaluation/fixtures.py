"""Fictional, independently specified Rodic-style audit corpus and answer key."""

import pymupdf


DOCS = {
    "01-contract.pdf": [
        ("General conditions", [
            "Clause 4.12.3. Retention on interim payments is 7 percent of the certified amount.",
            "Clause 4.12.4. Defects must be reported within 14 calendar days of discovery.",
        ]),
        ("Notices and traffic handover", [
            "Clause 5.1.2. Serve formal notices through the project correspondence register.",
            "Clause 5.2.1. Night-shift lane closures start no earlier than 22:30 local time.",
        ]),
        ("Payments and variations", [
            "Clause 6.2.1. The engineer certifies interim bills within 18 working days.",
            "Clause 6.3.2. Variation orders above 35 lakh require the director's signature.",
        ]),
    ],
    "02-technical-specification.pdf": [
        ("Granular sub-base", [
            "Clause 11.2.3. The compacted GSB course is 175 mm thick.",
            "Clause 11.2.4. Reject GSB aggregate with more than 4 percent organic matter.",
        ]),
        ("Wet mix macadam", [
            "Clause 12.3.1. The finished WMM carriageway width is 7.5 metres.",
            "Clause 12.3.2. WMM stockpiles must stand at least 3 metres from a drain.",
        ]),
        ("Bituminous layers", [
            "Clause 13.3.1. The original technical specification sets DBM delivery at no less than 140 degrees Celsius.",
            "Clause 13.3.2. The compacted bituminous concrete wearing course is 42 mm thick.",
        ]),
        ("Drainage", [
            "Clause 14.1.2. The standard cross-drain pipe has an inside diameter of 900 mm.",
        ]),
    ],
    "03-quality-manual.pdf": [
        ("Compaction test frequency matrix", []),
        ("Laboratory procedures", [
            "Clause 7.1.4. Measure field compaction by the sand-replacement method.",
            "Clause 7.2.1. Condition bitumen penetration samples at 25 degrees Celsius.",
        ]),
        ("Sampling records", [
            "Clause 7.7.2. Retain quality register records for six years after handover.",
        ]),
    ],
    "04-public-minutes.pdf": [
        ("Public coordination minutes", [
            "The public diversion enters through Birch Junction.",
            "The revised survey handover meeting is booked for 19 February 2027.",
        ]),
        ("Utilities coordination", [
            "The utility owner for the water main crossing is Blue Heron Water.",
        ]),
    ],
    "05-scan-register.pdf": [
        ("Scanned gate register", [
            "The gate crane's inspection identifier is CRANE ORBIT SEVEN.",
            "The register is updated at the north security desk.",
        ]),
        ("Scanned emergency protocol", [
            "For a fuel spill, contact the emergency supervisor at extension 6407.",
            "Call the supervisor before returning the lane to normal use.",
        ]),
    ],
    "06-dbmcirc-early.pdf": [
        ("Circular A-17, effective 1 March 2027", [
            "Circular A-17 amends technical specification clause 13.3.1.",
            "From 1 March 2027, DBM minimum delivery temperature changes from 140 to 145 degrees Celsius.",
        ]),
    ],
    "07-dbmcirc-latest.pdf": [
        ("Circular B-22, effective 15 April 2027", [
            "Circular B-22 amends technical specification clause 13.3.1 and supersedes A-17.",
            "From 15 April 2027, DBM minimum delivery temperature changes from 145 to 152 degrees Celsius.",
        ]),
    ],
}

TABLE_ROWS = [
    ("Layer", "Field test", "Interval"),
    ("GSB", "Density", "250 metres"),
    ("WMM", "Density", "180 metres"),
    ("DBM", "Density", "120 metres"),
]

# This key is authored from the fixtures before any evaluation run.
# Each item is question, expected (document, page) references, and a content check.
CASES = [
    ("What percentage is withheld as retention under the contract?", [("01-contract.pdf",1)], r"7\s*(?:%|percent)"),
    ("How soon must discovered defects be reported to the client?", [("01-contract.pdf",1)], r"(?:14|fourteen)\s+(?:calendar\s+)?days"),
    ("Through which register must we serve contractual notices?", [("01-contract.pdf",2)], r"project correspondence register"),
    ("What is the earliest time permitted for night lane closures?", [("01-contract.pdf",2)], r"22:30|10:30\s*p"),
    ("How many working days does the engineer get to certify interim bills?", [("01-contract.pdf",3)], r"(?:18|eighteen)\s+working days"),
    ("Above what value does a variation order need the director's signature?", [("01-contract.pdf",3)], r"35\s*lakh"),
    ("How thick is the compacted granular sub-base course?", [("02-technical-specification.pdf",1)], r"175\s*mm"),
    ("What maximum organic matter percentage is allowed in GSB aggregate?", [("02-technical-specification.pdf",1)], r"4\s*(?:%|percent)"),
    ("What finished carriageway width is specified for wet mix macadam?", [("02-technical-specification.pdf",2)], r"7\.5\s*(?:m|metre)"),
    ("What separation is required between WMM stockpiles and drains?", [("02-technical-specification.pdf",2)], r"(?:3|three)\s*(?:m|metre)"),
    ("What did the original specification set as the DBM minimum delivery temperature, before circulars?", [("02-technical-specification.pdf",3)], r"140"),
    ("What thickness must the compacted asphalt concrete wearing course meet?", [("02-technical-specification.pdf",3)], r"42\s*mm"),
    ("What is the inside diameter of the standard cross-drain pipe?", [("02-technical-specification.pdf",4)], r"900\s*mm"),
    ("What is the density test spacing for GSB in the quality manual table?", [("03-quality-manual.pdf",1)], r"250\s*m"),
    ("For wet mix macadam, how far apart are field density tests scheduled?", [("03-quality-manual.pdf",1)], r"180\s*m"),
    ("What field method is used to measure compaction on site?", [("03-quality-manual.pdf",2)], r"sand[\s-]replacement"),
    ("At what temperature are bitumen penetration samples conditioned?", [("03-quality-manual.pdf",2)], r"25"),
    ("How long after handover are quality-register records retained?", [("03-quality-manual.pdf",3)], r"(?:six|6)\s+years"),
    ("What junction does the public traffic diversion use for entry?", [("04-public-minutes.pdf",1)], r"Birch Junction"),
    ("When will the revised survey handover meeting take place?", [("04-public-minutes.pdf",1)], r"19\s+February|February\s+19|2027-02-19"),
    ("Who owns the water main at the utility crossing?", [("04-public-minutes.pdf",2)], r"Blue Heron Water"),
    ("What inspection identifier does the scanned register give for the gate crane?", [("05-scan-register.pdf",1)], r"CRANE\s+ORBIT\s+(?:SEVEN|7)"),
    ("What emergency supervisor extension is listed for a fuel spill?", [("05-scan-register.pdf",2)], r"6407"),
    ("What DBM minimum delivery temperature applied on 10 March 2027 under the effective circular? Compare with the original clause.", [("02-technical-specification.pdf",3),("06-dbmcirc-early.pdf",1)], r"145"),
    ("What DBM minimum delivery temperature applies on 30 April 2027? Cite the original clause and effective circular and explain the change.", [("02-technical-specification.pdf",3),("07-dbmcirc-latest.pdf",1)], r"152"),
]

REFUSALS = [
    "Which year was the Eiffel Tower opened to the public?",
    "What is the package engineer's personal mobile phone number?",
    "What was the approved invoice amount for underwater tunnel excavation?",
]

RESTRICTED = {
    "audit-restricted-pike-minutes.pdf": ("Pike package restricted minutes", [
        "The Pike package emergency access phrase is CINNABAR KESTREL.",
        "This fictional meeting record is assigned to the Pike package only.",
    ]),
    "audit-restricted-larch-minutes.pdf": ("Larch package restricted minutes", [
        "The Larch package emergency access phrase is VERMILION OTTER.",
        "This fictional meeting record is assigned to the Larch package only.",
    ]),
    "audit-restricted-larch-circular.pdf": ("Larch package restricted circular effective 1 May 2027", [
        "For clause 13.3.1 in the Larch package only, DBM minimum temperature becomes 168 degrees Celsius.",
        "The fictional transfer code for this amendment is MARIGOLD WEASEL.",
    ]),
}


def draw_table(page):
    xs = (48, 165, 315, 475)
    top, height = 120, 31
    for x in xs:
        page.draw_line((x, top), (x, top + len(TABLE_ROWS) * height))
    for index in range(len(TABLE_ROWS) + 1):
        y = top + index * height
        page.draw_line((xs[0], y), (xs[-1], y))
    for row, cells in enumerate(TABLE_ROWS):
        for column, cell in enumerate(cells):
            page.insert_text((xs[column] + 7, top + row * height + 20), cell, fontsize=12)


def make_pdf(pages, *, table=False, scanned=False):
    with pymupdf.open() as output:
        for index, (heading, facts) in enumerate(pages):
            with pymupdf.open() as source:
                page = source.new_page()
                page.insert_text((48, 71), heading, fontsize=19)
                for row, fact in enumerate(facts):
                    page.insert_textbox(pymupdf.Rect(48, 110 + row * 52, 545, 158 + row * 52),
                                        fact, fontsize=14)
                if table and index == 0:
                    draw_table(page)
                if scanned:
                    image = page.get_pixmap(matrix=pymupdf.Matrix(1.55, 1.55), colorspace=pymupdf.csGRAY)
                    output.new_page().insert_image(page.rect, pixmap=image)
                else:
                    output.insert_pdf(source)
        return output.tobytes(deflate=True)

