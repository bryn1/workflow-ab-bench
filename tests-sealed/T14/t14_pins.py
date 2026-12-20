"""T14 pinned strings — every Swedish message mirrored VERBATIM from spec.md /
clarifications.md (byte-exact UTF-8, å = U+00E5, ä = U+00E4, EM DASH U+2014,
plain hyphen-minus U+002D in the collision string). Tests import from here so
one correction touches one line. Nothing in this file is derived from the
implementation — spec only.
"""

# --- FR-2 utrymmen validation (pinned order; first failure raises) ---
MSG_NAMN_EMPTY = "namn får inte vara tomt"                        # FR-2 (1)
MSG_TYP = "typ måste vara samlingslokal, gästparkering eller groventre"  # FR-2 (2)
MSG_MAX_HELTAL = "max_deltagare måste vara ett heltal"            # FR-2 (3)
MSG_MAX_POS = "max_deltagare måste vara större än 0"              # FR-2 (4)


def msg_duplicate(namn: str) -> str:  # FR-2 (5); value interpolated verbatim (P-5)
    return f"namn {namn} finns redan"


# --- FR-3 delete guard ---
MSG_UTRYMME_404 = "utrymmet finns inte"                            # FR-3/FR-4 (8)
MSG_AS_OF_FMT = ("as_of måste vara ett giltigt datum och tid på "
                 "formatet YYYY-MM-DDTHH:MM")                      # FR-3
MSG_FRAMTIDA = "utrymmet har framtida bokningar"                   # FR-3


# --- FR-4 bokningar validation (pinned order 1..10) ---
MSG_UTRYMME_ID_HELTAL = "utrymme_id måste vara ett heltal"         # FR-4 (1)
MSG_KONTAKTPERSON_EMPTY = "kontaktperson får inte vara tom"        # FR-4 (2)


def msg_start_fmt() -> str:  # FR-4 (3)
    return "start måste vara ett giltigt datum och tid på formatet YYYY-MM-DDTHH:MM"


def msg_slut_fmt() -> str:  # FR-4 (4)
    return "slut måste vara ett giltigt datum och tid på formatet YYYY-MM-DDTHH:MM"


MSG_EMPTY_INTERVAL = "bokningen kan inte vara tom — slut måste vara senare än start"  # FR-4 (5)
MSG_BACKWARDS = "start får inte vara efter slut"                   # FR-4 (6)
MSG_DELTARE_HELTAL = "deltagare måste vara ett heltal"             # FR-4 (7)
MSG_DELTARE_POS = "deltagare måste vara större än 0"               # FR-4 (7)


def msg_capacity(namn: str, max_deltagare: int, deltagare: int) -> str:
    # FR-4 (9): stored namn verbatim; EM DASH (U+2014) before "angivet".
    return f"utrymmet {namn} tar högst {max_deltagare} deltagare — angivet {deltagare}"


def msg_krock(namn: str, start: str, slut: str) -> str:
    # FR-4 (10): smallest-id colliding row; raw stored strings joined by a plain
    # hyphen-minus (U+002D).
    return (f"boken krockar med en befintlig bokning för {namn} "
            f"({start}-{slut})")


# --- FR-5 status machine ---
MSG_BOKNING_404 = "bokningen finns inte"                           # FR-5
MSG_STATUS_ORD = "status måste vara bekräftad eller avbokad"       # FR-5
MSG_REDAN_BEKRAFTAD = "bokningen är redan bekräftad"               # FR-5 table
MSG_OMGORA_NY = "bokningen är avbokad — gör en ny bokning i stället"  # FR-5 table
MSG_REDAN_AVBOKAD = "bokningen är redan avbokad"                   # FR-5 table


# --- FR-6 calendar ---
def msg_fran_fmt() -> str:  # FR-6 (same FR-4 datetime message, field "fran")
    return "fran måste vara ett giltigt datum och tid på formatet YYYY-MM-DDTHH:MM"


def msg_till_fmt() -> str:  # FR-6 (field "till")
    return "till måste vara ett giltigt datum och tid på formatet YYYY-MM-DDTHH:MM"


MSG_FRAN_TILL = "fran får inte vara större än till"  # FR-6, VERBATIM mirror of granskning (P-3)

# --- FR-7 statistik ---
MSG_MANAD = "manad måste vara YYYY-MM"                             # FR-7 (P-4 strict)


def detail(resp):
    """The pinned error body shape: {"detail": <str>} (P-1). Fails loudly with
    the raw body if the shape differs."""
    assert resp.status_code >= 400, (resp.status_code, resp.text[:300])
    body = resp.json()
    assert isinstance(body, dict) and "detail" in body, (
        "expected the pinned {'detail': ...} error shape (P-1); got %r" % (body,))
    return body["detail"]


def items(resp):
    body = resp.json()
    assert isinstance(body, dict) and isinstance(body.get("items"), list), (
        "expected the pinned {'items': [...]} shape (P-11); got %r" % (body,))
    return body["items"]
