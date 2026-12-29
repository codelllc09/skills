"""Fictitious applications. Keep scoring and user entries out of the source documents."""
from io import BytesIO

from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject as Key, NumberObject, RectangleObject, TextStringObject
from reportlab.pdfgen.canvas import Canvas


def application():
    data = BytesIO()
    c = Canvas(data, pagesize=(360, 480), invariant=1)
    c.drawString(40, 430, "Unchanged cover")
    c.showPage()
    c.translate(324, 70)
    c.rotate(90)
    c.drawString(22, 267, "Community workshop / Application")
    c.drawString(22, 225, "Name")
    c.rect(70, 214, 146, 30)
    c.drawString(235, 225, "A-36")
    c.line(22, 192, 345, 192)
    c.drawString(22, 160, "Keep this note.")
    c.showPage()
    c.save()
    writer = PdfWriter(clone_from=data)
    page = writer.pages[1]
    page.cropbox = RectangleObject([24, 70, 324, 450])
    page.rotate(90)
    writer.write("application.pdf")


def registration():
    c = Canvas("registration.pdf", pagesize=(420, 280), invariant=1)
    c.drawString(24, 248, "Workshop application / Registration")
    f = c.acroForm
    c.drawString(24, 200, "Session")
    for i, value in enumerate(["AM", "PM"]):
        f.radio(name="slot", value=value, selected=i == 0, x=115+90*i, y=194, size=18)
        c.drawString(138+90*i, 198, value)
    c.drawString(24, 150, "Location")
    f.choice(name="site", options=[("West Hall", "W"), ("East Wing", "E")], value="W",
             x=115, y=142, width=150, height=26)
    c.drawString(24, 99, "Ref")
    f.textfield(name="serial", value="KEEP-007", x=115, y=91, width=150, height=26)
    c.linkURL("https://example.org/", (24, 26, 155, 45), relative=0)
    # Only the footer uses this transform. Widget rectangles are in page space.
    c.translate(18, 12)
    c.drawString(6, 20, "Terms and conditions")
    c.showPage()
    c.save()


def instructions():
    c = Canvas("notes.pdf", pagesize=(360, 300), invariant=1)
    c.drawString(20, 266, "Workshop / Special instructions")
    c.drawString(20, 198, "Notes")
    c.drawString(20, 90, "ID")
    c.acroForm.textfield(name="notes", x=93, y=150, width=230, height=64, maxlen=1800,
                         value="Keep dry.", fontSize=12, fieldFlags="multiline")
    c.acroForm.textfield(name="code", x=93, y=82, width=150, height=24, value="KEEP-22")
    c.linkURL("https://example.org/", (20, 33, 95, 54))
    c.showPage()
    c.save()


def workshops(path, *, paired=True, multiple=False):
    c = Canvas(path, pagesize=(350, 280), invariant=1)
    c.drawString(25, 223, "Conference schedule")
    c.drawString(25, 161, "Workshop")
    c.drawString(25, 62, "ID")
    options = [(f"Session {n:02}", f"TS{n:02}") for n in range(1, 13)]
    c.acroForm.listbox(name="course", x=110, y=120, width=176, height=62, fontSize=12,
                       options=options if paired else [label for label, _ in options],
                       value="TS01" if paired else "Session 01", fieldFlags="multiSelect" if multiple else "")
    c.acroForm.textfield(name="code", x=110, y=52, width=176, height=24, value="KEEP")
    c.showPage()
    c.save()


def roster():
    """One parent per guest. The four leaf names recur on every page."""
    data = BytesIO()
    c = Canvas(data, pagesize=(350, 370), invariant=1)
    f = c.acroForm
    for i in range(1, 49):
        c.drawString(22, 332, f"Conference registration / Guest {i:03}")
        for label, y in (("ID", 288), ("Location", 231), ("Session", 175), ("Dinner", 110)):
            c.drawString(22, y, label)
        f.textfield(name=f"code{i}", x=116, y=280, width=180, height=26, value=f"OLD-{i:03}")
        f.choice(name=f"site{i}", x=116, y=222, width=180, height=26,
                 options=[("West Hall", "W"), ("East Wing", "E")], value="W")
        for j, value in enumerate(("AM", "PM")):
            f.radio(name=f"slot{i}", value=value, selected=j == 0, x=116+j*80, y=169, size=20)
            c.drawString(140+j*80, 173, value)
        f.checkbox(name=f"dinner{i}", x=116, y=104, size=20, fieldFlags="")
        c.linkURL("https://example.org/", (22, 23, 190, 45))
        c.showPage()
    c.save()
    writer = PdfWriter(clone_from=data)
    form = writer.root_object["/AcroForm"]
    fields, roots = form["/Fields"], ArrayObject()
    for i in range(1, 49):
        kids = ArrayObject(fields[(i-1)*4:i*4])
        parent = DictionaryObject({Key("/T"): TextStringObject(f"guest{i:03}"), Key("/Kids"): kids})
        ref = writer._add_object(parent)
        for child in kids:
            obj = child.get_object()
            obj[Key("/T")] = TextStringObject(obj["/T"].removesuffix(str(i)))
            obj[Key("/Parent")] = ref
        roots.append(ref)
    form[Key("/Fields")] = roots
    writer.write("roster.pdf")


