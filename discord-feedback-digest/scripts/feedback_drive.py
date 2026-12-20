"""Drive-only publication. No public image URLs or persistent staging."""
import hashlib
import io
import json
import os
import re
from pathlib import Path

from docx import Document
from docx.shared import Inches
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from google.auth import default
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload
from PIL import Image

FOLDER = "1Vk1yDZMBgmlnYmi4Bmm1om1sE79iWhFn"
APP = "1H9NPvFsQNT9-likqKBeQLKpGLXjZaOng"
DRIVE = "0AOj8CrVI4bpTUk9PVA"
DOC = "application/vnd.google-apps.document"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
CHANNELS = ("1488485129058783272", "1554423633282338836")
ROUTES = {"reality": "User Constitution review", "request": "Solution Journal",
          "commitment": "Decision log", "incident": "Authorized pair"}
REVIEW_DOCS = {
    "reality": "14zsw2jGzpEdsptQI26ygAUNEz8oTdIswP5oyuRuJ0Jg",
    "request": "1xWwGPR0AmjqV5cx2OUAujzfh4RNmmDq1UweWtUSE0Z4",
    "commitment": "1-yr0BrOYHcDOQIN_O6P-XdTFhyS6liZXMtjLvOYty9o",  # Decisions tab
    "incident": "1-GuE9PKexGQ0ziTPG4ADg0QD-kpVi7bUHD1kJnSh180",  # private review instructions
}
TYPES = {"direct observation", "user report", "measurement", "team assumption", "AI hypothesis"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def source(row):
    channel, mid = row["channel"], row["id"]
    require(channel in CHANNELS and re.fullmatch(r"[0-9]{17,20}", mid)
            and re.fullmatch(rf"https://discord.com/channels/[0-9]+/{channel}/{mid}", row["jump_url"]),
            "Unexpected Discord source")
    return f"discord:{channel}:{mid}"


def records(rows, result):
    refs = {f"m{i}": r for i, r in enumerate(rows, 1)}
    ignored = set(result["non_feedback"])
    used = set()
    require(ignored <= refs.keys(), "Unknown non-feedback reference")
    output = []
    for item in result["items"]:
        ids = list(dict.fromkeys(item["messages"]))
        require(ids and set(ids) <= refs.keys() and not ignored.intersection(ids),
                "Invalid message citations")
        cited = [refs[i] for i in ids]
        require(item["audience"] == "mother", "Partner or uncertain scope requires private review")
        require(item["confidence"] in ("low", "medium", "high")
                and item["type"] in TYPES and item["route"] in ROUTES
                and item["priority"] in ("P0", "P1", "P2")
                and item["section"] in ("dev", "design", "l10n", "unclear"),
                "Invalid evidence classification")
        for key in ("title", "detail", "claim", "reason", "scope", "language",
                    "persona", "job", "independent_sources", "contradictions", "feature"):
            require(isinstance(item[key], str) and item[key].strip(), "Incomplete evidence")
        used.update(ids)
        output.append(dict(item, evidence=[source(r) for r in cited], sources=cited,
                           product="WeBuddhist App", partner="none", review="Draft for pair review"))
    require(used | ignored == refs.keys(), "Unaccounted messages")
    return sorted(output, key=lambda x: (x["priority"], x["section"], x["feature"]))


def link(p, label, url):
    rel = p.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), rel)
    run = p.add_run(label)
    run.underline = True
    h.append(run._r)
    p._p.append(h)


def render(items, seen):
    doc = Document()
    doc.add_heading("WeBuddhist App • Feedback", 0)
    doc.add_paragraph("User Evidence • Draft for community pair review")
    shots = {}
    for item in items:
        doc.add_heading(f"{item['priority']} | {item['section']} | {item['feature']} • {item['title']}", 1)
        doc.add_paragraph(item["detail"])
        doc.add_paragraph(f"Claim — {item['claim']} ({item['type']})")
        doc.add_paragraph(f"Confidence — {item['confidence']}. {item['reason']}")
        for key in ("scope", "language", "persona", "job", "independent_sources", "contradictions"):
            doc.add_paragraph(key.replace("_", " ").capitalize() + " — " + item[key])
        route = ROUTES[item["route"]]
        if item["priority"] == "P0":
            route += " • urgent review by authorized pair"
        link(doc.add_paragraph("Proposed destination — "), route,
             "https://docs.google.com/document/d/" + REVIEW_DOCS[item["route"]] + "/edit")
        if item.get("done"):
            doc.add_paragraph("Reported fixed • technical and user validation pending")
        for r in item["sources"]:
            p = doc.add_paragraph(r["timestamp"] + "  ")
            link(p, source(r), r["jump_url"])
            for filename in r["images"]:
                data = Path(filename).read_bytes()
                digest = hashlib.sha256(data).hexdigest()
                if digest in seen:
                    link(doc.add_paragraph(), "Previously captured screenshot",
                         "https://docs.google.com/document/d/" + seen[digest] + "/edit")
                elif digest not in shots:
                    with Image.open(io.BytesIO(data)) as img:
                        buf = io.BytesIO()
                        img.convert("RGB").save(buf, "PNG")
                        buf.seek(0)
                        doc.add_picture(buf, width=Inches(min(5, 6 * img.width / img.height)))
                    shots[digest] = True
                else:
                    doc.add_paragraph("Same screenshot as above.")
    if not items:
        doc.add_paragraph("No feedback in the reviewed messages.")
    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf, list(shots)


def check_acl(permissions, readers):
    require(readers and permissions and all(p["type"] == "user"
            and p.get("emailAddress", "").lower() in readers for p in permissions),
            "Unapproved or unverifiable Drive access")