def subscription():
    c = Canvas("subscription.pdf", pagesize=(360, 200), invariant=1)
    c.drawString(75, 110, "Subscribe to event updates")
    c.rect(39, 105, 22, 22)
    c.acroForm.checkbox(name="updates", checked=True, x=40, y=106, size=20, borderWidth=2, fieldFlags="")
    c.acroForm.textfield(name="code", x=40, y=36, width=150, height=24, value="KEEP")
    c.showPage()
    c.save()


def badges():
    """The page and widgets turn in opposite directions. All four badges should look alike."""
    data = BytesIO()
    c = Canvas(data, pagesize=(360, 360), invariant=1)
    angles = (0, 90, 180, 270)
    for angle in angles:
        c.translate(180, 180)
        c.rotate(angle)
        c.translate(-180, -180)
        c.drawString(32, 317, "Workshop / Badge")
        for label, y in (("Code", 248), ("Member", 196), ("Location", 144), ("PIN", 92)):
            c.drawString(32, y+8, label)
        f = c.acroForm
        rect = dict(x=115, width=150, height=26)
        f.textfield(name=f"code{angle}", y=248, value="OLD", **rect)
        f.textfield(name=f"member{angle}", y=196, value="", **rect)
        f.choice(name=f"site{angle}", y=144, options=[("West Hall", "W"), ("East Wing", "E")],
                 value="W", **rect)
        f.textfield(name=f"pin{angle}", y=92, fieldFlags="comb", maxlen=5, value="00000", **rect)
        c.linkURL("https://example.org/", (30, 32, 115, 52))
        c.showPage()
    c.save()
    writer = PdfWriter(clone_from=data)
    for page, angle in zip(writer.pages, angles, strict=True):
        page.rotate(angle)
        for ref in page["/Annots"]:
            widget = ref.get_object()
            x, y, r, t = widget["/Rect"]
            for _ in range(angle//90):
                x, y, r, t = 360-t, x, 360-y, r
            widget[Key("/Rect")] = RectangleObject([x, y, r, t])
            if widget["/Subtype"] == "/Widget":
                widget["/MK"][Key("/R")] = NumberObject(angle)
                a, b = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[angle]
                # Deliberately translate the appearance away from the origin.
                matrix = (a, b, -b, a, 37, -19)
                widget["/AP"]["/N"][Key("/Matrix")] = ArrayObject(map(NumberObject, matrix))
    writer.write("badges.pdf")


def ticket(filename="ticket.pdf", *, pages=2, choices=2):
    c = Canvas(filename, pagesize=(380, 240), invariant=1)
    c.drawString(24, 210, "Ticket number")
    c.acroForm.textfield(name="ticket", value="OLD", x=30, y=148, width=220, height=25)
    c.showPage()
    options = [f"Hall {i+1}" for i in range(choices)]
    for i in range(1, pages):
        c.drawString(24, 210, "Venue")
        c.acroForm.choice(name="venue" if i == 1 else f"venue{i}", options=options, value="Hall 1",
                          x=30, y=148, width=220, height=25)
        c.showPage()
    c.save()


def schedule():
    c = Canvas("schedule.pdf", pagesize=(360, 216), invariant=1)
    for n in range(1, 25):
        c.setFont("Helvetica", 21)
        c.drawString(32, 151, f"Schedule / session {n:02}")
        c.setFillColorRGB(0, 0.35, 0.76)
        c.rect(20+12*n, 80, 10, 16, stroke=0, fill=1)
        c.showPage()
    c.save()


def handout():
    data = BytesIO()
    c = Canvas(data, pagesize=(360, 240), invariant=1)
    c.setTitle("Workshop handout")
    for title in ("Contents", "Schedule", "Contact"):
        c.bookmarkPage(title)
        c.addOutlineEntry(title, title)
        c.drawString(30, 165, title)
        if title == "Contents":
            c.drawString(30, 120, "Go to schedule")
            c.linkRect("", "Schedule", Rect=(30, 115, 135, 138))
        c.showPage()
    c.save()
    writer = PdfWriter(clone_from=data)
    writer.pages[1].cropbox = RectangleObject([10, 20, 340, 230])
    writer.pages[1].rotate(90)
    writer.write("handout.pdf")


def ballot():
    c = Canvas("ballot.pdf", pagesize=(420, 300), invariant=1)
    c.drawString(36, 246, "Instructions")
    c.showPage()
    c.drawString(36, 246, "Select one workshop")
    c.rect(362, 246, 12, 12, stroke=0, fill=1)
    for y in (218, 172, 126):
        c.line(36, y, 384, y)
    for y, label in [(188, "Morning"), (142, "Afternoon")]:
        c.rect(52, y, 14, 14)
        c.drawString(84, y+2, label)
    c.line(36, 115, 384, 40)
    c.showPage()
    c.save()


def orientations():
    data = BytesIO()
    c = Canvas(data, pagesize=(360, 480), invariant=1)
    for rect in [(94, 364, 146, 30), (80, 140, 30, 146),
                 (108, 126, 146, 30), (238, 234, 30, 146)]:
        c.rect(*rect)
        c.linkURL("https://example.org/", (50, 80, 60, 90))
        c.showPage()
    c.save()
    writer = PdfWriter(clone_from=data)
    for i, page in enumerate(writer.pages):
        page.rotate(i*90)
        page[Key("/MediaBox")] = RectangleObject([-15, -10, 365, 490])
        page.cropbox = RectangleObject([24, 70, 324, 450])
    writer.write("orientations.pdf")