class Drive:
    def __init__(self):
        creds, _ = default(scopes=["https://www.googleapis.com/auth/drive"])
        self.files = build("drive", "v3", credentials=creds).files()
        self.docs = build("docs", "v1", credentials=creds).documents()
        self.permissions = build("drive", "v3", credentials=creds).permissions()
        self.readers = set(os.environ["FEEDBACK_READERS"].lower().split())
        self.check_folder()

    def check_folder(self):
        f = self.files.get(fileId=FOLDER, supportsAllDrives=True,
                           fields="name,parents,driveId,trashed,inheritedPermissionsDisabled").execute()
        require(f["parents"] == [APP] and f["name"] == "Feedback" and f["driveId"] == DRIVE
                and not f.get("trashed") and f.get("inheritedPermissionsDisabled"),
                "Expected limited-access Feedback folder")
        self.check_permissions(FOLDER)

    def check_permissions(self, fid):
        result = self.permissions.list(fileId=fid, supportsAllDrives=True, pageSize=100,
            fields="nextPageToken,permissions(type,emailAddress)").execute()
        require(not result.get("nextPageToken"), "Review access list")
        check_acl(result["permissions"], self.readers)

    def verify(self, fid, props):
        self.check_permissions(fid)
        doc = self.docs.get(documentId=fid).execute()
        elements = [e for p in doc["body"]["content"] for e in p.get("paragraph", {}).get("elements", [])]
        links = {e["textRun"]["textStyle"].get("link", {}).get("url")
                 for e in elements if "textRun" in e}
        require(sum("inlineObjectElement" in e for e in elements) == int(props["images"]),
                "Image conversion incomplete")
        for key, value in props.items():
            if key.startswith("route"):
                require("https://docs.google.com/document/d/" + REVIEW_DOCS[value] + "/edit" in links,
                        "Missing review link")
            if key.startswith("src"):
                require(any(url and url.endswith("/" + value) for url in links), "Missing source link")

    def pilot(self, row, items):
        self.check_folder()
        result = self.files.list(q=f"'{FOLDER}' in parents and trashed=false and "
            "properties has { key='wb' and value='synthetic-v1' }",
            corpora="drive", driveId=DRIVE, supportsAllDrives=True, includeItemsFromAllDrives=True,
            fields="nextPageToken,incompleteSearch,files(id,properties)").execute()
        matches = result.get("files", [])
        require(len(matches) <= 1 and not result.get("nextPageToken")
                and not result.get("incompleteSearch"), "Check pilot inventory")
        if matches:
            self.verify(matches[0]["id"], matches[0]["properties"])
        else:
            self.publish([row], items, {}, False, pilot=True)

    def inventory(self):
        seed = json.loads(Path(__file__).with_name(".discord-feedback-state.json").read_text())
        self.watermarks = {c: int(seed[c]["last_message_id"]) for c in CHANNELS}
        done, shots = set(), {}
        token = None
        while True:
            page = self.files.list(q=f"'{FOLDER}' in parents and trashed=false",
                corpora="drive", driveId=DRIVE, supportsAllDrives=True, includeItemsFromAllDrives=True,
                fields="nextPageToken,incompleteSearch,files(id,mimeType,properties)", pageToken=token).execute()
            require(not page.get("incompleteSearch"), "Incomplete Drive listing")
            for f in page.get("files", []):
                props = f.get("properties", {})
                if props.get("wb") != "discord-v1":
                    continue
                require(f["mimeType"] == DOC, "Unexpected evidence format")
                self.verify(f["id"], props)
                if "cursor" in props:
                    channel, mid = props["cursor"].split(":")
                    require(f"discord:{channel}:{mid}" in props.values(), "Invalid cursor")
                    self.watermarks[channel] = max(self.watermarks[channel], int(mid))
                for k, v in props.items():
                    if k.startswith("msg"):
                        require(v not in done, "Duplicate source in Drive")
                        done.add(v)
                    if k.startswith("img"):
                        shots[v] = f["id"]
            token = page.get("nextPageToken")
            if not token:
                return done, shots

    def publish(self, rows, items, seen, incremental, pilot=False):
        data, images = render(items, seen)
        props = {"wb": "discord-v1", "images": str(len(images))}
        if pilot:
            props["wb"] = "synthetic-v1"
        if incremental:
            props["cursor"] = rows[-1]["channel"] + ":" + rows[-1]["id"]
        props.update({f"msg{i}": source(row) for i, row in enumerate(rows)})
        cited = sorted({s for item in items for s in item["evidence"]})
        props.update({f"src{i}": s.split(":")[-1] for i, s in enumerate(cited)})
        props.update({f"img{i}": digest for i, digest in enumerate(images)})
        routes = sorted({item["route"] for item in items})
        props.update({f"route{i}": route for i, route in enumerate(routes)})
        require(len(props) <= 30, "Split oversized evidence batch")
        self.check_folder()
        result = self.files.create(body={"name": ("TEST ONLY • " if pilot else "") + "Feedback • " + rows[0]["timestamp"][:10]
            + " • " + rows[0]["id"], "parents": [FOLDER], "mimeType": DOC, "properties": props},
            media_body=MediaIoBaseUpload(data, mimetype=DOCX), supportsAllDrives=True,
            fields="id,mimeType,parents,properties").execute()
        require(result["mimeType"] == DOC and result["parents"] == [FOLDER]
                and result["properties"] == props, "Drive publication incomplete")
        self.verify(result["id"], props)
        seen.update(dict.fromkeys(images, result["id"]))
